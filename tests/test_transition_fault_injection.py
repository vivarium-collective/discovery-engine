"""Increment 5 / Transition authority, Step 5 (Master Blueprint): fault injection — close Increment 5.

Controlled failures at the pipeline's recovery-critical points, plus concurrent stale inputs and
policy denial, validating the two things a rollback cannot fix: no duplicate external effect
(simulation) and no duplicate knowledge edit, with evidence left immutable.

The pipeline points (commit_transition / commit_application):
  pre-effect · after external effect · after receipt · pre-commit · after journal · after materialize.
"""
import json

import pytest
import yaml

from discovery_engine.discover.transition import (
    CommitLedger,
    TransitionRequest,
    TransitionResult,
    already_run_targets,
    commit_transition,
    record_run_effect,
    run_action_id,
)
from discovery_engine.phases.generation import GenerationRequest, GenerationResult
from discovery_engine.phases.generation_apply import commit_application, plan_application


def _req(**kw) -> TransitionRequest:
    base = dict(operation="run", input_refs=["study:s1@v1"], expected_state_version="v1")
    base.update(kw)
    return TransitionRequest(**base)


def _effect(req, ref="run:r1"):
    return TransitionResult(action_id=req.action_id, status="executed", artifact_refs=[ref],
                            effect_receipts=[{"kind": "simulation", "ref": ref}],
                            validation_findings=[], proposed_patch=None)


# --- pre-effect: a crash before the effect leaves no trace; a retry runs exactly once ----

def test_pre_effect_crash_then_clean_retry_runs_once(tmp_path):
    ledger = CommitLedger(tmp_path / "L.jsonl")
    req = _req()
    with pytest.raises(RuntimeError):
        commit_transition(ledger, req, lambda r: (_ for _ in ()).throw(RuntimeError("pre-effect")),
                          current_state_version="v1")
    assert ledger.get(req.action_id) is None                 # nothing recorded
    runs = []
    commit_transition(ledger, req, lambda r: (runs.append(1), _effect(r))[1], current_state_version="v1")
    assert len(runs) == 1                                     # the effect ran exactly once


# --- after receipt / after journal: a retry REPLAYS, never re-runs the external effect ---

def test_after_journal_crash_retry_replays_not_reexecutes(tmp_path):
    ledger = CommitLedger(tmp_path / "L.jsonl")
    req, runs = _req(), []
    commit_transition(ledger, req, lambda r: (runs.append(1), _effect(r))[1], current_state_version="v1")
    # the "process restarts" — a fresh ledger reads the same journal file
    reread = CommitLedger(tmp_path / "L.jsonl")
    commit_transition(reread, req, lambda r: (runs.append(1), _effect(r))[1], current_state_version="v1")
    assert len(runs) == 1                                     # replayed from the journal, effect once


# --- after external effect, before receipt-in-ledger: the honest gap + its reconciliation ---

def test_effect_recorded_by_identity_blocks_a_duplicate_run_after_a_lost_commit(tmp_path):
    # The one un-idempotent window is "effect happened, commit lost". The receipt-first protocol
    # closes it for a LOCAL deterministic run: record the effect by stable identity, so a retry that
    # lost its commit still sees the effect on record and does not re-run the simulation.
    ledger = CommitLedger(tmp_path / "L.jsonl")
    record_run_effect(ledger, "s1", "m1", ["run:r1"])        # receipt-first, keyed on (target, version)
    reread = CommitLedger(tmp_path / "L.jsonl")               # process restart
    assert reread.effect_already_performed(run_action_id("s1", "m1"))
    assert "s1" in already_run_targets(reread, {"s1": ["m1"]})   # resume skips the already-run sim


def test_record_run_effect_is_idempotent(tmp_path):
    ledger = CommitLedger(tmp_path / "L.jsonl")
    a = record_run_effect(ledger, "s1", "m1", ["run:r1"])
    b = record_run_effect(ledger, "s1", "m1", ["run:r1"])    # retry after a crash
    assert a.action_id == b.action_id
    rows = [json.loads(ln) for ln in (tmp_path / "L.jsonl").read_text().splitlines() if ln.strip()]
    assert sum(1 for r in rows if r["id"] == run_action_id("s1", "m1")) == 1   # one effect on record


# --- concurrent stale inputs: a request planned against a superseded state is refused -----

def test_concurrent_stale_input_is_refused_without_effect(tmp_path):
    ledger = CommitLedger(tmp_path / "L.jsonl")
    runs = []
    # a concurrent writer advanced the state v1 -> v2 after this request was planned at v1
    out = commit_transition(ledger, _req(expected_state_version="v1"),
                            lambda r: (runs.append(1), _effect(r))[1], current_state_version="v2")
    assert out.status == "stale" and runs == []              # refused, no external effect
    assert ledger.get(_req(expected_state_version="v1").action_id) is None


# --- policy denial: a refused request never runs its effect --------------------------------

def test_policy_denied_request_is_not_executed(tmp_path):
    ledger = CommitLedger(tmp_path / "L.jsonl")
    runs = []
    out = commit_transition(ledger, _req(policy_decision="deny"),
                            lambda r: (runs.append(1), _effect(r))[1], current_state_version="v1")
    assert out.status == "denied" and runs == []             # never executed
    assert out.effect_receipts == []


# --- evidence immutability + no duplicate knowledge edit, across a lost journal ------------

def _ws(tmp_path):
    (tmp_path / "investigations" / "demo").mkdir(parents=True)
    (tmp_path / "investigations" / "demo" / "investigation.yaml").write_text(
        yaml.safe_dump({"name": "demo", "studies": ["s1"]}))
    (tmp_path / "studies" / "s1").mkdir(parents=True)
    (tmp_path / "studies" / "s1" / "study.yaml").write_text(yaml.safe_dump({
        "name": "s1",
        "findings": [{"id": "f1", "evidence": {"from_test": "t", "observed": 1.0}}]}))
    return tmp_path


def _interpret(ws):
    req = GenerationRequest(kind="interpret_finding", target="claim:s1",
                            produces="finding/v1", provenance={"op": "synthesize"})
    res = GenerationResult(request_id=req.id, artifact={
        "study": "s1", "finding": "f1", "statement": "inside the window.",
        "explanation": "stays within [40, 91]."})
    return req, res


def test_lost_journal_replays_idempotently_no_duplicate_edit(tmp_path):
    ws = _ws(tmp_path)
    req, res = _interpret(ws)
    # first apply: materialized + journaled
    commit_application(plan_application(req, res, ws_root=ws, inv_slug="demo"),
                       ledger=CommitLedger(tmp_path / "L1.jsonl"), current_state_version="v1")
    after_first = (ws / "studies" / "s1" / "study.yaml").read_text()
    # crash AFTER materialize, journal lost: a retry runs against a FRESH ledger -> re-materializes
    commit_application(plan_application(req, res, ws_root=ws, inv_slug="demo"),
                       ledger=CommitLedger(tmp_path / "L2.jsonl"), current_state_version="v1")
    after_retry = (ws / "studies" / "s1" / "study.yaml").read_text()
    assert after_retry == after_first                        # idempotent edit — no duplication/garble
    s = yaml.safe_load(after_retry)
    assert s["findings"][0]["evidence"]["observed"] == 1.0   # numeric evidence immutable throughout
