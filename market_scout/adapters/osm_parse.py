"""Shared OSM result parsing (used by the live MCP client and the replay adapter)."""
EDU_KEYS = ("school", "university", "college", "kindergarten")
HOSP_KEYS = ("hospital", "clinic")

def has_error(o, depth=0):
    """True if an 'error' key (or an error string) is hidden anywhere in a tool result (the server returns false zeros with isError=false)."""
    if depth > 6: return False
    if isinstance(o, str): return o.startswith("Error executing tool")
    if isinstance(o, dict): return "error" in o or any(has_error(v, depth + 1) for v in o.values())
    if isinstance(o, list): return any(has_error(v, depth + 1) for v in o[:50])
    return False

def ok(r): return bool(r) and not r.get("isError") and not has_error(r.get("result"))

def normalize_geocode(r):
    """Tool result -> list of candidates [{display_name, lat, lon, bbox:[S,N,W,E]}]."""
    if not ok(r): return []
    res = r["result"]; items = res if isinstance(res, list) else [res]
    out = []
    for it in items:
        try:
            lat, lon = float(it["lat"]), float(it["lon"])
            bb = [float(x) for x in it["boundingbox"]]
            out.append({"display_name": it.get("display_name", ""), "lat": lat, "lon": lon, "bbox": bb})
        except Exception: continue
    return out

def parse_anchors(calls, radius_m):
    """calls: {tool: {isError, result}} -> anchors dict with counts per category (None = NA)."""
    counts = {c: None for c in ("offices", "education", "transit", "hospitals", "parking")}
    errors, sources, names = {}, {}, {}
    ex = calls.get("explore_area")
    cats = None
    if ok(ex):
        cats = ex["result"].get("categories", {})
        amen = cats.get("amenity", {}) or {}
        counts["hospitals"] = sum(len(amen.get(k, [])) for k in HOSP_KEYS); sources["hospitals"] = "explore_area"
        counts["parking"] = len(amen.get("parking", [])); sources["parking"] = "explore_area"
        counts["education"] = sum(len(amen.get(k, [])) for k in EDU_KEYS); sources["education"] = "explore_area"
        names["education"] = _names(amen, EDU_KEYS); names["hospitals"] = _names(amen, HOSP_KEYS)
    else: errors["explore_area"] = _err(ex)
    sc = calls.get("find_schools_nearby")
    if ok(sc):
        n = _count(sc["result"]);
        if n is not None: counts["education"] = n; sources["education"] = "find_schools_nearby"
    else: errors["find_schools_nearby"] = _err(sc)
    pk = calls.get("find_parking_facilities")
    if ok(pk):
        n = _count(pk["result"])
        if n is not None: counts["parking"] = n; sources["parking"] = "find_parking_facilities"
    else: errors["find_parking_facilities"] = _err(pk)
    for key, tool in (("offices", "search_category:office"), ("transit", "search_category:public_transport")):
        r = calls.get(tool)
        if ok(r):
            n = _count(r["result"])
            if n is not None: counts[key] = n; sources[key] = tool
        else: errors[tool] = _err(r)
    got = [v for v in counts.values() if v is not None]
    status = "failed" if not got else ("ok" if len(got) == len(counts) else "partial")
    return {"status": status, "radius_m": radius_m, "counts": counts, "names": names, "sources": sources, "errors": errors}

def _names(amen, keys, limit=8):
    out = []
    for k in keys:
        for it in amen.get(k, []):
            n = (it.get("name") or "").strip() if isinstance(it, dict) else ""
            if n and n.lower() != "unnamed" and n not in out: out.append(n[:70])
    return out[:limit]

def _count(res):
    if not isinstance(res, dict): return None
    for k in ("count", "total_count", "total"):
        if isinstance(res.get(k), int): return res[k]
    for k in ("results", "schools", "facilities", "parking_facilities", "places"):
        if isinstance(res.get(k), list): return len(res[k])
    return None

def _err(r):
    if not r: return "not run"
    res = r.get("result", r.get("error"))
    return (str(res)[:160] if isinstance(res, str) else "tool reported an error inside its result") if True else ""
