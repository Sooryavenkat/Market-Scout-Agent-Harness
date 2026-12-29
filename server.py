"""Local API + static UI (Phase 4). Binds to 127.0.0.1 only. `python server.py` (live) or `MOCK=1 python server.py` (sample data, no API cost)."""
import asyncio, io, json, os, sys
from pathlib import Path
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from market_scout.config import load_env, runs_dir
load_env()
if os.environ.get("MOCK") == "1":
    os.environ["SOURCES"] = "replay"; os.environ.setdefault("ENGINE", "mock")
from market_scout.pipeline.run import run_scan, respond, cancel
from market_scout import runs as R
import export as EX
from market_scout.config import load_scoring
from market_scout.usage import RateLimiter

PORT = int(os.environ.get("PORT", "8000"))
ALLOWED_ORIGINS = {f"http://127.0.0.1:{PORT}", f"http://localhost:{PORT}"}
ALLOWED_HOSTS = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}
_Q = (load_scoring().get("quotas") or {})
LIMITER = RateLimiter(int(os.environ.get("RATE_PER_MIN", _Q.get("rate_per_minute", 6))), 60)          # scans per IP per minute
MAX_CONCURRENT = int(os.environ.get("MAX_CONCURRENT_SCANS", _Q.get("max_concurrent_scans", 4)))   # scans running at once
app = FastAPI(title="Market Scout (local)", docs_url=None, redoc_url=None)

class RunState:
    def __init__(self): self.events = []; self.cv = asyncio.Condition(); self.done = False
STATE: dict[str, RunState] = {}

def is_replay(): return os.environ.get("SOURCES", "live").lower() == "replay"

@app.middleware("http")
async def guard(request: Request, call_next):
    """Reject other origins (a website open in your browser must not be able to spend your Places quota) and rebinding hosts."""
    if request.headers.get("host", "") not in ALLOWED_HOSTS: return JSONResponse({"error": "bad host"}, status_code=403)
    o = request.headers.get("origin")
    if o and o not in ALLOWED_ORIGINS: return JSONResponse({"error": "origin not allowed"}, status_code=403)
    if request.method not in ("GET", "HEAD") and not o and request.headers.get("sec-fetch-site", "same-origin") not in ("same-origin", "none"):
        return JSONResponse({"error": "origin not allowed"}, status_code=403)
    resp = await call_next(request)
    resp.headers["Cache-Control"] = "no-store"; resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp

async def _push(st: RunState, ev):
    async with st.cv: st.events.append(ev); st.cv.notify_all()

async def _consume(gen, st, first=None):
    try:
        async for ev in gen:
            await _push(st, ev)
            if first is not None and not first.done(): first.set_result(ev["run_id"])
    except Exception as e:
        await _push(st, {"run_id": "", "seq": len(st.events) + 1, "ts": "", "stage": "run", "type": "error", "message": "Unexpected server error.", "data": {"fatal": True}})
    finally:
        if first is not None and not first.done(): first.set_result(None)
        async with st.cv: st.done = True; st.cv.notify_all()

@app.get("/api/config")
def config(): return {"mode": "sample" if is_replay() else "live", "engine": os.environ.get("ENGINE") or ("mock" if is_replay() else "claude_code")}

@app.post("/api/scan")
async def start(request: Request):
    ip = request.client.host if request.client else "unknown"
    wait = LIMITER.check(ip)
    if wait: raise HTTPException(429, f"Too many scans from your address. Please try again in {wait} seconds.")
    if sum(1 for s in STATE.values() if not s.done) >= MAX_CONCURRENT: raise HTTPException(429, "The server is busy with other scans. Please try again in a minute.")
    body = await request.json()
    bt, loc = str(body.get("business_type", "")), str(body.get("location", ""))
    level = "area" if body.get("level") == "area" else "pin"; area = str(body.get("area", ""))[:120]; radius_m = body.get("radius_m")
    disable = tuple(d for d in body.get("disable", []) if d in ("census", "osm", "places", "zero", "llm")) if is_replay() else ()   # test switches: sample mode only
    st = RunState(); first = asyncio.get_running_loop().create_future()
    asyncio.create_task(_consume(run_scan(bt, loc, area=area, radius_m=radius_m, level=level, disable=disable, user_id=f"ip:{ip}"), st, first))
    run_id = await first
    if not run_id:
        err = next((e for e in st.events if e["type"] == "error"), None)
        raise HTTPException(500, err["message"] if err else "could not start")
    STATE[run_id] = st
    for e in st.events[:1]: pass
    return {"run_id": run_id}

