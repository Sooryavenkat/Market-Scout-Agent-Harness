"""Real MCP client (stdio) for the patched OSM server. A fresh server process per call (a long session was seen to drop)."""
import asyncio, json, math, os
from .osm_parse import normalize_geocode, parse_anchors

class OsmMcp:
    def __init__(self, call_timeout_s=25):
        self.call_timeout_s = call_timeout_s
    def _params(self):
        from mcp import StdioServerParameters
        cmd, args = os.environ.get("OSM_MCP_COMMAND"), os.environ.get("OSM_MCP_ARGS", "").split()
        if not cmd: raise RuntimeError("OSM_MCP_COMMAND is not set (see .env)")
        env = {"OVERPASS_URL": os.environ["OVERPASS_URL"]} if os.environ.get("OVERPASS_URL") else None
        return StdioServerParameters(command=cmd, args=args, env=env)
    ALLOWED = {"geocode_address", "explore_area", "analyze_neighborhood", "search_category", "find_nearby_places", "find_schools_nearby", "find_parking_facilities"}
    async def call(self, name, args):
        if name not in self.ALLOWED: raise PermissionError(f"OSM tool {name} is not on the allow-list")
        from mcp import ClientSession
        from mcp.client.stdio import stdio_client
        async def go():
            async with stdio_client(self._params(), errlog=open(os.devnull, 'w')) as (r, w):
                async with ClientSession(r, w) as s:
                    await s.initialize()
                    res = await s.call_tool(name, args)
                    t = "".join(c.text for c in res.content if hasattr(c, "text"))
                    try: t = json.loads(t)
                    except Exception: pass
                    return {"isError": bool(res.isError), "result": t}
        try: return await asyncio.wait_for(go(), self.call_timeout_s)
        except asyncio.TimeoutError: return {"isError": True, "result": f"Error executing tool {name}: timed out after {self.call_timeout_s}s"}
        except Exception as e: return {"isError": True, "result": f"Error executing tool {name}: {type(e).__name__}: {str(e)[:120]}"}
    async def geocode(self, query):
        res = normalize_geocode(await self.call("geocode_address", {"address": f"{query} India" if query.isdigit() else query}))
        return res or await self._nominatim(query)       # the MCP server returned nothing for suburb names in live tests; public Nominatim finds them

    async def _nominatim(self, query):
        """Direct OpenStreetMap Nominatim lookup (free, India only, up to 5 candidates). A generic client name is sent, as their usage policy asks."""
        import httpx
        try:
            async with httpx.AsyncClient(timeout=20, headers={"User-Agent": "market-scout-local/1.0"}) as c:
                r = await c.get("https://nominatim.openstreetmap.org/search", params={"q": f"{query} India" if query.isdigit() else query, "format": "jsonv2", "countrycodes": "in", "limit": 5})
            if r.status_code != 200: return []
            return normalize_geocode({"isError": False, "result": [{"lat": x["lat"], "lon": x["lon"], "boundingbox": x["boundingbox"], "display_name": x.get("display_name", "")} for x in r.json()]})
        except Exception:
            return []
    async def anchors(self, lat, lon, bbox, radius_m, emit=None):
        d = radius_m / 111000; dl = radius_m / (111000 * math.cos(math.radians(lat)))
        box = dict(min_latitude=lat - d, min_longitude=lon - dl, max_latitude=lat + d, max_longitude=lon + dl)
        jobs = {"explore_area": ("explore_area", {"latitude": lat, "longitude": lon, "radius": radius_m}),
                "find_schools_nearby": ("find_schools_nearby", {"latitude": lat, "longitude": lon, "radius": radius_m}),
                "find_parking_facilities": ("find_parking_facilities", {"latitude": lat, "longitude": lon, "radius": radius_m}),
                "search_category:office": ("search_category", {"category": "office", **box}),
                "search_category:public_transport": ("search_category", {"category": "public_transport", **box})}
        res = await asyncio.gather(*(self.call(t, a) for t, a in jobs.values()))
        return parse_anchors(dict(zip(jobs, res)), radius_m)
