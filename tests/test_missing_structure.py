"""E1.1 (sub-PR 1): missing-structure rules for hypothesis structure.

The frontier reacts only to artifacts that exist, so an absence — a question with no
hypotheses, a hypothesis with no prediction — produced no request. These two rules
emit an opportunity for each such absence, mapped to a `hypothesize` generation request.
"""
from __future__ import annotations

from discovery_engine.projection.engine import frontier, opportunities
from discovery_engine.projection.missing_structure import missing_structure_items
from discovery_engine.phases.generation_emit import generation_requests


# ---------------------------------------------------------------------------
# the rule table (pure)
# ---------------------------------------------------------------------------

def test_question_only_fires_on_a_bare_question():
    inv = {"slug": "colony", "question": "Does diffusion set colony radius?"}
    kinds = [k for k, _t, _w in missing_structure_items({}, inv)]
    assert kinds == ["question_only"]
    (_k, target, _why), = missing_structure_items({}, inv)
    assert target == "colony"


def test_question_only_is_silent_once_a_study_exists():
    # a mature investigation that has progressed past the bare question is not flagged
    inv = {"slug": "colony", "question": "Q?", "studies": ["colony-baseline"]}
    assert missing_structure_items({}, inv) == []


def test_question_only_is_silent_without_a_question():
    assert missing_structure_items({}, {"slug": "colony"}) == []


def test_question_only_is_silent_once_hypotheses_exist():
    inv = {"slug": "colony", "question": "Q?",
           "hypotheses": [{"id": "h1", "predictions": [{"observable": "r"}]}]}
    assert [k for k, _t, _w in missing_structure_items({}, inv)] == []


def test_hypotheses_without_predictions_fires_per_bare_hypothesis():
    inv = {"slug": "colony", "question": "Q?",
           "hypotheses": [
               {"id": "h1", "predictions": [{"observable": "r", "expected": {"op": ">=", "value": 1.5}}]},
               {"id": "h2"},                       # no predictions -> flagged
               {"id": "h3", "predictions": []}]}   # empty predictions -> flagged
    items = missing_structure_items({}, inv)
    assert [(k, t) for k, t, _w in items] == [
        ("hypotheses_without_predictions", "h2"),
        ("hypotheses_without_predictions", "h3")]


def test_question_only_and_bare_hypotheses_do_not_both_fire():
    # with hypotheses present, question_only is suppressed; only the prediction gaps show
    inv = {"slug": "colony", "question": "Q?", "hypotheses": [{"id": "h1"}]}
    assert [k for k, _t, _w in missing_structure_items({}, inv)] == ["hypotheses_without_predictions"]


# ---------------------------------------------------------------------------
# wired through the frontier → opportunities → generation requests
# ---------------------------------------------------------------------------

def test_frontier_raises_question_only_as_a_nonblocking_item():
    inv = {"slug": "colony", "question": "Does diffusion set colony radius?"}
    fr = frontier({}, inv)
    qo = [it for it in fr if it["kind"] == "question_only"]
    assert len(qo) == 1
    assert qo[0]["op"] == "hypothesize"
    assert qo[0]["target"] == "colony"
    # ranked below the correctness repairs (priority < the P0 closure-blocking items)
    assert qo[0]["priority"] < 50


def test_question_only_becomes_a_hypothesize_request():
    inv = {"slug": "colony", "question": "Does diffusion set colony radius?"}
    reqs = generation_requests(opportunities({}, inv), inv_spec=inv)
    hyp = [r for r in reqs if r.kind == "hypothesize"]
    assert len(hyp) == 1
    assert hyp[0].target == "colony"
    assert hyp[0].produces == "hypothesis_proposal/v1"
    assert hyp[0].gate == "review"           # a Session·review act, not auto
    assert hyp[0].skill == "hypothesize"


def test_bare_hypothesis_becomes_a_hypothesize_refine_request():
    inv = {"slug": "colony", "question": "Q?", "hypotheses": [{"id": "h2"}]}
    reqs = generation_requests(opportunities({}, inv), inv_spec=inv)
    hyp = [r for r in reqs if r.kind == "hypothesize"]
    assert [r.target for r in hyp] == ["h2"]
    assert hyp[0].provenance["op"] == "hypothesize"


def test_a_resolved_investigation_still_emits_no_structure_noise():
    # question answered: a study exists and a hypothesis carries predictions -> no requests
    inv = {"slug": "colony", "question": "Q?", "studies": ["s"],
           "hypotheses": [{"id": "h1", "predictions": [{"observable": "r", "expected": {"op": ">=", "value": 1.5}}]}]}
    kinds = [k for k, _t, _w in missing_structure_items({}, inv)]
    assert kinds == []
