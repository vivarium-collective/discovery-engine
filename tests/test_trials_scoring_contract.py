"""Tests for discovery_engine.trials.scoring_contract (frozen process/integrity rubric)."""
from __future__ import annotations

from discovery_engine.trials.scoring_contract import make_contract, score

SCORER = dict(trials_commit="abc123", engine_commit="99532ba",
              engine_pkg_version="0.7.6", engine_dunder="0.7.5")

BASELINE_SIGNALS = dict(
    gates_clean=True, lint_blocking=0, unsupported=0, contradicted=0,
    verified=7, total_findings=7, preregistered_studies=4, n_studies=4,
    code_graded_tests=6, total_tests=6, unhandled_overreach=0,
    narrative_spine_fraction=6 / 15, report_rendered=True, argument_connected=True,
)


def test_contract_hash_is_stable_and_rubric_only():
    c1 = make_contract(**SCORER)
    c2 = make_contract(**SCORER)
    assert c1.hash() == c2.hash()
    assert c1.hash().startswith("sha256:")
    # weights sum to 1.0 over process/integrity dimensions
    assert abs(sum(c1.weights.values()) - 1.0) < 1e-9
    # predictive dimensions are excluded, with reasons
    assert "mechanism_id" in c1.excluded and "heldout_prediction" in c1.excluded


def test_contract_hash_changes_with_scorer_version():
    c1 = make_contract(**SCORER)
    c2 = make_contract(**{**SCORER, "engine_commit": "deadbee"})
    assert c1.hash() != c2.hash()  # a different engine → a different frozen contract


def test_baseline_score_is_mechanical_and_high():
    c = make_contract(**SCORER)
    s = score(c, BASELINE_SIGNALS)
    # integrity + verification + prereg + design + honesty are all maxed from objective signals
    assert s.dimensions["integrity"]["value"] == 1.0
    assert s.dimensions["evidence_verification"]["value"] == 1.0
    assert s.dimensions["preregistration"]["value"] == 1.0
    assert s.dimensions["experimental_design"]["value"] == 1.0
    assert s.dimensions["provenance_honesty"]["value"] == 1.0
    # explanatory is the one sub-max dim (narrative spine incomplete): 0.5*0.4+0.25+0.25 = 0.70
    assert abs(s.dimensions["explanatory_completeness"]["value"] - 0.70) < 1e-9
    # total = .30+.20+.15+.15+.10 + .10*0.70 = 0.97
    assert abs(s.total - 0.97) < 1e-9
    assert s.contract_hash == c.hash()


def test_integrity_is_hard_zero_on_any_violation():
    c = make_contract(**SCORER)
    bad = {**BASELINE_SIGNALS, "unsupported": 1}
    assert score(c, bad).dimensions["integrity"]["value"] == 0.0
    bad2 = {**BASELINE_SIGNALS, "lint_blocking": 2}
    assert score(c, bad2).dimensions["integrity"]["value"] == 0.0


def test_unhandled_overreach_zeros_honesty():
    c = make_contract(**SCORER)
    s = score(c, {**BASELINE_SIGNALS, "unhandled_overreach": 1})
    assert s.dimensions["provenance_honesty"]["value"] == 0.0
    assert s.total < 0.97
