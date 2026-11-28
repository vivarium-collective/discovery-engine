"""Unified discovery ledger — the one closed-loop array (slice ②-3).

Three arrays used to carry one verdict-flip lifecycle, joined on the candidate id:

  - ``finding_candidates[]`` — the DETECTED candidate (``status: candidate|promoted|held``);
  - ``discoveries[]``        — the PROMOTED record (links back via ``finding_candidate_id``);
  - ``review_decisions[]``   — the DECISION stamp (links via ``target`` == candidate id).

This module collapses them into one ``discovery_ledger[]`` — **one row per candidate id** —
without breaking any existing instance. :func:`discovery_ledger_view` reads the NEW
``discovery_ledger`` when present, else JOINS the three OLD arrays on the candidate id, so an
old-shape ``investigation.yaml`` behaves identically. The small accessors below are what the
readers (``projection.closure_states``, ``benchmark.gates``) consume instead of the raw arrays.

A ledger row:

    { id, phase: candidate|promoted|held,           # the candidate's lifecycle phase
      assessment, discovery_id,                      # (set once reviewed/promoted)
      ...the candidate's own payload (study, to_verdict, evidence_refs, ...),
      discovery: {<the promoted Discovery record>} | null,
      decision:  {<the decision_record stamp>}      | null }

Pure; domain-neutral. The writers mirror the legacy arrays into this field during the
transition (:func:`sync_discovery_ledger`); TODO(②-3 phase F) inverts that — make
``discovery_ledger`` authoritative and drop the three legacy arrays + the mirror.
"""
from __future__ import annotations

# The candidate lifecycle phases (identical strings to phases.discovery_record.{CANDIDATE,…};
# redefined here to keep this low-level reader free of a heavier import at module load).
CANDIDATE = "candidate"
PROMOTED = "promoted"
HELD = "held"
_PHASES = (CANDIDATE, PROMOTED, HELD)


def ledger_row(candidate: dict, discovery: dict | None = None,
               decision: dict | None = None) -> dict:
    """Build one unified ledger row from a candidate (+ its promoted discovery / decision).

    The candidate's own payload is carried verbatim, its ``status`` field renamed to
    ``phase``; the discovery and decision are nested (``None`` when absent). Pure — copies,
    never mutates its inputs."""
    row = {k: v for k, v in candidate.items() if k != "status"}
    row["id"] = candidate.get("id")
    row["phase"] = candidate.get("status")
    row["discovery_id"] = candidate.get("discovery_id")
    row["discovery"] = dict(discovery) if isinstance(discovery, dict) else None
    row["decision"] = dict(decision) if isinstance(decision, dict) else None
    return row


def _join_legacy(inv_spec: dict) -> list[dict]:
    """Join the three OLD arrays into unified rows (one per candidate, + any orphans).

    The join key is the candidate id: a discovery links via ``finding_candidate_id``; a
    decision links via ``finding_candidate_id`` or (the real :func:`decision_record` shape)
    ``target``. Orphan discoveries / decisions with no matching candidate are kept as
    their own rows so the readers (notably the gate's "every discovery traces to a
    reviewed/promoted candidate" check) see exactly what the raw arrays would have shown."""
    cands = list(inv_spec.get("finding_candidates") or [])
    discs = [d for d in inv_spec.get("discoveries") or [] if isinstance(d, dict)]
    decisions = [d for d in inv_spec.get("review_decisions") or [] if isinstance(d, dict)]

    disc_by_cid: dict = {}
    for d in discs:
        cid = d.get("finding_candidate_id")
        if cid is not None and cid not in disc_by_cid:
            disc_by_cid[cid] = d
    dec_by_cid: dict = {}
    for dec in decisions:
        cid = dec.get("finding_candidate_id")
        if cid is None:
            cid = dec.get("target")        # real decision_record links the candidate via `target`
        if cid is not None and cid not in dec_by_cid:
            dec_by_cid[cid] = dec

    rows: list[dict] = []
    seen_disc: set = set()
    seen_dec: set = set()
    for c in cands:
        if not isinstance(c, dict):
            # a bare (non-dict) finding_candidate entry — a pending-id placeholder; keep it as a
            # minimal candidate row so the active-discoveries count matches the raw legacy array.
            rows.append({"id": c, "phase": CANDIDATE, "discovery_id": None,
                         "discovery": None, "decision": None})
            continue
        cid = c.get("id")
        disc = disc_by_cid.get(cid)
        dec = dec_by_cid.get(cid)
        if disc is not None:
            seen_disc.add(id(disc))
        if dec is not None:
            seen_dec.add(id(dec))
        rows.append(ledger_row(c, disc, dec))
    for d in discs:                        # orphan discoveries → keep so the gate can flag them
        if id(d) in seen_disc:
            continue
        rows.append({"id": d.get("finding_candidate_id"), "phase": None,
                     "discovery_id": d.get("id"), "discovery": dict(d), "decision": None})
    for dec in decisions:                  # orphan decisions → keep for reviewed-id fidelity
        if id(dec) in seen_dec:
            continue
        rows.append({"id": dec.get("finding_candidate_id") or dec.get("target"), "phase": None,
                     "discovery_id": None, "discovery": None, "decision": dict(dec)})
    return rows


