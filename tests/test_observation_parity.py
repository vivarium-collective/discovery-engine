"""Increment 2 / Evidence spine, Step 5 (Master Blueprint): parity + availability-to-evaluation.

The measured Observation spine must AGREE with the legacy EvidenceRecord path (parity across
range/threshold readouts), and it must expose a graded — even finding-less — run's measurements to
evaluation. "17 graded formerly finding-less runs available to evaluation."
"""
from __future__ import annotations

from discovery_engine.study.evaluator.evidence_record import (
    observation_evidence_parity, observations_available_to_evaluation)


def _study(**run_outcomes):
    """A study with range (biomass) and threshold (acetate) readouts, graded across arms."""
    tests = [{"name": "biomass", "measure": {"observable": "mean_biomass"},
              "pass_if": {"low": 0.2, "high": 0.5}},
             {"name": "acetate", "measure": {"observable": "mean_acetate"},
              "pass_if": {"high": 1.0}}]
    runs = []
    for arm, (b, a) in run_outcomes.items():
        runs.append({"name": arm, "run_id": f"run-{arm}", "model_version": f"mv:{arm}",
                     "params": {"arm": arm},
                     "computed_outcomes": {"_grader": {"version": "g1"},
                                           "biomass": {"measured_value": b, "evaluated_by": "m@1"},
                                           "acetate": {"measured_value": a, "evaluated_by": "m@1"}}})
    return {"name": "s", "behavior_tests": tests, "runs": runs}


def test_parity_holds_across_range_and_threshold_readouts():
    study = _study(baseline=(0.28, 0.4), high_carbon=(0.44, 1.8))
    assert observation_evidence_parity(study) == []    # observations == legacy evidence values


def test_finding_less_graded_study_is_available_to_evaluation():
    """No findings anywhere — yet both arms' measurements are exposed to evaluation."""
    study = _study(baseline=(0.28, 0.4), high_carbon=(0.44, 1.8))
    assert "findings" not in study
    avail = observations_available_to_evaluation(study)
    assert avail["baseline"] == {"mean_biomass": 0.28, "mean_acetate": 0.4}
    assert avail["high_carbon"] == {"mean_biomass": 0.44, "mean_acetate": 1.8}


def test_failed_measurement_is_absent_never_fabricated():
    study = _study(baseline=(0.28, 0.4))
    study["runs"][0]["computed_outcomes"]["acetate"]["measured_value"] = None  # failed measure
    avail = observations_available_to_evaluation(study)
    assert avail["baseline"] == {"mean_biomass": 0.28}   # acetate dropped, not invented
    # parity still holds: both paths agree the acetate observation has no value
    assert observation_evidence_parity(study) == []
