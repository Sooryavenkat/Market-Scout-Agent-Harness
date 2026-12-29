"""
Market Scout - the arithmetic half of the harness (NO LLM in this file).

Teaching copy of the real code. Where the full version lives:
  market_scout/pipeline/metrics.py   (metrics + competitor building + relevance filter)
  market_scout/pipeline/scoring.py   (X / Y / Z scores)
  config/scoring.yaml                (the reference ranges and weights, scoring version 2)

THE IDEA: the model never calculates anything. Code turns raw data into metrics, and metrics
into three 0-100 scores. The model only receives the finished numbers and writes words about them.

    raw data  --->  METRICS (section A, B)  --->  SCORES X / Y / Z (section C)
    Places, OSM,    counts, density,                X = how crowded the market is   (higher = harder)
    WorldPop        shares, per-10k                 Y = nearby footfall drivers     (higher = better)
                                                    Z = how well people fit         (higher = better)

NA RULE: a missing value is None ("NA"), never 0. A score is None when its data is missing.
"""
from __future__ import annotations

import math
import re

# ==============================================================================
# 0. CONFIG (copied from config/scoring.yaml, version 2 - provisional street-level calibration)
# ==============================================================================

# Each metric is turned into 0-100 by comparing it with a fixed [low, high] reference range.
RANGES = {
    "competitors_per_10k": (0, 15),
    "established_share_pct": (0, 40),
    "competitors_substitute": (0, 60),           # per STANDARD area (see STANDARD_AREA_KM2)
    "target_age_share_per_year_pct": (1.0, 2.0),  # share of target-age residents / width of the age band
    "density": (1000, 20000),
    "anchor_density": {"offices": (0, 10), "education": (0, 4), "transit": (0, 12), "hospitals": (0, 5), "parking": (0, 3)},
}
WEIGHTS_X = {"competitors_per_10k": 0.5, "established_share_pct": 0.3, "competitors_substitute": 0.2}
WEIGHTS_Z = {"target_age_share_pct": 0.6, "density": 0.4}     # the age term uses the per-year share
Y_DEFAULT_WEIGHTS = {"offices": 0.25, "education": 0.2, "transit": 0.25, "hospitals": 0.15, "parking": 0.15}
ESTABLISHED = {"min_rating": 4.3, "min_reviews": 200}         # "established" = well reviewed AND busy
STANDARD_AREA_KM2 = 16.0                                      # a 2 km radius square (4 km x 4 km)
MIN_Y_CATEGORIES = 2                                          # Y is NA if fewer OSM categories came back
ANCHORS = ("offices", "education", "transit", "hospitals", "parking")


# ==============================================================================
# A. GEOMETRY HELPERS
# ==============================================================================

def area_km2(bbox):
    """bbox = [south, north, west, east] in degrees -> area in km2."""
    s, n, w, e = bbox
    return (n - s) * 111.32 * (e - w) * 111.32 * math.cos(math.radians((n + s) / 2))


def in_bbox(lat, lng, bbox):
    s, n, w, e = bbox
    return s <= lat <= n and w <= lng <= e


def square_bbox(lat, lng, radius_m):
    """Street / address level: a square of side 2 x radius around a point. Used for ALL three data sources."""
    d = radius_m / 111320
    dl = radius_m / (111320 * math.cos(math.radians(lat)))
    return [lat - d, lat + d, lng - dl, lng + dl]


def target_age_sum(pyramid, lo, hi):
    """WorldPop gives 5-year age groups. Sum the groups that fit fully inside [lo, hi]."""
    total = 0.0
    for group in pyramid:
        start = int(group["class"])
        end = 120 if start >= 90 else start + 4
        if start >= lo and end <= hi:
            total += group["female"] + group["male"]
    return total


# ==============================================================================
# B. COMPETITORS: dedupe, area check and the RELEVANCE FILTER
# ==============================================================================

GENERIC_WORDS = {"shop", "shops", "store", "stores", "center", "centre", "studio", "clinic", "parlour", "parlor",
                 "stall", "and", "the", "near", "for", "of", "bar", "house", "outlet", "in"}


