import os, httpx
BASE = "https://api.worldpop.org/v3"

class WorldPopError(Exception): pass

class WorldPop:
    def __init__(self, client=None, year=2025): self.client = client; self.year = year
    async def stats(self, bbox):
        S, N, W, E = bbox
        geo = {"type": "Polygon", "coordinates": [[[W, S], [E, S], [E, N], [W, N], [W, S]]]}
        h = {"X-API-Key": os.environ["WORLDPOP_API_KEY"]} if os.environ.get("WORLDPOP_API_KEY") else {}
        c = self.client or httpx.AsyncClient(timeout=30)
        out = {}
        for path in ("population", "agesex"):
            r = await c.post(f"{BASE}/{path}", json={"geojson": geo, "year": self.year}, headers=h)
            if r.status_code in (401, 403) and h: h = {}; r = await c.post(f"{BASE}/{path}", json={"geojson": geo, "year": self.year})
            if r.status_code != 200: raise WorldPopError(f"WorldPop /{path} HTTP {r.status_code}")
            out[path] = r.json()
        return {"total_population": out["population"]["total_population"], "area_km2": out["population"].get("area_km2"),
                "pyramid": out["agesex"]["agesex_pyramid"], "year": self.year}
