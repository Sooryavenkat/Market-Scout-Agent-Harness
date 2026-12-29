"""run_scan: fixed stages, three data layers in parallel and isolated, LLM only for language. Yields typed events."""
import asyncio, json, math, os, re, uuid, time
from pathlib import Path
from .. import ROOT
from ..config import load_scoring, runs_dir, load_env
from ..events import make_event, now
from ..guardrails import validate_input, validate_area, clamp_radius, redact, redact_obj
from ..budget import Budget, BudgetExceeded
from ..usage import get_ledger, QuotaExceeded
from ..trace import Trace
from ..prompts import PromptStore
from ..engines import get_engine
from ..adapters import get_adapters
from ..tools.fs import RunFs
from ..tools.registry import ToolRegistry, ToolDenied
from . import metrics as M, scoring as S, validate_output as V

SCORING_CFG = None
_ACTIVE: dict[str, asyncio.Task] = {}
_QUESTIONS: dict[str, asyncio.Future] = {}
_SENTINEL = object()

class Fatal(Exception): pass

class Ctx:
    def __init__(self, run_id, cfg, engine, prompts, adapters, disable, seq_start=0, user_id="local", ledger=None):
        self.run_id, self.cfg, self.engine, self.prompts, self.adapters, self.disable = run_id, cfg, engine, prompts, adapters, set(disable or ())
        self.area_info = {"level": "pin", "requested_level": "pin", "radius_m": None, "label": None, "area_input": None, "fallback_reason": None}; self.anchor_radius = None
        self.dir = runs_dir() / run_id; self.fs = RunFs(self.dir) if self.dir.exists() else None
        self.q: asyncio.Queue = asyncio.Queue(); self.seq = seq_start
        lim = cfg["limits"]
        self.budget = Budget(int(os.environ.get("MAX_PLACES_REQUESTS", lim["max_places_requests"])), int(os.environ.get("MAX_LLM_CALLS", lim["max_llm_calls"])),
                             int(os.environ.get("RUN_TIMEOUT_S", lim["run_timeout_s"])),
                             other_caps={k[4:]: v for k, v in lim.items() if k in ("max_osm_geocode", "max_osm_overpass", "max_worldpop")}, ledger=ledger, user_id=user_id)
        self.trace = None; self.registry = None; self.notes = []; self.cancelled = False
    def init_dir(self):
        self.dir.mkdir(parents=True, exist_ok=True); self.fs = RunFs(self.dir); self.trace = Trace(self.dir / "trace.jsonl")
        self.registry = ToolRegistry(self.emit, self.trace, self.budget)
    async def emit(self, stage, type_, message, data=None):
        self.seq += 1
        ev = make_event(self.run_id, self.seq, stage, type_, redact(message), redact_obj(data or {}))
        if self.trace: self.trace.log("event", stage=stage, type=type_, message=ev["message"])
        await self.q.put(ev)
    def save(self, name, obj): self.fs.write_file(name, json.dumps(redact_obj(obj), indent=2, ensure_ascii=False, default=str))
    def layer_timeout(self, key="layer_timeout_s"): return max(5.0, min(self.cfg["limits"][key], self.budget.remaining_s() - 8))

# ------------------------------------------------------------------ public interface
async def run_scan(business_type, location, *, area=None, radius_m=None, level="pin", engine=None, adapters=None, disable=(), yes=False, sources=None, user_id="local", ledger="auto"):
    """Async generator of events. `disable` (dev/test only): subset of {census, osm, places, zero, llm}."""
    load_env()
    cfg = load_scoring()
    prompts = PromptStore()
    adapters = adapters or get_adapters(sources, disable)
    if engine is None:
        replay = (sources or os.environ.get("SOURCES", "live")).lower() == "replay"
        engine = get_engine(os.environ.get("ENGINE") or ("mock" if replay else "claude_code"))
    if "llm" in disable:
        from ..engines.mock import MockEngine; engine = MockEngine(fail_summary=True)
    run_id = uuid.uuid4().hex[:12]
    ctx = Ctx(run_id, cfg, engine, prompts, adapters, disable, user_id=user_id, ledger=get_ledger(cfg) if ledger == "auto" else ledger)
    ctx.init_dir()
    task = asyncio.create_task(_producer(ctx, business_type, location, yes, area, radius_m, level))
    _ACTIVE[run_id] = task
    try:
        while True:
            ev = await ctx.q.get()
            if ev is _SENTINEL: break
            yield ev
    finally:
        if not task.done(): task.cancel()
        _ACTIVE.pop(run_id, None)

