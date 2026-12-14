"""E0.3: evaluate each arm against the prediction for ITS condition — no pooling.

The colony run scored predictions registered "when baseline" against all four diffusion
regimes (h-uniform favored at 40 steps, a 2-2 tie at 100). E0.3 matches a finding to a
prediction only when the finding's arm equals the prediction's intervention (E1.4), so a
baseline prediction is tested by the baseline finding alone; other arms are reported
separately via `per_arm_support`, not pooled into the hypothesis tally.
"""
from __future__ import annotations

from discovery_engine.phases.hypotheses import score_support, per_arm_support, SUPPORTS, WEAKENS


def _study(findings, variants=None):
    s = {"name": "colony", "findings": findings}
    if variants is not None:
        s["variants"] = variants
    return s


def _h(intervention=None, band=(1.5, 2.5)):
    pred = {"observable": "ratio", "expected": {"low": band[0], "high": band[1]}}
    if intervention is not None:
        pred["intervention"] = intervention
    return {"id": "h-diff", "study": "colony", "predictions": [pred]}


def test_baseline_prediction_is_tested_by_the_baseline_finding_only():
    # the colony Done-when: baseline 1.93 ⇒ supported; the two arms do NOT pool in
    h = _h(intervention={})
    study = _study([
        {"evidence": {"from_test": "ratio", "observed": 1.93, "params": {}}},
        {"evidence": {"from_test": "ratio", "observed": 0.5, "params": {"glucose_diffusion": 0.1}}},
        {"evidence": {"from_test": "ratio", "observed": 3.2, "params": {"glucose_diffusion": 0.9}}},
    ])
    tally = score_support(h, [study])
    assert len(tally) == 1 and tally[0]["delta"] == SUPPORTS
    assert "1.93" in tally[0]["observation"]


def test_other_arms_are_reported_separately_not_pooled():
    h = _h(intervention={})
    study = _study([
        {"evidence": {"from_test": "ratio", "observed": 1.93, "params": {}}},
        {"evidence": {"from_test": "ratio", "observed": 0.5, "params": {"glucose_diffusion": 0.1}}},
    ])
    rows = per_arm_support(h, [study])
    baseline = [r for r in rows if r["arm"] == {}]
    arm = [r for r in rows if r["arm"] == {"glucose_diffusion": 0.1}]
    assert len(baseline) == 1 and baseline[0]["delta"] == SUPPORTS
    assert len(arm) == 1 and arm[0]["delta"] is None     # reported, no verdict, not pooled


def test_an_arm_prediction_matches_only_its_arm():
    # a prediction made FOR the glucose_diffusion=0.9 arm is tested by that arm alone
    h = _h(intervention={"glucose_diffusion": 0.9}, band=(3.0, 3.5))
    study = _study([
        {"evidence": {"from_test": "ratio", "observed": 1.93, "params": {}}},
        {"evidence": {"from_test": "ratio", "observed": 3.2, "params": {"glucose_diffusion": 0.9}}},
    ])
    tally = score_support(h, [study])
    assert len(tally) == 1 and "3.2" in tally[0]["observation"] and tally[0]["delta"] == SUPPORTS


def test_finding_arm_resolves_from_variant_name():
    # a finding carrying only a variant NAME resolves its params from the study's variants[]
    h = _h(intervention={"glucose_diffusion": 0.9}, band=(3.0, 3.5))
    study = _study(
        [{"evidence": {"from_test": "ratio", "observed": 3.2, "variant": "arm-hi"}}],
        variants=[{"name": "arm-hi", "params": {"glucose_diffusion": 0.9}}])
    tally = score_support(h, [study])
    assert len(tally) == 1 and tally[0]["delta"] == SUPPORTS


def test_legacy_prediction_without_intervention_is_unchanged():
    # no `intervention` → the existing when/conditions matching is used (no regression)
    h = {"id": "h-x", "study": "colony",
         "predictions": [{"observable": "ratio", "expected": {"low": 1.5, "high": 2.5}}]}
    study = _study([{"evidence": {"from_test": "ratio", "observed": 1.93, "params": {"glucose_diffusion": 0.1}}}])
    tally = score_support(h, [study])
    # unconditional legacy prediction still matches the finding regardless of its arm
    assert len(tally) == 1 and tally[0]["delta"] == SUPPORTS


def test_status_renders_a_per_arm_section_when_arms_exist():
    from discovery_engine.discover.cli import _summarize_hypotheses
    inv = {"name": "colony", "hypotheses": [
        {"id": "h-diff", "study": "colony", "status": "open",
         "predictions": [{"observable": "ratio", "expected": {"low": 1.5, "high": 2.5},
                          "intervention": {}}]}]}
    study = _study([
        {"evidence": {"from_test": "ratio", "observed": 1.93, "params": {}}},
        {"evidence": {"from_test": "ratio", "observed": 0.5, "params": {"glucose_diffusion": 0.1}}},
    ])
    out = _summarize_hypotheses(inv, [study])
    assert "per-arm" in out
    assert "glucose_diffusion=0.1" in out and "baseline" in out


def test_status_has_no_per_arm_section_without_arms():
    from discovery_engine.discover.cli import _summarize_hypotheses
    inv = {"name": "colony", "hypotheses": [
        {"id": "h-x", "study": "colony", "status": "open",
         "predictions": [{"observable": "ratio", "expected": {"low": 1.5, "high": 2.5}}]}]}
    study = _study([{"evidence": {"from_test": "ratio", "observed": 1.93}}])
    out = _summarize_hypotheses(inv, [study])
    assert "per-arm" not in out
