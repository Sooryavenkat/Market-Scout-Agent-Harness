import json, time
from .guardrails import redact_obj
from .events import now

class Trace:
    def __init__(self, path): self.path = path; path.parent.mkdir(parents=True, exist_ok=True)
    def log(self, kind, **kw):
        rec = redact_obj({"ts": now(), "kind": kind, **kw})
        with open(self.path, "a", encoding="utf-8") as f: f.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