def cancel(run_id):
    t = _ACTIVE.get(run_id)
    if t and not t.done(): t.cancel(); return True
    return False

def respond(run_id, answer):
    f = _QUESTIONS.get(run_id)
    if f and not f.done(): f.set_result(answer); return True
    return False

# ------------------------------------------------------------------ producer
async def _producer(ctx, business_type, location, yes, area=None, radius_m=None, level="pin"):
    status = "complete"
    try:
        await asyncio.wait_for(_pipeline(ctx, business_type, location, yes, area, radius_m, level), ctx.budget.timeout_s + 15)
    except asyncio.CancelledError:
        status = "cancelled"; await ctx.emit("run", "error", "Run cancelled.", {"cancelled": True})
    except asyncio.TimeoutError:
        status = "failed"; await ctx.emit("run", "error", "The run exceeded its time budget.", {"fatal": True})
    except Fatal as e:
        status = "failed"; await ctx.emit("run", "error", str(e), {"fatal": True})
    except Exception as e:
        status = "failed"; ctx.trace.log("crash", error=f"{type(e).__name__}: {e}")
        await ctx.emit("run", "error", "Something went wrong while running the scan. See trace.jsonl in the run folder.", {"fatal": True})
    finally:
        try: ctx.fs.write_file("status.json", json.dumps({"status": status, "finished_at": now()}))
        except Exception: pass
        _QUESTIONS.pop(ctx.run_id, None)
        await ctx.q.put(_SENTINEL)

async def _llm_json(ctx, task, system_names, user, schema, validator):
    """Single-shot LLM call + validator + up to 2 retries with the specific problems. Returns (obj|None, problems)."""
    system = ctx.prompts.system(*system_names); history = []; last = ["no output"]
    for attempt in range(3):
        try: ctx.budget.use_llm()
        except BudgetExceeded as e: return None, [str(e)]
        t0 = time.monotonic()
        try:
            out, usage = await asyncio.wait_for(ctx.engine.generate_json(system=system, user=user, schema=schema, task=task, history=history or None), 120)
        except asyncio.CancelledError: raise
        except Exception as e:
            ctx.trace.log("llm", task=task, status="error", error=f"{type(e).__name__}: {str(e)[:200]}", prompt_version=ctx.prompts.version); return None, [f"engine error: {str(e)[:120]}"]
        ctx.budget.add_usage(usage)
        problems = validator(out)
        ctx.trace.log("llm", task=task, status="ok" if not problems else "invalid", problems=problems[:5], attempt=attempt, ms=int((time.monotonic() - t0) * 1000), prompt_version=ctx.prompts.version, **usage)
        if not problems: return out, []
        last = problems
        history = [user, json.dumps(out, ensure_ascii=False), ctx.prompts.user("retry", problems="\n".join(f"- {p}" for p in problems))]
    return None, last

