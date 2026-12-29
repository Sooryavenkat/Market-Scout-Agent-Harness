"""Plain-Python validators for every LLM output (never trust the model)."""
import json, re
from .metrics import ANCHORS

# fixed numbers the product itself states (per-10k basis, 0-100 scale, "established" thresholds, Places 60-result cap)
CONSTANTS = (10000, 100, 4.3, 200, 60)
_NUM = re.compile(r"(?<![\w.])\d[\d,]*(?:\.\d+)?(?![\w])")   # "10k" is a unit, not a number

def canon(tok):
    try: return ("%.6f" % float(str(tok).replace(",", ""))).rstrip("0").rstrip(".")
    except ValueError: return None

def variants(v):
    out = set()
    if isinstance(v, bool) or v is None: return out
    if isinstance(v, (int, float)):
        for nd in (0, 1, 2, 3): out.add(canon(round(v, nd)))
    return out

def allowed_numbers(*objs):
    """Every number the model is allowed to quote: all numbers in the data it was given (and their roundings)."""
    a = set(canon(c) for c in CONSTANTS)
    def walk(o):
        if isinstance(o, dict): [walk(v) for v in o.values()]
        elif isinstance(o, list): [walk(v) for v in o]
        elif isinstance(o, (int, float)): a.update(variants(o))
    for o in objs:
        walk(o)
        for t in _NUM.findall(json.dumps(o, ensure_ascii=False, default=str)): a.add(canon(t))
    a.discard(None); return a

def bad_numbers(text, allowed, small_ok=0):
    text = re.sub(r"(?m)^\s*(?:#+\s*)?\d+[.)]\s", "", text)            # list / section numbering
    bad = []
    for t in _NUM.findall(text):
        c = canon(t.rstrip(","))
        if c is None or c in allowed: continue
        if float(c) <= small_ok and float(c).is_integer(): continue
        bad.append(t)
    return sorted(set(bad))

def validate_expansion(o):
    """Returns (clean|None, problems)."""
    if not isinstance(o, dict): return None, ["output is not a JSON object"]
    if o.get("error"): return None, [f"model reported: {o['error']}"]
    p = []
    def strs(k, lo, hi):
        v = o.get(k)
        if not isinstance(v, list) or not all(isinstance(s, str) and 2 <= len(s) <= 60 for s in v): p.append(f"{k} must be a list of short strings"); return []
        if not lo <= len(v) <= hi: p.append(f"{k} must have {lo}-{hi} items")
        return v
    d = strs("direct_queries", 1, 3); s = strs("substitute_queries", 0, 3)
    t = o.get("direct_place_types", [])
    if not isinstance(t, list) or not all(isinstance(x, str) for x in t): p.append("direct_place_types must be a list of strings"); t = []
    ar = o.get("target_age_range") or {}
    try:
        lo, hi = int(ar["min"]), int(ar["max"])
        if not (0 <= lo < hi <= 80): p.append("target_age_range must satisfy 0 <= min < max <= 80")
    except Exception: p.append("target_age_range needs integer min and max"); lo, hi = 20, 44
    aw = o.get("anchor_weights")
    if not isinstance(aw, dict) or not all(isinstance(aw.get(k), (int, float)) for k in ANCHORS): p.append("anchor_weights must give a number for each of " + ", ".join(ANCHORS))
    if p: return None, p
    return {"normalized_business_type": str(o.get("normalized_business_type", ""))[:40], "direct_queries": d, "substitute_queries": s,
            "direct_place_types": t, "anchor_weights": {k: float(aw[k]) for k in ANCHORS}, "target_age_range": {"min": lo, "max": hi},
            "rationale": str(o.get("rationale", ""))[:300], "age_reason": str(o.get("age_reason", ""))[:220]}, []

def validate_summary(o, allowed):
    """The model writes one short narrative. It may not contain a number that is not in the data it was given."""
    if not isinstance(o, dict): return ["output is not a JSON object"]
    n = o.get("narrative"); p = []
    if not isinstance(n, str) or not n.strip(): p.append("narrative must be a non-empty string")
    elif len(n.split()) > 120: p.append("narrative is longer than 120 words")
    b = bad_numbers(n if isinstance(n, str) else "", allowed)
    if b: p.append("these numbers do not appear in the data: " + ", ".join(b))
    return p

def validate_result(result, fetched_ids, fetched_addresses):
    """Final integrity check on competitors: every one exists in the fetched Places data, addresses unchanged."""
    p = []
    for c in result.get("competitors", []):
        if c["place_id"] not in fetched_ids: p.append(f"competitor {c['name']!r} is not in the fetched Places data")
        elif fetched_addresses.get(c["place_id"]) != c.get("street_address"): p.append(f"address of {c['name']!r} was changed")
    return p
