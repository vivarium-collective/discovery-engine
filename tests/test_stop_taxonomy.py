"""R3 — honest-stop taxonomy (Regeneration PR2).

The autonomous loop collapsed distinct halt causes into coarse/overlapping reasons:
a stall was reported as "closed" (resolution) and a missing filler as
"budget_exhausted". ``classify_stop`` replaces that with exactly ONE mutually
exclusive primary state, chosen by a fixed precedence, so a reviewer (and
Experiment A) can tell WHY the engine stopped:

  genuine_resolution > unavailable_reasoning > budget_exhausted >
  unavailable_methods > missing_approval   (residual: insufficient_evidence)

A sixth "non_discriminating" state is intentionally absent — it is unreachable
under deterministic tie-breaking (the engine always has a unique top pick and
never halts at selection); the tie rides in ``stop_detail``, not as a primary.
"""
from __future__ import annotations

from discovery_engine.discover._policy import (
    BUDGET_EXHAUSTED, GENUINE_RESOLUTION, INSUFFICIENT_EVIDENCE, MISSING_APPROVAL,
    PRIMARY_STOP_STATES, UNAVAILABLE_METHODS, UNAVAILABLE_REASONING, classify_stop)


# --------------------------------------------------------------------------- #
# one scenario per primary state
# --------------------------------------------------------------------------- #

def test_genuine_resolution():
    assert classify_stop(resolved_and_settled=True) == GENUINE_RESOLUTION


def test_unavailable_reasoning_no_filler_configured():
    assert classify_stop(had_auto_reqs=True, filler_unavailable=True) == UNAVAILABLE_REASONING


def test_genuine_budget_exhaustion():
    # a budget cap WITH a filler configured is genuine — even if nothing applied yet
    assert classify_stop(budget_bound=True) == BUDGET_EXHAUSTED
    assert classify_stop(budget_bound=True, had_auto_reqs=True, filler_unavailable=False) == BUDGET_EXHAUSTED


def test_unavailable_methods():
    assert classify_stop(no_runnable_method=True) == UNAVAILABLE_METHODS


def test_missing_approval_when_otherwise_ready():
    assert classify_stop(approval_pending=True) == MISSING_APPROVAL


def test_residual_insufficient_evidence():
    assert classify_stop() == INSUFFICIENT_EVIDENCE


# --------------------------------------------------------------------------- #
# the conflations R3 closes
# --------------------------------------------------------------------------- #

def test_missing_filler_is_not_budget_exhausted():
    """A budget cap fired, but NO Reasoner is configured: the binding constraint is the
    missing Reasoner, not the budget — unavailable_reasoning outranks budget_exhausted."""
    s = classify_stop(budget_bound=True, had_auto_reqs=True, filler_unavailable=True)
    assert s == UNAVAILABLE_REASONING
    assert s != BUDGET_EXHAUSTED


def test_stall_with_auto_work_and_no_filler_is_not_resolution():
    """The frozen-W4 shape: auto-gated work exists but no Reasoner — a stall, classified
    as unavailable_reasoning, never genuine_resolution or budget_exhausted."""
    s = classify_stop(had_auto_reqs=True, filler_unavailable=True, budget_bound=True)
    assert s == UNAVAILABLE_REASONING
    assert s not in (GENUINE_RESOLUTION, BUDGET_EXHAUSTED)


# --------------------------------------------------------------------------- #
# precedence (mutual exclusivity)
# --------------------------------------------------------------------------- #

def test_resolution_outranks_everything():
    assert classify_stop(resolved_and_settled=True, budget_bound=True,
                         had_auto_reqs=True, filler_unavailable=True,
                         approval_pending=True) == GENUINE_RESOLUTION


def test_unavailable_reasoning_outranks_budget():
    assert classify_stop(had_auto_reqs=True, filler_unavailable=True, budget_bound=True) == UNAVAILABLE_REASONING


def test_unavailable_methods_outranks_budget():
    # a genuine no-runnable-method stop is never masked as "budget"
    assert classify_stop(no_runnable_method=True, budget_bound=True) == UNAVAILABLE_METHODS


def test_missing_approval_outranks_budget():
    # a pending human gate is never masked as "budget"
    assert classify_stop(approval_pending=True, budget_bound=True) == MISSING_APPROVAL


def test_each_call_returns_exactly_one_known_primary_or_residual():
    out = classify_stop(had_auto_reqs=True, filler_unavailable=True,
                        no_runnable_method=True, approval_pending=True, budget_bound=True)
    assert out in set(PRIMARY_STOP_STATES) | {INSUFFICIENT_EVIDENCE}
    assert len(PRIMARY_STOP_STATES) == 5  # the honest five; no unreachable sixth
