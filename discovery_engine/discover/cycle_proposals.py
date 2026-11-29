"""Unified cycle-proposals array — the one review-tier proposal container (slice ②-2).

Four review-tier proposal arrays carried the SAME pattern — each entry a
``{id, status, source, suggested, history, built}`` row, each read by the frontier with the
IDENTICAL "disk-status-wins, emit-only-when-status is still open" logic (the four per-kind
blocks in ``projection.engine``):

  - ``viz_proposals[]``               → kind ``"viz"``    (prio 44, op ``build_viz``);
  - ``capability_gaps[]``             → kind ``"capability"`` (prio 43, op ``build_process``);
  - ``model_acquisition_proposals[]`` → kind ``"model_acquisition"`` (prio 43);
  - ``revision_proposals[]``          → kind ``"revision"`` (prio 58, op ``revise_model``).

This module collapses them into one ``cycle_proposals[]{kind, ...}`` — **one row per
proposal**, tagged with its ``kind``, every kind-specific field preserved VERBATIM
(``capability``'s ``resolution_route``/``mechanism``/``accept``, ``revision``'s
``affected_model_version``/``inadequacy``/``source``, ``viz``'s ``sharpens``/``derivable``, …).
The accessors below (:func:`by_kind`) are what the frontier (``projection.engine``) consumes
instead of the four raw arrays.

**Phase F — ``cycle_proposals`` is the AUTHORITATIVE representation the frontier reads.**
:func:`cycle_proposals_view` reads the ``cycle_proposals`` container as the source of truth when
present (it no longer prefers the legacy arrays while they exist); the four legacy arrays are now
a **migration fallback only** — an old-shape ``investigation.yaml`` that still has them (and no
container yet) is joined on the fly so it behaves identically, and :func:`sync_cycle_proposals`
performs the one-time legacy→container upgrade on load. The in-engine writers (``discover.cycle`` /
``discover.actions``) edit the per-kind rows through a hydrate/finalize pair
(:func:`hydrate_cycle_proposals` / :func:`finalize_cycle_proposals`) that keeps the container the
authority a reader sees.

The four legacy arrays are **deprecated** (so marked in the schema) but are still RETAINED on disk
as a derived shadow: a large set of display / dedup readers (``viz.proposals``, ``feedback.
capability_gaps``, ``phases.model_revision``/``evaluation``, ``discover.cli`` list modes,
``benchmark`` runners, ``projection.workspace_profile``) and ~100 tests still read the raw arrays,
and old instances are edited out-of-band as the raw arrays. Fully DROPPING the legacy arrays (and
migrating those remaining readers + tests + cross-workspace on-disk instances) is the deferred
step; until then the shadow is kept and rebuilt from the per-kind rows on every persist.

A cycle-proposal row:

    { kind: "viz"|"capability"|"model_acquisition"|"revision",
      id, status, source, suggested, history, built,   # the shared review-tier payload
      ...the kind's own extras (resolution_route, affected_model_version, sharpens, …) }

Pure; domain-neutral.
"""
from __future__ import annotations

# The four proposal kinds and their legacy array names (identical strings to the
# investigation-extensions schema). Order is the canonical concatenation order.
KINDS = ("viz", "capability", "model_acquisition", "revision")
_LEGACY = {
    "viz": "viz_proposals",
    "capability": "capability_gaps",
    "model_acquisition": "model_acquisition_proposals",
    "revision": "revision_proposals",
}


def proposal_row(prop: dict, kind: str) -> dict:
    """Build one unified cycle-proposal row from a legacy proposal (+ its kind tag).

    The proposal's own payload is carried verbatim; ``kind`` is set to the given kind. Pure —
    copies, never mutates its input."""
    row = dict(prop)
    row["kind"] = kind
    return row


def _legacy_row(row: dict) -> dict:
    """Inverse of :func:`proposal_row`: a container row minus its ``kind`` tag — the legacy-shaped
    proposal the per-kind edit logic (``discover.cycle`` / ``discover.actions``) still works on."""
    return {k: v for k, v in row.items() if k != "kind"}


