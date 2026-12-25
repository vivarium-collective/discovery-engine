"""Increment 4 / Experiment planning, Step 5 (Master Blueprint): runtime replay — the stress design.

End-to-end through the composed planner (`plan_experiments`) plus the join, verifying the runtime
invariants the increment's gate names:
  - identical deterministic conditions never rerun merely because two hypotheses asked (0 unplanned
    equivalent deterministic effects);
  - stochastic repeats (distinct seeds) stay distinct;
  - a single observation evaluates ALL applicable predictions;
  - a crash/partial run resumes without duplicating completed scientific work.
"""
from __future__ import annotations

from discovery_engine.phases.assessment import OUTSIDE_TOLERANCE, SUPPORTED, assess
from discovery_engine.phases.experiment_plan import plan_experiments
from discovery_engine.phases.prediction_registry import register_hypothesis_predictions

STUDY = {"name": "s1", "observables": ["growth"],
         "baseline": [{"name": "baseline", "params": {"carbon": 1.0}}],
         "variants": [{"name": "low", "params": {"carbon": 0.1}}]}

# two competing hypotheses, each predicting `growth` under the SAME low-carbon condition
HYPS = [{"id": "H_up", "predictions": [{"observable": "growth", "expected": {"low": 0.2, "high": 0.5},
                                        "when": {"carbon": 0.1}}]},
        {"id": "H_down", "predictions": [{"observable": "growth", "expected": {"low": 0.6, "high": 0.9},
                                          "when": {"carbon": 0.1}}]}]


def _requests():
    reqs = []
    for h in HYPS:
        for pr in register_hypothesis_predictions(h):
            reqs.append({"model": "m1", "intervention": pr["condition"], "observable": pr["observable"],
                         "prediction_ref": pr["ref"]})
    return reqs


def test_identical_condition_across_rivals_is_one_run():
    plan = plan_experiments(_requests(), study_spec=STUDY)
    # both hypotheses asked for the same deterministic condition -> ONE reserved run, both refs on it
    assert len(plan["specs"]) == 1
    assert len(plan["allocation"]["reserved"]) == 1
    assert len(plan["specs"][0]["prediction_refs"]) == 2
    assert plan["stop"] is None                                  # a complete, funded plan proceeds


def test_stochastic_repeats_stay_distinct():
    reqs = [{**_requests()[0], "seed": 1}, {**_requests()[0], "seed": 2}]
    plan = plan_experiments(reqs, study_spec=STUDY)
    assert len(plan["specs"]) == 1                               # one deterministic spec
    assert plan["specs"][0]["replicates"] == [{"seed": 1}, {"seed": 2}]   # both seeds kept


def test_single_observation_evaluates_all_applicable_predictions():
    # one recorded observation of `growth` under the low-carbon condition, joined to BOTH predictions
    preds = [p for h in HYPS for p in register_hypothesis_predictions(h)]
    obs = {"id": "obs:1", "observable": "growth", "value": 0.35, "status": "ok",
           "authority": "verified_trace", "source": {"kind": "candidate_model_prediction"},
           "semantics": {"quantity": "growth", "context": {"carbon": 0.1}}}
    verdicts = {p["hypothesis"]: assess(p, obs, transfer=True)["verdict"] for p in preds}
    assert verdicts["H_up"] == SUPPORTED and verdicts["H_down"] == OUTSIDE_TOLERANCE  # one obs, both tested


def test_crash_resume_does_not_recharge_completed_work():
    reqs = [{"model": "m1", "intervention": {"carbon": 0.1}, "observable": "growth"},
            {"model": "m1", "intervention": {}, "observable": "growth"}]       # low-carbon + baseline
    full = plan_experiments(reqs, study_spec=STUDY)
    done = full["allocation"]["reserved"][0]["spec_id"]                         # pretend this arm ran
    resumed = plan_experiments(reqs, study_spec=STUDY, completed_spec_ids={done})
    assert done in [s["spec_id"] for s in resumed["allocation"]["already_complete"]]
    assert done not in [s["spec_id"] for s in resumed["allocation"]["reserved"]]  # not rerun
    assert resumed["allocation"]["required_cost"] < full["allocation"]["required_cost"]


def test_reused_observation_spares_a_run_and_plan_still_proceeds():
    reqs = [{"model": "m1", "intervention": {"carbon": 0.1}, "observable": "growth"}]
    obs = [{"id": "obs:1", "observable": "growth", "status": "ok", "authority": "verified_trace",
            "conditions": {"carbon": 0.1}}]
    plan = plan_experiments(reqs, study_spec=STUDY, observations=obs)
    assert plan["reuse_spec_ids"] == [plan["specs"][0]["spec_id"]]
    assert plan["allocation"]["reused"][0]["cost"] == 0.0        # reuse charged 0


def test_insufficient_budget_stops_typed_partial():
    reqs = [{"model": "m1", "intervention": {"carbon": 0.1}, "observable": "growth"},
            {"model": "m1", "intervention": {}, "observable": "growth"}]
    plan = plan_experiments(reqs, study_spec=STUDY, budget=1)
    from discovery_engine.phases.experiment_budget import INSUFFICIENT_BUDGET
    assert plan["allocation"]["partial"] is True and plan["stop"] == INSUFFICIENT_BUDGET
