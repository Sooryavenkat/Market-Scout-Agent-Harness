import json, shutil, time
from pathlib import Path
from .config import runs_dir

RESULT_FILES = ("result.json",)

def run_path(run_id):
    if not run_id or any(c in run_id for c in "/\\.") : raise ValueError("bad run id")
    return runs_dir() / run_id

def load_run(run_id):
    d = run_path(run_id)
    if not d.is_dir(): raise FileNotFoundError(run_id)
    res = d / "result.json"
    status = json.loads((d / "status.json").read_text(encoding="utf-8")) if (d / "status.json").exists() else {}
    return {"run_id": run_id, "result": json.loads(res.read_text(encoding="utf-8")) if res.exists() else None,
            "status": status.get("status", "complete" if res.exists() else "incomplete"),
            "files": sorted(str(p.relative_to(d)).replace("\\", "/") for p in d.rglob("*") if p.is_file())}

def list_runs():
    out = []
    for d in runs_dir().iterdir():
        if not d.is_dir(): continue
        q = d / "query.json"
        if not q.exists(): continue
        try: query = json.loads(q.read_text(encoding="utf-8"))
        except Exception: continue
        st = json.loads((d / "status.json").read_text(encoding="utf-8")) if (d / "status.json").exists() else {}
        out.append({"run_id": d.name, "business_type": query.get("business_type"), "location": query.get("location_input"),
                    "date": query.get("started_at"), "status": st.get("status", "incomplete"), "mode": query.get("mode")})
    return sorted(out, key=lambda r: r["date"] or "", reverse=True)

def clean(older_than_days):
    cut = time.time() - older_than_days * 86400; n = 0
    for d in runs_dir().iterdir():
        if d.is_dir() and d.stat().st_mtime < cut: shutil.rmtree(d); n += 1
    return n
