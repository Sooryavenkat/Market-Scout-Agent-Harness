import os, json, time, requests, _env
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "fixtures", "raw", "worldpop_600116.json")
S, N, W, E = 12.9874806, 13.0778978, 80.1146548, 80.2068726   # bbox from OSM geocode "600116 India"
geo = {"type": "Polygon", "coordinates": [[[W, S], [E, S], [E, N], [W, N], [W, S]]]}
BASE = "https://api.worldpop.org/v3"
key = os.environ.get("WORLDPOP_API_KEY", "")
out = {"bbox_s_n_w_e": [S, N, W, E], "base": BASE}
def call(path, body, use_key):
    h = {"X-API-Key": key} if (use_key and key) else {}
    t0 = time.time(); r = requests.post(BASE + path, json=body, headers=h, timeout=60)
    j = r.json()
    return r, j, round(time.time() - t0, 2)
use_key = True
for name, path, body in [("population", "/population", {"geojson": geo, "year": 2025}),
                         ("agesex", "/agesex", {"geojson": geo, "year": 2025}),
                         ("agesex_20_39", "/agesex", {"geojson": geo, "year": 2025, "age_range": [20, 39]})]:
    r, j, secs = call(path, body, use_key)
    if r.status_code in (401, 403) and use_key:
        print("  key rejected:", r.status_code, j.get("error") or j.get("detail"), "-> retrying anonymously"); out["key_status"] = f"{r.status_code} {j}"; use_key = False
        r, j, secs = call(path, body, False)
    out[name] = {"request": {k: v for k, v in body.items() if k != "geojson"}, "http": r.status_code, "secs": secs, "limit_headers": {k: v for k, v in r.headers.items() if k.lower().startswith("x-ratelimit")}, "response": j}
    print(name, r.status_code, secs, "s | keys:", list(j.keys())[:15])
    print("   ", json.dumps(j)[:500])
json.dump(out, open(OUT, "w", encoding="utf-8"), indent=2, ensure_ascii=False)