# ------------------------------------------------------------------ pipeline
async def _pipeline(ctx, business_type, location, yes, area=None, radius_m=None, level="pin"):
    started = now(); mode = ctx.adapters.mode
    await ctx.emit("run", "stage_started", "Validating input…")
    try: ctx.budget.start_scan()          # per-user daily quota, global monthly capacity, kill switch (only when quotas are enabled)
    except QuotaExceeded as e: raise Fatal(str(e))
    bt, loc, kind, err = validate_input(business_type, location)
    if err: raise Fatal(err)
    level = "area" if level == "area" else "pin"
    area_txt, aerr = validate_area(area) if level == "area" else (None, None)
    if aerr: raise Fatal(aerr)
    if level == "area" and not area_txt: raise Fatal("Enter a street, address or landmark, or switch to PIN code level.")
    radius = clamp_radius(radius_m)
    if mode == "replay":
        from ..adapters.replay import check_scope
        err = check_scope(bt, loc)
        if err: raise Fatal(err)
    qjson = {"business_type": bt, "location_input": loc, "location_kind": kind, "started_at": started, "mode": mode, "engine": ctx.engine.name, "disable": sorted(ctx.disable), "level": level, "area_input": area_txt, "radius_m": radius if level == "area" else None}
    ctx.save("query.json", qjson)

    # --- 1. geocode
    await ctx.emit("osm", "stage_started", f"Locating {loc}…", {"step": "geocode"})
    try:
        cands = await ctx.registry.call("geocode", "osm.geocode_address", ctx.adapters.osm.geocode, summarize=lambda r: {"candidates": len(r)}, query=loc)
    except Exception as e:
        raise Fatal(f"Could not look up “{loc}”: {_why(e)}")
    if not cands: raise Fatal(f"Could not find “{loc}”. Check the PIN code or suburb name and try again.")
    if len(cands) > 1 and kind == "suburb":
        opts = [{"id": i, "label": c["display_name"]} for i, c in enumerate(cands[:5])]
        if yes: choice = 0
        else:
            fut = asyncio.get_running_loop().create_future(); _QUESTIONS[ctx.run_id] = fut
            await ctx.emit("osm", "question", f"“{loc}” matches several places. Which one?", {"question": "Which place did you mean?", "options": opts})
            try: choice = int(await asyncio.wait_for(fut, 600))
            except asyncio.TimeoutError: raise Fatal("No answer was given to the location question.")
        g = cands[min(max(choice, 0), len(cands) - 1)]
    else: g = cands[0]
    geo = {"display_name": g["display_name"], "lat": g["lat"], "lng": g["lon"], "bbox": g["bbox"]}
    parent_label = f"PIN {loc}" if kind == "pin" else loc
    ctx.area_info.update(label=geo["display_name"], parent_label=parent_label, requested_level=level, area_input=area_txt)
    if level == "area":   # street / address level: a square of +-radius around the resolved point; the PIN (or suburb) area is the fallback
        await ctx.emit("osm", "stage_started", f"Locating “{area_txt}” inside {parent_label}…", {"step": "area"})
        sel, why = await _resolve_area(ctx, area_txt, loc, geo, yes)
        if sel:
            pin_geo = geo; geo = _square_geo(sel, radius); ctx.anchor_radius = radius
            ctx.area_info.update(level="address", radius_m=radius, label=sel["display_name"], parent_display=pin_geo["display_name"])
        else:
            ctx.area_info["fallback_reason"] = why
            ctx.notes.append(f"Street / address level was not possible ({why}), so {parent_label} was used.")
            await ctx.emit("osm", "warning", f"Street / address level was not possible: {why} Using {parent_label} instead.", {"fallback": True})
    ctx.area_info["area_km2"] = round(M.area_km2(geo["bbox"]), 2)
    ctx.save("geocode.json", {**geo, "analysis_area": ctx.area_info})
    ctx.save("query.json", {**qjson, "resolved": geo, "analysis_area": ctx.area_info})
    await ctx.emit("osm", "layer_done", "Location found.", {"status": "ok", "step": "geocode", "display_name": geo["display_name"]})

    # --- 2. query expansion (LLM)
    await ctx.emit("run", "stage_started", "Planning searches for this business type…")
    exp, probs = await _llm_json(ctx, "expand", ("expand",), ctx.prompts.user("expand", business_type=bt), None, lambda o: V.validate_expansion(o)[1])
    if exp is None:
        low = bt.lower()
        exp = {"normalized_business_type": low[:40], "direct_queries": [low], "substitute_queries": [], "direct_place_types": [],
               "anchor_weights": ctx.cfg["weights"]["y_default"], "target_age_range": {"min": 20, "max": 44}, "rationale": "Default settings (the language model was unavailable).", "age_reason": "Default working-age band used because the language model was unavailable."}
        ctx.notes.append("Search settings used defaults because the language model was unavailable."); await ctx.emit("run", "warning", "Using default search settings.")
    else: exp = V.validate_expansion(exp)[0]
    ctx.save("expansion.json", exp)

    # --- 3. layers in parallel, isolated
    layers = await asyncio.gather(_census(ctx, geo, exp), _anchors(ctx, geo), _competitors(ctx, geo, exp, loc, kind), return_exceptions=True)
    for L in layers:
        if isinstance(L, asyncio.CancelledError): raise L
    census, anchors, places = [None if isinstance(L, BaseException) else L for L in layers]

    # --- 4/5. metrics + scores
    await ctx.emit("scoring", "stage_started", "Computing metrics and X-Y-Z scores…")
    m = M.compute_metrics(geo["bbox"], census, anchors, places, ctx.cfg)
    sc = S.score_xyz(m, ctx.cfg, exp["anchor_weights"])
    ctx.save("metrics.json", m); ctx.save("scores.json", sc)
    dq = {"census": (census or {}).get("status", "failed"), "osm": (anchors or {}).get("status", "failed"), "places": (places or {}).get("status", "failed"), "notes": []}
    dq["notes"] = _quality_notes(ctx, census, anchors, places, m, sc)
    flat = {k: v for k, v in m.items() if k not in ("anchor_count", "anchor_density")}
    flat["anchor_density"] = m["anchor_density"]; flat["anchor_count"] = m["anchor_count"]
    comps = (places or {}).get("competitors", [])
    nb = {"population": m["population"], "density_per_sq_km": m["density"], "target_age_share_pct": m["target_age_share_pct"], "land_use_mix": None,
          "anchors": m["anchor_count"], "anchor_radius_m": (anchors or {}).get("radius_m"), "analysis_area": ctx.area_info,
          "anchor_names": (anchors or {}).get("names") or {}, "target_age_range": exp.get("target_age_range"), "target_age_reason": exp.get("age_reason") or exp.get("rationale")}

    # --- 6. summary (LLM)
    await ctx.emit("scoring", "stage_started", "Writing the neighborhood summary…")
    top10 = sorted([c for c in comps if c["business_status"] == "OPERATIONAL"], key=lambda c: -(c["review_count"] or 0))[:10]
    rows = [{k: c[k] for k in ("name", "kind", "category", "rating", "review_count", "price_tier")} for c in top10]
    data = {"business_type": bt, "score_inputs": flat, "xyz_scores": sc["scores"], "anchors": m["anchor_count"], "neighborhood": nb, "data_quality": dq, "analysis_area": ctx.area_info}
    allowed = V.allowed_numbers(data, rows, geo)
    user = ctx.prompts.user("summarize", metrics_json=json.dumps(data, ensure_ascii=False), competitor_rows=json.dumps(rows, ensure_ascii=False))
    summ, probs = await _llm_json(ctx, "summarize", ("base", "summarize"), user, None, lambda o: V.validate_summary(o, allowed))
    if summ is None:
        ctx.notes.append("The written summary is unavailable (language model failed or its output did not pass validation)."); dq["notes"].append(ctx.notes[-1])
        await ctx.emit("scoring", "warning", "Summary text unavailable; scores and table are unaffected.", {"problems": probs})
        nb.update(narrative=None)
    else: nb.update(narrative=summ["narrative"])

    # --- 7. assemble + validate
    result = {"query": {"business_type": bt, "location_input": loc, "resolved": geo}, "analysis_area": ctx.area_info,
              "xyz_scores": sc["scores"], "xyz_status": sc["status"], "y_weights": sc["y_weights"],
              "score_inputs": flat, "neighborhood_summary": nb, "competitors": comps,
              "expansion": exp, "data_quality": dq,
              "meta": {"run_id": ctx.run_id, "generated_at": now(), "mode": mode, "engine": ctx.engine.name, "model": getattr(ctx.engine, "model", ""),
                       "prompt_version": ctx.prompts.version, "scoring_version": ctx.cfg["version"], "duration_ms": ctx.budget.elapsed_ms(),
                       "places_requests": ctx.budget.places, "llm_calls": ctx.budget.llm, "api_calls": dict(ctx.budget.counts), "tokens_in": ctx.budget.tokens_in, "tokens_out": ctx.budget.tokens_out,
                       "cost_usd": round(ctx.budget.cost_usd, 4)}}
    fetched = (places or {}).get("_fetched", {"ids": set(), "addr": {}})
    bad = V.validate_result(result, fetched["ids"], fetched["addr"])
    if bad: raise Fatal("Internal consistency check failed: " + "; ".join(bad))
    ctx.save("result.json", result)
    ctx.trace.log("done", **result["meta"])
    await ctx.emit("scoring", "layer_done", "Scores ready.", {"status": "ok", "step": "scoring"})
    await ctx.emit("run", "result", "Scan complete.", result)

