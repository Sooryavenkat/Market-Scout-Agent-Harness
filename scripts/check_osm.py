import os, asyncio, json, _env
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "fixtures", "raw", "osm_600116.json")
P = StdioServerParameters(command=os.environ["OSM_MCP_COMMAND"], args=os.environ["OSM_MCP_ARGS"].split())
def txt(res):
    t = "".join(c.text for c in res.content if hasattr(c, "text"))
    try: return json.loads(t)
    except Exception: return t
async def one(name, args):
    """Fresh server per call (a long session was seen to drop); one retry."""
    for attempt in (1, 2):
        try:
            async with stdio_client(P) as (r, w):
                async with ClientSession(r, w) as s:
                    await s.initialize()
                    res = await s.call_tool(name, args)
                    return {"args": args, "isError": res.isError, "result": txt(res)}
        except BaseException as e:
            err = {"args": args, "isError": True, "error": repr(e)[:300]}
            await asyncio.sleep(5)
    return err
async def main():
    out = {}
    async def call(name, args):
        out[name] = await one(name, args)
        v = out[name].get("result", out[name].get("error"))
        print(name, "ERR" if out[name]["isError"] else "ok", "| bytes", len(json.dumps(v)), flush=True)
        await asyncio.sleep(10)
        return v
    g = await call("geocode_address", {"address": "600116 India"})
    lat, lon = float(g["lat"]), float(g["lon"])
    s_, n_, w_, e_ = [float(x) for x in g["boundingbox"]]
    await call("explore_area", {"latitude": lat, "longitude": lon, "radius": 1000})
    await call("analyze_neighborhood", {"latitude": lat, "longitude": lon, "radius": 1000})
    await call("search_category", {"category": "office", "min_latitude": lat-.02, "min_longitude": lon-.02, "max_latitude": lat+.02, "max_longitude": lon+.02})
    await call("find_nearby_places", {"latitude": lat, "longitude": lon, "radius": 1000, "limit": 5})
    await call("find_schools_nearby", {"latitude": lat, "longitude": lon, "radius": 1500})
    await call("find_parking_facilities", {"latitude": lat, "longitude": lon, "radius": 1000})
    json.dump(out, open(OUT, "w", encoding="utf-8"), indent=2, ensure_ascii=False)
asyncio.run(main())
