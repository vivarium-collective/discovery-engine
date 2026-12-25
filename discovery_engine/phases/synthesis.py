"""Synthesis — close one discovery cycle and justify the next (Blueprint Increment 6, Step 5).

From a held-out evaluation (Step 4), synthesis:
  1. commits the supported, scoped CONCLUSION (the reviewed scoped change);
  2. DERIVES a successor question (q2) from the RESIDUAL — never prewritten: a registered rule
     (``formulate_question``), referencing q1's assessment;
  3. names the justified second step (``classify_next_operation``), to drive automatically under policy;
  4. preserves the negative held-out result when the model improved but a residual persists, so an
     inadequate model never receives a false resolution.

Pure — composes the inference/design kernels + the question rule; adds no new scoring path.
"""
from __future__ import annotations

from discovery_engine.phases.intervention_selection import conclusions_and_residuals
from discovery_engine.phases.question import classify_next_operation, formulate_question


def _residual_persists(cr: dict) -> bool:
    return bool(cr.get("residuals")) or cr.get("comparison") in ("anomaly", "inconclusive")


def _successor_from_residual(observation: dict, residuals: list, version) -> "dict | None":
    """q2: a successor question DERIVED from the residual by the registered question rule, carrying a
    reference back to q1's assessment (``source_evidence_ref`` -> ``motivating_evidence_refs``). Not
    prewritten."""
    observable = str((observation or {}).get("observable") or "")
    if not observable:
        return None
    ev_ref = next((r.get("assessment") for r in (residuals or []) if r.get("assessment")), "")
    gap = {"kind": "anomaly", "study": str((observation or {}).get("study") or ""),
           "observable": observable, "observed": (observation or {}).get("value"),
           "source_evidence_ref": ev_ref,
           "note": f"residual after candidate {version}" if version else "residual after candidate"}
    return formulate_question(gap)


def synthesize(evaluation: dict, held_out_observation: dict, *, candidate_version=None,
               hypotheses: list | None = None) -> dict:
    """Synthesize one closed cycle. Commits the supported scoped conclusion, derives the successor
    question from the residual, and names the second step. Refuses to commit anything when the
    held-out evaluation failed its integrity check (a prediction altered after the observation).

    Returns ``{committed, conclusions, residuals, residual_persists, improved_but_inadequate,
    successor_question, second_step, false_resolution_guarded}``. Pure."""
    if not evaluation.get("integrity_ok"):
        return {"committed": [], "conclusions": [], "residuals": [], "residual_persists": False,
                "improved_but_inadequate": False, "successor_question": None, "second_step": None,
                "false_resolution_guarded": True,
                "reason": "held-out evaluation failed its integrity check — nothing committed"}

    cr = conclusions_and_residuals(evaluation)
    conclusions, residuals = cr["conclusions"], cr["residuals"]
    committed = [{"hypothesis": c["hypothesis"], "verdict": c["verdict"], "assessment": c["assessment"],
                  "scope": "held_out", "model_version": candidate_version} for c in conclusions]

    persists = _residual_persists(cr)
    successor = _successor_from_residual(held_out_observation, residuals, candidate_version) if persists else None
    nxt = classify_next_operation(successor, hypotheses=hypotheses) if successor else None
    return {
        "committed": committed,                               # the reviewed scoped change(s)
        "conclusions": conclusions,
        "residuals": residuals,
        "residual_persists": persists,
        "improved_but_inadequate": bool(conclusions) and persists,
        "successor_question": successor,                      # q2 — derived, refs q1's assessment
        "second_step": (nxt or {}).get("next_operation"),     # the justified second step, under policy
        # a persisting residual is never silently resolved: it is either absent, or carried into a
        # generated successor question (not the same as `residual_persists` — this also fails if a
        # residual persisted but no successor was derived to carry it forward).
        "false_resolution_guarded": (not persists) or (successor is not None),
    }
