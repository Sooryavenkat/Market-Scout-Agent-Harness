"""Usage limits: per-scan counters, the ledger (per-user daily, global monthly, kill switch), the rate limiter and the server's 429s."""
import asyncio
import pytest
from market_scout.budget import Budget, BudgetExceeded
from market_scout.usage import UsageLedger, QuotaExceeded, RateLimiter, get_ledger
from market_scout.pipeline.run import run_scan
from market_scout.config import load_scoring

Q = {"per_user_daily": {"scans": 2}, "global_monthly": {"places": 10, "scans": 100}, "warn_at": 0.8}

@pytest.fixture
def ledger(tmp_path): return UsageLedger(tmp_path / "usage.db", Q)

def test_per_user_daily_scan_quota(ledger):
    for _ in range(2): ledger.check_can_start("a"); ledger.record_scan("a")
    with pytest.raises(QuotaExceeded, match="Daily limit"): ledger.check_can_start("a")
    ledger.check_can_start("b")                                   # another user is unaffected

def test_global_monthly_cap_refuses_and_does_not_count(ledger):
    assert ledger.record("places", 6, "a") == 0.6
    with pytest.raises(QuotaExceeded, match="monthly capacity"): ledger.record("places", 5, "b")
    assert ledger.summary()["month"]["places"]["used"] == 6        # the refused call was not counted
    ledger.record("places", 4, "b")                                # exactly at the cap is allowed
    with pytest.raises(QuotaExceeded): ledger.check_can_start("c")  # cap reached: no new scans start

def test_summary_alert_and_kill_switch(ledger, monkeypatch):
    ledger.record("places", 9, "a"); s = ledger.summary()
    assert s["month"]["places"]["pct"] == 90.0 and s["month"]["places"]["alert"] and s["today_by_user"]["a"]["places"] == 9
    monkeypatch.setenv("KILL_SWITCH", "1")
    with pytest.raises(QuotaExceeded, match="paused"): ledger.check_can_start("z")
    assert ledger.summary()["kill_switch"] is True

def test_quota_exceeded_is_a_budget_exceeded():                    # existing handlers (layers, LLM retry) treat it as "stop spending"
    assert issubclass(QuotaExceeded, BudgetExceeded)

def test_budget_counts_every_service_and_enforces_caps():
    b = Budget(max_places=3, max_llm=1, other_caps={"osm_overpass": 10, "worldpop": 4})
    b.use("osm_overpass", 5); b.use("osm_overpass", 5); b.use("worldpop", 2); b.use("worldpop", 2); b.use_places(3); b.use_llm()
    assert b.counts == {"places": 3, "llm": 1, "osm_geocode": 0, "osm_overpass": 10, "worldpop": 4}
    for svc in ("osm_overpass", "worldpop", "places", "llm"):
        with pytest.raises(BudgetExceeded): b.use(svc, 1)
    assert b.counts["places"] == 3                                  # a refused call is not counted

def test_budget_feeds_the_ledger(ledger):
    b = Budget(max_places=5, ledger=ledger, user_id="u1"); b.use_places(2)
    assert ledger.summary()["month"]["places"]["used"] == 2 and ledger.summary()["today_by_user"]["u1"]["places"] == 2
    b2 = Budget(max_places=50, ledger=ledger, user_id="u2")
    with pytest.raises(QuotaExceeded): b2.use_places(9)              # 2 + 9 > the global cap of 10

def test_get_ledger_is_off_by_default(tmp_path, monkeypatch):
    monkeypatch.delenv("QUOTAS", raising=False)
    assert get_ledger(load_scoring(), tmp_path / "u.db") is None
    monkeypatch.setenv("QUOTAS", "1"); assert get_ledger(load_scoring(), tmp_path / "u.db") is not None

def test_rate_limiter():
    r = RateLimiter(2, 60)
    assert r.check("ip", now=0) == 0 and r.check("ip", now=1) == 0
    assert r.check("ip", now=2) > 0 and r.check("other", now=2) == 0   # third is refused, another IP is fine
    assert r.check("ip", now=61) == 0                                  # the window slides

def _scan(ledger, user="u", **kw):
    async def go():
        return [e async for e in run_scan("Cake Shop", "600116", sources="replay", ledger=ledger, user_id=user, **kw)]
    return asyncio.run(go())

def test_scan_reports_api_calls_and_records_to_ledger(tmp_path):
    led = UsageLedger(tmp_path / "u.db", {"per_user_daily": {"scans": 5}})
    r = next(e["data"] for e in _scan(led) if e["type"] == "result")
    assert r["meta"]["api_calls"]["worldpop"] == 2 and r["meta"]["api_calls"]["osm_geocode"] == 2 and r["meta"]["api_calls"]["osm_overpass"] == 5
    m = led.summary()["month"]; assert m["scans"]["used"] == 1 and m["places"]["used"] == r["meta"]["places_requests"] and m["llm"]["used"] == r["meta"]["llm_calls"]

def test_scan_refused_before_any_paid_call_when_quota_is_used(tmp_path):
    led = UsageLedger(tmp_path / "u.db", {"per_user_daily": {"scans": 1}})
    _scan(led)
    evs = _scan(led)
    assert evs[-1]["type"] == "error" and "Daily limit" in evs[-1]["message"]
    assert not any(e["type"] == "tool_call" for e in evs)            # nothing was called
    assert any(e["type"] == "result" for e in _scan(led, user="someone-else"))

def test_global_cap_mid_scan_degrades_to_na_not_a_crash(tmp_path):
    led = UsageLedger(tmp_path / "u.db", {"global_monthly": {"places": 1}})
    r = next(e["data"] for e in _scan(led) if e["type"] == "result")
    assert r["xyz_scores"]["x_saturation_friction"] is None and r["xyz_scores"]["z_demographic_fit"] is not None

def test_server_returns_429_for_rate_limit_and_busy(monkeypatch):
    from fastapi.testclient import TestClient
    import server
    monkeypatch.setenv("SOURCES", "replay"); monkeypatch.setattr(server, "LIMITER", RateLimiter(1, 60))
    monkeypatch.setattr(server, "STATE", {"x": type("S", (), {"done": False})()}); monkeypatch.setattr(server, "MAX_CONCURRENT", 1)
    c = TestClient(server.app, base_url="http://127.0.0.1:8000"); body = {"business_type": "Cake Shop", "location": "600116"}
    r = c.post("/api/scan", json=body); assert r.status_code == 429 and "busy" in r.json()["detail"]
    r = c.post("/api/scan", json=body); assert r.status_code == 429 and "Too many scans" in r.json()["detail"]
