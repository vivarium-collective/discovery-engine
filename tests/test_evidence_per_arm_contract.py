"""Increment 2 / Evidence spine (Master Blueprint): the per-arm Observation adapter.

A measurement is a typed extraction from an EXACT recorded run — with a content-addressed
identity, unambiguous provenance, and an explicit status when it is missing or failed. It never
interpolates or invents a value. These are the increment's acceptance measures (blueprint p.23):
coverage, unambiguous provenance, idempotence, and failure semantics.
"""
from __future__ import annotations

from discovery_engine.study.evaluator.evidence_record import (
    OBS_FAILED_MEASURE, OBS_MISSING_ARM, OBS_OK, condition_ref, observation_record,
    observations_for_study, required_arm_coverage)


def _study():
    """A two-arm study: baseline and high_carbon, each with a graded run."""
    tests = [{"name": "biomass", "measure": {"observable": "mean_biomass", "version": 1}}]
    return {"name": "s", "behavior_tests": tests, "runs": [
        {"name": "baseline", "run_id": "run-001", "model_version": "mv:base",
         "params": {"carbon": "low"},
         "computed_outcomes": {"_grader": {"version": "g1"},
                               "biomass": {"measured_value": 1.79071, "evaluated_by": "time_mean@1"}}},
        {"name": "high_carbon", "run_id": "run-002", "model_version": "mv:hc",
         "params": {"carbon": "high"},
         "computed_outcomes": {"_grader": {"version": "g1"},
                               "biomass": {"measured_value": 3.86965, "evaluated_by": "time_mean@1"}}}]}


def test_per_arm_observations_are_distinct_and_well_formed():
    by_arm = observations_for_study(_study())
    assert set(by_arm) == {"baseline", "high_carbon"}
    base = by_arm["baseline"]["biomass"]            # keyed by TEST name
    assert base["status"] == OBS_OK and base["value"] == 1.79071
    assert base["arm"] == "baseline" and base["measure_ref"] == "mean_biomass@1"
    assert base["source"]["run_ref"] == "run-001" and base["source"]["model_version"] == "mv:base"
    assert base["source"]["grader"] == "g1" and base["authority"] == "verified_trace"
    # the two arms are different observations with different ids
    assert base["id"] != by_arm["high_carbon"]["biomass"]["id"]


def test_two_tests_on_the_same_observable_do_not_collide():
    """Regression: keying per-arm observations by test (not observable) keeps two tests that resolve
    to the SAME observable both present — neither is silently dropped (last-wins)."""
    from discovery_engine.study.evaluator.evidence_record import (observation_evidence_parity,
                                                                  observations_available_to_evaluation)
    study = {"name": "s",
             "behavior_tests": [{"name": "t1", "measure": {"observable": "growth"}},
                                {"name": "t2", "measure": {"observable": "growth"}}],
             "runs": [{"name": "arm1", "run_id": "r1", "model_version": "m@1",
                       "computed_outcomes": {"_grader": {"version": "g1"},
                                             "t1": {"measured_value": 1.0, "evaluated_by": "m@1"},
                                             "t2": {"measured_value": 2.0, "evaluated_by": "m@1"}}}]}
    by_arm = observations_for_study(study)
    assert set(by_arm["arm1"]) == {"t1", "t2"}       # both tests present, not collapsed
    # parity does not fire a spurious mismatch (each test compared like-for-like)
    assert observation_evidence_parity(study) == []
    # availability exposes a value for the observable (observable-keyed contract; no upstream drop)
    assert observations_available_to_evaluation(study)["arm1"].get("growth") in (1.0, 2.0)


def test_condition_ref_is_stable_and_separates_arms():
    s = _study()
    r_base, r_hc = s["runs"]
    assert condition_ref(r_base) == condition_ref(dict(r_base))      # stable
    assert condition_ref(r_base) != condition_ref(r_hc)             # different conditions


def test_identity_is_idempotent_under_regrade_of_the_same_trace():
    s = _study()
    run = s["runs"][0]
    entry = run["computed_outcomes"]["biomass"]
    a = observation_record(s, run, "biomass", entry)
    b = observation_record(s, run, "biomass", dict(entry))          # same trace + method
    assert a["id"] == b["id"]
    # a different measured value is a DIFFERENT observation
    c = observation_record(s, run, "biomass", {**entry, "measured_value": 2.0})
    assert c["id"] != a["id"]


def test_failed_measure_is_explicit_never_fabricated():
    s = _study()
    run = s["runs"][0]
    rec = observation_record(s, run, "biomass", {"measured_value": None, "evaluated_by": "time_mean@1"})
    assert rec["status"] == OBS_FAILED_MEASURE
    assert rec["value"] is None and rec["authority"] == "unverified"


def test_required_arm_coverage_reports_missing_arms():
    cov = required_arm_coverage(_study(), [("baseline", "mean_biomass"),
                                           ("oxygen_rescue", "mean_biomass")])  # arm never run
    assert cov[0]["status"] == OBS_OK and cov[0]["arm"] == "baseline"
    assert cov[1]["status"] == OBS_MISSING_ARM and cov[1]["arm"] == "oxygen_rescue"


def test_full_coverage_when_every_required_arm_graded():
    cov = required_arm_coverage(_study(), [("baseline", "mean_biomass"),
                                           ("high_carbon", "mean_biomass")])
    assert all(r["status"] == OBS_OK for r in cov)
