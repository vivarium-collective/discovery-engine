"""Increment 3 / Inference kernel, Step 2 (Master Blueprint): the exact prediction-observation join.

`assess(prediction, observation)` is the single admissibility + join function. It must: refuse a
wrong or merely same-named-but-out-of-scope observable (not_comparable); hold a provisional/missing
observation; keep a technical-test outcome distinct; and otherwise record residual + a scoped
verdict. These mirror the increment's regression table (blueprint p.24).
"""
from __future__ import annotations

from discovery_engine.phases.assessment import (MISSING_OR_PROVISIONAL, NOT_COMPARABLE,
                                                OUTSIDE_TOLERANCE, SUPPORTED, TECHNICAL_PASS, assess)


def _obs(value, observable="mean_biomass", **kw):
    base = {"id": "obs:x", "observable": observable, "value": value, "status": "ok",
            "authority": "verified_trace", "source": {"kind": "candidate_model_prediction"}}
    base.update(kw)
    return base


def _pred(expected, observable="mean_biomass", **kw):
    p = {"id": "P:h1", "observable": observable, "expected": expected}
    p.update(kw)
    return p


def test_in_band_observation_is_supported_with_residual():
    a = assess(_pred({"low": 0.2, "high": 0.5}), _obs(0.35))
    assert a["verdict"] == SUPPORTED and a["within_tolerance"] is True
    assert a["residual"] == 0.35 - 0.35          # midpoint 0.35
    assert a["prediction_ref"] == "P:h1" and a["observation_ref"] == "obs:x"
    assert a["id"].startswith("A:")


def test_out_of_band_is_outside_predictive_tolerance():
    a = assess(_pred({"low": 0.2, "high": 0.5}), _obs(0.9))
    assert a["verdict"] == OUTSIDE_TOLERANCE and a["within_tolerance"] is False
    assert a["residual"] == 0.9 - 0.35


def test_wrong_observable_is_not_comparable():
    a = assess(_pred({"low": 0.2, "high": 0.5}, observable="mean_biomass"),
               _obs(0.35, observable="mean_acetate"))
    assert a["verdict"] == NOT_COMPARABLE


def test_same_named_observable_different_scope_needs_explicit_transfer():
    pred = _pred({"low": 0.2, "high": 0.5}, scope={"context": {"carbon": "low"}})
    obs = _obs(0.35, semantics={"quantity": "mean_biomass", "context": {"carbon": "high"}})
    assert assess(pred, obs)["verdict"] == NOT_COMPARABLE          # scope conflict, no transfer
    assert assess(pred, obs, transfer=True)["verdict"] == SUPPORTED  # explicit transfer declared


def test_provisional_observation_is_not_a_discovery():
    assert assess(_pred({"low": 0.2, "high": 0.5}),
                  _obs(0.35, authority="unverified"))["verdict"] == MISSING_OR_PROVISIONAL
    assert assess(_pred({"low": 0.2, "high": 0.5}),
                  _obs(None, status="failed_measure"))["verdict"] == MISSING_OR_PROVISIONAL


def test_technical_test_output_is_kept_distinct():
    obs = _obs(0.35, source={"kind": "technical_test_output"})
    assert assess(_pred({"low": 0.2, "high": 0.5}), obs)["verdict"] == TECHNICAL_PASS


def test_identity_is_content_addressed_and_stable():
    a = assess(_pred({"low": 0.2, "high": 0.5}), _obs(0.35))
    b = assess(_pred({"low": 0.2, "high": 0.5}), _obs(0.35))
    assert a["id"] == b["id"]
    c = assess(_pred({"low": 0.2, "high": 0.5}), _obs(0.35, id="obs:y"))
    assert c["id"] != a["id"]          # a different observation ref is a different assessment


def test_one_sided_operator_prediction_is_scientific_not_technical():
    # survival_advantage <= 0 is a legitimate directional prediction, not a sanity band
    a = assess(_pred({"op": "<=", "value": 0.0}, observable="survival_advantage"),
               _obs(-0.2, observable="survival_advantage"))
    assert a["verdict"] == SUPPORTED
