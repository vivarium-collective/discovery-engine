"""Increment 4 / Experiment planning, Step 2 (Master Blueprint): required-arm completion.

A plan is COMPLETE enough to resolve its comparison only with a mandatory control, at least one
intervention contrast, and every arm resolvable (authored, intervention keys in the study's
parameter space, measures emittable). An incomplete plan is BLOCKED — never patched with a
fabricated arm ("incomplete cannot be resolved").
"""
from __future__ import annotations

from discovery_engine.phases.experiment_plan import plan_runs, required_arms, validate_plan

STUDY = {"name": "s1", "observables": ["growth"],
         "baseline": [{"name": "baseline", "params": {"carbon": 1.0}}],
         "variants": [{"name": "low", "params": {"carbon": 0.1}}]}


def _specs():
    return plan_runs([
        {"model": "m1", "observable": "growth"},                               # control (no intervention)
        {"model": "m1", "intervention": {"carbon": 0.1}, "observable": "growth"},  # the contrast arm
    ])


def test_complete_plan_passes():
    r = validate_plan(_specs(), STUDY)
    assert r["complete"] is True and r["blocking"] == []
    assert len(r["controls"]) == 1 and len(r["interventions"]) == 1


def test_missing_control_blocks():
    specs = plan_runs([{"model": "m1", "intervention": {"carbon": 0.1}, "observable": "growth"}])
    r = validate_plan(specs, STUDY)
    assert r["complete"] is False
    assert any(b["issue"] == "missing_control" for b in r["blocking"])


def test_unresolved_parameter_key_blocks():
    specs = plan_runs([{"model": "m1", "observable": "growth"},
                       {"model": "m1", "intervention": {"nonexistent": 1}, "observable": "growth"}])
    r = validate_plan(specs, STUDY)
    assert any(b["issue"] == "unresolved_parameter_key" and b["key"] == "nonexistent"
               for b in r["blocking"])


def test_measurement_capability_blocks():
    specs = plan_runs([{"model": "m1", "observable": "growth"},
                       {"model": "m1", "intervention": {"carbon": 0.1}, "observable": "unmeasurable"}])
    r = validate_plan(specs, STUDY)
    assert any(b["issue"] == "measurement_capability" for b in r["blocking"])


def test_needs_author_arm_blocks():
    specs = plan_runs([{"model": "m1", "observable": "growth"},
                       {"model": "m1", "intervention": {"topology": "3d"}, "observable": "growth",
                        "needs_author": True}])
    r = validate_plan(specs, STUDY)
    assert any(b["issue"] == "needs_author" for b in r["blocking"])


def test_incomplete_plan_is_not_patched_with_fake_arms():
    specs = plan_runs([{"model": "m1", "intervention": {"carbon": 0.1}, "observable": "growth"}])
    r = validate_plan(specs, STUDY)
    # blocked, and the arms returned are exactly what was planned — nothing fabricated
    assert r["complete"] is False
    assert len(r["controls"]) + len(r["interventions"]) == len(specs)


def test_required_control_by_name_must_appear():
    specs = plan_runs([{"model": "m1", "observable": "growth"},
                       {"model": "m1", "intervention": {"carbon": 0.1}, "observable": "growth"}])
    r = validate_plan(specs, STUDY, required_controls=["passive-force"])
    assert any(b["issue"] == "missing_required_control" for b in r["blocking"])


def test_required_control_is_not_satisfied_by_a_substring():
    # a required 'o2' control must NOT be matched by a 'co2' intervention key (substring bug)
    specs = plan_runs([{"model": "m1", "observable": "growth"},
                       {"model": "m1", "intervention": {"co2": 1}, "observable": "growth"}])
    r = validate_plan(specs, STUDY, required_controls=["o2"])
    assert any(b["issue"] == "missing_required_control" and b["control"] == "o2"
               for b in r["blocking"])
    # but the exact key (normalized) IS accepted
    specs_ok = plan_runs([{"model": "m1", "observable": "growth"},
                          {"model": "m1", "intervention": {"passive_force": 1}, "observable": "growth"}])
    r2 = validate_plan(specs_ok, STUDY, required_controls=["passive-force"])
    assert not any(b["issue"] == "missing_required_control" for b in r2["blocking"])


def test_required_arms_partitions_control_and_interventions():
    arms = required_arms(_specs())
    assert len(arms["controls"]) == 1 and len(arms["interventions"]) == 1
    assert not arms["controls"][0]["intervention"] and arms["interventions"][0]["intervention"]
