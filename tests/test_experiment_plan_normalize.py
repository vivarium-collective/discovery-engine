"""Increment 4 / Experiment planning, Step 1 (Master Blueprint): canonical run-spec normalization.

Each requested condition normalizes into a canonical run specification whose `spec_id` is fixed by
the DETERMINISTIC fields only. Two competing predictions asking for the same deterministic condition
collapse to ONE run (preserving both prediction refs) — the "0 unplanned equivalent deterministic
repeats" invariant — while distinct seeds stay distinct and candidate vs reference never merge.
"""
from __future__ import annotations

from discovery_engine.phases.experiment_plan import (CANDIDATE, REFERENCE, canonical_run_spec,
                                                     plan_runs)
from discovery_engine.phases.prediction_registry import register_prediction


def test_identical_deterministic_condition_shares_spec_id():
    a = canonical_run_spec({"model": "m1", "when": {"carbon": "low"}, "observable": "growth"})
    b = canonical_run_spec({"model": "m1", "intervention": {"carbon": "low"}, "measure": "growth"})
    assert a["spec_id"] == b["spec_id"] and a["spec_id"].startswith("run:")


def test_different_intervention_is_a_different_spec():
    a = canonical_run_spec({"model": "m1", "when": {"carbon": "low"}, "observable": "growth"})
    b = canonical_run_spec({"model": "m1", "when": {"carbon": "high"}, "observable": "growth"})
    assert a["spec_id"] != b["spec_id"]


def test_seed_does_not_change_the_spec_id():
    base = {"model": "m1", "when": {"carbon": "low"}, "observable": "growth"}
    assert canonical_run_spec(base)["spec_id"] == canonical_run_spec({**base, "seed": 7})["spec_id"]


def test_competing_predictions_on_one_condition_collapse_to_one_run():
    # H1 and H2 both need the same deterministic condition — plan ONE run serving both
    reqs = [{"model": "m1", "when": {"carbon": "low"}, "observable": "growth", "prediction_ref": "P:h1"},
            {"model": "m1", "when": {"carbon": "low"}, "observable": "growth", "prediction_ref": "P:h2"}]
    plan = plan_runs(reqs)
    assert len(plan) == 1
    assert plan[0]["prediction_refs"] == ["P:h1", "P:h2"]       # both preserved, deduped run


def test_distinct_seeds_stay_distinct_replicates():
    reqs = [{"model": "m1", "when": {"c": "low"}, "observable": "g", "seed": 1},
            {"model": "m1", "when": {"c": "low"}, "observable": "g", "seed": 2}]
    plan = plan_runs(reqs)
    assert len(plan) == 1                                        # same deterministic spec
    assert {"seed": 1} in plan[0]["replicates"] and {"seed": 2} in plan[0]["replicates"]


def test_replicate_order_is_canonical_regardless_of_input_order():
    base = {"model": "m1", "when": {"c": "low"}, "observable": "g"}
    fwd = plan_runs([{**base, "seed": 1}, {**base, "seed": 2}])[0]["replicates"]
    rev = plan_runs([{**base, "seed": 2}, {**base, "seed": 1}])[0]["replicates"]
    assert fwd == rev                                            # order-independent canonical spec


def test_candidate_and_reference_roles_never_merge():
    cond = {"model": "m1", "when": {"c": "low"}, "observable": "g"}
    cand = canonical_run_spec(cond, role=CANDIDATE)
    ref = canonical_run_spec(cond, role=REFERENCE)
    assert cand["spec_id"] != ref["spec_id"]
    assert len(plan_runs([{**cond, "role": CANDIDATE}, {**cond, "role": REFERENCE}])) == 2


def test_registered_prediction_condition_flows_into_a_run_spec():
    # Increment 3 → 4: a registered prediction's condition is a planning request
    rec = register_prediction("H1", {"observable": "growth", "expected": {"low": 0.2, "high": 0.5},
                                     "when": {"carbon": "low"}})
    req = {"model": "m1", "intervention": rec["condition"], "observable": rec["observable"],
           "prediction_ref": rec["ref"]}
    spec = canonical_run_spec(req)
    assert spec["prediction_refs"] == [rec["ref"]]
    assert spec["intervention"] == {"carbon": "low"} and spec["measure"] == "growth"
