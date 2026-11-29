"""Tests for discovery_engine.trials.compare (fixed-version before/after)."""
from __future__ import annotations

from discovery_engine.trials.compare import compare_scores


def _score(contract, total, dims):
    return {"contract_hash": contract, "total": total,
            "dimensions": {k: {"value": v} for k, v in dims.items()}}


BASE = _score("sha256:42acbc", 0.97,
              {"integrity": 1.0, "evidence_verification": 1.0, "explanatory_completeness": 0.70})


def test_refuses_cross_contract_comparison():
    other = _score("sha256:DIFFERENT", 0.99,
                   {"integrity": 1.0, "evidence_verification": 1.0, "explanatory_completeness": 0.9})
    c = compare_scores(BASE, other)
    assert c.identity_match is False
    assert c.verdict == "INVALID"
    assert "INVALID" in c.render()


def test_genuine_improvement():
    improved = _score("sha256:42acbc", 0.98,
                      {"integrity": 1.0, "evidence_verification": 1.0, "explanatory_completeness": 0.80})
    c = compare_scores(BASE, improved)
    assert c.identity_match and c.verdict == "IMPROVED"
    assert abs(c.total_delta - 0.01) < 1e-9
    ec = next(d for d in c.deltas if d.dimension == "explanatory_completeness")
    assert abs(ec.delta - 0.10) < 1e-9 and not ec.regressed


def test_regression_in_maxed_dim_is_disqualifying():
    # explanatory up, but integrity (was 1.0) dropped → REGRESSION even if total rose
    bad = _score("sha256:42acbc", 0.98,
                 {"integrity": 0.9, "evidence_verification": 1.0, "explanatory_completeness": 0.95})
    c = compare_scores(BASE, bad)
    assert c.verdict == "REGRESSION"
    integ = next(d for d in c.deltas if d.dimension == "integrity")
    assert integ.regressed and integ.was_maxed


def test_flat_when_identical():
    c = compare_scores(BASE, BASE)
    assert c.verdict == "FLAT" and abs(c.total_delta) < 1e-9


def test_ambition_axis_uses_version_identity():
    b = {"version": "ambition-1.0", "total": 0.28,
         "dimensions": {"multiscale_depth": {"value": 0.10}, "cross_scale_causation": {"value": 0.15}}}
    i = {"version": "ambition-1.0", "total": 0.72,
         "dimensions": {"multiscale_depth": {"value": 0.70}, "cross_scale_causation": {"value": 0.60}}}
    c = compare_scores(b, i, identity_key="version", axis="ambition-1.0")
    assert c.identity_match and c.verdict == "IMPROVED"
    assert abs(c.total_delta - 0.44) < 1e-9
