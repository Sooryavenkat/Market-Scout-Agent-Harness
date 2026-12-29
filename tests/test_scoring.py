import copy
from market_scout.config import load_scoring
from market_scout.pipeline.metrics import area_km2, target_age_sum
from market_scout.pipeline.scoring import score_xyz, norm, sanitize_anchor_weights

CFG = load_scoring()
EXAMPLE = {  # Phase 3, Section 4 worked example
    "population": 154823, "density": 10200, "target_age_share_pct": 37.6, "target_age_share_per_year_pct": 1.213, "competitors_direct": 14, "competitors_substitute": 22,
    "competitors_per_10k": 0.90, "established_share_pct": 35.7,
    "anchor_density": {"offices": 1.45, "education": 0.59, "transit": 0.92, "hospitals": 0.33, "parking": 0.72}}
W = dict(offices=.35, education=.25, transit=.25, hospitals=.05, parking=.10)

def test_worked_example():
    r = score_xyz(EXAMPLE, CFG, W)["scores"]
    assert abs(r["x_saturation_friction"] - 37.1) <= 0.1
    assert abs(r["y_infrastructure_pull"] - 13.4) <= 0.1
    assert abs(r["z_demographic_fit"] - 32.1) <= 0.1

def test_area():
    assert abs(area_km2([13.0210, 13.0550, 80.1380, 80.1750]) - 15.2) < 0.05

def test_norm_edges():
    assert norm(5, 0, 3) == 100 and norm(-1, 0, 3) == 0 and norm(1, 2, 2) == 0 and norm(None, 0, 1) is None

def test_null_rules():
    m = copy.deepcopy(EXAMPLE); m["population"] = None; m["density"] = None; m["target_age_share_pct"] = None; m["competitors_per_10k"] = None
    r = score_xyz(m, CFG, W)
    assert r["scores"]["z_demographic_fit"] is None and r["status"]["z"] == "null"
    assert r["status"]["x"] == "partial" and r["scores"]["x_saturation_friction"] is not None
    m2 = copy.deepcopy(EXAMPLE); m2["competitors_direct"] = None
    assert score_xyz(m2, CFG, W)["scores"]["x_saturation_friction"] is None
    m3 = copy.deepcopy(EXAMPLE); m3["anchor_density"] = {k: None for k in W}
    assert score_xyz(m3, CFG, W)["scores"]["y_infrastructure_pull"] is None
    m4 = copy.deepcopy(EXAMPLE); m4["anchor_density"]["offices"] = None
    assert score_xyz(m4, CFG, W)["status"]["y"] == "partial"

def test_weight_sanitising():
    d = CFG["weights"]["y_default"]
    w = sanitize_anchor_weights({"offices": 2, "education": 2}, d); assert abs(sum(w.values()) - 1) < 1e-9
    assert sanitize_anchor_weights("garbage", d) == {k: v / sum(d.values()) for k, v in d.items()}

def test_monotonic():
    base = score_xyz(EXAMPLE, CFG, W)["scores"]; m = copy.deepcopy(EXAMPLE); m["competitors_substitute"] = 30; m["competitors_per_10k"] = 1.5
    assert score_xyz(m, CFG, W)["scores"]["x_saturation_friction"] >= base["x_saturation_friction"]
    m = copy.deepcopy(EXAMPLE); m["anchor_density"]["offices"] = 3.0
    assert score_xyz(m, CFG, W)["scores"]["y_infrastructure_pull"] >= base["y_infrastructure_pull"]

def test_zero_competitors():
    m = copy.deepcopy(EXAMPLE); m.update(competitors_direct=0, competitors_substitute=0, competitors_per_10k=0.0, established_share_pct=0.0)
    assert score_xyz(m, CFG, W)["scores"]["x_saturation_friction"] == 0.0

def test_age_cohorts():
    py = [{"class": str(c), "female": 10, "male": 10} for c in range(0, 95, 5)]
    assert target_age_sum(py, 20, 39) == 80

def test_y_is_na_with_fewer_than_two_anchor_categories():
    cfg = CFG; m = {"competitors_per_10k": 1, "established_share_pct": 10, "competitors_substitute": 1, "competitors_direct": 5, "target_age_share_pct": 30, "density": 5000, "population": 1000,
                             "anchor_density": {"offices": None, "education": None, "transit": None, "hospitals": None, "parking": 0.0}}
    assert score_xyz(m, cfg)["scores"]["y_infrastructure_pull"] is None
    m["anchor_density"]["transit"] = 1.0
    assert score_xyz(m, cfg)["scores"]["y_infrastructure_pull"] is not None

def test_relevance_filter_drops_unrelated_direct_hits():
    from market_scout.pipeline.metrics import build_competitors, relevance_keywords
    kw = relevance_keywords(["juice shop", "fresh juice center"], "juice shop"); assert "juice" in kw and "shop" not in kw
    bbox = [0, 1, 0, 1]; loc = {"latitude": .5, "longitude": .5}
    mk = lambda i, name, pt: {"id": i, "displayName": {"text": name}, "primaryType": pt, "types": [pt], "location": loc}
    runs = [{"kind": "direct", "query": "juice shop", "places": [mk("a", "Fresh Juice Park", "restaurant"), mk("b", "Anna Jewellers", "jewelry_store"), mk("c", "Cool Corner", "juice_shop")]},
            {"kind": "substitute", "query": "cafe", "places": [mk("d", "Some Cafe", "cafe")]}]
    comps, outside, dropped = build_competitors(runs, bbox, {"juice_shop"}, kw)
    kinds = {c["place_id"]: c["kind"] for c in comps}
    assert kinds == {"a": "direct", "c": "direct", "d": "substitute"} and dropped == 1

def test_age_term_does_not_depend_on_band_width():
    from market_scout.pipeline.metrics import compute_metrics
    pyr = [{"class": f"{a:02d}", "female": 100.0, "male": 100.0} for a in range(0, 80, 5)]
    census = lambda lo, hi: {"status": "ok", "population": 1000.0 * 0 + sum(x["female"] + x["male"] for x in pyr), "pyramid": pyr, "age_range": (lo, hi)}
    bb = [13.0, 13.04, 80.0, 80.04]
    a = compute_metrics(bb, census(20, 39), None, None, CFG); b = compute_metrics(bb, census(20, 59), None, None, CFG)
    assert a["target_age_share_pct"] != b["target_age_share_pct"]
    assert abs(a["target_age_share_per_year_pct"] - b["target_age_share_per_year_pct"]) < 0.05
