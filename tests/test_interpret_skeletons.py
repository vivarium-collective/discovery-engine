"""E1.5 (2/2): emit interpret_finding for a skeleton that still lacks a statement.

After E1.5 (1/2) materializes numbers-only finding skeletons, E1.1's
graded_run_without_finding gap would stop firing (a skeleton cites the test) and the
prose would never be written. 2/2 makes a skeleton NOT count as interpreting the run —
so the gap stays open — and names the skeleton (+ its measured value) in the
interpret_finding request context, so the filler authors the statement ONTO it.
"""
from __future__ import annotations

from discovery_engine.projection.missing_structure import graded_runs_without_finding
from discovery_engine.phases.generation_emit import (
    _graded_run_evidence, _uninterpreted_skeleton, generation_requests,
)


def _study(findings):
    return {"name": "colony",
            "behavior_tests": [{"name": "edge_core", "measure": {"field": "ratio"},
                                "pass_if": {"op": ">", "value": 1.0}}],
            "runs": [{"name": "r1", "params": {"gd": 0.3},
                      "computed_outcomes": {"edge_core": {"evaluated_by": "code", "result": "PASS",
                                                          "measured_value": 1.4,
                                                          "detail": "1.4 > 1.0"}}}],
            "findings": findings}


def _skeleton(statement=None):
    f = {"id": "f:abc", "evidence": {"from_test": "edge_core", "measure": "ratio",
                                     "observed": 1.4, "params": {"gd": 0.3}},
         "provenance": {"run_ids": ["r1"]}}
    if statement:
        f["statement"] = statement
    return f


def test_numbers_only_skeleton_does_not_close_the_graded_run_gap():
    study = _study([_skeleton()])                 # skeleton present, no statement
    assert len(graded_runs_without_finding({"colony": study})) == 1


def test_a_statement_bearing_finding_closes_the_gap():
    study = _study([_skeleton(statement="Baseline ratio supports h-diffusion.")])
    assert graded_runs_without_finding({"colony": study}) == []


def test_uninterpreted_skeleton_names_the_finding_and_its_number():
    sk = _uninterpreted_skeleton(_study([_skeleton()]))
    assert sk == {"finding": "f:abc", "observed": 1.4, "from_test": "edge_core"}


def test_uninterpreted_skeleton_is_none_once_interpreted():
    assert _uninterpreted_skeleton(_study([_skeleton(statement="done")])) is None
    assert _uninterpreted_skeleton(_study([])) is None


def test_interpret_finding_request_carries_the_skeleton_context():
    opp = {"action_type": "interpret", "source": "colony", "id": "op1",
           "value": {"score": 1.0}, "question": "interpret the graded arm"}
    reqs = generation_requests([opp], studies={"colony": _study([_skeleton()])})
    assert len(reqs) == 1
    r = reqs[0]
    assert r.kind == "interpret_finding"
    assert r.context.get("finding") == "f:abc"
    assert r.context.get("observed") == 1.4
    assert r.context.get("from_test") == "edge_core"


def test_graded_run_evidence_surfaces_the_recorded_value_verdict_and_band():
    # No finding at all, but a code-graded run no finding interprets: surface its RECORDED
    # value (not just the observable name) so the request is self-contained like the skeleton path.
    ev = _graded_run_evidence(_study([]))
    assert ev == {"from_test": "edge_core", "observed": 1.4, "graded_result": "PASS",
                  "detail": "1.4 > 1.0", "band": {"op": ">", "value": 1.0}}


def test_graded_run_evidence_is_none_once_a_finding_interprets_the_run():
    # a statement-bearing finding over the same test closes the gap → nothing to surface
    assert _graded_run_evidence(_study([_skeleton(statement="done")])) is None


def test_interpret_finding_request_without_a_skeleton_carries_graded_run_evidence():
    # fallback (no skeleton materialized): the request still emits without a finding id, but now
    # carries the graded run's recorded value so the filler cites it instead of re-fetching it.
    opp = {"action_type": "interpret", "source": "colony", "id": "op1",
           "value": {"score": 1.0}, "question": "q"}
    reqs = generation_requests([opp], studies={"colony": _study([])})
    assert len(reqs) == 1
    ctx = reqs[0].context
    assert "finding" not in ctx                     # no finding exists to target by id
    assert ctx.get("observed") == 1.4               # but the recorded number is present
    assert ctx.get("from_test") == "edge_core"
    assert ctx.get("graded_result") == "PASS"
