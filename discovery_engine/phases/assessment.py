"""The exact prediction-to-observation join — the Evaluate operation (Master Blueprint Increment 3).

Evaluation is the inference step, and it must never use a technical pass/fail check as a scientific
prediction. A Prediction names a hypothesis/model, condition, observable and an uncertainty/
acceptance rule; an Observation (Increment 2) names an exact recorded source and its measurement.
Their join is admissible only when the comparison has matching or explicitly-compatible scope — a
merely same-NAMED observable under a different scope is not comparable without a declared transfer
relation. The join records both refs, the method, the residual, and a typed verdict.

ONE admissibility function, reusing the existing compatibility gate (`evidence_compat`) and band
predicate (`hypotheses._evaluate`) rather than a second scoring path. Pure; AI-free.
"""
from __future__ import annotations

import hashlib
import json

from discovery_engine.phases.hypotheses import _evaluate, _expected_band, _to_float
from discovery_engine.study.evidence_compat import evidence_compatible

# Assessment outcomes (blueprint p.15). A verdict is evidence-relative and scoped — never "proof".
SUPPORTED = "supported"                       # observation satisfies the predicted band, in scope
OUTSIDE_TOLERANCE = "outside_predictive_tolerance"   # the prediction failed (anomaly if nothing covers it)
NOT_COMPARABLE = "not_comparable"             # wrong observable / scope; excluded from support
MISSING_OR_PROVISIONAL = "inconclusive_or_missing"   # no verified in-scope value
TECHNICAL_PASS = "technical_pass"             # a technical-test observation passed — not scientific support

_DEFAULT_METHOD = "interval_compare@1"


def _norm(v) -> str:
    return str(v).strip().lower()


def _assessment_id(pred_ref, obs_ref, method_ref) -> str:
    return "A:" + hashlib.sha256(
        json.dumps([pred_ref, obs_ref, method_ref], sort_keys=True, default=str).encode()).hexdigest()[:12]


# compare_alternatives outcomes
FAVORED = "favored"                 # exactly one admissible hypothesis is supported, with separation
INDISTINGUISHABLE = "indistinguishable"   # a tie or weak separation — abstain, do not favor
ANOMALY = "anomaly"                 # every admissible hypothesis fails — none covers the observation
INCONCLUSIVE = "inconclusive"       # no admissible assessment to compare


def _abs_residual(a: dict) -> float:
    r = a.get("residual")
    return abs(r) if isinstance(r, (int, float)) and not isinstance(r, bool) else float("inf")


def compare_alternatives(assessments: list, *, min_separation: float = 0.0) -> dict:
    """Adjudicate competing hypotheses from their per-prediction Assessments against the SAME
    observation (Master Blueprint Increment 3, Step 3). Abstains honestly:

    - ``FAVORED`` — exactly one admissible hypothesis is ``SUPPORTED`` and no failed rival came
      within ``min_separation`` of also passing (a weakly-separated rival forces abstention).
    - ``INDISTINGUISHABLE`` — two or more hypotheses are supported (a tie), or separation is weak.
      Favoring is a scoped preference, never proof; a tie is explicit, not index/order dependent.
    - ``ANOMALY`` — every admissible hypothesis fails; none covers the observation.
    - ``INCONCLUSIVE`` — nothing admissible to compare.

    Requires a comparable method across the assessments (a mixed-method set is not adjudicated). The
    ``digest`` is content-addressed over the full set of assessment ids + method — so it changes
    when the favored model, scope or evidence changes, not merely the status summary. Pure,
    order-independent."""
    admissible = [a for a in (assessments or [])
                  if isinstance(a, dict) and a.get("verdict") in (SUPPORTED, OUTSIDE_TOLERANCE)]
    ids = sorted(str(a.get("id")) for a in (assessments or []) if isinstance(a, dict) and a.get("id"))
    methods = {a.get("method") for a in admissible}
    digest = "cmp:" + hashlib.sha256(
        json.dumps([ids, sorted(str(m) for m in methods)], sort_keys=True, default=str).encode()).hexdigest()[:12]
    base = {"digest": digest, "assessment_refs": ids,
            "method": next(iter(methods)) if len(methods) == 1 else None}

    def _out(outcome, favored=None, **extra):
        return {**base, "outcome": outcome, "favored": favored, **extra}

    if not admissible:
        return _out(INCONCLUSIVE, reason="no admissible assessment to compare")
    if len(methods) > 1:
        return _out(INCONCLUSIVE, reason=f"mixed methods are not comparable: {sorted(map(str, methods))}")

    supported = [a for a in admissible if a.get("verdict") == SUPPORTED]
    failed = [a for a in admissible if a.get("verdict") == OUTSIDE_TOLERANCE]
    if not supported:
        return _out(ANOMALY, reason="every admissible hypothesis failed its prediction")
    if len(supported) > 1:
        return _out(INDISTINGUISHABLE,
                    reason=f"{len(supported)} hypotheses are supported — a tie, the experiment did not discriminate")
    # exactly one supported: favored, UNLESS a failed rival nearly passed (weak separation).
    fav = supported[0]
    nearest_fail = min((_abs_residual(a) for a in failed), default=float("inf"))
    if nearest_fail < min_separation:
        return _out(INDISTINGUISHABLE, favored=None,
                    reason=f"separation {nearest_fail} is below min_separation {min_separation} — weakly separated")
    return _out(FAVORED, favored=fav.get("prediction_ref"), separation=nearest_fail,
                reason="exactly one hypothesis is supported and rivals are clearly separated")


