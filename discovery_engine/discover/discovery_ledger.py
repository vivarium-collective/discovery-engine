"""Unified discovery ledger — the one closed-loop array (slice ②-3).

Three arrays used to carry one verdict-flip lifecycle, joined on the candidate id:

  - ``finding_candidates[]`` — the DETECTED candidate (``status: candidate|promoted|held``);
  - ``discoveries[]``        — the PROMOTED record (links back via ``finding_candidate_id``);
  - ``review_decisions[]``   — the DECISION stamp (links via ``target`` == candidate id).

This module collapses them into one ``discovery_ledger[]`` — **one row per candidate id**.

**Phase F — ``discovery_ledger`` is the AUTHORITATIVE representation the readers consume.**
:func:`discovery_ledger_view` reads the ``discovery_ledger`` container as the source of truth when
present; the three legacy arrays are now a **migration fallback only** — an old-shape
``investigation.yaml`` that still has them (and no container yet) is joined on the candidate id on
the fly so it behaves identically, and :func:`sync_discovery_ledger` performs the one-time
legacy→container upgrade on load. The in-engine writers (``discover.cycle`` finding-candidate
append, ``discover.actions`` review-findings promotion) edit the legacy-shaped rows through a
hydrate/finalize pair (:func:`hydrate_discovery_ledger` / :func:`finalize_discovery_ledger`) that
keeps the container the authority a reader sees. The small accessors below are what the readers
(``projection.closure_states``, ``benchmark.gates``) consume.

The three legacy arrays are **deprecated** (so marked in the schema) but are still RETAINED on disk
as a derived shadow: ``discover.cli`` review-findings list mode and ~existing tests still read the
raw arrays. Fully DROPPING them (and migrating those remaining readers + tests + cross-workspace
on-disk instances) is the deferred step; until then the shadow is kept and rebuilt from the
candidate rows on every persist.

A ledger row:

    { id, phase: candidate|promoted|held,           # the candidate's lifecycle phase
      assessment, discovery_id,                      # (set once reviewed/promoted)
      ...the candidate's own payload (study, to_verdict, evidence_refs, ...),
      discovery: {<the promoted Discovery record>} | null,
      decision:  {<the decision_record stamp>}      | null }

Pure; domain-neutral.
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

    Phase F: the ``discovery_ledger`` container is AUTHORITATIVE — read it when present. The three
    legacy arrays (``finding_candidates`` + ``discoveries`` + ``review_decisions``) are a
    **migration fallback only**, joined on the candidate id for an old-shape instance that still
    has them but no container yet, so it yields rows identical to a migrated instance and every
    downstream reader behaves the same. Pure (returns copies)."""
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


# --- load-time migration -----------------------------------------------------------------

_LEGACY3 = ("finding_candidates", "discoveries", "review_decisions")


def sync_discovery_ledger(spec: dict) -> list[dict] | None:
    """One-time legacy→container migration (run on load).

    If the ``discovery_ledger`` container is ABSENT but the three legacy arrays are present (an
    old-shape instance), build the container by joining them on the candidate id, so the instance
    becomes container-shaped and behaves identically thereafter. Idempotent: a no-op once the
    container exists, or when there is no discovery data. Mutates ``spec``; returns the rows
    (or ``None``)."""
    if spec.get("discovery_ledger") is None and any(spec.get(k) for k in _LEGACY3):
        spec["discovery_ledger"] = _join_legacy(spec)
        return spec["discovery_ledger"]
    ledger = spec.get("discovery_ledger")
    return ledger if isinstance(ledger, list) else None


# --- writer-side hydrate / finalize (transient legacy-shaped editing) ---------------------

def _split_legacy(ledger: list[dict]) -> tuple[list[dict], list[dict], list[dict]]:
    """Inverse of :func:`_join_legacy`: reconstruct the three legacy arrays from ledger rows.

    A row with a lifecycle ``phase`` yields a candidate (``phase`` renamed back to ``status``,
    the nested ``discovery``/``decision`` dropped); every row's nested ``discovery`` / ``decision``
    (candidate rows AND orphan rows) yields a ``discoveries`` / ``review_decisions`` entry. The
    round trip join→split→join is stable, so finalize re-derives an identical container."""
    cands: list[dict] = []
    discs: list[dict] = []
    decs: list[dict] = []
    for row in ledger:
        if not isinstance(row, dict):
            continue
        if row.get("phase") in _PHASES:
            cand = {k: v for k, v in row.items() if k not in ("phase", "discovery", "decision")}
            cand["status"] = row.get("phase")
            cands.append(cand)
        d = row.get("discovery")
        if isinstance(d, dict):
            discs.append(d)
        dec = row.get("decision")
        if isinstance(dec, dict):
            decs.append(dec)
    return cands, discs, decs


def hydrate_discovery_ledger(spec: dict) -> None:
    """Materialize the three legacy-shaped working arrays the in-engine promotion logic edits
    (``finding_candidates`` / ``discoveries`` / ``review_decisions``), so a **container-only**
    instance (migrated, legacy arrays absent) can still be edited by that logic — the rows are
    projected from the authoritative container.

    When the legacy arrays are already present they are the working arrays and are left untouched
    (bare-id placeholders preserved), so an out-of-band edit to them is honored and folded back into
    the container by :func:`finalize_discovery_ledger`. Transient scaffolding."""
    ledger = spec.get("discovery_ledger")
    if not isinstance(ledger, list):
        return  # old-shape / no container: the legacy arrays ARE the working arrays
    if any(spec.get(k) for k in _LEGACY3):
        return  # legacy working arrays present — authoritative for this edit (honor out-of-band edits)
    cands, discs, decs = _split_legacy(ledger)
    spec["finding_candidates"] = cands
    spec["discoveries"] = discs
    spec["review_decisions"] = decs


def finalize_discovery_ledger(spec: dict) -> list[dict] | None:
    """Phase-F persist step: rebuild the ``discovery_ledger`` container (the representation the
    readers — closure states, release gates — consume) from the (edited) legacy working arrays, so
    a reader always sees the current rows. The three legacy arrays are RETAINED on disk as a
    **schema-deprecated shadow** for the remaining un-migrated readers (dropping them is the
    deferred migration). A spec with no discovery data stays clean. Mutates ``spec``; returns the
    rows (or ``None``)."""
    if any(spec.get(k) for k in _LEGACY3) or isinstance(spec.get("discovery_ledger"), list):
        spec["discovery_ledger"] = _join_legacy(spec)
        return spec["discovery_ledger"]
    return None
