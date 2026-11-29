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
:func:`cycle_proposals_view` CONCATENATES the four OLD arrays while any of them is present
(tagging each row with its ``kind``), falling back to the migrated ``cycle_proposals`` only
for a legacy-free (phase-F) instance. The accessors below (:func:`by_kind`) are what the
frontier (``projection.engine``) consumes instead of the four raw arrays.

**Why legacy-authoritative-while-present (not new-if-present):** the four arrays are engine-
authored and stay the SOURCE OF TRUTH through the transition — the writers keep them
authoritative and MIRROR into ``cycle_proposals`` (write-both, read-old, flip at phase F).
A derived mirror plus a new-preferred reader would silently ignore an out-of-band legacy
edit (e.g. a human/tooling YAML edit, or a writer that changed a legacy status without
re-syncing); reading the legacy arrays while they exist keeps the frontier byte-identical to
the pre-collapse behavior for every old-shape instance. The migrated ``cycle_proposals`` path
is exercised by the (legacy-free) migrated/new-shape instances and becomes the sole path once
phase F drops the legacy arrays.

A cycle-proposal row:

    { kind: "viz"|"capability"|"model_acquisition"|"revision",
      id, status, source, suggested, history, built,   # the shared review-tier payload
      ...the kind's own extras (resolution_route, affected_model_version, sharpens, …) }

Pure; domain-neutral. The writers mirror the four legacy arrays into this field during the
transition (:func:`sync_cycle_proposals`); the legacy arrays stay authoritative and every
un-migrated reader (``discover/cli.py``, ``discover/campaign.py``, ``feedback``/``viz``/
``phases`` helpers, the benchmark runners) keeps reading them.

TODO(②-2 phase F): invert — make ``cycle_proposals`` authoritative, drop the four legacy
arrays + this mirror, migrate the remaining legacy reads and any on-disk instances across
workspaces (``discover migrate-proposals``).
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


def _concat_legacy(inv_spec: dict) -> list[dict]:
    """Concatenate the four OLD arrays into unified rows (each tagged with its ``kind``).

    Canonical order: viz, capability, model_acquisition, revision — the frontier re-sorts by
    (priority, kind, target) so this order never affects output, but a stable order keeps the
    mirror deterministic. Non-dict entries are dropped (a bare pending-id placeholder is not a
    real review-tier proposal)."""
    rows: list[dict] = []
    for kind in KINDS:
        for p in inv_spec.get(_LEGACY[kind]) or []:
            if isinstance(p, dict):
                rows.append(proposal_row(p, kind))
    return rows


def cycle_proposals_view(inv_spec: dict | None) -> list[dict]:
    """The unified cycle-proposal rows for an investigation spec.

    While any of the four OLD arrays (``viz_proposals`` + ``capability_gaps`` +
    ``model_acquisition_proposals`` + ``revision_proposals``) is present, concatenates them,
    tagging each row with its ``kind`` (the legacy arrays are authoritative during the
    transition — see the module docstring). Only for a legacy-free instance does it read the
    migrated ``cycle_proposals``. Back-compat guarantee: an old-shape instance yields rows
    identical to what a migrated instance would, so every downstream reader (the frontier)
    behaves the same — and an out-of-band legacy edit is honored, never masked by a stale
    mirror. Pure (returns copies)."""
    inv_spec = inv_spec or {}
    if any(inv_spec.get(_LEGACY[k]) for k in KINDS):
        return _concat_legacy(inv_spec)
    cp = inv_spec.get("cycle_proposals")
    if isinstance(cp, list):
        return [dict(r) for r in cp if isinstance(r, dict)]
    return []


# --- accessors the readers consume -------------------------------------------------------

def by_kind(view: list[dict], kind: str) -> list[dict]:
    """The rows of one kind — mirrors the old per-array ``inv_spec.get(<legacy array>)``."""
    return [r for r in view if r.get("kind") == kind]


# --- writer-side mirror (transition) -----------------------------------------------------

def sync_cycle_proposals(spec: dict) -> list[dict] | None:
    """Mirror the four legacy arrays into ``spec['cycle_proposals']`` (writer helper).

    During the ②-2 transition the four legacy arrays stay authoritative and this derives the
    unified ``cycle_proposals`` from them, so both shapes are always consistent and any
    un-migrated reader still works. A spec with no proposal data is left untouched (no empty
    block added). Mutates ``spec``; returns the synced rows (or ``None``).

    TODO(②-2 phase F): invert — make ``cycle_proposals`` the authoritative write target, drop
    the four legacy arrays + this mirror, and migrate the remaining legacy reads + on-disk
    instances (see module docstring)."""
    has_legacy = any(spec.get(_LEGACY[k]) for k in KINDS)
    if has_legacy or spec.get("cycle_proposals") is not None:
        spec["cycle_proposals"] = _concat_legacy(spec)
        return spec["cycle_proposals"]
    return None
