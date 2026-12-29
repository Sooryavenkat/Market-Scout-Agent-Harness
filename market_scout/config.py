import os, yaml
from . import ROOT

def load_env(path=None):
    p = path or ROOT / ".env"
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"'))

def load_scoring(path=None):
    return yaml.safe_load((path or ROOT / "config" / "scoring.yaml").read_text(encoding="utf-8"))

def runs_dir():
    d = ROOT / os.environ.get("RUNS_DIR", "runs"); d.mkdir(parents=True, exist_ok=True); return d

def secrets():
    """Values that must never appear in logs, events or files."""
    out = []
    for k, v in os.environ.items():
        if any(t in k.upper() for t in ("KEY", "TOKEN", "SECRET")) and len(v) >= 8:
            out.append(v)
    return out