def relevance_keywords(direct_queries, business_type=""):
    """Distinctive words of the business ('juice', 'gym', 'dental'). Generic words like 'shop' are ignored."""
    words = []
    for text in list(direct_queries) + [business_type]:
        words += re.findall(r"[a-z]{3,}", (text or "").lower())
    keep = [w for w in dict.fromkeys(words) if w not in GENERIC_WORDS]
    return keep or list(dict.fromkeys(words))


def is_relevant(name, primary_type, types, direct_types, keywords):
    """Found by a direct search, but is it really the same kind of business?
    Yes if its Google type is an expected type, or its name / type mentions a distinctive word."""
    if primary_type in direct_types or any(t in direct_types for t in (types or [])[:2]):
        return True
    text = f"{name or ''} {(primary_type or '').replace('_', ' ')}".lower()
    return any(k in text for k in keywords)


def build_competitors(search_runs, bbox, direct_types, keywords):
    """search_runs = [{"kind": "direct" | "substitute", "places": [...Google place dicts...]}]
    Returns (competitors, n_outside_area, n_irrelevant_dropped). One entry per unique place id."""
    seen, outside, irrelevant = {}, 0, set()
    for run in search_runs:
        for p in run["places"]:
            pid = p.get("id")
            if not pid:
                continue
            kind = run["kind"]
            name = (p.get("displayName") or {}).get("text", "(unnamed)")
            if p.get("primaryType") in direct_types or any(t in direct_types for t in p.get("types", [])[:2]):
                kind = "direct"                                    # its type says "same business": direct wins
            elif kind == "direct" and not is_relevant(name, p.get("primaryType"), p.get("types", []), direct_types, keywords):
                irrelevant.add(pid)                                # found by a direct search but a different business
                continue
            if pid in seen:
                if kind == "direct":
                    seen[pid]["kind"] = "direct"
                continue
            loc = p.get("location") or {}
            if loc.get("latitude") is None or not in_bbox(loc["latitude"], loc["longitude"], bbox):
                outside += 1                                       # outside the analysis area: ignored
                continue
            seen[pid] = {"place_id": pid, "name": name, "kind": kind, "category": p.get("primaryType"),
                         "rating": p.get("rating"), "review_count": p.get("userRatingCount"),
                         "business_status": p.get("businessStatus", "UNKNOWN"), "street_address": p.get("formattedAddress")}
    return list(seen.values()), outside, len(irrelevant - set(seen))


# ==============================================================================
# C. METRICS: raw layer results -> numbers
# ==============================================================================

def compute_metrics(bbox, census, anchors, places):
    """census / anchors / places are the three layer results (or {"status": "failed"}).
    Any number whose input is missing stays None (NA)."""
    area = area_km2(bbox)
    m = {"area_km2": round(area, 2), "population": None, "density": None,
         "target_age_share_pct": None, "target_age_share_per_year_pct": None,
         "competitors_direct": None, "competitors_substitute": None, "competitors_per_10k": None,
         "established_share_pct": None, "anchor_count": {c: None for c in ANCHORS}, "anchor_density": {c: None for c in ANCHORS}}

    if census.get("status") == "ok":                                # --- WorldPop -> Z inputs
        pop = census["population"]
        lo, hi = census["age_range"]
        m["population"] = round(pop)
        m["density"] = round(pop / area, 1)
        m["target_age_share_pct"] = round(target_age_sum(census["pyramid"], lo, hi) / pop * 100, 1)
        # Why per year? The raw share grows with the WIDTH of the age band the model picked (a 55-year band
        # always has a bigger share than a 23-year band). Dividing by the width makes areas comparable.
        m["target_age_share_per_year_pct"] = round(m["target_age_share_pct"] / max(1, hi - lo + 1), 3)

    if places.get("status") in ("ok", "partial"):                   # --- Google Places -> X inputs
        open_now = [c for c in places["competitors"] if c["business_status"] == "OPERATIONAL"]
        direct = [c for c in open_now if c["kind"] == "direct"]
        subst = [c for c in open_now if c["kind"] == "substitute"]
        m["competitors_direct"], m["competitors_substitute"] = len(direct), len(subst)
        strong = [c for c in direct if (c["rating"] or 0) >= ESTABLISHED["min_rating"] and (c["review_count"] or 0) >= ESTABLISHED["min_reviews"]]
        m["established_share_pct"] = round(len(strong) / len(direct) * 100, 1) if direct else 0.0
        if m["population"]:
            m["competitors_per_10k"] = round(len(direct) / m["population"] * 10000, 3)

    if anchors.get("status") in ("ok", "partial"):                  # --- OpenStreetMap -> Y inputs
        circle_km2 = math.pi * (anchors["radius_m"] / 1000) ** 2     # OSM searches a CIRCLE, so divide by circle area
        for c in ANCHORS:
            n = anchors["counts"].get(c)
            m["anchor_count"][c] = n
            m["anchor_density"][c] = round(n / circle_km2, 3) if n is not None else None
    return m


