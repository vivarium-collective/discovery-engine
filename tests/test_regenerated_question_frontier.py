"""Regenerated questions reach the frontier as proposable studies (ADR-0002 A4, loop close).

The cycle constructs successor questions from measured gaps (`cycle_result["questions"]`,
persisted as the scientific agenda). This closes the loop end-to-end: each open agenda
question surfaces on the action frontier as a NON-blocking `regenerated_question` item whose
op is `branch`, so the existing branch -> propose_study path (`generation_emit`) turns it
into a run-ready study proposal — the same path `coverage_gap` uses. A question the engine
asked becomes a study it can run.
"""
from __future__ import annotations

from discovery_engine.phases.discrepancy import build_discrepancy
from discovery_engine.phases.generation_emit import _OP_TO_KIND
from discovery_engine.phases.question import questions_from_cycle
from discovery_engine.projection import engine as de


def _result_with_questions(inv_spec):
    qs = questions_from_cycle(
        [build_discrepancy("s1", "growth.rate", kind="anomaly", observed=0.95)], inv_spec)
    return {"questions": qs, "knowledge": {}, "argument": {}}, qs


def test_an_open_question_surfaces_as_a_regenerated_question_item() -> None:
    result, qs = _result_with_questions({})
    items = de.frontier(result, {})
    regen = [i for i in items if i["kind"] == "regenerated_question"]
    assert len(regen) == 1
    it = regen[0]
    assert it["target"] == qs[0]["id"]
    assert it["op"] == "branch"           # routes to propose_study
    assert it["rationale"] == qs[0]["question"]


def test_regenerated_question_never_blocks_closure() -> None:
    assert "regenerated_question" not in de._CLOSURE_BLOCKING
    with_q, _ = _result_with_questions({})
    without_q = {"questions": [], "knowledge": {}, "argument": {}}
    # an open agenda question is non-blocking: it must not change the closure verdict
    assert de.closure(with_q, {})["closed"] == de.closure(without_q, {})["closed"]


def test_a_resolution_discharges_the_item() -> None:
    result, qs = _result_with_questions({})
    inv = {"resolutions": [{"kind": "regenerated_question", "target": qs[0]["id"],
                            "rationale": "seeded a study"}]}
    items = de.frontier(result, inv)
    assert not [i for i in items if i["kind"] == "regenerated_question"]


def test_branch_op_routes_to_propose_study() -> None:
    # the existing generation_emit mapping already turns a branch op into a study proposal
    assert _OP_TO_KIND["branch"] == "propose_study"


def test_no_questions_no_items() -> None:
    items = de.frontier({"questions": [], "knowledge": {}, "argument": {}}, {})
    assert not [i for i in items if i["kind"] == "regenerated_question"]
