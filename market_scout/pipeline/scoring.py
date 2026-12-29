"""Phase 3, Section 3: X / Y / Z scores (0-100)."""
from .metrics import ANCHORS

def norm(v, lo, hi):
    if v is None: return None
    if hi == lo: return 0.0
    return max(0.0, min(1.0, (v - lo) / (hi - lo))) * 100

def _wsum(terms):
    """terms: [(weight, normed|None)] -> (score|None, status). Missing terms are dropped and weights renormalised."""
    have = [(w, n) for w, n in terms if n is not None]
    if not have: return None, "null"
    tw = sum(w for w, _ in have)
    return sum(w * n for w, n in have) / tw, ("ok" if len(have) == len(terms) else "partial")

def sanitize_anchor_weights(w, default):
    try:
        w = {k: max(0.0, min(1.0, float(w.get(k, 0)))) for k in ANCHORS}
        s = sum(w.values())
        if s <= 0: raise ValueError
        return {k: v / s for k, v in w.items()}
    except Exception:
        s = sum(default.values()); return {k: v / s for k, v in default.items()}

def _sub_std(m, cfg):
    """Substitute count scaled to the standard analysis area, so a 500 m scan and a whole-PIN scan are comparable (the range in scoring.yaml is per standard area)."""
    v, a = m.get("competitors_substitute"), m.get("area_km2")
    if v is None or not a: return v
    return v * cfg.get("standard_area_km2", 16.0) / a

def score_xyz(m, cfg, anchor_weights=None):
    r, w = cfg["ranges"], cfg["weights"]
    n_x = {"competitors_per_10k": norm(m["competitors_per_10k"], *r["competitors_per_10k"]),
           "established_share_pct": norm(m["established_share_pct"], *r["established_share_pct"]),
           "competitors_substitute": norm(_sub_std(m, cfg), *r["competitors_substitute"])}
    if m["competitors_direct"] is None: x, xs = None, "null"        # Places failed -> X = null
    else: x, xs = _wsum([(w["x"][k], n_x[k]) for k in n_x])
    age = m.get("target_age_share_per_year_pct")
    n_z = {"target_age_share_pct": norm(age, *r["target_age_share_per_year_pct"]) if age is not None else norm(m["target_age_share_pct"], *r["target_age_share_pct"]), "density": norm(m["density"], *r["density"])}
    if m["population"] is None: z, zs = None, "null"                  # WorldPop failed -> Z = null
    else: z, zs = _wsum([(w["z"][k], n_z[k]) for k in n_z])
    wy = sanitize_anchor_weights(anchor_weights or {}, w["y_default"])
    n_y = {c: norm(m["anchor_density"][c], *r["anchor_density"][c]) for c in ANCHORS}
    y, ys = _wsum([(wy[c], n_y[c]) for c in ANCHORS])
    if sum(v is not None for v in n_y.values()) < int(cfg.get("anchors", {}).get("min_categories", 2)): y, ys = None, "null"   # too few OSM categories: NA, never a score from one category
    rnd = lambda v: None if v is None else round(v, 1)
    return {"scores": {"x_saturation_friction": rnd(x), "y_infrastructure_pull": rnd(y), "z_demographic_fit": rnd(z)},
            "status": {"x": xs, "y": ys, "z": zs}, "y_weights": {k: round(v, 3) for k, v in wy.items()},
            "norms": {"x": {k: rnd(v) for k, v in n_x.items()}, "y": {k: rnd(v) for k, v in n_y.items()}, "z": {k: rnd(v) for k, v in n_z.items()}}}