def discovery_ledger_view(inv_spec: dict | None) -> list[dict]:
    """The unified discovery-ledger rows for an investigation spec.

    Reads the NEW ``discovery_ledger`` when present; otherwise joins the three OLD arrays
    (``finding_candidates`` + ``discoveries`` + ``review_decisions``) on the candidate id.
    Back-compat guarantee: an old-shape instance yields rows identical to what a migrated
    instance would, so every downstream reader behaves the same. Pure (returns copies)."""
    inv_spec = inv_spec or {}
    ledger = inv_spec.get("discovery_ledger")
    if isinstance(ledger, list):
        return [dict(r) for r in ledger if isinstance(r, dict)]
    return _join_legacy(inv_spec)


# --- accessors the readers consume -------------------------------------------------------

def candidates(view: list[dict]) -> list[dict]:
    """The candidate rows (lifecycle phase set) — the ``active_discoveries`` signal.

    Mirrors the old ``inv_spec.get('finding_candidates')``: one row per candidate id,
    every lifecycle phase (candidate/promoted/held). Orphan discovery/decision rows are
    excluded."""
    return [r for r in view if r.get("phase") in _PHASES]


def discoveries(view: list[dict]) -> list[dict]:
    """The promoted Discovery records — mirrors the old ``inv_spec.get('discoveries')``."""
    return [r["discovery"] for r in view if isinstance(r.get("discovery"), dict)]


def promoted_ids(view: list[dict]) -> set:
    """Ids of candidates whose phase is ``promoted`` — mirrors the old promoted set."""
    return {r.get("id") for r in view if r.get("phase") == PROMOTED}


def reviewed_ids(view: list[dict]) -> set:
    """The ``finding_candidate_id`` of each recorded decision — mirrors the old
    ``{d.get('finding_candidate_id') for d in review_decisions}`` exactly (real
    :func:`decision_record` stamps carry no ``finding_candidate_id``, so this is ``{None}``
    on real data; the promoted set is what actually gates)."""
    return {(r.get("decision") or {}).get("finding_candidate_id")
            for r in view if isinstance(r.get("decision"), dict)}


# --- writer-side mirror (transition) -----------------------------------------------------

def sync_discovery_ledger(spec: dict) -> list[dict] | None:
    """Mirror the legacy arrays into ``spec['discovery_ledger']`` (writer helper).

    During the ②-3 transition the three legacy arrays stay authoritative and this derives
    the unified ``discovery_ledger`` from them, so both shapes are always consistent and
    any un-migrated reader still works. A spec with no discovery data is left untouched
    (no empty block added). Mutates ``spec``; returns the synced rows (or ``None``).

    TODO(②-3 phase F): invert — make ``discovery_ledger`` the authoritative write target,
    drop the ``finding_candidates`` / ``discoveries`` / ``review_decisions`` arrays and this
    mirror, and migrate the remaining legacy reads (``discover/cli.py`` review-findings
    list mode) + any on-disk instances across workspaces."""
    has_legacy = any(spec.get(k) for k in ("finding_candidates", "discoveries", "review_decisions"))
    if has_legacy or spec.get("discovery_ledger") is not None:
        spec["discovery_ledger"] = _join_legacy(spec)
        return spec["discovery_ledger"]
    return None
