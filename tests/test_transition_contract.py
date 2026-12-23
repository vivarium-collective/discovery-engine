"""The common typed transition contract (ADR-0002 A3, review §6).

An operation is a guarded transformation: Propose -> Guard -> Authorize -> Execute ->
Check -> Commit. This module gives the three typed objects (TransitionRequest /
TransitionResult / CommitRecord), an append-only idempotent CommitLedger keyed by a
content-addressed action_id, and one `commit_transition` dispatch pathway. The two things
the review insists on are tested here: deterministic REPLAY (the same committed action is
never re-executed) and no DUPLICATE EXTERNAL EFFECT on retry (a simulation/lab effect
receipt, once recorded, blocks re-execution even if the commit itself failed), plus the
STALE guard (a request planned against an old state version is refused, not silently
applied).
"""
from __future__ import annotations

import pytest

from discovery_engine.discover.transition import (
    CommitLedger,
    CommitRecord,
    TransitionRequest,
    TransitionResult,
    commit_transition,
)


def _req(**kw) -> TransitionRequest:
    base = dict(operation="run", input_refs=["study:s1@v3"], expected_state_version="v3",
                guard={"requires": [], "consequence": "simulation"},
                policy_context={"policy_version": "p1", "actor": "engine", "autonomous": True},
                budget_estimate={"simulation_runs": 1})
    base.update(kw)
    return TransitionRequest(**base)


# --- action_id: content-addressed + deterministic ---------------------------------

def test_action_id_is_content_addressed_and_deterministic() -> None:
    a, b = _req(), _req()
    assert a.action_id == b.action_id
    assert a.action_id.startswith("tx:")
    # a different input or state version is a different action
    assert _req(input_refs=["study:s1@v4"]).action_id != a.action_id
    assert _req(expected_state_version="v4").action_id != a.action_id


# --- the happy path: execute once, commit once ------------------------------------

def test_commit_transition_executes_and_records(tmp_path) -> None:
    ledger = CommitLedger(tmp_path / "commit_ledger.jsonl")
    calls = []

    def execute(req):
        calls.append(req.action_id)
        return TransitionResult(action_id=req.action_id, status="executed",
                                artifact_refs=["run:r1"],
                                effect_receipts=[{"kind": "simulation", "ref": "run:r1"}],
                                validation_findings=[], proposed_patch={"runs": ["r1"]})

    req = _req()
    commit = commit_transition(ledger, req, execute, current_state_version="v3")
    assert calls == [req.action_id]
    assert commit.status == "committed"
    assert commit.effect_receipts == [{"kind": "simulation", "ref": "run:r1"}]
    assert ledger.already_committed(req.action_id)
    # persisted: a fresh ledger over the same file sees it
    assert CommitLedger(tmp_path / "commit_ledger.jsonl").already_committed(req.action_id)


# --- REPLAY: a committed action is never re-executed ------------------------------

def test_replay_does_not_re_execute(tmp_path) -> None:
    ledger = CommitLedger(tmp_path / "commit_ledger.jsonl")
    calls = []

    def execute(req):
        calls.append(req.action_id)
        return TransitionResult(action_id=req.action_id, status="executed", artifact_refs=[],
                                effect_receipts=[{"kind": "simulation", "ref": "run:r1"}],
                                validation_findings=[], proposed_patch=None)

    req = _req()
    first = commit_transition(ledger, req, execute, current_state_version="v3")
    second = commit_transition(ledger, req, execute, current_state_version="v3")
    assert calls == [req.action_id]            # executed exactly once
    assert second.action_id == first.action_id  # the prior commit replayed


# --- no DUPLICATE EXTERNAL EFFECT on retry, even after a failed commit -------------

def test_effect_receipt_blocks_re_execution_after_failure(tmp_path) -> None:
    ledger = CommitLedger(tmp_path / "commit_ledger.jsonl")
    calls = []

    def execute(req):
        calls.append(req.action_id)
        # the sim RAN (an external effect happened) but grading/commit failed afterward
        return TransitionResult(action_id=req.action_id, status="failed", artifact_refs=[],
                                effect_receipts=[{"kind": "simulation", "ref": "run:r1"}],
                                validation_findings=["grade crashed"], proposed_patch=None,
                                detail="grader error")

    req = _req()
    c1 = commit_transition(ledger, req, execute, current_state_version="v3")
    assert c1.status == "failed"
    assert ledger.effect_already_performed(req.action_id)
    # retry MUST NOT re-run the simulation — the effect receipt guards it
    c2 = commit_transition(ledger, req, execute, current_state_version="v3")
    assert calls == [req.action_id]            # the sim ran only once


def test_failure_without_effect_is_retryable(tmp_path) -> None:
    ledger = CommitLedger(tmp_path / "commit_ledger.jsonl")
    calls = []
    outcomes = iter([
        TransitionResult("x", "failed", [], [], ["blocked before any effect"], None, "needs_build"),
        TransitionResult("x", "executed", ["run:r1"], [{"kind": "simulation", "ref": "run:r1"}], [], None),
    ])

    def execute(req):
        calls.append(req.action_id)
        return next(outcomes)

    req = _req()
    c1 = commit_transition(ledger, req, execute, current_state_version="v3")
    assert c1.status == "failed" and not ledger.effect_already_performed(req.action_id)
    c2 = commit_transition(ledger, req, execute, current_state_version="v3")  # retried
    assert len(calls) == 2 and c2.status == "committed"


# --- STALE: a request planned against an old state version is refused --------------

def test_stale_request_is_refused_not_applied(tmp_path) -> None:
    ledger = CommitLedger(tmp_path / "commit_ledger.jsonl")
    calls = []

    def execute(req):
        calls.append(req.action_id)
        return TransitionResult(req.action_id, "executed", [], [], [], None)

    req = _req(expected_state_version="v3")
    commit = commit_transition(ledger, req, execute, current_state_version="v9")
    assert commit.status == "stale"
    assert calls == []                          # never executed
    assert not ledger.already_committed(req.action_id)  # a stale attempt commits nothing
