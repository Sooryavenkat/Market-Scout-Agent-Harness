"""python cli.py usage   |   python cli.py "Cake Shop" 600116 [--area "street or landmark" [--radius 500|1000|1500|2000]] [--engine mock|claude_code|anthropic|gemini] [--sources live|replay] [--yes]"""
import argparse, asyncio, json, os, sys
from market_scout.config import load_env
from market_scout.pipeline.run import run_scan, cancel
from market_scout import runs as R

def _out(s): print(s.encode(sys.stdout.encoding or "utf-8", "replace").decode(sys.stdout.encoding or "utf-8", "replace"), flush=True)

async def amain(a):
    load_env()
    if a.engine: os.environ["ENGINE"] = a.engine
    if a.sources: os.environ["SOURCES"] = a.sources
    from market_scout.engines import get_engine
    engine = get_engine(a.engine or os.environ.get("ENGINE") or ("mock" if os.environ.get("SOURCES") == "replay" else "claude_code")); result = None; run_id = None; last_seq = 0
    try:
        async for ev in run_scan(a.business_type, a.location, area=a.area, radius_m=a.radius, level="area" if a.area else "pin", engine=engine, sources=a.sources, yes=a.yes, disable=tuple(a.disable or ())):
            run_id = ev["run_id"]; last_seq = ev["seq"]
            if ev["type"] == "result": result = ev["data"]; continue
            if ev["type"] in ("tool_call", "tool_result") and not a.verbose: continue
            if ev["type"] == "question":
                opts = ev["data"]["options"]
                for o in opts: _out(f"  [{o['id']}] {o['label']}")
                from market_scout.pipeline.run import respond
                respond(run_id, int(input("Pick a number: ")))
            _out(f"[{ev['stage']:<7}] {ev['type']:<13} {ev['message']}")
    except KeyboardInterrupt:
        if run_id: cancel(run_id)
        _out("Cancelled."); return 130
    if not result: return 1
    if a.json: _out(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        x = result["xyz_scores"]; _out(f"\nX {x['x_saturation_friction']}  Y {x['y_infrastructure_pull']}  Z {x['z_demographic_fit']}   (None = NA)")
        _out(f"Competitors: {len(result['competitors'])}   Run folder: runs/{run_id}")
        ai = result["analysis_area"]; _out("Area: " + (f"{ai['radius_m']} m around {ai['label']}" if ai["level"] == "address" else f"whole {ai.get('parent_label') or 'PIN'} area" + (f" (fallback: {ai['fallback_reason']})" if ai.get("fallback_reason") else "")))
        for n in result["data_quality"]["notes"]: _out(f"  note: {n}")
    return 0

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("business_type", nargs="?"); ap.add_argument("location", nargs="?")
    ap.add_argument("--engine"); ap.add_argument("--sources", choices=["live", "replay"])
    ap.add_argument("--area", help="street / address / landmark inside the PIN (street level scan)"); ap.add_argument("--radius", type=int, default=2000, help="metres: 500, 1000, 1500 or 2000 (default 2000)")
    ap.add_argument("--yes", action="store_true"); ap.add_argument("--json", action="store_true"); ap.add_argument("--verbose", action="store_true")
    ap.add_argument("--disable", nargs="*", choices=["census", "osm", "places", "zero", "llm"], help="dev/test: simulate a failed layer")
    if len(sys.argv) > 1 and sys.argv[1] == "usage":        # python cli.py usage   (needs QUOTAS=1 or quotas.enabled: true)
        load_env(); from market_scout.config import load_scoring; from market_scout.usage import get_ledger
        led = get_ledger(load_scoring())
        if not led: print("Usage limits are off (set QUOTAS=1 or quotas.enabled: true in config/scoring.yaml)."); return
        s = led.summary(); print("KILL SWITCH:", "ON" if s["kill_switch"] else "off")
        for k, v in s["month"].items(): print(f"  {k:<13} used {v['used']:>7}" + (f" / {v['cap']} ({v['pct']}%)" if v["cap"] else "  (no cap)") + ("   <-- ALERT" if v["alert"] else ""))
        print("Today by user:", s["today_by_user"] or "none"); return
    if len(sys.argv) > 1 and sys.argv[1] == "clean":        # python cli.py clean --older-than 30d
        days = int(sys.argv[sys.argv.index("--older-than") + 1].rstrip("d")) if "--older-than" in sys.argv else 30
        load_env(); print("removed", R.clean(days), "run(s)"); return
    a = ap.parse_args()
    if not a.business_type or not a.location: ap.error("business_type and location are required")
    sys.exit(asyncio.run(amain(a)))

if __name__ == "__main__": main()
