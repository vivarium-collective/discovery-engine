"""Unified cycle-feedback queue — the one staged-feedback array (slice ②-1).

Two arrays used to carry one staged-feedback lifecycle, joined on the feedback id:

  - ``pending_feedback[]`` — the STAGED scientist feedback (a ``CompiledRequest``:
    ``{id, actions, feedback, ...}``), an authored input slot only READ in-engine;
  - ``applied_feedback[]`` — the APPLIED marker (``{feedback: <id>, at}``), written by
    the ``reopen`` advance op after ``reconcile_and_reopen`` (idempotency).

This module collapses them into one ``cycle_feedback[]`` — **one row per feedback id** —
each row carrying its own ``applied`` flag.

**``cycle_feedback`` is the SOLE source of truth.** :func:`cycle_feedback_view` reads the
``cycle_feedback`` container; every reader consumes it (or the accessors below). The two legacy
arrays (``pending_feedback`` / ``applied_feedback``) are **no longer written** —
:func:`finalize_cycle_feedback` drops them, so the on-disk shadow is gone. The authoring target is
``cycle_feedback`` itself (the staged row IS the container row); the in-engine writer
:func:`mark_applied` stamps the container row directly.

The legacy arrays survive ONLY as a **one-time load-migration input**: :func:`sync_cycle_feedback`
(and :func:`finalize_cycle_feedback` on an old-shape instance) still JOIN them → container, so an
un-migrated old instance — or a one-off hand-authored ``pending_feedback`` block (there is NO
external stager; it is a plain authored input slot) — is picked up once and upgraded, then the
arrays are dropped.

A cycle-feedback row:

    { id, actions, feedback,              # the staged CompiledRequest's own payload
      ...any other staged fields (summary, ...),
      applied: { at } | null }            # null while pending; the marker once applied

The small accessors below are what the readers (the frontier ``projection.engine`` and the
``reopen`` apply in ``discover.cycle``) consume. Pure; domain-neutral.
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

    Phase F: the ``cycle_feedback`` container is AUTHORITATIVE — read it when present. The two
    legacy arrays (``pending_feedback`` + ``applied_feedback``) are a **migration fallback only**,
    joined on the feedback id for an old-shape instance that still has them but no container yet,
    so it yields rows identical to a migrated instance and every downstream reader (frontier,
    apply) behaves the same. Pure (returns copies)."""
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


# --- load-time migration -----------------------------------------------------------------

_LEGACY2 = ("pending_feedback", "applied_feedback")


def sync_cycle_feedback(spec: dict) -> list[dict] | None:
    """One-time legacy→container migration (run on load).

    If the ``cycle_feedback`` container is ABSENT but the two legacy arrays are present (an
    old-shape instance), build the container by joining them on the feedback id, so the instance
    becomes container-shaped and behaves identically thereafter. Idempotent: a no-op once the
    container exists, or when there is no feedback data. Mutates ``spec``; returns the rows
    (or ``None``)."""
    if spec.get("cycle_feedback") is None and any(spec.get(k) for k in _LEGACY2):
        spec["cycle_feedback"] = _join_legacy(spec)
        return spec["cycle_feedback"]
    cf = spec.get("cycle_feedback")
    return cf if isinstance(cf, list) else None


# --- persist step (drop the legacy shadow) -----------------------------------------------

def finalize_cycle_feedback(spec: dict) -> list[dict] | None:
    """Persist step: ensure the ``cycle_feedback`` container (the representation every reader
    consumes) reflects the current feedback, then DROP the two legacy arrays so the container is the
    SOLE on-disk shape (no shadow).

    The container is the authoritative write target (``mark_applied`` stamps it directly), so a
    present container is kept as-is; an old instance or a one-off hand-authored ``pending_feedback``
    block (legacy arrays, no container yet) is migrated by joining them. The legacy arrays are then
    dropped. A spec with no feedback data stays clean. Mutates ``spec``; returns the rows
    (or ``None``)."""
    if not isinstance(spec.get("cycle_feedback"), list) and any(spec.get(k) for k in _LEGACY2):
        spec["cycle_feedback"] = _join_legacy(spec)   # migrate old-shape → container
    for k in _LEGACY2:
        spec.pop(k, None)
    cf = spec.get("cycle_feedback")
    return cf if isinstance(cf, list) else None


def mark_applied(spec: dict, feedback_id, at: str) -> dict:
    """Mark the staged feedback ``feedback_id`` applied on the authoritative ``cycle_feedback``
    container (writer helper).

    Sets ``applied = {"at": at}`` on the matching ``cycle_feedback`` row. On an old-shape instance
    (no ``cycle_feedback`` yet) the row set is first materialised from the view, so the container
    exists and becomes authoritative going forward. Idempotent — a second call for the same id does
    not change the already-applied row. Mutates ``spec``; returns it.

    ``cycle_feedback`` is the sole source of truth; the legacy ``applied_feedback`` array is no
    longer written (``finalize_cycle_feedback`` drops it)."""
    rows = spec.get("cycle_feedback")
    if not isinstance(rows, list):
        rows = cycle_feedback_view(spec)   # materialise from the legacy join on an old-shape instance
    else:
        rows = [dict(r) for r in rows if isinstance(r, dict)]
    for r in rows:
        if r.get("id") == feedback_id:
            r["applied"] = {"at": at}
    spec["cycle_feedback"] = rows
    return spec
