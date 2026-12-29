"""Record sample outputs + event streams from the replay sources (no API cost) for UI work and tests.
   python scripts/record_fixtures.py   ->  fixtures/results/*.result.json, fixtures/events/*.events.json"""
import asyncio, json, os, sys, pathlib
ROOT = pathlib.Path(__file__).resolve().parent.parent; sys.path.insert(0, str(ROOT))
os.environ["REPLAY_DELAY"] = "0"
from market_scout.pipeline.run import run_scan, respond

CASES = {"cake_600116_normal": ((), "600116"), "cake_600116_census_failed": (("census",), "600116"), "cake_600116_osm_failed": (("osm",), "600116"),
         "cake_600116_places_failed": (("places",), "600116"), "cake_600116_zero_competitors": (("zero",), "600116"),
         "cake_600116_llm_unavailable": (("llm",), "600116"), "cake_demo_ambiguous_suburb": ((), "demo-ambiguous"), "invalid_pin": ((), "12345")}

async def main():
    (ROOT / "fixtures" / "results").mkdir(parents=True, exist_ok=True); (ROOT / "fixtures" / "events").mkdir(parents=True, exist_ok=True)
    for name, (dis, loc) in CASES.items():
        evs = []
        async for e in run_scan("Cake Shop", loc, sources="replay", disable=dis):
            evs.append(e)
            if e["type"] == "question": respond(e["run_id"], 0)
        (ROOT / "fixtures" / "events" / f"{name}.events.json").write_text(json.dumps(evs, indent=1, ensure_ascii=False), encoding="utf-8")
        res = next((e["data"] for e in evs if e["type"] == "result"), None)
        if res: (ROOT / "fixtures" / "results" / f"{name}.result.json").write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
        print(f"{name:34} events={len(evs):3} last={evs[-1]['type']}")
asyncio.run(main())
