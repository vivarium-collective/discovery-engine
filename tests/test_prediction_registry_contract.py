"""Increment 3 / Inference kernel, Step 1 (Master Blueprint): the immutable prediction registry.

Each hypothesis prediction gets a content-addressed, immutable `ref` binding the hypothesis, model
realization, condition, observable, expected value and precommitment status. A legacy `when` /
`intervention` field is adapted into the resolved condition; anything unmappable is recorded
explicitly, never dropped. The registered record is exactly what `assessment.assess` consumes.
"""
from __future__ import annotations

from discovery_engine.phases.assessment import SUPPORTED, assess
from discovery_engine.phases.prediction_registry import (prediction_ref, register_hypothesis_predictions,
                                                         register_prediction)


def test_ref_is_immutable_and_content_addressed():
    pr = {"observable": "closure_gap", "expected": {"low": 0.0, "high": 0.1}}
    a = prediction_ref("H1", pr)
    assert a == prediction_ref("H1", pr) and a.startswith("P:")   # stable for the same binding
    assert prediction_ref("H2", pr) != a                           # different hypothesis
    assert prediction_ref("H1", {**pr, "expected": {"low": 0.0, "high": 0.2}}) != a  # different expected
    assert prediction_ref("H1", pr, model_version="m@2") != a       # different model realization


def test_registered_record_binds_the_full_comparison():
    rec = register_prediction("H1", {"observable": "closure_gap", "expected": {"low": 0.0, "high": 0.1}},
                              model_version="m@1")
    assert rec["hypothesis"] == "H1" and rec["model_version"] == "m@1"
    assert rec["observable"] == "closure_gap" and rec["expected"] == {"low": 0.0, "high": 0.1}
    assert rec["ref"].startswith("P:") and rec["precommitted"] is True


def test_legacy_when_and_intervention_resolve_into_condition():
    rec = register_prediction("H1", {"observable": "x", "expected": {"op": "<=", "value": 0.0},
                                     "when": {"regime": "low_o2"}, "intervention": {"carbon": "glucose"}})
    assert rec["condition"] == {"regime": "low_o2", "carbon": "glucose"}
    assert rec["legacy"] == {"when": {"regime": "low_o2"}, "intervention": {"carbon": "glucose"}}
    assert "unresolved" not in rec


def test_unmappable_legacy_field_is_recorded_not_dropped():
    rec = register_prediction("H1", {"observable": "x", "expected": {"value": 1.0},
                                     "when": "low oxygen (prose)", "note": "freeform"})
    fields = {u["field"] for u in rec["unresolved"]}
    assert "when" in fields and "note" in fields         # malformed condition + unknown key, both explicit


def test_precommitment_status_is_false_for_post_hoc_prediction():
    # a prediction carrying an already-inlined observed value is post-hoc, not pre-committed
    rec = register_prediction("H1", {"observable": "x", "expected": {"value": 1.0}, "observed": 0.9})
    assert rec["precommitted"] is False
    # ...and `observed` is a KNOWN key — it must not also be flagged as an unresolved lost field
    assert "unresolved" not in rec
    # an explicit flag wins
    assert register_prediction("H1", {"observable": "x", "expected": {"value": 1.0},
                                      "precommitted": False})["precommitted"] is False


def test_register_hypothesis_predictions_binds_each_to_the_hypothesis():
    h = {"id": "closure-without-viability",
         "predictions": [{"observable": "closure_gap", "expected": {"low": 0.0, "high": 0.1}},
                         {"observable": "survival_advantage", "expected": {"op": "<=", "value": 0.0}}]}
    recs = register_hypothesis_predictions(h)
    assert len(recs) == 2
    assert all(r["hypothesis"] == "closure-without-viability" for r in recs)
    assert {r["observable"] for r in recs} == {"closure_gap", "survival_advantage"}
    assert len({r["ref"] for r in recs}) == 2             # distinct bindings → distinct refs


def test_registered_prediction_is_consumable_by_the_join():
    # Step 1 → Step 2: a registered Prediction joins directly against an Observation.
    rec = register_prediction("H1", {"observable": "closure_gap", "expected": {"low": 0.0, "high": 0.1}})
    obs = {"id": "obs:1", "observable": "closure_gap", "value": 0.05, "status": "ok",
           "authority": "verified_trace", "source": {"kind": "candidate_model_prediction"}}
    a = assess(rec, obs)
    assert a["verdict"] == SUPPORTED and a["prediction_ref"] == rec["ref"]
