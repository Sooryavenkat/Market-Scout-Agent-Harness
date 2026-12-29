import time

class BudgetExceeded(Exception): pass

# per-scan caps for the services other than Places and the model (those have their own arguments)
DEFAULT_OTHER_CAPS = {"osm_geocode": 6, "osm_overpass": 10, "worldpop": 4}

class Budget:
    """Per-scan counters and caps for EVERY external service, plus an optional usage ledger (per-user and global limits)."""
    def __init__(self, max_places=6, max_llm=4, timeout_s=90, other_caps=None, ledger=None, user_id="local"):
        self.max_places, self.max_llm, self.timeout_s = max_places, max_llm, timeout_s
        self.other_caps = {**DEFAULT_OTHER_CAPS, **(other_caps or {})}
        self.counts = {"places": 0, "llm": 0, "osm_geocode": 0, "osm_overpass": 0, "worldpop": 0}
        self.ledger, self.user_id = ledger, user_id
        self.tokens_in = 0; self.tokens_out = 0; self.cost_usd = 0.0
        self.t0 = time.monotonic()
    places = property(lambda self: self.counts["places"])
    llm = property(lambda self: self.counts["llm"])
    def remaining_s(self): return max(0.0, self.timeout_s - (time.monotonic() - self.t0))
    def elapsed_ms(self): return int((time.monotonic() - self.t0) * 1000)
    def start_scan(self):
        """Once, before any paid call: per-user daily quota, global monthly capacity and the kill switch."""
        if self.ledger: self.ledger.check_can_start(self.user_id); self.ledger.record_scan(self.user_id)
    def use(self, service, n=1):
        """Count n calls of a service: per-scan cap first, then the ledger. Raises BudgetExceeded / QuotaExceeded."""
        cap = {"places": self.max_places, "llm": self.max_llm}.get(service, self.other_caps.get(service))
        if cap is not None and self.counts[service] + n > cap:
            raise BudgetExceeded(f"{service} call budget ({cap}) reached")
        if self.ledger: self.ledger.record(service, n, self.user_id)
        self.counts[service] += n
    def use_places(self, n=1): self.use("places", n)
    def use_llm(self): self.use("llm", 1)
    def add_usage(self, usage):
        self.tokens_in += int(usage.get("input_tokens", 0) or 0); self.tokens_out += int(usage.get("output_tokens", 0) or 0)
        self.cost_usd += float(usage.get("cost_usd", 0) or 0)
