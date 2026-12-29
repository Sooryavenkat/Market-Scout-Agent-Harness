"""Deterministic offline engine: writes text from the numbers it is given (no model, no network)."""
import json, re
from .base import Engine

PRESETS = [  # keyword -> (direct, substitute, types, anchor weights, age range)
    (("coffee", "cafe", "café"), (["specialty coffee shop", "cafe"], ["bakery", "tea shop"], ["coffee_shop", "cafe"],
        dict(offices=.35, education=.25, transit=.25, parking=.10, hospitals=.05), (20, 39))),
    (("cake", "bakery", "dessert"), (["cake shop", "bakery"], ["dessert shop", "sweet shop"], ["cake_shop", "bakery"],
        dict(offices=.2, education=.2, transit=.2, parking=.2, hospitals=.2), (20, 39))),
    (("dental", "dentist", "clinic"), (["dental clinic", "dentist"], ["orthodontist", "general clinic"], ["dentist", "dental_clinic"],
        dict(offices=.15, education=.1, transit=.2, parking=.25, hospitals=.3), (25, 59))),
    (("gym", "fitness"), (["gym", "fitness center"], ["yoga studio", "sports club"], ["gym", "fitness_center"],
        dict(offices=.3, education=.2, transit=.2, parking=.25, hospitals=.05), (18, 39))),
]

def _expand(bt):
    low = bt.lower()
    for keys, (d, s, t, w, a) in PRESETS:
        if any(k in low for k in keys):
            return {"normalized_business_type": low[:40], "direct_queries": d, "substitute_queries": s, "direct_place_types": t,
                    "anchor_weights": w, "target_age_range": {"min": a[0], "max": a[1]}, "rationale": "Mock engine preset for this business type.", "age_reason": "Sample data: this age band is typical for frequent walk-in customers of this kind of business."}
    return {"normalized_business_type": low[:40], "direct_queries": [low], "substitute_queries": [],
            "direct_place_types": [], "anchor_weights": dict(offices=.25, education=.2, transit=.25, hospitals=.15, parking=.15),
            "target_age_range": {"min": 20, "max": 44}, "rationale": "Mock engine default.", "age_reason": "Sample data: this age band is typical for frequent walk-in customers of this kind of business."}

def _fmt(v, nd=1):
    if v is None: return "NA"
    return f"{v:,.0f}" if abs(v) >= 1000 or float(v).is_integer() else f"{v:.{nd}f}"

class MockEngine(Engine):
    name = "mock"; model = "mock-1"
    def __init__(self, fail_summary=False): self.fail_summary = fail_summary
    async def generate_json(self, *, system, user, schema=None, task="", history=None):
        usage = {"input_tokens": len(user) // 4, "output_tokens": 120}
        if task == "expand":
            m = re.search(r"<untrusted_data>(.*?)</untrusted_data>", user, re.S)
            return _expand(m.group(1).strip() if m else ""), usage
        if task == "summarize":
            if self.fail_summary: raise RuntimeError("mock engine configured to fail")
            data = json.loads(re.search(r"<data>(.*?)</data>", user, re.S).group(1))
            return self._summary(data), usage
        raise ValueError(f"mock engine: unknown task {task}")
    def _summary(self, d):
        s, x = d["score_inputs"], d["xyz_scores"]
        nz = d.get("neighborhood", {})
        pop = _fmt(s.get("population")); dens = _fmt(s.get("density")); age = _fmt(s.get("target_age_share_pct"))
        parts = [f"About {pop} people live in the search area (density {dens} per km²)." if s.get("population") is not None else "Population data is unavailable (NA)."]
        if s.get("target_age_share_pct") is not None: parts.append(f"{age}% of residents are in the target age band.")
        ac = {k: v for k, v in (d.get("anchors") or {}).items() if v is not None}
        miss = [k for k, v in (d.get("anchors") or {}).items() if v is None]
        if ac: parts.append("Mapped anchors nearby: " + ", ".join(f"{k} {v}" for k, v in ac.items()) + ".")
        if miss: parts.append("Not available (NA): " + ", ".join(miss) + ".")
        if s.get("competitors_direct") is not None:
            parts.append(f"{s['competitors_direct']} direct and {s['competitors_substitute']} substitute competitors were found.")
        else: parts.append("Competitor data is unavailable (NA).")
        return {"narrative": " ".join(parts)}
    async def generate_text(self, *, system, user, task=""):
        raise ValueError("mock engine: report text is produced by the pipeline template (see pipeline/report.py)")
