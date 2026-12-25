"""Increment 5 / Transition authority, Step 1 (Master Blueprint): the extended A3 contract.

Step 1 extends the existing A3 types with the two identities the live authority boundary needs kept
apart — the LOGICAL intent (``intent_id`` / ``intent`` / ``action_id``) and the state-INDEPENDENT
EXTERNAL-effect identity (``effect_key`` / ``effect_identity``) — plus the resolved
``policy_decision``. The new behaviour is dedup by recorded EFFECT identity: a different intent that
would repeat a recorded external effect reconciles to it rather than re-running it.
"""
from __future__ import annotations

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


def _effect(req, ref="run:r1"):
    return TransitionResult(action_id=req.action_id, status="executed", artifact_refs=[ref],
                            effect_receipts=[{"kind": "simulation", "ref": ref}],
                            validation_findings=[], proposed_patch=None)


# --- the two identities are distinct ----------------------------------------------

def test_intent_and_effect_identities_default_to_action_id() -> None:
    r = _req()
    assert r.intent == r.action_id                       # no explicit intent_id -> the action id
    assert r.effect_identity == r.action_id              # no explicit effect_key -> the action id
    assert r.policy_decision == ""                        # unset until authority resolves it


def test_effect_identity_is_state_independent_when_set() -> None:
    # same deterministic effect, two different state versions -> SAME effect identity, DIFFERENT action
    a = _req(effect_key="eff:run@m1", expected_state_version="v3")
    b = _req(effect_key="eff:run@m1", expected_state_version="v9")
    assert a.effect_identity == b.effect_identity == "eff:run@m1"
    assert a.action_id != b.action_id                    # the logical proposals still differ


# --- dedup by recorded EFFECT identity, across differing intents -------------------

def test_a_second_intent_reconciles_to_a_recorded_effect(tmp_path) -> None:
    ledger = CommitLedger(tmp_path / "commit_ledger.jsonl")
    calls = []

    def execute(req):
        calls.append(req.action_id)
        return _effect(req)

    first = _req(effect_key="eff:run@m1", intent_id="H_up", expected_state_version="v3")
    c1 = commit_transition(ledger, first, execute, current_state_version="v3")
    assert c1.status == "committed" and c1.effect_key == "eff:run@m1" and c1.intent_id == "H_up"

    # a DIFFERENT intent (new intent_id, new state) that declares the SAME effect — must not re-run
    second = _req(effect_key="eff:run@m1", intent_id="H_down", expected_state_version="v9")
    c2 = commit_transition(ledger, second, execute, current_state_version="v9")
    assert calls == [first.action_id]                    # executed exactly once
    assert c2.effect_receipts == c1.effect_receipts      # reconciled to the recorded effect


def test_no_effect_key_means_no_effect_reconcile(tmp_path) -> None:
    ledger = CommitLedger(tmp_path / "commit_ledger.jsonl")
    calls = []

    def execute(req):
        calls.append(req.action_id)
        return _effect(req, ref=f"run:{len(calls)}")

    # two distinct actions, neither declaring an effect_key -> each runs (no false reconcile)
    commit_transition(ledger, _req(input_refs=["study:a"]), execute, current_state_version="v3")
    commit_transition(ledger, _req(input_refs=["study:b"]), execute, current_state_version="v3")
    assert len(calls) == 2


def test_stale_request_is_refused_before_effect_reconcile(tmp_path) -> None:
    ledger = CommitLedger(tmp_path / "commit_ledger.jsonl")
    # the effect exists on record, but a stale request must still be refused (replan), not reconciled
    ledger.record(CommitRecord(action_id="tx:prior", operation="run", status="committed",
                               effect_key="eff:run@m1",
                               effect_receipts=[{"kind": "simulation", "ref": "run:r1"}]))
    stale = _req(effect_key="eff:run@m1", expected_state_version="v3")
    out = commit_transition(ledger, stale, lambda r: _effect(r), current_state_version="v9")
    assert out.status == "stale"


# --- the durable record round-trips the new fields --------------------------------

def test_commit_record_round_trips_intent_and_effect_key(tmp_path) -> None:
    ledger = CommitLedger(tmp_path / "commit_ledger.jsonl")
    req = _req(effect_key="eff:x", intent_id="H1")
    commit_transition(ledger, req, lambda r: _effect(r), current_state_version="v3")
    reread = CommitLedger(tmp_path / "commit_ledger.jsonl")          # fresh read from disk
    row = reread.get(req.action_id)
    assert row["intent_id"] == "H1" and row["effect_key"] == "eff:x"
    assert reread.effect_performed("eff:x") is not None             # findable by effect identity
