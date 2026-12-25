"""Regenerative model search — one end-to-end cycle (Blueprint Increment 6, runtime).

Composes the three Increment-6 phases into a single, replayable cycle, the analogue of Increment 4's
``plan_experiments``:

    realize_candidate   (Step 3) — bind the accepted mechanism to a real PBG composite edit, smoke-run
                                    it, register the candidate's own executed prediction;
    select_intervention (Step 4) — choose the discriminating condition + registered control + held-out
                                    observable among the competing hypotheses;
    evaluate_held_out   (Step 4) — observe the chosen condition, assess the PRECOMMITTED predictions;
    synthesize          (Step 5) — commit the supported scoped conclusion and derive the successor.

The impure boundary is three injected seams — ``smoke_run(candidate) -> {observable: value}``,
``predict(hypothesis, condition) -> prediction``, ``observe(condition) -> observation`` — so the
composition itself is pure and deterministic given them (replay yields identical records). Stops early,
with a typed stage, when the graph is unrealizable / does not run, or when nothing discriminates the
hypotheses. Adds no new scoring path: every judgement is the existing phases'.
"""
from __future__ import annotations

from discovery_engine.phases.intervention_selection import evaluate_held_out, select_intervention
from discovery_engine.phases.model_realize import realize_candidate
from discovery_engine.phases.prediction_registry import register_prediction
from discovery_engine.phases.synthesis import synthesize


def _prediction_band(pr: dict) -> "dict | None":
    """A ``predict`` output's expected band, accepting a top-level ``{low, high}`` or a nested
    ``expected``."""
    if not isinstance(pr, dict):
        return None
    if "expected" in pr:
        return pr["expected"]
    if "low" in pr and "high" in pr:
        return {"low": pr["low"], "high": pr["high"]}
    return None


def _competing_predictions(candidate_id, realized: dict, competing: list, condition, *, predict,
                           version) -> list:
    """The precommitted predictions to evaluate: the candidate's OWN executed prediction (from
    realization), plus one registered prediction per rival hypothesis under the chosen condition."""
    preds = list(realized.get("predictions") or [])          # candidate's executed, registered prediction
    for h in competing or []:
        hid = (h or {}).get("id")
        if hid == candidate_id:
            continue                                         # already have the candidate's executed one
        pr = predict(h, condition)
        preds.append(register_prediction(
            hid, {"observable": (pr or {}).get("observable"), "expected": _prediction_band(pr)},
            model_version=version))
    return preds


def regenerate_model(*, candidate_proposal: dict, baseline: dict, competing: list, conditions: list,
                     predict, smoke_run, observe, candidate_version: str = "v1", min_score: float = 0.5,
                     min_separation: float = 0.0, control=None, hypotheses_for_next: list | None = None
                     ) -> dict:
    """Run one regenerative-model-search cycle for an accepted ``candidate_proposal`` against a
    ``baseline`` composite and its ``competing`` rivals. Returns the composed record

        ``{status, stage, realization, selection, observation, evaluation, synthesis}``

    where ``status`` is ``complete`` (realized → discriminated → evaluated → synthesized), or an early
    typed stop: ``invalid`` / ``smoke_failed`` (stage ``realize``) or ``no_experiment`` (stage
    ``select``). Pure given the three seams; deterministic under replay."""
    realization = realize_candidate(candidate_proposal, baseline, smoke_run=smoke_run,
                                    model_version=candidate_version, )
    if realization.get("status") != "realized":
        return {"status": realization.get("status"), "stage": "realize", "realization": realization,
                "selection": None, "observation": None, "evaluation": None, "synthesis": None}
    version = realization.get("version") or candidate_version

    selection = select_intervention(competing, conditions, predict=predict, min_score=min_score,
                                    control=control)
    if not selection.get("selected"):
        return {"status": "no_experiment", "stage": "select", "realization": realization,
                "selection": selection, "observation": None, "evaluation": None, "synthesis": None}
    condition = selection["condition"]

    preds = _competing_predictions(candidate_proposal.get("id"), realization, competing, condition,
                                   predict=predict, version=version)
    observation = observe(condition)
    evaluation = evaluate_held_out(preds, observation, min_separation=min_separation)
    synth = synthesize(evaluation, observation, candidate_version=version,
                       hypotheses=hypotheses_for_next)
    return {"status": "complete", "stage": "synthesize", "realization": realization,
            "selection": selection, "observation": observation, "evaluation": evaluation,
            "synthesis": synth}