def _band_point(band: dict | None) -> float | None:
    """A representative expected point for the residual: the explicit value/threshold, or the band
    midpoint. ``None`` when the band names no numeric level (e.g. a bare operator)."""
    if not isinstance(band, dict):
        return None
    for k in ("value", "threshold"):
        if isinstance(band.get(k), (int, float)) and not isinstance(band.get(k), bool):
            return float(band[k])
    if isinstance(band.get("low"), (int, float)) and isinstance(band.get("high"), (int, float)):
        return (float(band["low"]) + float(band["high"])) / 2.0
    return None


def _obs_semantics(observation: dict) -> dict:
    """The {quantity, units, context} an Observation presents for the compatibility gate. An
    explicit ``semantics`` wins; otherwise the observable is the quantity and declared conditions
    are the context. Undeclared metadata never blocks (``evidence_compatible`` is additive)."""
    sem = observation.get("semantics")
    if isinstance(sem, dict):
        return sem
    return {"quantity": observation.get("observable"), "context": observation.get("conditions") or {}}


def assess(prediction: dict, observation: dict, *, method: dict | None = None,
           transfer: bool = False) -> dict:
    """Join one Prediction to one Observation into a typed, scoped Assessment.

    Returns a dict with a content-addressed ``id``, ``prediction_ref``/``observation_ref``, the
    ``method``, ``scope``, a typed ``verdict`` (one of the module constants), and — when the join is
    admissible — the signed ``residual`` and ``within_tolerance``. Order of guards:

    1. NOT_COMPARABLE — a different observable, or an incompatible scope with no declared
       ``transfer`` relation (a same-named observable under a different scope is not evidence).
    2. TECHNICAL_PASS — a ``technical_test_output`` observation: a passing technical check is not a
       scientific prediction-observation join (the distinct technical outcome is preserved).
    3. MISSING_OR_PROVISIONAL — no verified in-scope numeric value, or a non-``verified_trace``
       authority; a positive tally alone never implies the favored hypothesis.
    4. SUPPORTED / OUTSIDE_TOLERANCE — the residual against the predicted band.

    Pure. Reuses ``evidence_compatible`` (scope) and ``hypotheses._evaluate`` (band)."""
    pred, obs = prediction or {}, observation or {}
    method_ref = (method or {}).get("ref") or (method or {}).get("version") or _DEFAULT_METHOD
    base = {
        "id": _assessment_id(pred.get("ref") or pred.get("id"), obs.get("id") or obs.get("ref"), method_ref),
        "prediction_ref": pred.get("ref") or pred.get("id"),
        "observation_ref": obs.get("id") or obs.get("ref"),
        "method": method_ref,
        "scope": pred.get("scope"),
    }

    def _out(verdict, **extra):
        return {**base, "verdict": verdict, **extra}

    # 1) comparability: same observable AND compatible scope (else an explicit transfer relation).
    p_obs, o_obs = pred.get("observable"), obs.get("observable")
    if not p_obs or not o_obs or _norm(p_obs) != _norm(o_obs):
        return _out(NOT_COMPARABLE, reason=f"observable mismatch: prediction {p_obs!r} vs observation {o_obs!r}")
    ok, why = evidence_compatible(pred.get("scope") or {}, _obs_semantics(obs))
    if not ok and not transfer:
        return _out(NOT_COMPARABLE, reason=(why or "scope mismatch") + " — no declared transfer relation")

    # 2) a technical-test observation never stands in for a scientific prediction join.
    if _norm((obs.get("source") or {}).get("kind")) == "technical_test_output":
        return _out(TECHNICAL_PASS, reason="observation is a technical_test_output, not a scientific measurement")

    # 3) admissibility: a verified, in-scope numeric value.
    value = _to_float(obs.get("value"))
    if obs.get("status") not in (None, "ok") or value is None:
        return _out(MISSING_OR_PROVISIONAL, reason="observation has no verified in-scope numeric value")
    if obs.get("authority") not in (None, "verified_trace"):
        return _out(MISSING_OR_PROVISIONAL, reason=f"observation authority {obs.get('authority')!r} is not a verified trace")

    band = _expected_band(pred.get("expected"))
    if band is None:
        return _out(MISSING_OR_PROVISIONAL, reason="prediction declares no numeric expected band")

    # 4) the join.
    point = _band_point(band)
    residual = (value - point) if point is not None else None
    satisfied = _evaluate(value, band)
    return _out(SUPPORTED if satisfied else OUTSIDE_TOLERANCE,
                residual=residual, within_tolerance=satisfied)
