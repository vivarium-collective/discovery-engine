"""Increment 4 / Experiment planning, Step 4 (Master Blueprint): budget + typed stops.

A plan reserves budget for required runs/replicates or is marked explicitly partial; each effect is
charged once (a completed arm never recharges on resume, a reused observation costs 0). The five
typed stops reuse the engine's existing stop vocabulary plus the one planning distinction.
"""
from __future__ import annotations

from discovery_engine.discover._policy import (BUDGET_EXHAUSTED, GENUINE_RESOLUTION,
                                               MISSING_APPROVAL, NO_INFORMATIVE_EXPERIMENT)
from discovery_engine.phases.experiment_budget import (NO_ADMISSIBLE_EXPERIMENT, allocate_budget,
                                                       plan_stop)


def _spec(sid, replicates=None):
    return {"spec_id": sid, "replicates": replicates or []}


def test_unbounded_budget_reserves_every_fresh_spec_once():
    a = allocate_budget([_spec("r1"), _spec("r2")])
    assert len(a["reserved"]) == 2 and a["required_cost"] == 2.0 and a["partial"] is False
    assert [s["cost"] for s in a["reserved"]] == [1.0, 1.0]


def test_completed_arm_is_not_recharged_on_resume():
    a = allocate_budget([_spec("r1"), _spec("r2")], completed_spec_ids={"r1"})
    assert [s["spec_id"] for s in a["already_complete"]] == ["r1"]
    assert [s["spec_id"] for s in a["reserved"]] == ["r2"]     # resume only the missing arm
    assert a["required_cost"] == 1.0                            # r1's effect not charged again


def test_reused_observation_costs_zero_and_is_explicit():
    a = allocate_budget([_spec("r1"), _spec("r2")], reuse_spec_ids={"r1"})
    assert a["reused"][0]["spec_id"] == "r1" and a["reused"][0]["cost"] == 0.0
    assert a["reused"][0]["reused"] is True
    assert a["required_cost"] == 1.0                            # only the non-reused run is charged


def test_insufficient_budget_yields_an_explicit_partial_plan():
    a = allocate_budget([_spec("r1"), _spec("r2"), _spec("r3")], budget=2)
    assert a["partial"] is True
    assert a["reserved_cost"] <= 2                              # never overspends
    assert len(a["reserved"]) == 2 and len(a["deferred"]) == 1  # the rest deferred, not dropped/faked


def test_replicates_increase_cost():
    a = allocate_budget([_spec("r1", replicates=[{"seed": 1}, {"seed": 2}, {"seed": 3}])])
    assert a["required_cost"] == 3.0 and a["reserved"][0]["cost"] == 3.0


def test_typed_stop_precedence():
    assert plan_stop(resolved=True) == GENUINE_RESOLUTION
    assert plan_stop(any_admissible=False) == NO_ADMISSIBLE_EXPERIMENT
    assert plan_stop(awaiting_author=True) == MISSING_APPROVAL
    assert plan_stop(any_informative=False) == NO_INFORMATIVE_EXPERIMENT
    assert plan_stop(within_budget=False) == BUDGET_EXHAUSTED
    assert plan_stop() is None                                  # all clear → proceed


def test_stop_labels_reuse_the_engine_vocabulary():
    from discovery_engine.phases import experiment_budget as b
    assert b.RESOLVED is GENUINE_RESOLUTION
    assert b.AWAITING_AUTHOR_REVIEW is MISSING_APPROVAL
    assert b.INSUFFICIENT_BUDGET is BUDGET_EXHAUSTED        # no parallel taxonomy
    assert NO_ADMISSIBLE_EXPERIMENT != NO_INFORMATIVE_EXPERIMENT   # the one genuine new distinction
