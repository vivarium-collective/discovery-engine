"""Unified cycle-feedback queue — the one staged-feedback array (slice ②-1).

Two arrays used to carry one staged-feedback lifecycle, joined on the feedback id:

  - ``pending_feedback[]`` — the STAGED scientist feedback (a ``CompiledRequest``:
    ``{id, actions, feedback, ...}``), an authored input slot only READ in-engine;
  - ``applied_feedback[]`` — the APPLIED marker (``{feedback: <id>, at}``), written by
    the ``reopen`` advance op after ``reconcile_and_reopen`` (idempotency).

This module collapses them into one ``cycle_feedback[]`` — **one row per feedback id** —
each row carrying its own ``applied`` flag.

**Phase F — ``cycle_feedback`` is the AUTHORITATIVE representation the readers consume.**
:func:`cycle_feedback_view` reads the ``cycle_feedback`` container as the source of truth when
present; the two legacy arrays are now a **migration fallback only** — an old-shape
``investigation.yaml`` that still has them (and no container yet) is joined on the feedback id on
the fly so it behaves identically, and :func:`sync_cycle_feedback` performs the one-time
legacy→container upgrade on load. The authoring target going forward is ``cycle_feedback`` itself
(the staged row IS the container row); the in-engine writer :func:`mark_applied` stamps the
container row and the ``reopen`` path threads it through a hydrate/finalize pair
(:func:`hydrate_cycle_feedback` / :func:`finalize_cycle_feedback`). The small accessors below are
what the readers (the frontier ``projection.engine`` and the ``reopen`` apply in
``discover.cycle``) consume.

A cycle-feedback row:

    { id, actions, feedback,              # the staged CompiledRequest's own payload
      ...any other staged fields (summary, ...),
      applied: { at } | null }            # null while pending; the marker once applied

The two legacy arrays are **deprecated** (so marked in the schema) but are still RETAINED on disk
as a derived shadow: there is NO external stager producing ``pending_feedback`` (it is an unused
authored input slot — a hand-authored ``pending_feedback`` block is migrated into ``cycle_feedback``
on load), and ~existing tests still set / read the raw arrays. Fully DROPPING them (plus the
cross-workspace on-disk instance migration) is the deferred step, the same safe boundary as ②-2 /
②-3; until then the shadow is kept.

Pure; domain-neutral.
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


# --- writer-side hydrate / finalize (transient legacy-shaped shadow) ----------------------

def hydrate_cycle_feedback(spec: dict) -> None:
    """Materialize the two legacy-shaped shadow arrays (``pending_feedback`` /
    ``applied_feedback``) for a **container-only** instance (migrated, legacy arrays absent), by
    projecting them from the authoritative ``cycle_feedback`` container — so any remaining
    un-migrated legacy reader stays consistent.

    When the legacy arrays are already present they are left untouched, so an out-of-band edit to
    them (a hand-authored ``pending_feedback`` block) is honored and folded into the container by
    :func:`finalize_cycle_feedback`. Transient scaffolding."""
    cf = spec.get("cycle_feedback")
    if not isinstance(cf, list):
        return  # old-shape / no container: the legacy arrays ARE the shadow
    if any(spec.get(k) for k in _LEGACY2):
        return  # legacy shadow present — authoritative for this edit (honor out-of-band edits)
    view = cycle_feedback_view(spec)
    spec["pending_feedback"] = [{k: v for k, v in r.items() if k != "applied"} for r in view]
    spec["applied_feedback"] = [{"feedback": r.get("id"), "at": (r["applied"] or {}).get("at")}
                                for r in view if isinstance(r.get("applied"), dict)]


def finalize_cycle_feedback(spec: dict) -> list[dict] | None:
    """Phase-F persist step: ensure the ``cycle_feedback`` container (the representation the view
    reads) reflects the current feedback, keeping the two legacy arrays on disk as a
    **schema-deprecated shadow**.

    The container is the authoritative write target (``mark_applied`` stamps it directly), so when
    it is present it is kept as-is; an old-shape instance (legacy arrays, no container yet) is
    migrated by joining them. The legacy arrays are retained (dropping them is the deferred
    migration). A spec with no feedback data stays clean. Mutates ``spec``; returns the rows
    (or ``None``)."""
    if isinstance(spec.get("cycle_feedback"), list):
        return spec["cycle_feedback"]          # container authoritative — keep (do not rebuild over it)
    if any(spec.get(k) for k in _LEGACY2):
        spec["cycle_feedback"] = _join_legacy(spec)   # migrate old-shape → container
        return spec["cycle_feedback"]
    return None


def mark_applied(spec: dict, feedback_id, at: str) -> dict:
    """Mark the staged feedback ``feedback_id`` applied, in BOTH shapes (writer helper).

    Sets ``applied = {"at": at}`` on the matching ``cycle_feedback`` row AND mirrors the
    legacy ``applied_feedback`` list with a ``{"feedback": feedback_id, "at": at}`` marker —
    preserving the exact idempotency the frontier relies on (an applied id is suppressed
    whether a reader prefers the new ``cycle_feedback`` or the old ``applied_feedback``).

    On an old-shape instance (no ``cycle_feedback`` yet) the row set is first materialised
    from the view, so the container becomes authoritative going forward while the legacy
    shadow keeps un-migrated readers correct. Idempotent — a second call for the same id
    neither duplicates the legacy marker nor changes the already-applied row. Mutates
    ``spec``; returns it.

    Phase F: ``cycle_feedback`` is the authoritative write target here; the legacy
    ``applied_feedback`` marker is a deprecated shadow (dropping it is the deferred migration)."""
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
