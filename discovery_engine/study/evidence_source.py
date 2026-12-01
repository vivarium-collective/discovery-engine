"""Typed evidence sources — one evidence-authority contract, multiple admissible
sources (Round-3 P0).

Today a finding's grounding is implicitly a simulation run. This module makes the
SOURCE explicit and typed so empirical observations and a literature register are
first-class evidence — admissible WITHOUT ``runs.db`` and WITHOUT masquerading as
simulation runs — while ``runs.db`` stays authoritative for *simulation*
provenance. Pure; no heavy deps (keeps ``test_core_import_isolation`` green).

A finding's evidence declares (all optional; absent ⇒ inferred, back-compat)::

    evidence:
      source:
        kind: simulation | empirical | literature
        authority: measured | reported | asserted
        provenance: {...}                 # kind-specific
        measurement_semantics:
          quantity: <observable>
          units: <str>
          context: {<condition>: <value>, ...}

When ``source`` is absent the kind is INFERRED from the existing shape: a
run-backed finding ⇒ ``simulation``; a ``calibration_anchor.literature_target`` /
``expert_reference`` / ``expected.cites`` ⇒ ``empirical`` or ``literature``. So
every existing finding keeps a well-defined source with no authoring change.
"""
from __future__ import annotations

#: the admissible evidence kinds.
SIMULATION = "simulation"
EMPIRICAL = "empirical"
LITERATURE = "literature"
EVIDENCE_KINDS = frozenset({SIMULATION, EMPIRICAL, LITERATURE})

#: authority ordering — a claim's grounding strength. ``measured`` (a direct
#: simulation or empirical measurement) outranks ``reported`` (literature) which
#: outranks ``asserted`` (expert judgment). Literature can never reach ``measured``.
AUTHORITY_RANK = {"measured": 3, "reported": 2, "asserted": 1}

#: the strongest authority each kind may claim (the anti-masquerade cap).
MAX_AUTHORITY_BY_KIND = {
    SIMULATION: "measured",
    EMPIRICAL: "measured",
    LITERATURE: "reported",
}


def _evidence(finding: dict) -> dict:
    ev = (finding or {}).get("evidence")
    return ev if isinstance(ev, dict) else {}


def _is_run_backed(finding: dict) -> bool:
    """True when a finding is tied to a simulation run (the classic grounding)."""
    ev = _evidence(finding)
    if ev.get("from_test") or ev.get("from_run") or ev.get("run_id"):
        return True
    prov = (finding or {}).get("provenance") or ev.get("provenance") or {}
    return bool(isinstance(prov, dict) and prov.get("run_ids"))


def _has_literature_anchor(finding: dict) -> bool:
    ev = _evidence(finding)
    anchor = (finding or {}).get("calibration_anchor") or ev.get("calibration_anchor") or {}
    if isinstance(anchor, dict) and anchor.get("literature_target") is not None:
        return True
    ref = (finding or {}).get("expert_reference") or ev.get("expert_reference") or {}
    if isinstance(ref, dict) and (ref.get("doc") or ref.get("quote")):
        return True
    expected = (finding or {}).get("expected") or {}
    return bool(isinstance(expected, dict) and expected.get("cites"))


def evidence_source(finding: dict) -> dict:
    """The typed source for a finding's evidence — authored ``evidence.source`` if
    present, else INFERRED from the finding's shape. Always returns a dict with a
    valid ``kind`` and an ``authority`` capped to what that kind may claim."""
    ev = _evidence(finding)
    declared = ev.get("source")
    if isinstance(declared, dict) and declared.get("kind") in EVIDENCE_KINDS:
        kind = declared["kind"]
        authority = declared.get("authority") or _default_authority(kind)
        src = dict(declared)
    else:
        kind = _infer_kind(finding)
        authority = _default_authority(kind)
        src = {"kind": kind, "inferred": True}
    # anti-masquerade: never let a kind claim more authority than it may.
    cap = MAX_AUTHORITY_BY_KIND[kind]
    if AUTHORITY_RANK.get(authority, 0) > AUTHORITY_RANK[cap]:
        authority = cap
    src["kind"] = kind
    src["authority"] = authority
    return src


def _infer_kind(finding: dict) -> str:
    if _is_run_backed(finding):
        return SIMULATION
    if _has_literature_anchor(finding):
        # a literature_target / expert_reference / cites is a reported source.
        return LITERATURE
    # an observation with no run and no citation is treated as empirical-asserted.
    return EMPIRICAL


def _default_authority(kind: str) -> str:
    return {SIMULATION: "measured", EMPIRICAL: "reported", LITERATURE: "reported"}.get(kind, "asserted")


def source_authority(finding: dict) -> str:
    """The authority level of a finding's evidence source (``measured`` /
    ``reported`` / ``asserted``)."""
    return evidence_source(finding).get("authority", "asserted")


def measurement_semantics(finding: dict) -> dict:
    """The declared measurement semantics (quantity / units / context) of a
    finding's evidence, for the compatibility gate. Empty dict when undeclared."""
    src = evidence_source(finding)
    ms = src.get("measurement_semantics")
    return ms if isinstance(ms, dict) else {}
