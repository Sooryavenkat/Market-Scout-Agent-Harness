"""The teaching copy in agent_harness/ must agree with the real harness (so the walkthrough cannot silently drift)."""
import asyncio, json
import pytest
from agent_harness import harness as H
from tests.test_pipeline import scan, result_of


@pytest.fixture
def walk(monkeypatch, tmp_path):
    def run(simulate=(), **consts):
        H.EVENTS.clear(); H.TRACE.clear()
        monkeypatch.setattr(H, "BUDGET", H.Budget()); monkeypatch.setattr(H, "SOURCES", H.MockSources())
        monkeypatch.setattr(H, "RUN_DIR", tmp_path / "run"); monkeypatch.setattr(H, "SIMULATE", set(simulate))
        for k, v in consts.items(): monkeypatch.setattr(H, k, v)
        return asyncio.run(H.run_scan())
    return run


def test_walkthrough_matches_real_harness(walk):
    real = result_of(scan()); w = walk()
    assert w["xyz_scores"] == real["xyz_scores"]
    for k in ("population", "density", "competitors_direct", "competitors_substitute", "competitors_per_10k", "established_share_pct", "target_age_share_per_year_pct"):
        assert w["score_inputs"][k] == real["score_inputs"][k], k
    assert len(w["competitors"]) == len(real["competitors"])


def test_walkthrough_layer_failure_becomes_na(walk):
    assert walk(["osm"])["xyz_scores"]["y_infrastructure_pull"] is None
    assert walk(["places"])["xyz_scores"]["x_saturation_friction"] is None
    assert walk(["census"])["xyz_scores"]["z_demographic_fit"] is None


def test_walkthrough_validator_catches_invented_number(walk):
    r = walk(["llm_lies"])
    assert r["summary"] and "7,777,777" not in r["summary"]["narrative"] and r["meta"]["llm_calls"] == 3   # expand + bad summary + retry


def test_walkthrough_llm_down_uses_fallback(walk):
    r = walk(["llm_down"]); assert r["summary"] is None and r["xyz_scores"]["x_saturation_friction"] is not None


def test_walkthrough_street_level_and_fallback(walk):
    ok = walk(LEVEL="area", AREA_TEXT="Porur Junction")["analysis_area"]; assert ok["level"] == "address" and abs(ok["area_km2"] - 16.0) < 0.2
    fb = walk(LEVEL="area", AREA_TEXT="Marina Beach")["analysis_area"]; assert fb["level"] == "pin" and "could not be found" in fb["fallback_reason"]


def test_walkthrough_gate_blocks_forbidden_tool(walk):
    walk(TRY_FORBIDDEN_TOOL=True); assert any(t["kind"] == "tool_denied" and t["tool"] == "places.search_text" and t["stage"] == "census" for t in H.TRACE)
