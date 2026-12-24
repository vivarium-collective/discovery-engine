"""E0.2 regression: closure must require CONTENT, not just an empty frontier.

A bare question has nothing to do, so the frontier is empty — but "nothing to do"
is not "scientifically resolved", it's "nothing done". Closure now requires >=1
member study, >=1 graded run, and >=1 evaluated claim that is not ``unresolved``;
and ``scientifically_resolved`` is never true while a member is unresolved/contested.
"""
from __future__ import annotations

from discovery_engine import discover
from discovery_engine.projection import engine as de


def _cycle(inv, studies):
    return (de.run_cycle(inv, studies) if hasattr(de, "run_cycle")
            else discover.run_cycle(inv, studies))


def test_bare_question_is_open_not_resolved():
    """A question with no hypotheses and no studies is OPEN, with a reason."""
    inv = {"name": "q", "question": "does glucose diffusion set colony form?"}
    result = _cycle(inv, {})
    clo = de.closure(result, inv)
    assert clo["closed"] is False
    assert "no member studies" in clo["missing_content"]
    states = de.crank(result, inv)["closure_states"]
    assert states["scientifically_resolved"] is False


def test_member_study_without_a_graded_run_is_open():
    """A member study that has not run is not resolved (was wrongly 'resolved')."""
    inv = {"name": "i", "studies": ["s"]}
    studies = {"s": {"name": "s", "investigation": "i"}}
    result = _cycle(inv, studies)
    clo = de.closure(result, inv)
    assert clo["closed"] is False
    assert "no graded runs" in clo["missing_content"]
    assert de.crank(result, inv)["closure_states"]["scientifically_resolved"] is False


def test_unresolved_member_is_never_scientifically_resolved():
    """Colony at 100 steps with a 2-2 tally (unresolved) → not resolved."""
    cycle_result = {"knowledge": {"verdicts": {"colony": {"verdict": "unresolved"}}}}
    inv = {"name": "colony-inv", "studies": ["colony"]}
    clo = de.closure(cycle_result, inv)
    assert clo["unresolved_members"] == ["colony"]
    # the only claim is unresolved → no resolved claim → OPEN
    assert clo["closed"] is False
    assert de.crank(cycle_result, inv)["closure_states"]["scientifically_resolved"] is False


def test_resolved_investigation_still_closes():
    """Positive control: a member study with a graded, supported verdict, a formed
    hypothesis and a clear frontier still reads CLOSED + scientifically resolved."""
    cycle_result = {"knowledge": {"verdicts": {"s": {"verdict": "supported"}}}}
    inv = {"name": "i", "studies": ["s"],
           "hypotheses": [{"id": "h1", "statement": "s reproduces the target"}]}
    clo = de.closure(cycle_result, inv)
    assert clo["missing_content"] == []
    assert clo["unresolved_members"] == []
    assert clo["closed"] is True
    assert de.crank(cycle_result, inv)["closure_states"]["scientifically_resolved"] is True


def test_narrative_gap_is_workflow_only_not_a_scientific_blocker():
    """A7 (review §9): an open narrative gap gates WORKFLOW completion but NOT scientific
    resolution. The science is settled; the unwritten narrative link is a separate obligation,
    surfaced on the frontier, never a reason the investigation reads scientifically unresolved."""
    cycle_result = {"knowledge": {"verdicts": {"s": {"verdict": "supported"}}},
                    "open_calls": [{"kind": "narrative_gap", "refs": ["t1"], "title": "link missing"}]}
    inv = {"name": "i", "studies": ["s"],
           "hypotheses": [{"id": "h1", "statement": "s reproduces the target"}]}
    clo = de.closure(cycle_result, inv)
    assert clo["open_gaps"] == 1                 # the gap is still surfaced, not hidden
    assert clo["closed"] is True                 # but the science is resolved
    states = de.crank(cycle_result, inv)["closure_states"]
    assert states["scientifically_resolved"] is True
    assert states["workflow_complete"] is False  # the narrative gap gates workflow, not resolution


def test_graded_study_without_a_testable_claim_is_open():
    """A graded, supported study but NO hypothesis and NO acceptance criterion is a run
    the investigation never framed — OPEN, not 'scientifically resolved' (the audit's
    'an empty / question-only investigation reads as finished')."""
    cycle_result = {"knowledge": {"verdicts": {"s": {"verdict": "supported"}}}}
    inv = {"name": "i", "studies": ["s"]}          # no hypotheses, no acceptance criteria
    clo = de.closure(cycle_result, inv)
    assert clo["closed"] is False
    assert any("testable claim" in m for m in clo["missing_content"])
    assert de.crank(cycle_result, inv)["closure_states"]["scientifically_resolved"] is False


def test_criteria_driven_investigation_still_closes():
    """A criteria-driven investigation (acceptance criteria instead of hypotheses) with a
    graded, supported, met criterion still closes — the hypothesis requirement does not
    over-block reproduction-style work that frames its claim as criteria."""
    cycle_result = {"knowledge": {"verdicts": {"s": {"verdict": "supported"}}}}
    inv = {"name": "i", "studies": ["s"],
           "acceptance_criteria": [{"id": "c1", "addressed_by": ["s"]}]}
    clo = de.closure(cycle_result, inv)
    assert clo["missing_content"] == []
    assert clo["closed"] is True
