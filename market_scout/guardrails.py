import re
from .config import secrets

_BT = re.compile(r"^[\w &'’\-./,()+]+$", re.UNICODE)
_PIN = re.compile(r"^[1-9]\d{5}$")
_PLACE = re.compile(r"^[^\W\d_][\w .,'’\-]*$", re.UNICODE)

RADII_M = (500, 1000, 1500, 2000)
DEFAULT_RADIUS_M = 2000          # the standard analysis radius for street / address level scans
_AREA = re.compile(r"^[\w .,'’\-/#&()]+$", re.UNICODE)

def validate_area(area):
    """Optional street / address / landmark text. Returns (area|None, error|None)."""
    a = (area or "").strip()
    if not a: return None, None
    if not 2 <= len(a) <= 80 or not _AREA.match(a): return None, "Street / address must be 2-80 characters (letters, digits and . , - / # & ( ) only)."
    return a, None

def clamp_radius(r):
    try: r = int(r)
    except Exception: return DEFAULT_RADIUS_M
    return r if r in RADII_M else DEFAULT_RADIUS_M

def validate_input(business_type, location):
    """Returns (business_type, location, kind, error). kind is 'pin' or 'suburb'."""
    bt = (business_type or "").strip(); loc = (location or "").strip()
    if not 1 <= len(bt) <= 60: return bt, loc, None, "Business type must be 1-60 characters."
    if not _BT.match(bt): return bt, loc, None, "Business type contains characters that are not allowed."
    if not loc: return bt, loc, None, "Enter a 6-digit PIN code or a suburb name."
    if loc.isdigit() or re.fullmatch(r"\d[\d ]*", loc):
        loc = loc.replace(" ", "")
        if not _PIN.match(loc): return bt, loc, None, "PIN code must be 6 digits and cannot start with 0."
        return bt, loc, "pin", None
    if not 2 <= len(loc) <= 60 or not _PLACE.match(loc): return bt, loc, None, "Suburb name must be 2-60 letters (optionally with a city)."
    return bt, loc, "suburb", None

def redact(text):
    if not isinstance(text, str): return text
    for s in secrets(): text = text.replace(s, "***")
    return text

def redact_obj(o):
    if isinstance(o, str): return redact(o)
    if isinstance(o, dict): return {k: redact_obj(v) for k, v in o.items()}
    if isinstance(o, list): return [redact_obj(v) for v in o]
    return o
