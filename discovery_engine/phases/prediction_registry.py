"""Immutable prediction registry — reference IDs for the inference join (Master Blueprint Increment 3,
Step 1).

A Prediction must be an addressable, pre-committed object before it can be joined to an Observation
(Step 2): the inference kernel compares *registered* predictions to recorded measurements, never an
ad-hoc rescan of every same-named observable. This module gives each hypothesis prediction an
immutable, content-addressed ``ref`` that binds the hypothesis, the model realization, the
condition, the observable, the expected value/distribution and its precommitment status — and a
compatibility adapter for the legacy ``when`` / ``intervention`` fields that records any mapping it
could not resolve, rather than dropping it silently.

Pure; AI-free. The registered record is exactly the Prediction shape ``assessment.assess`` consumes.
"""
from __future__ import annotations

import hashlib
import json

#: Prediction keys the registry understands; anything else is an explicit unresolved mapping.
_KNOWN_KEYS = frozenset({"observable", "expected", "when", "intervention", "condition",
                         "precommitted", "observed", "ref", "model_version"})

#: A mechanism claims it reproduces a MEASURED value within this fraction — the symmetric band a
#: realization or a library mechanism registers around the real observation (never an invented number),
#: matching the anomaly question's resolution criterion. One definition, shared by every phase that
#: bands a measured value.
DEFAULT_TOLERANCE = 0.2


def relative_band(value: float, tolerance: float = DEFAULT_TOLERANCE) -> dict:
    """The ``{low, high}`` band of ±``tolerance`` around a measured ``value``. Pure."""
    lo, hi = sorted((value * (1 - tolerance), value * (1 + tolerance)))
    return {"low": lo, "high": hi}


def expected_band_of(pred) -> "dict | None":
    """The expected band of a prediction, whether it carries a nested canonical ``expected`` or a
    top-level ``{low, high}``. The single normalizer for a prediction's band shape — so the one place
    a ``predict`` output is adapted to the registry's canonical ``expected`` is here, not re-derived at
    each call site. Pure."""
    if not isinstance(pred, dict):
        return None
    if pred.get("expected") is not None:
        return pred["expected"]
    lo, hi = pred.get("low"), pred.get("high")
    if lo is not None and hi is not None:
        return {"low": lo, "high": hi}
    return None


def primary_observable(predictions, fallback: str = "") -> str:
    """The first prediction's observable — skipping entries without one — else ``fallback``. The single
    definition of "which observable does this prediction set concern", shared by the phases that read
    the leading prediction (realization, the mechanism library, the held-out selector). Pure."""
    for p in predictions or []:
        if isinstance(p, dict) and p.get("observable"):
            return str(p["observable"])
    return fallback


def _canon(payload) -> str:
    return json.dumps(payload, sort_keys=True, default=str)


def prediction_ref(hypothesis_id, prediction: dict, *, model_version=None) -> str:
    """The immutable, content-addressed id of a prediction's binding — stable for the same
    (hypothesis, model realization, condition, observable, expected), so re-registering an
    unchanged prediction yields the same ``ref`` and any change to the binding yields a new one."""
    cond = _resolved_condition(prediction)
    key = _canon([str(hypothesis_id or ""), prediction.get("observable"),
                  prediction.get("expected"), cond, str(model_version or "")])
    return "P:" + hashlib.sha256(key.encode()).hexdigest()[:12]


def _resolved_condition(prediction: dict) -> dict:
    """Merge the condition a prediction is scoped to from an explicit ``condition`` plus the legacy
    ``when`` (regime) and ``intervention`` (arm params) fields. Only dict-valued legacy fields are
    merged; a malformed one is left for :func:`register_prediction` to flag as unresolved."""
    cond: dict = {}
    for src in (prediction.get("condition"), prediction.get("when"), prediction.get("intervention")):
        if isinstance(src, dict):
            cond.update(src)
    return cond


def _unresolved(prediction: dict) -> list:
    """The legacy/unknown mappings the adapter could NOT resolve — a malformed ``when`` /
    ``intervention`` (present but not a dict), or any unrecognised prediction key. Explicit, so a
    migration never silently discards a scoping field."""
    out: list = []
    for k in ("when", "intervention", "condition"):
        if k in prediction and not isinstance(prediction[k], dict):
            out.append({"field": k, "reason": "not a mapping", "value": prediction[k]})
    for k in prediction:
        if k not in _KNOWN_KEYS:
            out.append({"field": k, "reason": "unrecognised prediction key"})
    return out


def register_prediction(hypothesis_id, prediction: dict, *, model_version=None) -> dict:
    """Register one prediction into an immutable Prediction record binding the full comparison.

    The record carries ``ref`` (content-addressed), ``hypothesis``, ``model_version``,
    ``observable``, ``expected``, the resolved ``condition`` (and a ``scope`` the Step-2 join's
    compatibility gate reads), ``precommitted`` (default True for a pre-registered prediction; False
    when an ``observed`` value is already inlined, i.e. post-hoc), a ``legacy`` echo of the raw
    ``when`` / ``intervention``, and any ``unresolved`` mappings. Pure."""
    p = prediction or {}
    cond = _resolved_condition(p)
    legacy = {k: p[k] for k in ("when", "intervention") if k in p}
    unresolved = _unresolved(p)
    precommitted = bool(p.get("precommitted", "observed" not in p))
    rec = {
        "ref": p.get("ref") or prediction_ref(hypothesis_id, p, model_version=model_version),
        "hypothesis": hypothesis_id,
        "model_version": model_version,
        "observable": p.get("observable"),
        "expected": p.get("expected"),
        "condition": cond,
        "scope": {"context": cond} if cond else {},
        "precommitted": precommitted,
    }
    if legacy:
        rec["legacy"] = legacy
    if unresolved:
        rec["unresolved"] = unresolved
    return rec


def register_hypothesis_predictions(hypothesis: dict, *, model_version=None) -> list:
    """Register every prediction a hypothesis declares, each bound to the hypothesis id. Returns
    the list of immutable Prediction records (empty when the hypothesis declares none). Pure."""
    h = hypothesis or {}
    hid = h.get("id") or h.get("hypothesis_id") or h.get("statement")
    out: list = []
    for pr in h.get("predictions") or []:
        if isinstance(pr, dict):
            out.append(register_prediction(hid, pr, model_version=model_version))
    return out
