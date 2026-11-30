"""Shared runs and evidence (A1.8).

Two studies may reference ONE compatible execution instead of each re-running it —
but the reuse is valid only when the executions would be identical: the same model
(composite / ``spec_id``), the same seed(s), and the same solver / simulator. An
altered model, seed, or solver INVALIDATES the reuse and forces a fresh run.

Reuse identity is judged on the run's recorded provenance — A1.5 (executable
provenance) makes the execution identity explicit; this decides when one run may
stand in for another. A run that reuses another records a ``reuse_of`` snapshot of
the source's identity; if the run's own identity later drifts from that snapshot,
the reuse is stale and a fresh run is required.
"""
from __future__ import annotations


def run_reuse_identity(run: dict) -> dict:
    """The reuse-identity of a run — the fields that must match for two runs to be
    interchangeable: ``model`` (``spec_id`` / composite), ``seeds``, and ``solver``
    (``simulator``). Anything outside this set (timestamps, store paths, run id)
    does not affect reuse-compatibility."""
    if not isinstance(run, dict):
        return {}
    seeds = run.get("seeds")
    if seeds is None:
        seeds = run.get("seed")
    return {
        "model": run.get("spec_id") or run.get("composite"),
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
    return issues


def runs_compatible(a: dict, b: dict) -> bool:
    """True when run ``a`` may be reused in place of run ``b`` — same model, seed,
    and solver. A difference in any one forces a fresh run."""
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