def _why(e):
    return redact(f"{type(e).__name__}: {str(e)[:150]}")

def _quality_notes(ctx, census, anchors, places, m, sc):
    n = list(ctx.notes)
    if not census or census.get("status") != "ok": n.append("Census data (WorldPop) is unavailable: population, density and the Z score are NA.")
    if not places or places.get("status") == "failed": n.append("Google Places data is unavailable: competitor counts and the X score are NA.")
    elif places.get("status") == "partial": n.append("Some Google Places searches failed, so competitor counts may be incomplete.")
    if places and places.get("irrelevant_dropped"): n.append(f"{places['irrelevant_dropped']} loosely related places (a different kind of business) were left out of the competitor count.")
    if places and places.get("outside"): n.append(f"{places['outside']} places found outside the search area were ignored.")
    if places and places.get("status") == "ok" and not places["competitors"]: n.append("No competitors were found for this search (zero is a valid result, not an error).")
    if m["search_cap_hit"]: n.append("A Places search was cut off by the result limit (60 per search, or our page limit), so competitor counts are undercounted and X is understated.")
    if anchors and anchors.get("status") in ("ok", "partial"):
        na = [k for k, v in anchors["counts"].items() if v is None]
        if na: n.append("OpenStreetMap could not provide: " + ", ".join(na) + " (NA). Y uses the other categories only.")
        if sc["scores"]["y_infrastructure_pull"] is None and any(v is not None for v in anchors["counts"].values()): n.append("Y is NA: fewer than 2 OpenStreetMap categories came back, which is too little to score reliably.")
    elif not anchors or anchors.get("status") == "failed": n.append("OpenStreetMap data is unavailable: all anchors and the Y score are NA.")
    if sc["status"]["x"] == "partial": n.append("X is partial: some inputs were unavailable and the rest were reweighted.")
    if ctx.adapters.mode == "replay": n.append("Sample-data mode: competitors come from one recorded “cake shop” search (4 places); no substitute search was recorded, so substitutes show 0.")
    ai = ctx.area_info
    if ai["level"] == "address": n.append(f"Analysis area: a {ai['radius_m']} m radius (a square of about {ai.get('area_km2')} km²) around the chosen street / address. Population, competitors and anchors all describe that area.")
    else: n.append("The search area is the bounding box of the location, not the exact PIN boundary; population and density describe that box.")
    return n