def _concat_legacy(inv_spec: dict) -> list[dict]:
    """Concatenate the four OLD arrays into unified rows (each tagged with its ``kind``).

    Canonical order: viz, capability, model_acquisition, revision — the frontier re-sorts by
    (priority, kind, target) so this order never affects output, but a stable order keeps the
    container deterministic. Non-dict entries are dropped (a bare pending-id placeholder is not a
    real review-tier proposal)."""
    rows: list[dict] = []
    for kind in KINDS:
        for p in inv_spec.get(_LEGACY[kind]) or []:
            if isinstance(p, dict):
                rows.append(proposal_row(p, kind))
    return rows


def cycle_proposals_view(inv_spec: dict | None) -> list[dict]:
    """The unified cycle-proposal rows for an investigation spec.

    Phase F: the ``cycle_proposals`` container is AUTHORITATIVE — read it when present. The four
    OLD arrays (``viz_proposals`` + ``capability_gaps`` + ``model_acquisition_proposals`` +
    ``revision_proposals``) are a **migration fallback only**, joined on the fly for an old-shape
    instance that still has them but no container yet, so it yields rows identical to a migrated
    instance and every downstream reader (the frontier) behaves the same. Pure (returns copies)."""
    inv_spec = inv_spec or {}
    cp = inv_spec.get("cycle_proposals")
    if isinstance(cp, list):
        return [dict(r) for r in cp if isinstance(r, dict)]
    # migration fallback: an old-shape instance (legacy arrays, no container yet)
    if any(inv_spec.get(_LEGACY[k]) for k in KINDS):
        return _concat_legacy(inv_spec)
    return []


# --- accessors the readers consume -------------------------------------------------------

def by_kind(view: list[dict], kind: str) -> list[dict]:
    """The rows of one kind — mirrors the old per-array ``inv_spec.get(<legacy array>)``."""
    return [r for r in view if r.get("kind") == kind]


# --- load-time migration -----------------------------------------------------------------

def sync_cycle_proposals(spec: dict) -> list[dict] | None:
    """One-time legacy→container migration (run on load).

    If the ``cycle_proposals`` container is ABSENT but the four legacy arrays are present (an
    old-shape instance), build the container from them so the instance becomes container-shaped
    and behaves identically thereafter. Idempotent: a no-op once the container exists, or when
    there is no proposal data at all. Mutates ``spec``; returns the container rows (or ``None``)."""
    if spec.get("cycle_proposals") is None and any(spec.get(_LEGACY[k]) for k in KINDS):
        spec["cycle_proposals"] = _concat_legacy(spec)
        return spec["cycle_proposals"]
    cp = spec.get("cycle_proposals")
    return cp if isinstance(cp, list) else None


# --- writer-side hydrate / finalize (transient per-kind editing) --------------------------

def hydrate_cycle_proposals(spec: dict) -> None:
    """Materialize the four legacy-shaped working arrays the in-engine edit logic appends to /
    flips rows on, so a **container-only** instance (migrated, legacy arrays absent) can still be
    edited by that logic — the rows are projected from the authoritative container.

    When the legacy arrays are already present they are the working arrays and are left untouched,
    so an out-of-band edit to them (e.g. a human approving a proposal on disk) is honored and folded
    back into the container by :func:`finalize_cycle_proposals`. Transient scaffolding."""
    if not isinstance(spec.get("cycle_proposals"), list):
        return  # old-shape / no container: the legacy arrays ARE the working arrays
    if any(spec.get(_LEGACY[k]) for k in KINDS):
        return  # legacy working arrays present — authoritative for this edit (honor out-of-band edits)
    view = cycle_proposals_view(spec)
    for kind in KINDS:
        spec[_LEGACY[kind]] = [_legacy_row(r) for r in view if r.get("kind") == kind]


def finalize_cycle_proposals(spec: dict) -> list[dict] | None:
    """Phase-F persist step: rebuild the ``cycle_proposals`` container (the representation the view
    reads) from the (edited) per-kind working arrays, so a reader always sees the current rows. The
    four legacy arrays are RETAINED on disk as a **schema-deprecated shadow** for the remaining
    un-migrated display / dedup readers (dropping them is the deferred migration). A spec with no
    proposal data stays clean. Mutates ``spec``; returns the container rows (or ``None``)."""
    if any(spec.get(_LEGACY[k]) for k in KINDS) or isinstance(spec.get("cycle_proposals"), list):
        spec["cycle_proposals"] = _concat_legacy(spec)
        return spec["cycle_proposals"]
    return None
