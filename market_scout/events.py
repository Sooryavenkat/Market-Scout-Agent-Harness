import datetime as dt
STAGES = ("census", "osm", "places", "scoring", "run")
TYPES = ("stage_started", "tool_call", "tool_result", "layer_done", "warning", "question", "result", "error")

def now():
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

def make_event(run_id, seq, stage, type_, message, data=None):
    assert stage in STAGES and type_ in TYPES, (stage, type_)
    return {"run_id": run_id, "seq": seq, "ts": now(), "stage": stage, "type": type_, "message": message, "data": data or {}}
