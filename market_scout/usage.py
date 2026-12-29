"""Usage limits: a per-day / per-month ledger of every paid or rate-limited call, a rate limiter, and a kill switch.

Three layers of control (see phase_5_cloud_hosting_and_cache.md, Section 4b):
  1. per-scan caps ........ budget.py (always on)
  2. per-user and global .. UsageLedger below (off by default locally; `quotas.enabled` or env QUOTAS=1)
  3. per-IP rate + concurrent scans ... RateLimiter below + server.py

The ledger is a small SQLite file locally. In the cloud the same interface moves to Postgres (Phase 5).
Counts for Places and model calls are exact. OSM and WorldPop calls are worst-case estimates counted at the tool gate.
"""
import datetime as dt, os, sqlite3, time
from collections import defaultdict, deque
from pathlib import Path
from .budget import BudgetExceeded
from .config import runs_dir

SERVICES = ("scans", "places", "llm", "osm_geocode", "osm_overpass", "worldpop")

class QuotaExceeded(BudgetExceeded):
    """A per-user or global limit was reached. str(e) is safe to show to the user."""

def _utc(): return dt.datetime.now(dt.timezone.utc)
def _day(): return _utc().strftime("%Y-%m-%d")
def _month(): return _utc().strftime("%Y-%m")

class UsageLedger:
    def __init__(self, path, quotas):
        self.path, self.q = str(path), quotas or {}
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with self._conn() as c:
            c.execute("CREATE TABLE IF NOT EXISTS usage (period TEXT, scope TEXT, service TEXT, n INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (period, scope, service))")
    def _conn(self):
        c = sqlite3.connect(self.path, timeout=10, isolation_level=None); return c
    @staticmethod
    def _add(c, period, scope, service, n):
        c.execute("INSERT INTO usage VALUES (?,?,?,?) ON CONFLICT(period, scope, service) DO UPDATE SET n = n + excluded.n", (period, scope, service, n))
    @staticmethod
    def _get(c, period, scope, service):
        r = c.execute("SELECT n FROM usage WHERE period=? AND scope=? AND service=?", (period, scope, service)).fetchone()
        return r[0] if r else 0
    def _kill(self): return os.environ.get("KILL_SWITCH", "").lower() in ("1", "true", "yes") or bool(self.q.get("kill_switch"))

    def check_can_start(self, user_id):
        """Called once before any paid call. Raises QuotaExceeded with a message fit for the user."""
        if self._kill(): raise QuotaExceeded("Scans are temporarily paused. Please try again later.")
        cap = (self.q.get("per_user_daily") or {}).get("scans")
        with self._conn() as c:
            if cap is not None and self._get(c, _day(), f"user:{user_id}", "scans") >= int(cap):
                raise QuotaExceeded(f"Daily limit reached ({cap} scans per day). Please try again tomorrow.")
            for svc, gcap in (self.q.get("global_monthly") or {}).items():
                if gcap is not None and self._get(c, _month(), "global", svc) >= int(gcap):
                    raise QuotaExceeded("This service has reached its monthly capacity. Please try again later.")
    def record_scan(self, user_id):
        with self._conn() as c:
            self._add(c, _day(), f"user:{user_id}", "scans", 1); self._add(c, _month(), "global", "scans", 1)
    def record(self, service, n, user_id):
        """Reserve n calls of `service`. Refuses (QuotaExceeded) if the global monthly cap would be passed. Returns the fraction of the cap used."""
        gcap = (self.q.get("global_monthly") or {}).get(service)
        with self._conn() as c:
            c.execute("BEGIN IMMEDIATE")
            try:
                used = self._get(c, _month(), "global", service)
                if gcap is not None and used + n > int(gcap):
                    c.execute("ROLLBACK"); raise QuotaExceeded("This service has reached its monthly capacity. Please try again later.")
                self._add(c, _month(), "global", service, n); self._add(c, _day(), f"user:{user_id}", service, n)
                c.execute("COMMIT")
            except QuotaExceeded: raise
            except Exception:
                c.execute("ROLLBACK"); raise
        return (used + n) / int(gcap) if gcap else 0.0
    def summary(self):
        """{'month': {service: {'used': n, 'cap': n|None, 'pct': 0-100|None, 'alert': bool}}, 'today_by_user': {user: {service: n}}}"""
        warn = float(self.q.get("warn_at", 0.8)); caps = self.q.get("global_monthly") or {}
        with self._conn() as c:
            month = {s: self._get(c, _month(), "global", s) for s in SERVICES}
            rows = c.execute("SELECT scope, service, n FROM usage WHERE period=? AND scope LIKE 'user:%'", (_day(),)).fetchall()
        users = defaultdict(dict)
        for scope, svc, n in rows: users[scope[5:]][svc] = n
        out = {}
        for s, used in month.items():
            cap = caps.get(s); pct = round(used / cap * 100, 1) if cap else None
            out[s] = {"used": used, "cap": cap, "pct": pct, "alert": bool(cap) and used / cap >= warn}
        return {"month": out, "today_by_user": dict(users), "kill_switch": self._kill()}

def get_ledger(cfg, path=None):
    """None (no limits, local default) unless quotas.enabled or env QUOTAS=1."""
    q = (cfg or {}).get("quotas") or {}
    if not (q.get("enabled") or os.environ.get("QUOTAS", "").lower() in ("1", "true", "yes")): return None
    return UsageLedger(path or os.environ.get("USAGE_DB") or (runs_dir().parent / "usage.db"), q)

class RateLimiter:
    """Sliding window per key (an IP address). In memory, so per server instance; Phase 5 moves it to Redis or the front door."""
    def __init__(self, max_calls, window_s=60): self.max, self.window, self.hits = int(max_calls), float(window_s), defaultdict(deque)
    def check(self, key, now=None):
        """Returns 0 if allowed (and records the hit), otherwise the seconds to wait."""
        now = time.monotonic() if now is None else now; d = self.hits[key]
        while d and now - d[0] >= self.window: d.popleft()
        if len(d) >= self.max: return max(1, int(self.window - (now - d[0])) + 1)
        d.append(now); return 0