# ------------------------------------------------------------------ street / address level
_PIN6 = re.compile(r"\b[1-9]\d{5}\b")

def _square_geo(c, radius_m):
    lat, lng = c["lat"], c["lon"]; d = radius_m / 111320; dl = radius_m / (111320 * math.cos(math.radians(lat)))
    return {"display_name": c["display_name"], "lat": lat, "lng": lng, "bbox": [lat - d, lat + d, lng - dl, lng + dl]}

def _usable_areas(cands, parent, pin):
    """Keep candidates that lie inside the PIN / suburb box, are not tagged with another PIN, are not a whole-city shape, and are not duplicates (within 300 m)."""
    out = []
    for c in cands:
        if not M.in_bbox(c["lat"], c["lon"], parent["bbox"]): continue
        if pin:
            pins = _PIN6.findall(c.get("display_name", ""))
            if pins and pin not in pins: continue
        bb = c.get("bbox")
        if bb and max((bb[1] - bb[0]) * 111.3, (bb[3] - bb[2]) * 111.3 * math.cos(math.radians(c["lat"]))) > 8: continue    # too broad to be a street / area
        if any(abs(c["lat"] - o["lat"]) * 111320 < 300 and abs(c["lon"] - o["lon"]) * 111320 * math.cos(math.radians(c["lat"])) < 300 for o in out): continue
        out.append(c)
    return out

