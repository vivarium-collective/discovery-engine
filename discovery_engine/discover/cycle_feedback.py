"""Unified cycle-feedback queue — the one staged-feedback array (slice ②-1).

Two arrays used to carry one staged-feedback lifecycle, joined on the feedback id:

  - ``pending_feedback[]`` — the STAGED scientist feedback (a ``CompiledRequest``:
    ``{id, actions, feedback, ...}``), written by EXTERNAL tooling, only READ in-engine;
  - ``applied_feedback[]`` — the APPLIED marker (``{feedback: <id>, at}``), written by
    the ``reopen`` advance op after ``reconcile_and_reopen`` (idempotency).

This module collapses them into one ``cycle_feedback[]`` — **one row per feedback id** —
each row carrying its own ``applied`` flag, without breaking any existing instance.
:func:`cycle_feedback_view` reads the NEW ``cycle_feedback`` when present, else JOINS the
OLD ``pending_feedback`` with the ``applied_feedback`` id-set (``applied`` = the marker when
the id is in ``applied_feedback`` else ``None``), so an old-shape ``investigation.yaml``
behaves identically. The small accessors below are what the readers (the frontier
``projection.engine`` and the ``reopen`` apply in ``discover.cycle``) consume.

A cycle-feedback row:

    { id, actions, feedback,              # the staged CompiledRequest's own payload
      ...any other staged fields (summary, ...),
      applied: { at } | null }            # null while pending; the marker once applied

Pure; domain-neutral. The writer helper :func:`mark_applied` sets ``applied`` on the
matching row AND mirrors the legacy ``applied_feedback`` list during the transition.

TODO(②-1 phase F): invert — make ``cycle_feedback`` authoritative, drop the legacy
``pending_feedback`` / ``applied_feedback`` arrays + the mirror, and migrate the EXTERNAL
``pending_feedback`` stager (it lives OUTSIDE ``discovery_engine/`` — candidates in
viva-superpowers / the workbench / human-authored investigation.yaml) to stage
``cycle_feedback`` rows directly. Until then the engine keeps reading the old shape — which
the view does.
"""
from __future__ import annotations


def feedback_row(entry: dict, applied: dict | None = None) -> dict:
    """Build one unified cycle-feedback row from a staged entry (+ its applied marker).

    The staged entry's own payload is carried verbatim; ``applied`` is the marker dict
    (``{feedback, at}`` or ``{at}``) when applied, else ``None``. Pure — copies, never
    mutates its inputs."""
    row = dict(entry)
    row["applied"] = dict(applied) if isinstance(applied, dict) else None
    return row


def _join_legacy(inv_spec: dict) -> list[dict]:
    """Join the OLD two arrays into unified rows (one per staged feedback entry).

    The join key is the feedback id: an ``applied_feedback`` marker links via its
    ``feedback`` field. A staged entry whose id is in the applied-id set carries that
    marker in ``applied``; otherwise ``applied`` is ``None`` — exactly what the frontier's
    old ``applied_fb`` suppress-set and the apply path computed from the raw arrays."""
    pending = [f for f in inv_spec.get("pending_feedback") or [] if isinstance(f, dict)]
    applied_by: dict = {}
    for a in inv_spec.get("applied_feedback") or []:
        if isinstance(a, dict):
            fid = a.get("feedback")
            if fid is not None and fid not in applied_by:
                applied_by[fid] = a
    return [feedback_row(f, applied_by.get(f.get("id"))) for f in pending]


def cycle_feedback_view(inv_spec: dict | None) -> list[dict]:
    """The unified cycle-feedback rows for an investigation spec.

    Reads the NEW ``cycle_feedback`` when present; otherwise joins the OLD
    ``pending_feedback`` with the ``applied_feedback`` id-set. Back-compat guarantee: an
    old-shape instance yields rows identical to what a migrated instance would, so every
    downstream reader (frontier, apply) behaves the same. Pure (returns copies)."""
    inv_spec = inv_spec or {}
    cf = inv_spec.get("cycle_feedback")
    if isinstance(cf, list):
        return [dict(r) for r in cf if isinstance(r, dict)]
    return _join_legacy(inv_spec)


# --- accessors the readers consume -------------------------------------------------------

def pending(view: list[dict]) -> list[dict]:
    """The still-pending rows (``applied`` is null) — mirrors the old frontier's
    "``pending_feedback`` whose id is NOT in ``applied_feedback``" set exactly."""
    return [r for r in view if r.get("applied") is None]


def applied_ids(view: list[dict]) -> set:
    """Ids of rows that have been applied — mirrors the old
    ``{a.get('feedback') for a in applied_feedback}`` suppress-set."""
    return {r.get("id") for r in view if r.get("applied") is not None}


# --- writer-side mirror (transition) -----------------------------------------------------

def sync_cycle_feedback(spec: dict) -> list[dict] | None:
    """Mirror the legacy arrays into ``spec['cycle_feedback']`` (writer helper).

    During the ②-1 transition the two legacy arrays stay authoritative and this derives the
    unified ``cycle_feedback`` from them, so both shapes are always consistent and any
    un-migrated reader still works. A spec with no feedback data is left untouched (no empty
    block added). Mutates ``spec``; returns the synced rows (or ``None``).

    TODO(②-1 phase F): invert — make ``cycle_feedback`` the authoritative write target, drop
    the ``pending_feedback`` / ``applied_feedback`` arrays and this mirror, and migrate the
    EXTERNAL stager (see module docstring)."""
    has_legacy = any(spec.get(k) for k in ("pending_feedback", "applied_feedback"))
    if has_legacy or spec.get("cycle_feedback") is not None:
        spec["cycle_feedback"] = _join_legacy(spec)
        return spec["cycle_feedback"]
    return None


def mark_applied(spec: dict, feedback_id, at: str) -> dict:
    """Mark the staged feedback ``feedback_id`` applied, in BOTH shapes (writer helper).

    Sets ``applied = {"at": at}`` on the matching ``cycle_feedback`` row AND mirrors the
    legacy ``applied_feedback`` list with a ``{"feedback": feedback_id, "at": at}`` marker —
    preserving the exact idempotency the frontier relies on (an applied id is suppressed
    whether a reader prefers the new ``cycle_feedback`` or the old ``applied_feedback``).

    On an old-shape instance (no ``cycle_feedback`` yet) the row set is first materialised
    from the view, so the new array becomes authoritative going forward while the legacy
    mirror keeps un-migrated readers correct. Idempotent — a second call for the same id
    neither duplicates the legacy marker nor changes the already-applied row. Mutates
    ``spec``; returns it.

    TODO(②-1 phase F): drop the legacy ``applied_feedback`` mirror (see module docstring)."""
    marker = {"at": at}
    # 1. New shape: ensure the row set exists (materialise from the view on old-shape
    #    instances), then stamp `applied` on the matching row.
    rows = spec.get("cycle_feedback")
    if not isinstance(rows, list):
        rows = cycle_feedback_view(spec)
    else:
        rows = [dict(r) for r in rows if isinstance(r, dict)]
    for r in rows:
        if r.get("id") == feedback_id:
            r["applied"] = dict(marker)
    spec["cycle_feedback"] = rows
    # 2. Legacy mirror: append the marker iff not already recorded (idempotent).
    legacy = [a for a in spec.get("applied_feedback") or [] if isinstance(a, dict)]
    if not any(a.get("feedback") == feedback_id for a in legacy):
        legacy.append({"feedback": feedback_id, "at": at})
    spec["applied_feedback"] = legacy
    return spec
