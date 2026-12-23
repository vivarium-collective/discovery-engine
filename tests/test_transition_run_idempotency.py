"""The sim-run effect-receipt contract on the live campaign path (ADR-0002 A3.2, review §14).

A simulation run is an EXTERNAL effect a YAML rollback cannot undo. The campaign records each
run as a typed CommitRecord carrying an effect receipt, keyed version-sensitively on
(target, model_version), in a durable CommitLedger. On a resume, a study whose current
model version's effect is already on record is skipped — but a study at a NEW model version
(a revision) is NOT, so no un-run work is ever dropped. These pure helpers hold that safety
invariant; the campaign wires them in through its existing ``skip_targets`` mechanism.
"""
from __future__ import annotations

from discovery_engine.discover.transition import (
    CommitLedger,
    already_run_targets,
    record_run_effect,
    run_action_id,
)


def test_run_action_id_is_version_sensitive() -> None:
    a = run_action_id("study:growth", "mv:1")
    b = run_action_id("study:growth", "mv:2")   # a revision — different model version
    c = run_action_id("study:growth", "mv:1")
    assert a == c and a != b


def test_record_run_effect_writes_a_receipt(tmp_path) -> None:
    ledger = CommitLedger(tmp_path / "commit_ledger.jsonl")
    commit = record_run_effect(ledger, "study:growth", "mv:1", ["run:r1"], state_version="s7")
    assert commit.effect_receipts == [{"kind": "simulation", "ref": "run:r1"}]
    assert commit.target == "study:growth"
    # durable: a fresh ledger over the same file sees the effect
    assert CommitLedger(tmp_path / "commit_ledger.jsonl").effect_already_performed(
        run_action_id("study:growth", "mv:1"))


def test_record_run_effect_is_idempotent(tmp_path) -> None:
    ledger = CommitLedger(tmp_path / "commit_ledger.jsonl")
    record_run_effect(ledger, "study:growth", "mv:1", ["run:r1"], state_version="s7")
    again = record_run_effect(ledger, "study:growth", "mv:1", ["run:r1"], state_version="s7")
    assert again.effect_receipts == [{"kind": "simulation", "ref": "run:r1"}]
    # only one row on disk — the effect is recorded once
    rows = (tmp_path / "commit_ledger.jsonl").read_text().strip().splitlines()
    assert len(rows) == 1


def test_already_run_skips_only_fully_recorded_studies(tmp_path) -> None:
    ledger = CommitLedger(tmp_path / "commit_ledger.jsonl")
    record_run_effect(ledger, "study:a", "mv:1", ["run:r1"], state_version="s7")
    # study:a's only bound version has a receipt -> skip; study:b's does not -> run
    skip = already_run_targets(ledger, {"study:a": ["mv:1"], "study:b": ["mv:2"]})
    assert skip == {"study:a"}


def test_a_revised_study_is_not_skipped(tmp_path) -> None:
    # the safety invariant: the sim ran at mv:1, then the model was revised to mv:2.
    ledger = CommitLedger(tmp_path / "commit_ledger.jsonl")
    record_run_effect(ledger, "study:a", "mv:1", ["run:r1"], state_version="s7")
    skip = already_run_targets(ledger, {"study:a": ["mv:2"]})   # now bound to the NEW version
    assert skip == set()                                        # must re-run the revision


def test_study_with_any_unrun_version_is_not_skipped(tmp_path) -> None:
    ledger = CommitLedger(tmp_path / "commit_ledger.jsonl")
    record_run_effect(ledger, "study:a", "mv:1", ["run:r1"], state_version="s7")
    # two arms bound; only one has a receipt -> do not skip (no un-run work dropped)
    skip = already_run_targets(ledger, {"study:a": ["mv:1", "mv:2"]})
    assert skip == set()


def test_study_with_no_bound_version_is_not_skipped(tmp_path) -> None:
    ledger = CommitLedger(tmp_path / "commit_ledger.jsonl")
    assert already_run_targets(ledger, {"study:a": []}) == set()