@app.get("/api/scan/{run_id}/events")
async def events(run_id: str, request: Request):
    st = STATE.get(run_id)
    if st is None:                       # server restarted: replay the saved result instead
        try: info = R.load_run(run_id)
        except Exception: raise HTTPException(404, "unknown run")
        async def once():
            if info["result"]:
                yield "id: 1\ndata: " + json.dumps({"run_id": run_id, "seq": 1, "ts": "", "stage": "run", "type": "result", "message": "Loaded saved run.", "data": info["result"]}) + "\n\n"
        return StreamingResponse(once(), media_type="text/event-stream")
    start_at = int(request.headers.get("last-event-id") or request.query_params.get("from") or 0)
    async def gen():
        i = start_at
        while True:
            async with st.cv:
                while i >= len(st.events) and not st.done:
                    try: await asyncio.wait_for(st.cv.wait(), 15)
                    except asyncio.TimeoutError: break
                batch, finished = st.events[i:], st.done and i >= len(st.events)
            for ev in batch: i += 1; yield f"id: {i}\ndata: {json.dumps(ev, ensure_ascii=False)}\n\n"
            if finished: break
            if not batch: yield ": keep-alive\n\n"
            if await request.is_disconnected(): break
        yield "event: end\ndata: {}\n\n"
    return StreamingResponse(gen(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"})

@app.post("/api/scan/{run_id}/answer")
async def answer(run_id: str, request: Request):
    body = await request.json()
    if not respond(run_id, body.get("answer")): raise HTTPException(409, "no open question for this run")
    return {"ok": True}

@app.post("/api/scan/{run_id}/cancel")
def do_cancel(run_id: str): return {"cancelled": cancel(run_id)}

SAMPLE = ROOT / "fixtures" / "sample_result.json"

def _result(run_id):
    if run_id == "sample":  # the always-available sample output (Cake Shop @ 600116, recorded data)
        return {"result": json.loads(SAMPLE.read_text(encoding="utf-8"))}
    try: info = R.load_run(run_id)
    except Exception: raise HTTPException(404, "unknown run")
    if not info["result"]: raise HTTPException(409, "this run has no result")
    return info

@app.get("/api/scan/{run_id}")
def get_run(run_id: str): return _result(run_id)

@app.get("/api/scan/{run_id}/export")
def export(run_id: str, format: str = "csv", scope: str = "all", q: str = "", sort: str = ""):
    result = _result(run_id)["result"]
    rows = EX.filter_sort(result["competitors"], q[:100], sort[:30], scope if scope in ("all", "view") else "all")
    if format == "csv":
        if not rows: raise HTTPException(409, "no competitors to export")
        return Response(EX.to_csv(result, rows), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{EX.filename(result, "csv")}"'})
    if format == "pdf":
        buf = io.BytesIO(); EX.to_pdf(result, rows, buf)
        return Response(buf.getvalue(), media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{EX.filename(result, "pdf")}"'})
    raise HTTPException(400, "format must be csv or pdf")

@app.get("/")
def index(): return FileResponse(ROOT / "local_ui" / "index.html")
app.mount("/static", StaticFiles(directory=ROOT / "local_ui"), name="static")

if __name__ == "__main__":
    import uvicorn
    print(f"Market Scout: http://127.0.0.1:{PORT}  ({'SAMPLE DATA (MOCK=1)' if is_replay() else 'LIVE'})")
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")
