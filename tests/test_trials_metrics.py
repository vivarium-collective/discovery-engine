"""Tests for discovery_engine.trials.metrics (process scorecard)."""
from __future__ import annotations

import json
from pathlib import Path

from discovery_engine.trials.metrics import process_metrics
from discovery_engine.trials.trajectory import reconstruct_trajectory


def _inv(tmp_path: Path, recs: list[dict], cycle_state: dict | None = None) -> Path:
    import yaml
    d = tmp_path / "inv"
    d.mkdir()
    doc = {"slug": "x", "cycle_state": cycle_state or {"closure_states": ["discovery_active"]}}
    (d / "investigation.yaml").write_text(yaml.safe_dump(doc), encoding="utf-8")
    with (d / "campaign_ledger.jsonl").open("w", encoding="utf-8") as fh:
        for r in recs:
            fh.write(json.dumps(r) + "\n")
    return d


def _r(id, kind, cycle, status, ih="h"):
    return {"id": id, "kind": kind, "target": None, "cycle_index": cycle,
            "policy_decision": "autonomous", "execution_status": status,
            "input_hash": ih, "depends_on": [], "artifacts": [], "detail": None}


def test_counts_rates_separated(tmp_path):
    d = _inv(tmp_path, [
        _r("a1", "run", 0, "completed", ih="h1"),
        _r("a2", "run", 0, "blocked", ih="h2"),
        _r("a3", "generate:hypothesis", 1, "applied", ih="h3"),
        _r("a4", "run", 1, "refuted", ih="h4"),
    ])
    m = process_metrics(reconstruct_trajectory(d))
    assert m.counts["n_actions"] == 4
    assert m.counts["n_runs"] == 3
    assert m.counts["n_generations"] == 1
    assert m.counts["n_blocked"] == 1
    assert m.counts["n_refuted"] == 1
    # friction rate = (blocked+failed)/actions = 1/4, with explicit denominator
    fr = m.rates["friction"]
    assert fr["numerator"] == 1 and fr["denominator"] == 4 and abs(fr["value"] - 0.25) < 1e-9
    # refuted is NOT friction (science spoke)
    assert "refuted" not in str(fr["of"])


def test_duplicate_compute_detected(tmp_path):
    # same input_hash on two actions = one redundant recomputation
    d = _inv(tmp_path, [
        _r("a1", "run", 0, "completed", ih="SAME"),
        _r("a2", "run", 1, "completed", ih="SAME"),
        _r("a3", "run", 2, "completed", ih="OTHER"),
    ])
    m = process_metrics(reconstruct_trajectory(d))
    assert m.efficiency["duplicate_compute_actions"] == 1


def test_unknowns_reported_not_zeroed(tmp_path):
    d = _inv(tmp_path, [_r("a1", "run", 0, "completed")])
    m = process_metrics(reconstruct_trajectory(d))  # no budget passed
    assert m.efficiency["budget_spent"] is None
    assert any("budget_spent" in u for u in m.unknowns)
    assert any("held_out_accuracy" in u for u in m.unknowns)


def test_budget_passthrough(tmp_path):
    d = _inv(tmp_path, [_r("a1", "run", 0, "completed")])
    m = process_metrics(reconstruct_trajectory(d),
                        budget={"caps": {"simulation_runs": 100}, "spent": {"simulation_runs": 1}})
    assert m.efficiency["budget_spent"] == {"simulation_runs": 1}
    assert not any("budget_spent" in u for u in m.unknowns)


def test_empty_trajectory_no_divide_by_zero(tmp_path):
    d = _inv(tmp_path, [])
    m = process_metrics(reconstruct_trajectory(d))
    assert m.counts["n_actions"] == 0
    assert m.rates["friction"] is None            # denominator 0 → undefined, not 0.0
    assert m.efficiency["actions_per_cycle"] is None
    json.loads(json.dumps(m.to_dict()))           # serialises clean
    assert "PROCESS METRICS" in m.render()
