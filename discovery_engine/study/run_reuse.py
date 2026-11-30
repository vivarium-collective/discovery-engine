"""Shared runs and evidence (A1.8).

Two studies may reference ONE compatible execution instead of each re-running it —
but the reuse is valid only when the executions would be identical: the same model
(composite / ``spec_id``), the same **parameters / variant**, the same seed(s), and
the same solver / simulator. An altered model, parameter, variant, seed, or solver
INVALIDATES the reuse and forces a fresh run.

Reuse identity is judged on the run's recorded provenance — A1.5 (executable
provenance) makes the execution identity explicit; this decides when one run may
stand in for another. A run that reuses another records a ``reuse_of`` snapshot of
the source's identity; if the run's own identity later drifts from that snapshot,
the reuse is stale and a fresh run is required.

Parameters are part of the identity (TRACE-011): the SAME composite run at two
operating points (e.g. a different dilution rate, feed, or observation time — or any
variant) is NOT interchangeable, even though its model/seed/solver are identical.
Omitting the config made every variant of one composite look reuse-compatible, which
over-counts run *references* and corrupts the unique-executions-vs-references
denominator the efficiency metric depends on.
"""
from __future__ import annotations

import hashlib
import json


def _params_fingerprint(run: dict) -> str | None:
    """A stable fingerprint of the decision-relevant config that distinguishes two
    executions of the SAME composite: the applied ``params`` and the ``variant``
    label. ``None`` only when neither is recorded (a config-less run is matched on
    model/seed/solver alone, as before). Order-insensitive; non-JSON values fall back
    to ``str`` so an un-serialisable knob never crashes a reuse check."""
    variant = run.get("variant")
    params = run.get("params")
    if params is None:
        params = run.get("params_json")
        if isinstance(params, str):
            try:
                params = json.loads(params)
            except Exception:
                pass
    if variant is None and params is None:
        return None
    payload = json.dumps({"variant": variant, "params": params},
                         sort_keys=True, default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def run_reuse_identity(run: dict) -> dict:
    """The reuse-identity of a run — the fields that must match for two runs to be
    interchangeable: ``model`` (``spec_id`` / composite), ``params`` (a fingerprint
    of the applied parameters + variant), ``seeds``, and ``solver`` (``simulator``).
    Anything outside this set (timestamps, store paths, run id) does not affect
    reuse-compatibility."""
    if not isinstance(run, dict):
        return {}
    seeds = run.get("seeds")
    if seeds is None:
        seeds = run.get("seed")
    return {
        "model": run.get("spec_id") or run.get("composite"),
        "params": _params_fingerprint(run),
        "seeds": seeds,
        "solver": run.get("simulator") or run.get("solver"),
    }


def reuse_mismatch(reused: dict, against: dict) -> list[str]:
    """Reuse-incompatibility reasons between a run and the identity it is meant to
    stand in for (empty = compatible). ``against`` may be a full run dict or an
    already-extracted identity dict."""
    ia = run_reuse_identity(reused)
    ib = against if (isinstance(against, dict) and "model" in against and "seeds" in against
                     and "solver" in against) else run_reuse_identity(against)
    labels = {"model": "model/composite", "seeds": "seed", "solver": "solver/simulator"}
    issues: list[str] = []
    if not ia.get("model") or not ib.get("model"):
        issues.append("reuse-identity incomplete: a run with no model/composite cannot be reuse-matched")
        return issues
    for k, label in labels.items():
        if ia.get(k) != ib.get(k):
            issues.append(
                f"{label} differs ({ia.get(k)!r} vs {ib.get(k)!r}) — reuse invalid, a fresh run is required")
    # Parameters/variant (TRACE-011). Only enforced when the reference carries a
    # `params` fingerprint — a pre-TRACE-011 `reuse_of` snapshot has no `params` key,
    # so it is matched on model/seed/solver alone (backward-compatible); a full run
    # dict and any new snapshot always carry it.
    if "params" in ib and ia.get("params") != ib.get("params"):
        issues.append(
            f"parameters/variant differ ({ia.get('params')!r} vs {ib.get('params')!r}) "
            f"— reuse invalid, a fresh run is required")
    return issues


def runs_compatible(a: dict, b: dict) -> bool:
    """True when run ``a`` may be reused in place of run ``b`` — same model,
    parameters/variant, seed, and solver. A difference in any one forces a fresh run."""
    return reuse_mismatch(a, b) == []


def validate_run_reuse(run: dict) -> list[str]:
    """For a run that declares ``reuse_of`` (a snapshot of the source run's
    identity, ``{study, run, identity: {model, seeds, solver}}``), return issues
    when the run's own identity no longer matches that snapshot — i.e. the model,
    seed, or solver changed since the reference, so the reuse is invalidated."""
    if not isinstance(run, dict):
        return []
    reuse = run.get("reuse_of")
    if not isinstance(reuse, dict):
        return []
    snapshot = reuse.get("identity")
    if not isinstance(snapshot, dict):
        return ["reuse_of has no identity snapshot — cannot verify the reused run is still compatible"]
    src = reuse.get("run") or reuse.get("study") or "<source>"
    return [f"reuse of {src!r}: {m}" for m in reuse_mismatch(run, snapshot)]
