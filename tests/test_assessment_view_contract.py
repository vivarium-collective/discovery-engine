"""Increment 3 / Inference kernel, Step 5 (Master Blueprint): the assessment view — integration.

Composes the registry (Step 1) + join (Step 2) + compare-alternatives (Step 3) over an
investigation's hypotheses and a study's Observations, and projects the result to the LEGACY
verdict/status vocabulary so existing consumers are unchanged. Includes the increment's adversarial
rows (same-named-different-scope, technical pass) and a raw-data-style replay.
"""
from __future__ import annotations

from discovery_engine.phases.assessment_view import (build_assessment_view, legacy_status,
                                                     legacy_verdict, view_verdict_status)


def _obs(oid, observable, value, **kw):
    base = {"id": oid, "observable": observable, "value": value, "status": "ok",
            "authority": "verified_trace", "source": {"kind": "candidate_model_prediction"}}
    base.update(kw)
    return base


def _hyp(hid, observable, expected, **pred_extra):
    pred = {"observable": observable, "expected": expected}
    pred.update(pred_extra)
    return {"id": hid, "predictions": [pred]}


def test_discriminating_observation_favors_one_hypothesis():
    hyps = [_hyp("H1", "closure_gap", {"low": 0.0, "high": 0.1}),
            _hyp("H2", "closure_gap", {"low": 0.5, "high": 0.9})]
    view = build_assessment_view(hyps, [_obs("o1", "closure_gap", 0.05)])
    entry = view["by_observation"]["o1"]
    assert entry["comparison"]["outcome"] == "favored"
    assert entry["status"] == "supported"
    assert view_verdict_status(view) == "supported"


def test_tie_is_inconclusive():
    hyps = [_hyp("H1", "closure_gap", {"low": 0.0, "high": 0.1}),
            _hyp("H2", "closure_gap", {"low": 0.0, "high": 0.2})]
    view = build_assessment_view(hyps, [_obs("o1", "closure_gap", 0.05)])
    assert view["by_observation"]["o1"]["status"] == "inconclusive"
    assert view_verdict_status(view) == "inconclusive"


def test_all_hypotheses_fail_is_anomaly():
    hyps = [_hyp("H1", "closure_gap", {"low": 0.0, "high": 0.1}),
            _hyp("H2", "closure_gap", {"low": 0.2, "high": 0.3})]
    view = build_assessment_view(hyps, [_obs("o1", "closure_gap", 0.95)])
    assert view["by_observation"]["o1"]["status"] == "anomaly"
    assert view_verdict_status(view) == "anomaly"


def test_adversarial_same_named_observable_different_scope_does_not_support():
    # H1 predicts closure_gap under low carbon; the observation is under high carbon → not comparable
    hyps = [_hyp("H1", "closure_gap", {"low": 0.0, "high": 0.1}, when={"carbon": "low"})]
    obs = _obs("o1", "closure_gap", 0.05, semantics={"quantity": "closure_gap",
                                                     "context": {"carbon": "high"}})
    view = build_assessment_view(hyps, [obs])
    a = view["by_observation"]["o1"]["assessments"][0]
    assert a["verdict"] == "not_comparable" and a["legacy_verdict"] == "inconclusive"
    assert view["by_observation"]["o1"]["status"] == "inconclusive"


def test_adversarial_technical_test_output_does_not_promote():
    hyps = [_hyp("H1", "closure_gap", {"low": 0.0, "high": 0.1})]
    obs = _obs("o1", "closure_gap", 0.05, source={"kind": "technical_test_output"})
    view = build_assessment_view(hyps, [obs])
    a = view["by_observation"]["o1"]["assessments"][0]
    assert a["verdict"] == "technical_pass" and a["legacy_verdict"] == "inconclusive"


def test_legacy_projection_vocabulary():
    assert legacy_verdict({"verdict": "supported"}) == "supported"
    assert legacy_verdict({"verdict": "outside_predictive_tolerance"}) == "refuted"
    assert legacy_verdict({"verdict": "technical_pass"}) == "inconclusive"
    assert legacy_status({"outcome": "favored"}) == "supported"
    assert legacy_status({"outcome": "anomaly"}) == "anomaly"


def test_raw_data_style_replay():
    # a realistic investigation: two hypotheses, two observables, two graded arms
    hyps = [_hyp("closure-without-viability", "closure_gap", {"low": 0.0, "high": 0.1}),
            _hyp("closure-needs-viability", "closure_gap", {"low": 0.3, "high": 0.6})]
    hyps[0]["predictions"].append({"observable": "survival_advantage", "expected": {"op": "<=", "value": 0.0}})
    obs = [_obs("baseline#closure", "closure_gap", 0.04, model_version="m@1"),
           _obs("baseline#surv", "survival_advantage", -0.2, model_version="m@1")]
    view = build_assessment_view(hyps, obs, model_version="m@1")
    assert view["by_observation"]["baseline#closure"]["comparison"]["outcome"] == "favored"
    assert view["by_observation"]["baseline#surv"]["assessments"][0]["verdict"] == "supported"
    # every assessment is traceable to its registered prediction + observation
    assert all(a["prediction_ref"] and a["observation_ref"] for a in view["assessments"])
    assert view_verdict_status(view) == "supported"