async def _ask(ctx, text, opts, yes):
    if yes: return 0
    fut = asyncio.get_running_loop().create_future(); _QUESTIONS[ctx.run_id] = fut
    await ctx.emit("osm", "question", text, {"question": "Which place did you mean?", "options": opts})
    try: return int(await asyncio.wait_for(fut, 600))
    except asyncio.TimeoutError: raise Fatal("No answer was given to the location question.")

async def _resolve_area(ctx, area, loc, parent, yes):
    """Returns (candidate|None, reason). Google Places first, OpenStreetMap as the fallback; the picker is used when several places match."""
    text = f"{area}, {loc}"; pin = loc if re.fullmatch(r"[1-9]\d{5}", loc) else None; cands = []
    for q in (area, text):   # first the bare name biased to the PIN's box (a PIN in the text can return the postal-code centre itself), then "name, PIN"
        if cands: break
        try:
            cands = _usable_areas(await ctx.registry.call("geocode", "places.geocode_area", lambda **kw: ctx.adapters.places.geocode_area(budget=ctx.budget, **kw), summarize=lambda r: {"candidates": len(r)}, text=q, bias_bbox=parent["bbox"]), parent, pin)
        except asyncio.CancelledError: raise
        except Exception as e: ctx.trace.log("area_lookup_failed", source="places", reason=_why(e)); break
    if not cands:
        try: cands = _usable_areas(await ctx.registry.call("geocode", "osm.geocode_address", ctx.adapters.osm.geocode, summarize=lambda r: {"candidates": len(r)}, query=text), parent, pin)
        except asyncio.CancelledError: raise
        except Exception as e: ctx.trace.log("area_lookup_failed", source="osm", reason=_why(e))
    if not cands: return None, f"“{area}” could not be found inside {('PIN ' + loc) if pin else loc}."
    if len(cands) > 1:
        opts = [{"id": i, "label": c["display_name"]} for i, c in enumerate(cands[:4])] + [{"id": min(len(cands), 4), "label": f"None of these: use the whole {('PIN ' + loc) if pin else loc} area"}]
        choice = await _ask(ctx, f"“{area}” matches several places inside {loc}. Which one?", opts, yes)
        if choice >= min(len(cands), 4): return None, "you chose the whole area instead"
        return cands[max(choice, 0)], None
    return cands[0], None

# ------------------------------------------------------------------ layers
async def _layer(ctx, stage, label, coro_fn, timeout_key="layer_timeout_s"):
    await ctx.emit(stage, "stage_started", label)
    try:
        if stage in ctx.disable: raise RuntimeError("layer disabled for testing")
        out = await asyncio.wait_for(coro_fn(), ctx.layer_timeout(timeout_key))
        await ctx.emit(stage, "layer_done", f"{label.rstrip('…')}: {out['status']}.", {"status": out["status"]})
        return out
    except asyncio.CancelledError: raise
    except Exception as e:
        reason = "timed out" if isinstance(e, asyncio.TimeoutError) else _why(e)
        ctx.trace.log("layer_failed", stage=stage, reason=reason)
        await ctx.emit(stage, "warning", f"{label.rstrip('…')} unavailable: {reason}", {"reason": reason})
        await ctx.emit(stage, "layer_done", f"{label.rstrip('…')}: failed.", {"status": "failed", "reason": reason})
        return {"status": "failed", "reason": reason}

