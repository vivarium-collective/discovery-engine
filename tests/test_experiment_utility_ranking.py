"""Increment 4 / Experiment planning, Step 3 (Master Blueprint): scientific-utility ranking.

Admissible candidate experiments are ranked by a composite utility (expected separation, cost,
coverage) — with scientific decisions ALWAYS outranking visualization/report gaps — and each row
exposes its reason + source method. A reused observation that already covers a condition is recorded
as sufficient, sparing a run.
"""
from __future__ import annotations

from discovery_engine.phases.experiment_utility import (AUXILIARY, SCIENTIFIC, experiment_utility,
                                                        observation_reuse_sufficient, rank_by_utility)


def test_scientific_experiment_outranks_a_higher_scoring_viz_gap():
    cands = [{"id": "viz1", "kind": AUXILIARY, "coverage": 100.0, "cost": 1.0},     # huge raw number
             {"id": "sci1", "kind": SCIENTIFIC, "separation": 0.2, "coverage": 1.0, "cost": 1.0}]
    ranked = rank_by_utility(cands)
    assert ranked[0]["id"] == "sci1" and ranked[0]["tier"] == 1   # science first, always
    assert ranked[1]["id"] == "viz1" and ranked[1]["tier"] == 0


def test_within_scientific_higher_separation_and_lower_cost_wins():
    cands = [{"id": "a", "kind": SCIENTIFIC, "separation": 0.4, "coverage": 1.0, "cost": 2.0},
             {"id": "b", "kind": SCIENTIFIC, "separation": 0.4, "coverage": 1.0, "cost": 1.0},
             {"id": "c", "kind": SCIENTIFIC, "separation": 0.9, "coverage": 1.0, "cost": 1.0}]
    ranked = [r["id"] for r in rank_by_utility(cands)]
    assert ranked == ["c", "b", "a"]        # c highest separation; b beats a on cost


def test_non_discriminating_candidate_is_not_tier_one():
    u = experiment_utility({"id": "x", "kind": SCIENTIFIC, "separation": 0.0})
    assert u["tier"] == 0 and "no discrimination" in u["reason"]


def test_each_row_exposes_reason_and_source_method():
    u = experiment_utility({"id": "a", "kind": SCIENTIFIC, "separation": 0.3})
    assert u["reason"] and u["source_method"] == "separation_cost_coverage@1"


def test_reuse_sufficient_when_a_verified_observation_covers_the_condition():
    obs = [{"id": "obs:1", "observable": "growth", "status": "ok", "authority": "verified_trace",
            "conditions": {"carbon": "low"}}]
    r = observation_reuse_sufficient("growth", {"carbon": "low"}, obs)
    assert r["sufficient"] is True and r["observation_ref"] == "obs:1" and r["reason"]


def test_reuse_not_sufficient_without_matching_observation():
    obs = [{"id": "obs:1", "observable": "growth", "status": "ok", "authority": "verified_trace",
            "conditions": {"carbon": "high"}}]           # different condition
    assert observation_reuse_sufficient("growth", {"carbon": "low"}, obs)["sufficient"] is False
    # an unverified observation never counts as sufficient reuse
    unver = [{"id": "o", "observable": "growth", "authority": "unverified", "conditions": {"carbon": "low"}}]
    assert observation_reuse_sufficient("growth", {"carbon": "low"}, unver)["sufficient"] is False


def test_reuse_matches_numeric_equal_condition_values():
    # 1 (int) and 1.0 (float) are the same condition — reuse must still match
    obs = [{"id": "obs:1", "observable": "growth", "status": "ok", "authority": "verified_trace",
            "conditions": {"glucose": 1.0}}]
    assert observation_reuse_sufficient("growth", {"glucose": 1}, obs)["sufficient"] is True


def test_unconditioned_candidate_not_covered_by_a_conditioned_observation():
    # a baseline (no condition) candidate is NOT vacuously covered by a conditioned observation
    obs = [{"id": "obs:1", "observable": "growth", "status": "ok", "authority": "verified_trace",
            "conditions": {"glucose": 1.0}}]
    assert observation_reuse_sufficient("growth", {}, obs)["sufficient"] is False
    # but an unconditioned observation does cover it
    base = [{"id": "o", "observable": "growth", "status": "ok", "authority": "verified_trace"}]
    assert observation_reuse_sufficient("growth", {}, base)["sufficient"] is True
