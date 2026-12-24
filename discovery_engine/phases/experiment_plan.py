"""Canonical run-spec normalization — the experiment-planning spine (Master Blueprint Increment 4,
Step 1: Normalize).

An experiment plan must not re-run an identical deterministic condition merely because two competing
hypotheses asked for it: one canonical run serves every prediction that shares the deterministic
effect. This module normalizes each requested condition into a canonical run specification whose
``spec_id`` is content-addressed over the DETERMINISTIC fields only (source/model, intervention,
initial state, protocol, horizon, solver, measure) — seed/replicate are kept out of it, so two
conditions with the same deterministic effect collapse to one spec (the dedup target) while
stochastic repeats stay distinct. Candidate-prediction runs and reference-measurement runs carry
distinct roles and are never deduped together.

Pure; AI-free. Consumes the Increment-3 registered-prediction condition (``prediction_ref`` +
``condition``), so each planned run is traceable to the predictions it serves.
"""
from __future__ import annotations

import hashlib
import json

CANDIDATE = "candidate_prediction"       # a run that tests a hypothesis prediction
REFERENCE = "reference_measurement"      # a run that establishes an empirical reference, not a test

#: The deterministic fields that fix a run's effect — the content of ``spec_id``. seed/replicate
#: are deliberately excluded so stochastic repeats of the same condition stay distinct.
_DETERMINISTIC = ("model", "intervention", "initial_state", "protocol", "horizon", "solver", "measure")


def _canon(payload) -> str:
    return json.dumps(payload, sort_keys=True, default=str)


def _norm_request(request: dict, *, role: str | None = None) -> dict:
    """The normalized deterministic fields of a requested condition, tolerant of legacy key names
    (``when``→intervention, ``source``/``composite``→model, ``observable``→measure)."""
    r = request or {}
    return {
        "model": r.get("model") or r.get("source") or r.get("composite"),
        "intervention": r.get("intervention") or r.get("when") or {},
        "initial_state": r.get("initial_state") or {},
        "protocol": r.get("protocol"),
        "horizon": r.get("horizon"),
        "solver": r.get("solver"),
        "measure": r.get("measure") or r.get("observable"),
        "role": role or r.get("role") or CANDIDATE,
    }


def _spec_id(norm: dict) -> str:
    key = {k: norm.get(k) for k in _DETERMINISTIC}
    key["role"] = norm.get("role")
    return "run:" + hashlib.sha256(_canon(key).encode()).hexdigest()[:12]


def _replicate_of(request: dict):
    """A distinct replicate token (seed/replicate) for a request, or ``None`` for a single
    deterministic run. Two requests that differ only here are stochastic repeats — kept distinct."""
    r = request or {}
    seed, rep = r.get("seed"), r.get("replicate")
    if seed is None and rep is None:
        return None
    return {k: v for k, v in (("seed", seed), ("replicate", rep)) if v is not None}


def canonical_run_spec(request: dict, *, role: str | None = None) -> dict:
    """Normalize one requested experimental condition into a canonical run specification. The
    ``spec_id`` is content-addressed over the deterministic fields + role, so an identical
    deterministic condition yields an identical id regardless of which prediction asked for it, and
    seed/replicate never change it. Pure."""
    norm = _norm_request(request, role=role)
    rep = _replicate_of(request)
    ref = (request or {}).get("prediction_ref")
    return {
        "spec_id": _spec_id(norm),
        **norm,
        "prediction_refs": [ref] if ref else [],
        "replicates": [rep] if rep else [],
    }


def plan_runs(requests: list, *, role: str | None = None) -> list:
    """Group requested conditions into canonical run specs: one spec per deterministic effect (per
    role), carrying the union of the ``prediction_refs`` it serves and the distinct ``replicates``
    requested. Equivalent deterministic conditions across competing predictions collapse to a single
    run (0 unplanned equivalent deterministic repeats); distinct seeds stay as separate replicates.
    Returns specs sorted by ``spec_id``. Pure."""
    by_spec: dict = {}
    for req in requests or []:
        if not isinstance(req, dict):
            continue
        spec = canonical_run_spec(req, role=role)
        cur = by_spec.get(spec["spec_id"])
        if cur is None:
            by_spec[spec["spec_id"]] = spec
            continue
        for ref in spec["prediction_refs"]:
            if ref not in cur["prediction_refs"]:
                cur["prediction_refs"].append(ref)
        for rep in spec["replicates"]:
            if rep not in cur["replicates"]:
                cur["replicates"].append(rep)
    for spec in by_spec.values():
        spec["prediction_refs"].sort()
    return [by_spec[k] for k in sorted(by_spec)]
