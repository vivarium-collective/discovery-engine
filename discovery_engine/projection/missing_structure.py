"""E1.1: missing-structure rules — opportunities for what is ABSENT.

The frontier reacts to artifacts that EXIST, so absences produced no requests —
the root cause of most manual hand-offs in the 13-Dec colony run. This rule table,
evaluated in the crank (:func:`discovery_engine.projection.engine.frontier`), emits
one opportunity per detected absence, each ranked BELOW the correctness repairs
(non-closure-blocking) and mapped to a generation request in ``generation_emit``.

Pure: every rule reads only the already-derived cycle result and the investigation
spec — no disk I/O, no LLM, no fabrication. The engine NOTICES the gap; the request
it emits is authored across the seam by a filler / skill, never here.

This module is a growing table — E1.1 lands its rules across sub-PRs. This one
carries the two hypothesis-structure rules (both derivable from ``inv_spec`` alone):

- ``question_only``                — a stated question but not one hypothesis to test it.
- ``hypotheses_without_predictions`` — a hypothesis with no forward prediction to grade.

Each maps to a ``hypothesize`` request (see ``generation_emit._request_kind``).
"""
from __future__ import annotations

_CLIP = 80


def _as_list(v) -> list:
    return v if isinstance(v, list) else ([] if v is None else [v])


def _clip(s: str) -> str:
    s = " ".join(str(s).split())
    return s if len(s) <= _CLIP else s[: _CLIP - 1] + "…"


def _question_text(question) -> str:
    """The investigation's question as text — a bare string, or the ``question`` /
    ``statement`` / ``text`` field of a question mapping. Empty when none is stated."""
    if isinstance(question, str):
        return question.strip()
    if isinstance(question, dict):
        for k in ("question", "statement", "text", "title"):
            v = question.get(k)
            if isinstance(v, str) and v.strip():
                return v.strip()
    return ""


def _inv_target(inv_spec: dict) -> str:
    for k in ("slug", "id", "name"):
        v = inv_spec.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
    return "investigation"


def _has_studies(inv_spec: dict) -> bool:
    """True iff the investigation already has member studies — i.e. it has progressed
    past the bare-question stage (so ``question_only`` should not fire)."""
    return bool(inv_spec.get("studies") or inv_spec.get("members"))


def _has_predictions(h) -> bool:
    return isinstance(h, dict) and bool(_as_list(h.get("predictions")))


def missing_structure_items(cycle_result: dict, inv_spec: dict) -> list[tuple]:
    """The missing-structure opportunities for one cycle, as ``(kind, target, rationale)``
    triples the frontier raises via its ``add``. Deterministic order; pure."""
    inv_spec = inv_spec or {}
    out: list[tuple] = []
    hyps = _as_list(inv_spec.get("hypotheses"))
    q_text = _question_text(inv_spec.get("question"))

    # question_only — a stated question but no hypotheses, and no study has been built
    # yet (the bare-question stage). A mature investigation that simply does not use the
    # hypotheses block is NOT flagged (the member-study guard).
    if q_text and not hyps and not _has_studies(inv_spec):
        out.append((
            "question_only", _inv_target(inv_spec),
            f'the investigation asks "{_clip(q_text)}" but has no hypotheses — '
            f"author at least two discriminable hypotheses"))

    # hypotheses_without_predictions — a hypothesis with no forward prediction cannot be
    # discriminated or graded; refine it with an observable and an expected band.
    for h in hyps:
        if isinstance(h, dict) and not _has_predictions(h):
            hid = h.get("id") or h.get("name") or h.get("statement") or "hypothesis"
            out.append((
                "hypotheses_without_predictions", str(hid),
                f"hypothesis '{_clip(str(hid))}' has no predictions — add an observable "
                f"and an expected band so it can be discriminated and graded"))
    return out
