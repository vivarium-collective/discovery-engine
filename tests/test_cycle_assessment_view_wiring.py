"""Increment 3 / Inference kernel, Step 5 (Master Blueprint): the live wiring.

`run_cycle` attaches the assessment view (registry → join → compare, per observation) and its
legacy-projected roll-up to the cycle bundle, built from the investigation's hypotheses and the
studies' recorded Observations. Additive — existing bundle keys and verdict/status consumers are
untouched.
"""
from __future__ import annotations

from discovery_engine import discover


def _study_with_graded_run():
    # one graded arm whose computed_outcomes carry a measured closure_gap the hypotheses predict on
    return {
        "name": "s1", "investigation": "og", "claim": "closure holds",
        "behavior_tests": [{"name": "cg", "measure": {"observable": "closure_gap"},
                            "pass_if": {"low": 0.0, "high": 0.1}}],
        "runs": [{"name": "baseline", "run_id": "r1", "model_version": "m@1",
                  "computed_outcomes": {"_grader": {"version": "g1"},
                                        "cg": {"measured_value": 0.05, "evaluated_by": "m@1"}}}],
    }


def _inv():
    return {
        "name": "og", "studies": ["s1"],
        "hypotheses": [
            {"id": "H_closes", "predictions": [{"observable": "closure_gap",
                                                "expected": {"low": 0.0, "high": 0.1}}]},
            {"id": "H_open", "predictions": [{"observable": "closure_gap",
                                              "expected": {"low": 0.5, "high": 0.9}}]},
        ],
    }


def test_run_cycle_attaches_a_discriminating_assessment_view():
    bundle = discover.run_cycle(_inv(), {"s1": _study_with_graded_run()})
    assert "assessment_view" in bundle and "assessment_verdict_status" in bundle
    view = bundle["assessment_view"]
    # the observation discriminates: H_closes favored over H_open
    (entry,) = view["by_observation"].values()
    assert entry["observable"] == "closure_gap"
    assert entry["comparison"]["outcome"] == "favored"
    assert entry["status"] == "supported"
    assert bundle["assessment_verdict_status"] == "supported"
    # every assessment is traceable to a registered prediction + the observation
    assert all(a["prediction_ref"] and a["observation_ref"] for a in view["assessments"])


def test_run_cycle_view_is_empty_but_present_without_graded_runs():
    inv = _inv()
    study = {"name": "s1", "investigation": "og", "claim": "x", "runs": []}  # no graded runs
    bundle = discover.run_cycle(inv, {"s1": study})
    assert bundle["assessment_view"]["by_observation"] == {}
    assert bundle["assessment_verdict_status"] == "inconclusive"   # conservative: never claims support


def test_wiring_is_additive_existing_keys_intact():
    bundle = discover.run_cycle(_inv(), {"s1": _study_with_graded_run()})
    for key in ("questions", "discrepancies", "revision_proposals", "signals"):
        assert key in bundle
