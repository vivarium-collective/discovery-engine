"""The assessment view — the inference kernel composed over a study (Master Blueprint Increment 3,
Step 5, integration).

This is the single surface ``run_cycle`` and the campaign point at: for an investigation's
hypotheses and a study's recorded Observations it registers the predictions (Step 1), joins each to
the matching observations (Step 2), and compares the competing hypotheses per observation (Step 3).
It also projects every outcome back to the LEGACY verdict/status vocabulary
(``supported``/``refuted``/``inconclusive``/``anomaly``), so existing consumers read it unchanged
while the typed assessments underneath carry the evidence, scope and refs.

Pure; AI-free. Composes the existing kernel functions — no new scoring path, no new frontier kind.
"""
from __future__ import annotations

from discovery_engine.phases.assessment import (ANOMALY, FAVORED, INDISTINGUISHABLE,
                                                MISSING_OR_PROVISIONAL, NOT_COMPARABLE,
                                                OUTSIDE_TOLERANCE, SUPPORTED, TECHNICAL_PASS,
                                                compare_alternatives, assess)
from discovery_engine.phases.hypotheses import _expected_band
from discovery_engine.phases.prediction_registry import register_hypothesis_predictions


def _band_half_width(band: dict | None) -> float | None:
    """The tolerance half-width of an expected band, or ``None`` when it has no natural one.

    ``{low, high}`` -> ``(high - low) / 2``; an explicit symmetric ``{tolerance}`` / ``{epsilon}`` ->
    that value. A bare ``{threshold}`` / ``{value}`` / operator band names a point, not a width, so
    it has no half-width (the sufficiency rule then stays ``undetermined``, which is safe). Pure."""
    if not isinstance(band, dict):
        return None
    lo, hi = band.get("low"), band.get("high")
    if isinstance(lo, (int, float)) and not isinstance(lo, bool) \
            and isinstance(hi, (int, float)) and not isinstance(hi, bool):
        return (float(hi) - float(lo)) / 2.0
    for k in ("tolerance", "epsilon"):
        v = band.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return float(v)
    return None

#: Legacy verdict/status tokens the rest of the engine already consumes.
L_SUPPORTED = "supported"
L_REFUTED = "refuted"
L_INCONCLUSIVE = "inconclusive"
L_ANOMALY = "anomaly"

_VERDICT_TO_LEGACY = {
    SUPPORTED: L_SUPPORTED,
    OUTSIDE_TOLERANCE: L_REFUTED,
    NOT_COMPARABLE: L_INCONCLUSIVE,
    MISSING_OR_PROVISIONAL: L_INCONCLUSIVE,
    TECHNICAL_PASS: L_INCONCLUSIVE,     # a technical pass is never a scientific support
}
_OUTCOME_TO_LEGACY = {
    FAVORED: L_SUPPORTED,
    INDISTINGUISHABLE: L_INCONCLUSIVE,
    ANOMALY: L_ANOMALY,
    "inconclusive": L_INCONCLUSIVE,
}


def _norm(v) -> str:
    return str(v or "").strip().lower()


def legacy_verdict(assessment: dict) -> str:
    """Project one typed Assessment verdict to the legacy verdict vocabulary. Pure."""
    return _VERDICT_TO_LEGACY.get((assessment or {}).get("verdict"), L_INCONCLUSIVE)


def legacy_status(comparison: dict) -> str:
    """Project a compare_alternatives outcome to the legacy status vocabulary. Pure."""
    return _OUTCOME_TO_LEGACY.get((comparison or {}).get("outcome"), L_INCONCLUSIVE)


def assess_against_observation(predictions: list, observation: dict, *,
                               min_separation: float = 0.0) -> dict:
    """Join each prediction to one ``observation``, attach its legacy ``verdict`` + ``hypothesis``, and
    compare the alternatives. Returns ``{assessments, comparison}``. This is the single place the
    assess -> legacy-verdict -> compare loop lives — ``build_assessment_view`` (per observation) and the
    held-out ``evaluate_held_out`` both call it, so the attach-convention has one definition. Pure."""
    a_list = []
    for p in predictions or []:
        a = assess(p, observation)
        a["legacy_verdict"] = legacy_verdict(a)
        a["hypothesis"] = (p or {}).get("hypothesis")
        a_list.append(a)
    comparison = compare_alternatives(a_list, min_separation=min_separation)
    # M3: attach the favored prediction's band tolerance so the evidence-sufficiency rule can
    # normalize decisiveness (separation / tolerance). Purely additive; only on a favored outcome,
    # only when the band has a resolvable half-width.
    if comparison.get("outcome") == FAVORED:
        fav_ref = comparison.get("favored")
        fav_pred = next((p for p in predictions or []
                         if ((p or {}).get("ref") or (p or {}).get("id")) == fav_ref), None)
        half = _band_half_width(_expected_band((fav_pred or {}).get("expected")))
        if half is not None:
            comparison["tolerance"] = half
    return {"assessments": a_list, "comparison": comparison}


def build_assessment_view(hypotheses: list, observations: list, *,
                          model_version=None, min_separation: float = 0.0) -> dict:
    """Compose the inference kernel over ``hypotheses`` and a study's ``observations``.

    Returns ``{"predictions": [...], "by_observation": {obs_id: {...}}, "assessments": [...]}``.
    Each registered prediction is joined to every observation of its observable, and for a given
    observation the competing hypotheses are compared (``comparison``) with a legacy ``status``;
    each assessment also carries its legacy ``verdict``. Pure."""
    predictions: list = []
    for h in hypotheses or []:
        predictions.extend(register_hypothesis_predictions(h, model_version=model_version))

    by_observation: dict = {}
    all_assessments: list = []
    for o in observations or []:
        if not isinstance(o, dict):
            continue
        preds = [p for p in predictions if _norm(p.get("observable")) == _norm(o.get("observable"))]
        if not preds:
            continue
        scored = assess_against_observation(preds, o, min_separation=min_separation)
        a_list, cmp = scored["assessments"], scored["comparison"]
        by_observation[o.get("id")] = {
            "observable": o.get("observable"),
            "comparison": cmp,
            "status": legacy_status(cmp),
            "assessments": a_list,
        }
        all_assessments.extend(a_list)

    return {"predictions": predictions, "by_observation": by_observation,
            "assessments": all_assessments}


def view_verdict_status(view: dict) -> str:
    """One legacy token summarising a whole assessment view, for ``computed_verdict_status``
    compatibility: ``anomaly`` if any comparison is an anomaly, else ``supported`` if any is
    favored, else ``inconclusive``. A conservative roll-up — never claims support when the
    kernel abstained. Pure."""
    statuses = [b.get("status") for b in (view or {}).get("by_observation", {}).values()]
    if L_ANOMALY in statuses:
        return L_ANOMALY
    if L_SUPPORTED in statuses:
        return L_SUPPORTED
    return L_INCONCLUSIVE
