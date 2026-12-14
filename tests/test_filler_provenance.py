"""I3.5: filler provenance on every apply.

A grade carries its grader version + inputs hash; generated content carried only filler.kind.
Now every applied artifact records WHO produced it (filler kind/id/model, session or subagent id,
skill, request id, transcript) and WHO approved it — surfaced in the E2.6 report's provenance.
Done when: every colony artifact traces to its filler and approver.
"""
from __future__ import annotations

import yaml

from discovery_engine.discover._policy import AutonomyPolicy, decision_record
from discovery_engine.phases.generation import GenerationRequest, GenerationResult
from discovery_engine.phases.generation_apply import filler_provenance, run_requests
from discovery_engine.reporting.investigation_report import _filler_detail, _provenance


def _req(**kw):
    kw.setdefault("produces", "finding/v1")
    return GenerationRequest(target="claim:s1", **kw)


# --- the builder ---

def test_provenance_pulls_the_envelope_and_the_filler_self_report():
    req = _req(kind="interpret_finding", route="session", skill="tests",
               acceptance_check="finding_has_statement")
    res = GenerationResult(request_id=req.id, artifact={"statement": "x"},
                           filler={"kind": "ai", "id": "claude", "model": "claude-opus-4-8",
                                   "session_id": "sess-42", "transcript": "t/abc"})
    fp = filler_provenance(req, res, approver="engine")
    assert fp["request_id"] == req.id and fp["kind"] == "interpret_finding"
    assert fp["route"] == "session" and fp["skill"] == "tests"
    assert fp["acceptance_check"] == "finding_has_statement"
    assert fp["filler"] == {"kind": "ai", "id": "claude", "model": "claude-opus-4-8", "session_id": "sess-42"}
    assert fp["approver"] == "engine" and fp["transcript"] == "t/abc"
    assert fp["at"].endswith("Z")


def test_absent_filler_fields_are_omitted_not_fabricated():
    req = _req(kind="explain", produces="explanation/v1")
    fp = filler_provenance(req, GenerationResult(request_id=req.id, filler={"kind": "human"}), approver="human")
    assert fp["filler"] == {"kind": "human", "id": "human"}      # no model/session invented
    assert "transcript" not in fp and fp["approver"] == "human"


# --- decision_record carries it ---

def test_decision_record_carries_filler_provenance_when_present():
    pol = AutonomyPolicy()
    rec = decision_record(pol, actor="engine", consequence="generation:explain", target="r1",
                          rationale="explain -> applied", result="applied",
                          filler_provenance={"filler": {"id": "claude"}, "approver": "engine"})
    assert rec["filler_provenance"]["approver"] == "engine"
    # omitted when None (a non-generation decision)
    assert "filler_provenance" not in decision_record(
        pol, actor="human", consequence="steer", target="d", rationale="r", result="ok")


# --- integration: run_requests attaches it to an applied outcome ---

def _ws(tmp_path):
    (tmp_path / "investigations" / "demo").mkdir(parents=True)
    (tmp_path / "investigations" / "demo" / "investigation.yaml").write_text(
        yaml.safe_dump({"name": "demo", "studies": ["s1"]}), encoding="utf-8")
    (tmp_path / "studies" / "s1").mkdir(parents=True)
    (tmp_path / "studies" / "s1" / "study.yaml").write_text(yaml.safe_dump({"name": "s1"}), encoding="utf-8")
    return tmp_path


def test_run_requests_stamps_provenance_on_the_applied_outcome(tmp_path):
    ws = _ws(tmp_path)
    reqs = [GenerationRequest(kind="resolve_decision", target="Q?", produces="decision/v1", gate="auto"),
            GenerationRequest(kind="resolve_decision", target="Q2?", produces="decision/v1", gate="auto")]

    def fill(req):
        if req.target == "Q?":
            return GenerationResult(request_id=req.id, artifact={"rationale": "ok"},
                                    filler={"kind": "ai", "id": "claude", "model": "opus"})
        return GenerationResult(request_id=req.id, artifact={})      # malformed → error

    outs = run_requests(reqs, fill=fill, ws_root=ws, inv_slug="demo")
    applied = next(o for o in outs if o["outcome"] == "applied")
    fp = applied["filler_provenance"]
    assert fp["filler"]["id"] == "claude" and fp["filler"]["model"] == "opus"
    assert fp["approver"] == "engine" and fp["request_id"] == applied["request_id"]
    # the errored outcome carries no provenance (nothing was applied)
    assert "filler_provenance" not in next(o for o in outs if o["outcome"] == "error")


# --- the report surfaces it ---

def test_report_detail_and_provenance_row():
    fp = {"filler": {"kind": "ai", "id": "claude", "model": "opus", "subagent_id": "sa-7"},
          "skill": "study", "route": "subagent", "approver": "engine", "transcript": "t/9"}
    detail = _filler_detail(fp)
    for token in ("claude", "model opus", "subagent sa-7", "/study", "[subagent]", "✓ engine", "transcript t/9"):
        assert token in detail
    inv = {"name": "i", "decision_log": [
        {"at": "2026-12-14T05:00", "actor": "engine", "consequence": "generation:author_tests",
         "target": "gr-1", "result": "applied", "filler_provenance": fp}]}
    row = _provenance(inv, {})[0]
    assert row["by"] == "engine" and row["event"] == "generation:author_tests"
    assert "claude" in row["detail"] and "✓ engine" in row["detail"]
