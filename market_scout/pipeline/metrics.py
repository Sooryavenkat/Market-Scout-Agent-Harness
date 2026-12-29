"""Phase 3, Section 2: metric definitions. Plain arithmetic, no LLM. None = NA (never guessed)."""
import math, re

ANCHORS = ("offices", "education", "transit", "hospitals", "parking")
PRICE = {"PRICE_LEVEL_FREE": "Free", "PRICE_LEVEL_INEXPENSIVE": "₹", "PRICE_LEVEL_MODERATE": "₹₹",
         "PRICE_LEVEL_EXPENSIVE": "₹₹₹", "PRICE_LEVEL_VERY_EXPENSIVE": "₹₹₹₹"}

def area_km2(bbox):
    S, N, W, E = bbox
    return (N - S) * 111.32 * (E - W) * 111.32 * math.cos(math.radians((N + S) / 2))

def in_bbox(lat, lng, bbox):
    S, N, W, E = bbox
    return S <= lat <= N and W <= lng <= E

def target_age_sum(pyramid, lo, hi):
    """Sum 5-year cohorts fully inside [lo, hi] (a cohort 'class' is its start age; 90 = 90+)."""
    tot = 0.0
    for c in pyramid:
        s = int(c["class"]); e = 120 if s >= 90 else s + 4
        if s >= lo and e <= hi: tot += c["female"] + c["male"]
    return tot

def humanize(t): return (t or "").replace("_", " ").capitalize() if t else None

def price_tier(p):
    return PRICE.get(p.get("priceLevel")) if p.get("priceLevel") else None

def price_range_text(p):
    pr = p.get("priceRange")
    if not pr: return None
    try:
        a, b = pr["startPrice"], pr.get("endPrice")
        sym = "₹" if a.get("currencyCode") == "INR" else a.get("currencyCode", "") + " "
        return f"{sym}{a['units']}–{b['units']}" if b else f"{sym}{a['units']}+"
    except Exception: return None

GENERIC = {"shop", "shops", "store", "stores", "center", "centre", "studio", "clinic", "parlour", "parlor", "stall", "and", "the", "near", "for", "of", "bar", "house", "outlet", "in"}

def relevance_keywords(queries, business_type=""):
    """Distinctive words from the direct queries and the business type (generic words like shop/store/centre are dropped; kept only if nothing else is left)."""
    toks = []
    for q in list(queries) + [business_type]:
        toks += [t for t in re.findall(r"[a-z]{3,}", (q or "").lower())]
    keep = [t for t in dict.fromkeys(toks) if t not in GENERIC]
    return keep or list(dict.fromkeys(toks))

def is_relevant(name, primary_type, types, direct_types, keywords):
    """A place found by a direct query counts as a direct competitor only if its type is one of the expected types, or its name or category mentions a distinctive word of the business."""
    if primary_type in direct_types or any(t in direct_types for t in (types or [])[:2]): return True
    hay = " ".join([name or "", (primary_type or "").replace("_", " ")]).lower()
    return any(k in hay for k in keywords)

def build_competitors(search_runs, bbox, direct_types, keywords=None):
    """search_runs: [{kind:'direct'|'substitute', query, places:[...]}]. Dedupe by place.id (direct wins).
    Returns (competitors, n_outside)."""
    seen, outside, irrelevant = {}, 0, set()
    for run in search_runs:
        for p in run["places"]:
            pid = p.get("id")
            if not pid: continue
            kind = run["kind"]
            if p.get("primaryType") in direct_types or any(t in direct_types for t in p.get("types", [])[:2]): kind = "direct"
            elif kind == "direct" and keywords and not is_relevant((p.get("displayName") or {}).get("text", ""), p.get("primaryType"), p.get("types", []), direct_types, keywords):
                if pid not in seen and pid not in irrelevant: irrelevant.add(pid)
                continue   # found by a direct query but not the same kind of business: dropped, not counted
            if pid in seen:
                if kind == "direct": seen[pid]["kind"] = "direct"
                continue
            loc = p.get("location") or {}
            lat, lng = loc.get("latitude"), loc.get("longitude")
            if lat is None or lng is None or not in_bbox(lat, lng, bbox): outside += 1; continue
            seen[pid] = {"place_id": pid, "name": (p.get("displayName") or {}).get("text", "(unnamed)"),
                "category": humanize(p.get("primaryType")), "types": p.get("types", []), "kind": kind,
                "street_address": p.get("formattedAddress") or p.get("shortFormattedAddress"), "lat": lat, "lng": lng,
                "rating": p.get("rating"), "review_count": p.get("userRatingCount"), "price_tier": price_tier(p),
                "price_range": price_range_text(p), "business_status": p.get("businessStatus", "UNKNOWN"),
                "google_maps_uri": p.get("googleMapsUri"), "website": p.get("websiteUri")}
    dropped = len(irrelevant - set(seen))
    return list(seen.values()), outside, dropped

def compute_metrics(bbox, census, anchors, places, cfg):
    """census: {status, population, pyramid, age_range} | failed; anchors: osm_parse dict | None; places: {status, competitors, cap_hit}."""
    a = area_km2(bbox)
    m = {"area_km2": round(a, 2), "population": None, "density": None, "target_age_share_pct": None, "target_age_share_per_year_pct": None,
         "competitors_direct": None, "competitors_substitute": None, "competitors_per_10k": None, "established_share_pct": None,
         "anchor_count": {c: None for c in ANCHORS}, "anchor_density": {c: None for c in ANCHORS}, "anchor_area_km2": None,
         "search_cap_hit": False}
    if census and census.get("status") == "ok":
        pop = census["population"]; m["population"] = round(pop); m["density"] = round(pop / a, 1) if a else None
        lo, hi = census["age_range"]
        m["target_age_share_pct"] = round(target_age_sum(census["pyramid"], lo, hi) / pop * 100, 1) if pop else 0.0
        m["target_age_share_per_year_pct"] = round(m["target_age_share_pct"] / max(1, hi - lo + 1), 3)   # comparable across business types (the raw share grows with the width of the age band)
    if places and places.get("status") in ("ok", "partial"):
        op = [c for c in places["competitors"] if c["business_status"] == "OPERATIONAL"]
        d = [c for c in op if c["kind"] == "direct"]; s = [c for c in op if c["kind"] == "substitute"]
        m["competitors_direct"], m["competitors_substitute"] = len(d), len(s)
        e = cfg["established"]
        m["established_share_pct"] = round(sum(1 for c in d if (c["rating"] or 0) >= e["min_rating"] and (c["review_count"] or 0) >= e["min_reviews"]) / len(d) * 100, 1) if d else 0.0
        m["search_cap_hit"] = bool(places.get("cap_hit"))
        if m["population"]: m["competitors_per_10k"] = round(len(d) / m["population"] * 10000, 3)
    if anchors and anchors.get("status") in ("ok", "partial"):
        aa = math.pi * (anchors["radius_m"] / 1000) ** 2; m["anchor_area_km2"] = round(aa, 2)
        for c in ANCHORS:
            n = anchors["counts"].get(c)
            m["anchor_count"][c] = n; m["anchor_density"][c] = round(n / aa, 3) if n is not None else None
    return m