# ==============================================================================
# D. SCORES: metrics -> X / Y / Z (0-100)
# ==============================================================================

def norm(value, lo, hi):
    """Place a value on a 0-100 scale between two reference values (clamped)."""
    if value is None:
        return None
    return max(0.0, min(1.0, (value - lo) / (hi - lo))) * 100


def weighted(terms):
    """terms = [(weight, 0-100 or None)]. Missing terms are dropped and the weights renormalised ("partial")."""
    have = [(w, n) for w, n in terms if n is not None]
    if not have:
        return None, "null"
    total_w = sum(w for w, _ in have)
    return sum(w * n for w, n in have) / total_w, ("ok" if len(have) == len(terms) else "partial")


def clean_anchor_weights(w):
    """The model proposes weights per anchor type. Code clamps them to 0-1 and renormalises to sum 1;
    garbage falls back to the defaults. The model can never break the maths."""
    try:
        w = {k: max(0.0, min(1.0, float(w.get(k, 0)))) for k in ANCHORS}
        s = sum(w.values())
        if s <= 0:
            raise ValueError
        return {k: v / s for k, v in w.items()}
    except Exception:
        s = sum(Y_DEFAULT_WEIGHTS.values())
        return {k: v / s for k, v in Y_DEFAULT_WEIGHTS.items()}


def score_xyz(m, anchor_weights=None):
    r = RANGES

    # X: how crowded is the market? (higher = harder to enter)
    sub = m["competitors_substitute"]
    if sub is not None and m.get("area_km2"):
        sub = sub * STANDARD_AREA_KM2 / m["area_km2"]               # scale to the standard area so scans of any size compare
    n_x = {"competitors_per_10k": norm(m["competitors_per_10k"], *r["competitors_per_10k"]),
           "established_share_pct": norm(m["established_share_pct"], *r["established_share_pct"]),
           "competitors_substitute": norm(sub, *r["competitors_substitute"])}
    x, xs = (None, "null") if m["competitors_direct"] is None else weighted([(WEIGHTS_X[k], v) for k, v in n_x.items()])

    # Z: do the people here fit the customer? (higher = better)
    n_z = {"target_age_share_pct": norm(m["target_age_share_per_year_pct"], *r["target_age_share_per_year_pct"]),
           "density": norm(m["density"], *r["density"])}
    z, zs = (None, "null") if m["population"] is None else weighted([(WEIGHTS_Z[k], v) for k, v in n_z.items()])

    # Y: how many people-attracting places are nearby? (higher = better)
    wy = clean_anchor_weights(anchor_weights or {})
    n_y = {c: norm(m["anchor_density"][c], *r["anchor_density"][c]) for c in ANCHORS}
    y, ys = weighted([(wy[c], n_y[c]) for c in ANCHORS])
    if sum(v is not None for v in n_y.values()) < MIN_Y_CATEGORIES:  # one category is not enough to score honestly
        y, ys = None, "null"

    rnd = lambda v: None if v is None else round(v, 1)
    return {"scores": {"x_saturation_friction": rnd(x), "y_infrastructure_pull": rnd(y), "z_demographic_fit": rnd(z)},
            "status": {"x": xs, "y": ys, "z": zs}, "y_weights": {k: round(v, 3) for k, v in wy.items()}}
