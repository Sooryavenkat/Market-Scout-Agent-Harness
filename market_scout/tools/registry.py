"""Single gate for every tool call: allow-list per stage, budget, logging, events."""
import time
from ..guardrails import redact

OSM_TOOLS = {"osm.geocode_address", "osm.explore_area", "osm.analyze_neighborhood", "osm.search_category",
             "osm.find_nearby_places", "osm.find_schools_nearby", "osm.find_parking_facilities"}
ALLOW = {
    "geocode": {"osm.geocode_address", "places.geocode_area"},
    "census": {"worldpop.stats"},
    "osm": (OSM_TOOLS - {"osm.geocode_address"}) | {"osm.anchors"},   # osm.anchors = bundle of the allow-listed OSM tools
    "places": {"places.search_text"},
}
BLOCKED_OSM = {"get_route_directions", "analyze_commute", "suggest_meeting_point", "reverse_geocode", "find_ev_charging_stations"}

# What each tool costs against the per-scan caps and the ledger. Places and model calls are counted exactly where they happen
# (adapters/places.py, _llm_json); OSM and WorldPop are worst-case estimates: geocode = MCP + possible Nominatim fallback, anchors = 5 Overpass calls.
SERVICE_COST = {"osm.geocode_address": ("osm_geocode", 2), "osm.anchors": ("osm_overpass", 5), "worldpop.stats": ("worldpop", 2)}

class ToolDenied(Exception): pass

class ToolRegistry:
    def __init__(self, emit, trace, budget):
        self.emit, self.trace, self.budget = emit, trace, budget
    async def call(self, stage, tool, fn, summarize=lambda r: {}, **args):
        if tool not in ALLOW.get(stage, set()):
            self.trace.log("tool_denied", stage=stage, tool=tool); raise ToolDenied(f"{tool} is not allowed in stage {stage}")
        if tool in SERVICE_COST: self.budget.use(*SERVICE_COST[tool])      # may raise BudgetExceeded / QuotaExceeded before anything is sent
        ev_stage = {"geocode": "osm"}.get(stage, stage)
        await self.emit(ev_stage, "tool_call", f"{tool}", {"tool": tool})
        t0 = time.monotonic(); status = "ok"
        try:
            res = await fn(**args); return res
        except BaseException as e:
            status = "error"; res = None; raise
        finally:
            ms = int((time.monotonic() - t0) * 1000)
            info = summarize(res) if status == "ok" else {}
            self.trace.log("tool", stage=stage, tool=tool, outcome=status, ms=ms, args=_short(args), result=info)
            await self.emit(ev_stage, "tool_result", f"{tool} {status}", {"tool": tool, "status": status, "ms": ms, "info": info})

def _short(a): return {k: (redact(v) if isinstance(v, str) and len(v) < 200 else "…") for k, v in a.items()}
