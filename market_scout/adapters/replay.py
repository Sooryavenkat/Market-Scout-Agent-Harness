"""Replay adapters: read the Phase 1 raw fixtures instead of calling the live sources (UI / test mode, no cost)."""
import asyncio, json, os
from .. import ROOT
from .osm_parse import normalize_geocode, parse_anchors

FX = ROOT / "fixtures" / "raw"
DELAY = float(os.environ.get("REPLAY_DELAY", "0.8"))
SUPPORTED = "600116"

def _load(name): return json.loads((FX / name).read_text(encoding="utf-8"))

class ReplayError(Exception): pass

class ReplayOsm:
    def __init__(self): self.d = _load("osm_600116.json")
    async def geocode(self, query):
        if query.lower() == "demo-ambiguous":      # DEMO ONLY: exercises the suburb picker with two options over the same sample data
            await asyncio.sleep(DELAY / 2); base = normalize_geocode(self.d["geocode_address"])[0]
            return [{**base, "display_name": "Porur, Chennai (demo option A)"}, {**base, "display_name": "Porur, Tamil Nadu (demo option B)"}]
        if "," in query and query.lower() != "demo-ambiguous": await asyncio.sleep(DELAY / 3); return []   # street-level lookups are not recorded
        if SUPPORTED not in query:
            raise ReplayError(f"Sample-data mode only has data for PIN {SUPPORTED}. Run with SOURCES=live for other locations.")
        await asyncio.sleep(DELAY / 2)
        return normalize_geocode(self.d["geocode_address"])
    async def anchors(self, lat, lon, bbox, radius_m, emit=None):
        await asyncio.sleep(DELAY * 1.5)
        calls = {k: v for k, v in self.d.items()}
        calls["search_category:office"] = self.d["search_category"]       # recorded as failed (rate-limited) in Phase 1
        calls["search_category:public_transport"] = self.d["search_category"]
        out = parse_anchors(calls, 1000)  # the recorded explore_area used radius 1000 m
        return out

class ReplayPlaces:
    async def geocode_area(self, text, budget=None, limit=5, **_ignored):
        await asyncio.sleep(DELAY / 3); return []     # sample data has no street-level lookup: scans fall back to the PIN area (demonstrates the fallback)
    def __init__(self, zero=False): self.zero = zero; self.calls = 0; self.d = _load("google_places_600116_cake_shop.json")
    async def search(self, text_query, bbox, max_pages=3, budget=None, **_ignored):
        await asyncio.sleep(DELAY)
        self.calls += 1                      # the fixture is ONE recorded "cake shop" search; later queries get no data
        if self.zero or self.calls > 1:
            if budget: budget.use_places(1)
            return {"places": [], "pages": 1, "cap_hit": False}
        places = [p for pg in self.d for p in pg["response"].get("places", [])]
        if budget: budget.use_places(len(self.d))
        return {"places": places, "pages": len(self.d), "cap_hit": False}

class ReplayWorldPop:
    def __init__(self): self.d = _load("worldpop_600116.json")
    async def stats(self, bbox):
        await asyncio.sleep(DELAY)
        return {"total_population": self.d["population"]["response"]["total_population"],
                "area_km2": self.d["population"]["response"]["area_km2"],
                "pyramid": self.d["agesex"]["response"]["agesex_pyramid"], "year": 2025}

def check_scope(business_type, location):
    """Sample-data mode only covers the Phase 1 fixtures (cake shops at PIN 600116)."""
    bt = business_type.lower()
    if not any(k in bt for k in ("cake", "bakery")):
        return "Sample-data mode only has competitor data for “Cake Shop” at PIN 600116. Use SOURCES=live for other business types."
    if location.replace(" ", "") != SUPPORTED and location.lower() != "demo-ambiguous":
        return f"Sample-data mode only has data for PIN {SUPPORTED}. Use SOURCES=live for other locations."
    return None
