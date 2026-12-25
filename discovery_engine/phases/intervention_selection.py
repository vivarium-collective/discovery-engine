"""Intervention selection for a realized candidate (Blueprint Increment 6, Step 4).

Compose the inference kernel (Increment 3: ``assess`` / ``compare_alternatives`` / the precommitted
prediction registry) with the design kernel (Increment 4: ``best_experiment`` discrimination) to:
  1. choose the DISCRIMINATING condition, a registered CONTROL, and the held-out observable;
  2. evaluate the held-out observation against the PRECOMMITTED predictions WITHOUT altering them
     (a prediction edited after seeing the observation is refused, not scored);
  3. record the supported conclusions AND the residuals the candidate still does not explain.

Pure — composes the existing kernels; adds no new scoring path.
"""
from __future__ import annotations

from discovery_engine.phases.assessment import compare_alternatives, assess
from discovery_engine.phases.assessment_view import L_SUPPORTED, legacy_verdict
from discovery_engine.phases.experiment_utility import best_experiment


def _control_arm(control) -> dict:
    """The registered control arm — the caller's baseline condition, else the no-intervention baseline."""
    if isinstance(control, dict):
        return {**control, "role": "control"}
    return {"intervention": {}, "role": "control"}


def _held_out_observable(best: dict) -> "str | None":
    for p in best.get("predictions") or []:
        if isinstance(p, dict) and p.get("observable"):
            return str(p["observable"])
    return None


def select_intervention(hypotheses: list, conditions: list, *, predict, min_score: float = 0.5,
                        control=None) -> dict:
    """Choose the discriminating condition, its registered control, and the held-out observable for
    the competing ``hypotheses`` (design kernel ``best_experiment``). Abstains — ``selected: False`` —
    when nothing meaningfully separates them (the legitimate NO-EXPERIMENT stop, not a failure).
    ``predict(hypothesis, condition)`` returns that hypothesis's prediction. Pure."""
    best = best_experiment(hypotheses, conditions, predict=predict, min_score=min_score)
    if best.get("outcome") != "experiment":
        return {"selected": False, "condition": None, "control": _control_arm(control),
                "held_out_observable": None, "score": best.get("score"),
                "rationale": best.get("detail") or best.get("reason")
                or "no condition meaningfully separates the hypotheses"}
    return {"selected": True, "condition": best["condition"], "control": _control_arm(control),
            "held_out_observable": _held_out_observable(best), "score": best["score"],
            "rationale": f"condition discriminates the hypotheses (score {best['score']:.3f})"}


def evaluate_held_out(registered_predictions: list, observation: dict, *,
                      min_separation: float = 0.0) -> dict:
    """Assess the PRECOMMITTED predictions against the held-out ``observation`` WITHOUT altering them.
    The predictions were registered (content-addressed ``P:`` ref, ``precommitted``) before the
    observation was seen; a prediction that is post-hoc (not precommitted, or lacking a stable ref) is
    REFUSED — ``integrity_ok: False`` and nothing is scored — so no prediction can be edited after
    seeing the result. Returns ``{integrity_ok, assessments, comparison}``. Pure."""
    preds = [p for p in (registered_predictions or []) if isinstance(p, dict)]
    integrity = bool(preds) and all(
        p.get("precommitted") and str(p.get("ref") or "").startswith("P:") for p in preds)
    if not integrity:
        return {"integrity_ok": False, "assessments": [], "comparison": None,
                "reason": "predictions are not all precommitted — refusing to score a held-out test "
                          "on predictions that could have been altered after the observation"}
    assessments = []
    for p in preds:
        a = assess(p, observation)
        a["legacy_verdict"] = legacy_verdict(a)
        a["hypothesis"] = p.get("hypothesis")
        assessments.append(a)
    return {"integrity_ok": True, "assessments": assessments,
            "comparison": compare_alternatives(assessments, min_separation=min_separation)}


def conclusions_and_residuals(evaluation: dict) -> dict:
    """Split a held-out evaluation into the supported CONCLUSIONS and the RESIDUALS the candidate still
    does not explain. A supported assessment is a conclusion; any other verdict (outside tolerance, not
    comparable, missing) is a residual — so an improved-but-inadequate model records its residual and
    never receives a false resolution. Pure."""
    conclusions, residuals = [], []
    for a in evaluation.get("assessments") or []:
        entry = {"hypothesis": a.get("hypothesis"), "verdict": a.get("verdict"),
                 "residual": a.get("residual"), "assessment": a.get("id")}
        (conclusions if a.get("legacy_verdict") == L_SUPPORTED else residuals).append(entry)
    return {"conclusions": conclusions, "residuals": residuals,
            "comparison": (evaluation.get("comparison") or {}).get("outcome"),
            "integrity_ok": bool(evaluation.get("integrity_ok"))}
