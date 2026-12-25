"""A deterministic mechanism-library provider over the generation seam (Blueprint Increment 6, Step 2).

The engine's generation seam has one shape — ``fill(request) -> GenerationResult | None`` — that a
human skill, an LLM subprocess, OR this provider can satisfy. This provider proposes a hypothesis for
a measured anomaly from a SMALL catalog of known mechanism rewrites, reading only the trigger's
declared fields (the observable + its measured value) — never a hidden reference implementation. It
is interchangeable with the human / LLM fillers on identical inputs, and abstains (``None``) when it
cannot ground a falsifiable prediction, exactly as an LLM would.
"""
from __future__ import annotations

from discovery_engine.phases.generation import GenerationResult
from discovery_engine.phases.hypothesis_proposal import build_hypothesis_proposal

#: The mechanism claims it reproduces the MEASURED value within this tolerance — a band around the
#: real observation (never an invented number), matching the anomaly question's resolution criterion.
_TOLERANCE = 0.2


def _band(observed: float) -> dict:
    lo, hi = sorted((observed * (1 - _TOLERANCE), observed * (1 + _TOLERANCE)))
    return {"low": lo, "high": hi}


# --- the catalog: small, known mechanism rewrites ----------------------------------------------
# Each entry is (id, applies(trigger)->bool, rewrite(trigger)->dict). A rewrite is a statement + a
# mechanism (the proposed CAUSE, as a Process-Bigraph motif Step 3 can realize) + ONE falsifiable
# prediction grounded in the measured value. No entry reads anything but the trigger's declared fields.

def _overflow_feedback(trigger: dict) -> dict:
    obs, observed = str(trigger["observable"]), trigger["observed"]
    return {
        "statement": f"The anomalous {obs} arises from an overflow-feedback branch, not the primary route.",
        "mechanism": (f"Once an upstream pool saturates, a feedback branch diverts flux into an "
                      f"overflow pathway, so the measured {obs} reflects overflow rather than the "
                      f"primary route."),
        "prediction": {"observable": obs, "expected": _band(observed),
                       "falsifier": f"{obs} stays at the primary-route baseline when the overflow "
                                    f"branch is disabled."},
        "mechanism_motif": "add_process+rewire_port:overflow_feedback",
    }


def _limiting_cofactor(trigger: dict) -> dict:
    obs, observed = str(trigger["observable"]), trigger["observed"]
    return {
        "statement": f"An unmodeled limiting cofactor sets the observed {obs}.",
        "mechanism": (f"A cofactor the model omits caps {obs}; representing it (a store plus its "
                      f"consuming process) reproduces the measured level."),
        "prediction": {"observable": obs, "expected": _band(observed),
                       "falsifier": f"{obs} is unchanged when the cofactor store is added and coupled."},
        "mechanism_motif": "add_store+couple:limiting_cofactor",
    }


_CATALOG = [
    ("overflow_feedback",
     lambda t: any(k in str(t.get("observable", "")).lower()
                   for k in ("flux", "rate", "growth", "secretion")),
     _overflow_feedback),
    ("limiting_cofactor", lambda t: True, _limiting_cofactor),   # generic fallback (always applies)
]


def catalog_ids() -> list:
    """The provider's known mechanism-rewrite ids, in selection order."""
    return [cid for cid, _applies, _rewrite in _CATALOG]


def propose_from_library(trigger: dict) -> "dict | None":
    """Propose a hypothesis for a measured anomaly from the catalog, or ``None`` when the trigger
    carries no measured value to ground a falsifiable prediction (honest abstention). Deterministic:
    the FIRST catalog entry whose predicate matches. Pure; reads only the trigger's declared fields
    (``observable``, ``observed``), never a reference implementation."""
    if not isinstance(trigger, dict):
        return None
    obs = str(trigger.get("observable") or "").strip()
    observed = trigger.get("observed")
    if not obs or isinstance(observed, bool) or not isinstance(observed, (int, float)):
        return None
    for cid, applies, rewrite in _CATALOG:
        if applies(trigger):
            r = rewrite(trigger)
            return build_hypothesis_proposal(
                r["statement"], mechanism=r["mechanism"], predictions=[r["prediction"]],
                provenance={"trigger": f"anomaly:{trigger.get('study')}#{obs}",
                            "by": "mechanism_library", "source": cid,
                            "mechanism_motif": r["mechanism_motif"]})
    return None


def mechanism_library_fill(request) -> "GenerationResult | None":
    """A FILLER over the existing generation seam — a drop-in for the human / LLM fillers. Proposes a
    hypothesis for a ``hypothesize`` request from the mechanism library, reading the SAME input the
    other providers see (the request's ``context['discrepancy']``). Declines (``None``) for any other
    kind, or a trigger the library cannot ground, so a drive falls back to another provider exactly as
    on an LLM abstention — the identical-inputs comparison the blueprint asks for."""
    if getattr(request, "kind", None) != "hypothesize":
        return None
    trigger = (getattr(request, "context", None) or {}).get("discrepancy")
    proposal = propose_from_library(trigger)
    if proposal is None:
        return None
    return GenerationResult(request_id=request.id, artifact=proposal,
                            filler={"kind": "mechanism_library", "id": proposal["provenance"]["source"]})
