"""Task 2 — surface the favored band's tolerance onto the comparison (M3 quantitative autonomy).

The evidence-sufficiency rule normalizes decisiveness by the favored prediction's band tolerance,
which the comparison dict did not carry. ``assess_against_observation`` — the single place
comparisons are built — attaches it as ``comparison["tolerance"]`` for a favored outcome, when the
band has a resolvable half-width.
"""
from __future__ import annotations

from discovery_engine.phases.assessment_view import build_assessment_view
from discovery_engine.phases.assessment_view import _band_half_width


def _obs(oid, observable, value, **kw):
    base = {"id": oid, "observable": observable, "value": value, "status": "ok",
            "authority": "verified_trace", "source": {"kind": "candidate_model_prediction"}}
    base.update(kw)
    return base


def _hyp(hid, observable, expected, **pred_extra):
    pred = {"observable": observable, "expected": expected}
    pred.update(pred_extra)
    return {"id": hid, "predictions": [pred]}


def test_band_half_width_cases():
    assert _band_half_width({"low": 0.0, "high": 0.4}) == 0.2
    assert _band_half_width({"tolerance": 0.3}) == 0.3
    assert _band_half_width({"epsilon": 0.25}) == 0.25
    assert _band_half_width({"threshold": 5}) is None
    assert _band_half_width({"value": 5}) is None
    assert _band_half_width(None) is None


def test_tolerance_is_favored_band_half_width():
    # H1 (favored) band {0, 0.1} -> half-width 0.05; H2 fails.
    hyps = [_hyp("H1", "closure_gap", {"low": 0.0, "high": 0.1}),
            _hyp("H2", "closure_gap", {"low": 0.5, "high": 0.9})]
    view = build_assessment_view(hyps, [_obs("o1", "closure_gap", 0.05)])
    cmp = view["by_observation"]["o1"]["comparison"]
    assert cmp["outcome"] == "favored"
    assert cmp["tolerance"] == 0.05


def test_tie_comparison_has_no_tolerance():
    # two supported hypotheses -> indistinguishable; no favored band, so no tolerance attached.
    hyps = [_hyp("H1", "closure_gap", {"low": 0.0, "high": 0.1}),
            _hyp("H2", "closure_gap", {"low": 0.0, "high": 0.2})]
    view = build_assessment_view(hyps, [_obs("o1", "closure_gap", 0.05)])
    cmp = view["by_observation"]["o1"]["comparison"]
    assert cmp["outcome"] == "indistinguishable"
    assert "tolerance" not in cmp
