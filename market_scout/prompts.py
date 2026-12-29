import hashlib, re
from . import ROOT

class PromptStore:
    """Loads prompts/*.prompt.md once. Files: 'version: N', then '## SYSTEM' and/or '## USER' parts."""
    def __init__(self, folder=None):
        self.p = {}
        for f in sorted((folder or ROOT / "prompts").glob("*.prompt.md")):
            txt = f.read_text(encoding="utf-8")
            ver = re.search(r"^version:\s*(\S+)", txt, re.M); ver = ver.group(1) if ver else "0"
            parts = {"system": "", "user": ""}
            for m in re.finditer(r"^## (SYSTEM|USER)\s*\n(.*?)(?=^## (?:SYSTEM|USER)\s*$|\Z)", txt, re.M | re.S):
                parts[m.group(1).lower()] = m.group(2).strip()
            self.p[f.name.split(".")[0]] = {**parts, "version": ver}
        self.version = "p" + hashlib.sha1("".join(f"{k}{v['system']}{v['user']}{v['version']}" for k, v in sorted(self.p.items())).encode()).hexdigest()[:8]
    def system(self, *names): return "\n\n".join(self.p[n]["system"] for n in names if self.p[n]["system"])
    def user(self, name, **kw):
        t = self.p[name]["user"]
        missing = set(re.findall(r"\{(\w+)\}", t)) - set(kw)
        if missing: raise KeyError(f"prompt {name}: undefined placeholders {missing}")
        for k, v in kw.items(): t = t.replace("{" + k + "}", str(v))
        return t
