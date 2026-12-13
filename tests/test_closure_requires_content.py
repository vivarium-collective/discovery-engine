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
    """Positive control: a member study with a graded, supported verdict and a
    clear frontier still reads CLOSED + scientifically resolved (no over-blocking)."""
    cycle_result = {"knowledge": {"verdicts": {"s": {"verdict": "supported"}}}}
    inv = {"name": "i", "studies": ["s"]}
    clo = de.closure(cycle_result, inv)
    assert clo["missing_content"] == []
    assert clo["unresolved_members"] == []
    assert clo["closed"] is True
    assert de.crank(cycle_result, inv)["closure_states"]["scientifically_resolved"] is True
