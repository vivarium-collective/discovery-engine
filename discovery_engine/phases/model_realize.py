"""Realize an accepted mechanism as an ACTUAL Process-Bigraph composite edit (Blueprint Increment 6,
Step 3).

A hypothesis the engine proposes carries a mechanism *motif* (e.g. ``add_process+rewire_port:
overflow_feedback``). This module binds that motif to a real graph rewrite of a baseline composite —
adding a process and/or a store and rewiring a port — then validates the resulting graph (interface
preserved, no dangling wire, version advanced), smoke-runs the candidate through an injected runner,
and registers the predictions the candidate itself produces. It never scores a separately known-good
oracle: the predictions come from executing the realized candidate.

The composite is the standard Process-Bigraph document shape: ``{"state": {store: node}, "processes":
{name: {"address", "inputs": {port: path}, "outputs": {port: path}}}, "version": "vN"}``. A path is a
list like ``["state", "<store>"]``. Pure dict transformations (the smoke run is the one injected seam).
"""
from __future__ import annotations

import copy
import re

from discovery_engine.phases.prediction_registry import (
    DEFAULT_TOLERANCE, register_prediction, relative_band,
)


def _leaf(path) -> str:
    return str(path[-1]) if isinstance(path, (list, tuple)) and path else str(path)


def _producer_of(composite: dict, observable: str):
    """The ``(process_name, port)`` that outputs ``observable``, or ``(None, None)``."""
    for name, proc in (composite.get("processes") or {}).items():
        for port, path in (proc.get("outputs") or {}).items():
            if _leaf(path) == observable:          # the wired target, not merely a port named like it
                return name, port
    return None, None


def _camel(name: str) -> str:
    return "".join(part.capitalize() for part in re.split(r"[^0-9a-zA-Z]+", name) if part) or "Mechanism"


def _next_version(v) -> str:
    m = re.fullmatch(r"v(\d+)", str(v or ""))
    return f"v{int(m.group(1)) + 1}" if m else "v2"


def realize_mechanism(baseline: dict, *, motif: str, observable: str,
                      mechanism_id: str = "mechanism") -> dict:
    """Apply a mechanism motif to a baseline composite, returning a candidate composite (an actual
    graph rewrite). Supported motifs:

    * ``add_process+rewire_port:<name>`` — add an overflow store, REWIRE the observable's current
      producer onto a ``__primary`` store, and add a process that reads both and produces the
      observable (the feedback branch);
    * ``add_store+couple:<name>`` — add a cofactor store and a process that couples it to the
      observable.

    Records what it realized under ``_realized``. Raises ``ValueError`` on an unknown motif or an
    observable the baseline neither stores nor produces. Pure (deep-copies the baseline)."""
    if not str(observable or "").strip():
        raise ValueError("realize_mechanism needs an observable")
    cand = copy.deepcopy(baseline or {})
    state = cand.setdefault("state", {})
    procs = cand.setdefault("processes", {})

    produced_by, producer_port = _producer_of(cand, observable)
    if observable not in state and produced_by is None:
        raise ValueError(f"baseline neither stores nor produces {observable!r}; nothing to rewire")

    kind = str(motif or "").split(":")[0]
    name = (str(motif).split(":")[-1] if ":" in str(motif or "") else mechanism_id) or mechanism_id
    if name in procs:
        name = f"{name}__{mechanism_id}"

    if kind == "add_process+rewire_port":
        overflow = f"{observable}__overflow"
        state.setdefault(overflow, {"_value": 0.0})
        inputs = {"overflow": ["state", overflow]}
        if produced_by is not None:
            primary = f"{observable}__primary"                     # rewire the prior producer here
            state.setdefault(primary, state.get(observable, {"_value": 0.0}))
            procs[produced_by]["outputs"][producer_port] = ["state", primary]
            inputs["primary"] = ["state", primary]
        state.setdefault(observable, {"_value": 0.0})
        procs[name] = {"_type": "process", "address": f"local:{_camel(name)}",
                       "inputs": inputs, "outputs": {"out": ["state", observable]}}
    elif kind == "add_store+couple":
        cofactor = f"{observable}__cofactor"
        state.setdefault(cofactor, {"_value": 0.0})
        state.setdefault(observable, {"_value": 0.0})
        procs[name] = {"_type": "process", "address": f"local:{_camel(name)}",
                       "inputs": {"cofactor": ["state", cofactor]},
                       "outputs": {"out": ["state", observable]}}
    else:
        raise ValueError(f"unknown mechanism motif kind {kind!r}")

    cand["version"] = _next_version((baseline or {}).get("version"))
    cand["_realized"] = {"process": name, "motif": motif, "observable": observable}
    return cand


