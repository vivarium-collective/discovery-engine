"""Tests for discovery_engine.trials.trajectory (causal trajectory reconstruction)."""
from __future__ import annotations

import json
import textwrap
from pathlib import Path

from discovery_engine.trials.trajectory import reconstruct_trajectory


def _investigation(tmp_path: Path) -> Path:
    d = tmp_path / "investigations" / "crossfeeding"
    d.mkdir(parents=True)
    (d / "investigation.yaml").write_text(textwrap.dedent("""
        slug: crossfeeding
        decision_log:
          - {policy_version: "1", actor: engine, consequence: run, target: "study:mono", result: executed, at: "2026-11-29T10:00:00Z"}
          - {policy_version: "1", actor: engine, consequence: run, target: "study:co", result: executed, at: "2026-11-29T10:05:00Z"}
        cycle_state:
          closure_states: [discovery_active]
          next_action: {kind: run, target: "study:co"}
        agent_captures:
          - {id: "cap:1", outcome: ok}
    """), encoding="utf-8")
    return d


def _ledger(d: Path, records: list[dict]) -> None:
    with (d / "campaign_ledger.jsonl").open("w", encoding="utf-8") as fh:
        for r in records:
            fh.write(json.dumps(r) + "\n")


def _rec(id, kind, cycle, status, depends_on=None, artifacts=None, target=None):
    return {
        "id": id, "kind": kind, "target": target, "cycle_index": cycle,
        "policy_decision": "autonomous", "execution_status": status,
        "input_hash": "h" + id, "depends_on": depends_on or [], "artifacts": artifacts or [],
        "detail": None,
    }


def test_reconstruct_orders_by_cycle_then_append(tmp_path):
    d = _investigation(tmp_path)
    # write out of cycle order; reconstruction must sort by cycle_index
    _ledger(d, [
        _rec("a2", "run", 1, "completed", depends_on=["a1"], artifacts=["run:2"]),
        _rec("a1", "run", 0, "completed", artifacts=["run:1"]),
    ])
    traj = reconstruct_trajectory(d)
    assert [t.action_id for t in traj.transitions] == ["a1", "a2"]
    assert [t.seq for t in traj.transitions] == [0, 1]
    assert traj.by_status() == {"completed": 2}
    assert traj.by_kind() == {"run": 2}
    assert traj.causal_dag() == {"a1": [], "a2": ["a1"]}


def test_coverage_and_decision_log_passthrough(tmp_path):
    d = _investigation(tmp_path)
    _ledger(d, [_rec("a1", "run", 0, "completed", artifacts=["run:1"])])
    traj = reconstruct_trajectory(d)
    cov = traj.coverage
    assert cov.has_ledger and cov.has_investigation_yaml
    assert cov.has_decision_log and cov.has_cycle_state
    assert cov.n_actions == 1 and cov.n_decisions == 2 and cov.n_captures == 1
    assert cov.missing == []
    assert traj.cycle_summary()["closure_states"] == ["discovery_active"]
    assert len(traj.decision_log) == 2


def test_lineage_gap_detected(tmp_path):
    d = _investigation(tmp_path)
    # a2 depends on 'ghost' which nothing in this ledger produced -> lineage gap
    _ledger(d, [
        _rec("a1", "run", 0, "completed", artifacts=["run:1"]),
        _rec("a2", "run", 1, "completed", depends_on=["ghost"]),
    ])
    traj = reconstruct_trajectory(d)
    assert traj.coverage.lineage_gaps == ["ghost"]


def test_reads_commit_ledger_and_skips_effect_receipts(tmp_path):
    # The one ledger (commit_ledger.jsonl) holds the campaign's action rows AND advance's run-effect
    # receipts (keyed tx:…, no "kind"). The trajectory is the ACTION spine, so receipt rows are skipped.
    d = _investigation(tmp_path)
    with (d / "commit_ledger.jsonl").open("w", encoding="utf-8") as fh:
        fh.write(json.dumps(_rec("a1", "run", 0, "completed", target="study:mono")) + "\n")
        fh.write(json.dumps({"id": "tx:deadbeef", "operation": "run", "status": "completed",
                             "target": "study:mono", "effect_receipts": [{"kind": "simulation",
                             "ref": "run-1"}]}) + "\n")   # advance's effect receipt — not an action
        fh.write(json.dumps(_rec("a2", "revision_apply", 0, "applied")) + "\n")
    traj = reconstruct_trajectory(d)
    assert [t.action_id for t in traj.transitions] == ["a1", "a2"]   # the tx: receipt is not a transition
    assert traj.coverage.has_ledger


def test_missing_ledger_is_reported_not_raised(tmp_path):
    d = _investigation(tmp_path)  # no ledger written
    traj = reconstruct_trajectory(d)
    assert traj.transitions == []
    assert "action ledger (commit_ledger.jsonl)" in traj.coverage.missing
    assert traj.coverage.has_investigation_yaml
    # still exports clean JSON
    json.loads(traj.to_json())


def test_missing_investigation_yaml_reported(tmp_path):
    d = tmp_path / "empty"
    d.mkdir()
    traj = reconstruct_trajectory(d)
    assert "investigation.yaml" in traj.coverage.missing
    assert "action ledger (commit_ledger.jsonl)" in traj.coverage.missing
    assert traj.transitions == []


def test_torn_last_line_skipped(tmp_path):
    d = _investigation(tmp_path)
    with (d / "campaign_ledger.jsonl").open("w", encoding="utf-8") as fh:
        fh.write(json.dumps(_rec("a1", "run", 0, "completed")) + "\n")
        fh.write('{"id": "a2", "kind": "run"')  # torn (crash mid-append)
    traj = reconstruct_trajectory(d)
    assert [t.action_id for t in traj.transitions] == ["a1"]


def test_duplicate_ids_deduped_first_wins(tmp_path):
    d = _investigation(tmp_path)
    _ledger(d, [
        _rec("a1", "run", 0, "blocked"),
        _rec("a1", "run", 0, "completed"),  # same id re-appended
    ])
    traj = reconstruct_trajectory(d)
    assert len(traj.transitions) == 1
    assert traj.transitions[0].execution_status == "blocked"
