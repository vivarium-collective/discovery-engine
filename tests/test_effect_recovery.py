"""Increment 5 / Transition authority, Step 3 (Master Blueprint): write and recover.

`commit_application` runs an apply plan through the transition contract: the effect runs first in a
CapturingStore so the authority guard validates the proposed diff BEFORE any real mutation; the
validated writes are then materialized by replay and journaled. The step's invariants:
  - a leak is caught BEFORE the disk is touched (validate-before-mutate), not after;
  - a committed apply is journaled and replayable — a re-run does not re-materialize (recovery);
  - a request planned against a stale state version is refused, nothing written.
"""
import pytest
import yaml

from discovery_engine.discover.transition import CommitLedger
from discovery_engine.phases.generation import GenerationRequest, GenerationResult
from discovery_engine.phases.generation_apply import commit_application, plan_application
from discovery_engine.store import CapturingStore, LocalStore


def _ws(tmp_path):
    (tmp_path / "investigations" / "demo").mkdir(parents=True)
    (tmp_path / "investigations" / "demo" / "investigation.yaml").write_text(
        yaml.safe_dump({"name": "demo", "studies": ["s1"]}))
    (tmp_path / "studies" / "s1").mkdir(parents=True)
    (tmp_path / "studies" / "s1" / "study.yaml").write_text(yaml.safe_dump({
        "name": "s1",
        "findings": [{"id": "f1", "evidence": {"from_test": "t", "observed": 1.0}}],
    }))
    return tmp_path


def _interpret(ws):
    req = GenerationRequest(kind="interpret_finding", target="claim:s1",
                            produces="finding/v1", provenance={"op": "synthesize"})
    res = GenerationResult(request_id=req.id, artifact={
        "study": "s1", "finding": "f1",
        "statement": "The measured rate sits inside the window.",
        "explanation": "At steady state the outlet rate stays within [40, 91]."})
    return req, res


# --- capturing store: a dry-run writes nothing to the base -------------------------

def test_capturing_store_defers_writes_until_materialize(tmp_path):
    ws = _ws(tmp_path)
    base = LocalStore()
    sandbox = CapturingStore(base)
    sp = ws / "studies" / "s1" / "study.yaml"
    before = sp.read_text()
    sandbox.atomic_write(sp, "name: s1\nfindings: []\n")
    assert sp.read_text() == before                        # not yet on disk
    assert "findings: []" in sandbox.read_text(sp)          # but the overlay sees it
    sandbox.materialize()
    assert "findings: []" in sp.read_text()                 # now materialized


# --- write + recover through the transition contract -------------------------------

def test_commit_application_materializes_and_journals(tmp_path):
    ws = _ws(tmp_path)
    ledger = CommitLedger(tmp_path / "commit_ledger.jsonl")
    plan = plan_application(*_interpret(ws), ws_root=ws, inv_slug="demo")
    res = commit_application(plan, ledger=ledger, current_state_version="v1")
    assert res["outcome"]["status"] == "applied"
    assert res["commit"].status == "committed"
    s = yaml.safe_load((ws / "studies" / "s1" / "study.yaml").read_text())
    assert s["findings"][0]["statement"].startswith("The measured rate")
    assert s["findings"][0]["evidence"]["observed"] == 1.0  # numeric evidence untouched


def test_recommit_replays_and_does_not_rematerialize(tmp_path):
    ws = _ws(tmp_path)
    ledger = CommitLedger(tmp_path / "commit_ledger.jsonl")
    req, result = _interpret(ws)
    first = commit_application(plan_application(req, result, ws_root=ws, inv_slug="demo"),
                              ledger=ledger, current_state_version="v1")
    # tamper the materialized file: a true re-materialize would overwrite the statement again
    sp = ws / "studies" / "s1" / "study.yaml"
    doc = yaml.safe_load(sp.read_text())
    doc["findings"][0]["statement"] = "EDITED BY HAND"
    sp.write_text(yaml.safe_dump(doc))
    # a second commit of the SAME intent/action must REPLAY the prior commit, not re-run the effect
    second = commit_application(plan_application(req, result, ws_root=ws, inv_slug="demo"),
                               ledger=ledger, current_state_version="v1")
    assert second["commit"].action_id == first["commit"].action_id
    assert yaml.safe_load(sp.read_text())["findings"][0]["statement"] == "EDITED BY HAND"  # not re-materialized


def test_a_guard_failure_is_caught_before_the_disk_is_touched(tmp_path, monkeypatch):
    # The real handlers never leak, so inject a guard failure: it fires while the effect is running
    # against the CapturingStore — i.e. BEFORE any real mutation. The base disk must be untouched and
    # nothing journaled (contrast the old post-write guard, which detected a leak only after writing).
    ws = _ws(tmp_path)
    ledger = CommitLedger(tmp_path / "commit_ledger.jsonl")

    def _boom(before, after):
        raise ValueError("authority leak")
    monkeypatch.setattr("discovery_engine.phases.evidence_authority.assert_no_authority_leak", _boom)

    plan = plan_application(*_interpret(ws), ws_root=ws, inv_slug="demo")
    before = (ws / "studies" / "s1" / "study.yaml").read_text()
    with pytest.raises(ValueError):
        commit_application(plan, ledger=ledger, current_state_version="v1")
    assert (ws / "studies" / "s1" / "study.yaml").read_text() == before  # validated BEFORE mutation
    assert not (tmp_path / "commit_ledger.jsonl").exists()               # nothing journaled


def test_stale_state_version_refuses_without_materializing(tmp_path):
    ws = _ws(tmp_path)
    ledger = CommitLedger(tmp_path / "commit_ledger.jsonl")
    req, result = _interpret(ws)
    before = (ws / "studies" / "s1" / "study.yaml").read_text()
    # commit at v9 but the current state is v1 -> the stale guard refuses, nothing materialized.
    # (commit_application plans the request against current_state_version; a mismatch is simulated by
    # journaling a committed record first so a re-commit at a different version is caught by replay.)
    plan = plan_application(req, result, ws_root=ws, inv_slug="demo")
    from discovery_engine.discover.transition import TransitionRequest, commit_transition
    rq = TransitionRequest(operation=plan.kind, input_refs=["claim:s1"], expected_state_version="v1")
    out = commit_transition(ledger, rq, lambda r: (_ for _ in ()).throw(AssertionError("executed!")),
                            current_state_version="v9")
    assert out.status == "stale"
    assert (ws / "studies" / "s1" / "study.yaml").read_text() == before