async def _census(ctx, geo, exp):
    async def go():
        st = await ctx.registry.call("census", "worldpop.stats", ctx.adapters.worldpop.stats, summarize=lambda r: {"population": round(r["total_population"])}, bbox=geo["bbox"])
        ar = exp["target_age_range"]
        out = {"status": "ok", "population": st["total_population"], "pyramid": st["pyramid"], "age_range": (ar["min"], ar["max"]), "year": st.get("year")}
        ctx.save("census.json", out); return out
    r = await _layer(ctx, "census", "Loading population and age data…", go)
    if r["status"] == "failed": ctx.save("census.json", r)
    return r

async def _anchors(ctx, geo):
    radius = ctx.anchor_radius or ctx.cfg["anchors"]["radius_m"]
    async def go():
        a = await ctx.registry.call("osm", "osm.anchors", lambda **kw: ctx.adapters.osm.anchors(**kw), summarize=lambda r: {"status": r["status"], "na": [k for k, v in r["counts"].items() if v is None]},
                                    lat=geo["lat"], lon=geo["lng"], bbox=geo["bbox"], radius_m=radius)
        ctx.save("anchors.json", a)
        if a["status"] == "partial": await ctx.emit("osm", "warning", "Some OpenStreetMap categories are NA: " + ", ".join(k for k, v in a["counts"].items() if v is None))
        if a["status"] == "failed": raise RuntimeError("OpenStreetMap returned no usable data")
        return a
    r = await _layer(ctx, "osm", "Mapping transit, offices, schools, hospitals and parking…", go, "layer_timeout_s")
    if r["status"] == "failed": ctx.save("anchors.json", r)
    return r

async def _competitors(ctx, geo, exp, loc, kind):
    async def go():
        where = None if ctx.area_info["level"] == "address" else (loc if kind == "pin" else geo["display_name"])   # street level: the rectangle already limits the area
        qs = [("direct", q) for q in exp["direct_queries"][:2]] + [("substitute", q) for q in exp["substitute_queries"][:1]]
        runs, fails, cap = [], 0, False
        depth = int(ctx.cfg.get("places", {}).get("tile_depth", 0))
        order = list(range(1, len(qs))) + [0]   # cheap whole-area searches first; the first direct query (which may be split into quarters) gets the remaining budget
        for i in order:
            k, q = qs[i]
            try:   # only the first direct query is split into smaller areas when capped (keeps cost bounded)
                r = await ctx.registry.call("places", "places.search_text", lambda **kw: ctx.adapters.places.search(budget=ctx.budget, **kw), summarize=lambda r: {"places": len(r["places"]), "pages": r["pages"], "cells": r.get("cells", 1)},
                                            text_query=(f"{q} in {where}" if where else q), bbox=geo["bbox"], max_pages=3, tile_depth=depth if i == 0 else 0, plain_query=q)
                runs.append({"kind": k, "query": q, "places": r["places"], "_i": i}); cap = cap or r["cap_hit"]
            except (BudgetExceeded, ToolDenied) as e:
                ctx.notes.append(str(e)); break
            except asyncio.CancelledError: raise
            except Exception as e:
                fails += 1; await ctx.emit("places", "warning", f"Search “{q}” failed: {_why(e)}")
        if not runs: raise RuntimeError("all Google Places searches failed")
        runs.sort(key=lambda r_: r_.pop("_i"))
        kw = M.relevance_keywords(exp["direct_queries"], exp.get("normalized_business_type", ""))
        comps, outside, dropped = M.build_competitors(runs, geo["bbox"], set(exp["direct_place_types"]), kw)
        ids = {p["id"]: p.get("formattedAddress") or p.get("shortFormattedAddress") for r_ in runs for p in r_["places"] if p.get("id")}
        out = {"status": "ok" if not fails else "partial", "competitors": comps, "cap_hit": cap, "outside": outside, "irrelevant_dropped": dropped, "relevance_keywords": kw, "queries": [r_["query"] for r_ in runs]}
        ctx.save("competitors.json", out)
        out["_fetched"] = {"ids": set(ids), "addr": ids}
        return out
    r = await _layer(ctx, "places", "Finding competitors on Google Maps…", go, "places_timeout_s")
    if r["status"] == "failed": ctx.save("competitors.json", r)
    return r
