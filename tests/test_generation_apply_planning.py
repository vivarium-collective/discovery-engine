"""Increment 5 / Transition authority, Step 2 (Master Blueprint): pure planning.

`apply_result` is factored into a PROPOSAL + GUARD stage (`plan_application`, pure — no write) and an
EFFECT stage (`apply_plan`, writes). The invariants the step names:
  - planning writes nothing;
  - an inadmissible kind (no auto-apply handler) is refused BEFORE any write ("on guard failure, do
    not execute"), separating operational status from the scientific write;
  - the two-stage composition is behaviour-identical to the old one-shot `apply_result`.
"""
import yaml

from discovery_engine.phases.generation import GenerationRequest, GenerationResult
from discovery_engine.phases.generation_apply import (
    apply_plan,
    apply_result,
    plan_application,
)


def _ws(tmp_path):
    (tmp_path / "investigations" / "demo").mkdir(parents=True)
    (tmp_path / "investigations" / "demo" / "investigation.yaml").write_text(
        yaml.safe_dump({"name": "demo", "studies": ["s1"]}))
    (tmp_path / "studies" / "s1").mkdir(parents=True)
    (tmp_path / "studies" / "s1" / "study.yaml").write_text(yaml.safe_dump({
        "name": "s1",
        "findings": [{"id": "f1", "evidence": {"from_test": "t", "observed": 1.0}}],
    }))
    return tmp_path


def _interpret(tmp_path):
    req = GenerationRequest(kind="interpret_finding", target="claim:s1",
                            produces="finding/v1", provenance={"op": "synthesize"})
    res = GenerationResult(request_id=req.id, artifact={
        "study": "s1", "finding": "f1",
        "statement": "The measured rate sits inside the window.",
        "explanation": "At steady state the outlet rate stays within [40, 91]."})
    return req, res


def test_plan_application_writes_nothing(tmp_path):
    ws = _ws(tmp_path)
    req, res = _interpret(ws)
    before = (ws / "studies" / "s1" / "study.yaml").read_text()
    plan = plan_application(req, res, ws_root=ws, inv_slug="demo")
    assert plan.admissible is True
    assert plan.guard is not None                         # pre-image captured for the post-write re-check
    assert (ws / "studies" / "s1" / "study.yaml").read_text() == before   # planning is pure


def test_inadmissible_kind_is_refused_before_any_write(tmp_path):
    ws = _ws(tmp_path)
    # a CLI-verb kind (visualize) has no native auto-apply handler -> inadmissible
    req = GenerationRequest(kind="visualize", target="s1", produces="chart",
                            provenance={"op": "viz"})
    res = GenerationResult(request_id=req.id, artifact={"study": "s1"})
    plan = plan_application(req, res, ws_root=ws, inv_slug="demo")
    assert plan.admissible is False
    before = (ws / "studies" / "s1" / "study.yaml").read_text()
    out = apply_plan(plan, store=None)                    # the effect stage must NOT execute
    assert out["status"] == "queued_for_review"
    assert (ws / "studies" / "s1" / "study.yaml").read_text() == before   # nothing written


def test_apply_plan_executes_an_admissible_plan(tmp_path):
    ws = _ws(tmp_path)
    req, res = _interpret(ws)
    out = apply_plan(plan_application(req, res, ws_root=ws, inv_slug="demo"))
    assert out["status"] == "applied"
    assert "findings[f1].statement" in out["applied_to"]
    s = yaml.safe_load((ws / "studies" / "s1" / "study.yaml").read_text())
    assert s["findings"][0]["statement"].startswith("The measured rate")
    assert s["findings"][0]["evidence"]["observed"] == 1.0   # numeric evidence untouched


def test_two_stage_matches_one_shot_apply_result(tmp_path):
    # same request applied both ways lands the identical operational + scientific result
    ws_a = _ws(tmp_path / "a")
    ws_b = _ws(tmp_path / "b")
    req, res = _interpret(ws_a)
    direct = apply_result(req, res, ws_root=ws_a, inv_slug="demo")
    staged = apply_plan(plan_application(req, res, ws_root=ws_b, inv_slug="demo"))
    assert direct == staged