def validate_realization(candidate: dict, baseline: dict, *, observable: str) -> dict:
    """Validate a realized candidate composite before it is run: the realized process is well-formed
    (typed, addressed, wired), every wire resolves to a store (no dangling), the observable still has
    a producer (interface preserved), and the version advanced. Returns ``{"ok", "issues"}``. Pure."""
    issues: list = []
    realized = (candidate or {}).get("_realized") or {}
    name = realized.get("process")
    procs = (candidate or {}).get("processes") or {}
    state = (candidate or {}).get("state") or {}
    np = procs.get(name) if name else None
    if np is None:
        issues.append("no realized process on the candidate")
    else:
        if np.get("_type") != "process" or not str(np.get("address") or "").strip():
            issues.append("realized node is not an addressed process")
        if not (np.get("inputs") and np.get("outputs")):
            issues.append("realized process has empty inputs or outputs")
        for port, path in {**(np.get("inputs") or {}), **(np.get("outputs") or {})}.items():
            store = _leaf(path)
            if isinstance(path, (list, tuple)) and path and path[0] == "state" and store not in state:
                issues.append(f"dangling wire {port!r} -> missing store {store!r}")
    if _producer_of(candidate, observable) == (None, None):
        issues.append(f"interface broken: {observable!r} has no producer after the rewire")
    if (candidate or {}).get("version") == (baseline or {}).get("version"):
        issues.append("version did not advance")
    return {"ok": not issues, "issues": issues}


def realize_candidate(proposal: dict, baseline: dict, *, smoke_run, model_version: str = "v1",
                      tolerance: float = DEFAULT_TOLERANCE) -> dict:
    """Bind a hypothesis ``proposal`` to a realized composite, validate it, smoke-run it, and register
    the predictions the candidate itself produces (Blueprint Increment 6, Step 3). ``smoke_run(candidate)
    -> {observable: value}`` is the injected executor — the candidate is RUN; no oracle is scored.

    Returns ``{"status", "composite", "version", "validation", "predictions"}`` where ``status`` is
    ``realized`` (validated + run + predictions registered), ``invalid`` (graph validation failed, not
    run), or ``smoke_failed`` (the candidate did not execute). ``predictions`` are immutable registry
    records whose ``expected`` band comes from the SMOKE-RUN output (the candidate's own forward
    prediction), never an invented number."""
    prov = (proposal or {}).get("provenance") or {}
    motif = str(prov.get("mechanism_motif") or "")
    preds = [p for p in ((proposal or {}).get("predictions") or []) if isinstance(p, dict)]
    observable = str(preds[0].get("observable")) if preds else ""
    hyp_id = str((proposal or {}).get("id") or "")

    try:
        candidate = realize_mechanism(baseline, motif=motif, observable=observable,
                                      mechanism_id=str(prov.get("source") or "mechanism"))
    except ValueError as e:
        return {"status": "invalid", "composite": None, "version": None,
                "validation": {"ok": False, "issues": [str(e)]}, "predictions": []}

    validation = validate_realization(candidate, baseline, observable=observable)
    if not validation["ok"]:
        return {"status": "invalid", "composite": candidate, "version": candidate.get("version"),
                "validation": validation, "predictions": []}

    try:
        outputs = smoke_run(candidate)
    except Exception as e:  # noqa: BLE001 — a failed smoke run is a typed outcome, not a crash
        return {"status": "smoke_failed", "composite": candidate, "version": candidate.get("version"),
                "validation": validation, "predictions": [], "detail": str(e)}
    if not isinstance(outputs, dict) or observable not in outputs:
        return {"status": "smoke_failed", "composite": candidate, "version": candidate.get("version"),
                "validation": validation, "predictions": [],
                "detail": f"smoke run produced no {observable!r}"}

    registered = []
    value = outputs[observable]
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        registered.append(register_prediction(
            hyp_id, {"observable": observable, "expected": relative_band(value, tolerance),
                     "precommitted": True}, model_version=candidate.get("version") or model_version))
    return {"status": "realized", "composite": candidate, "version": candidate.get("version"),
            "validation": validation, "predictions": registered}
