"""DiscoveryCandidate — a traceable scientific knowledge change (ADR-0002 A8, review §10).

A discovery is not merely a changed verdict, nor a different value in an evaluation snapshot.
It is a scientifically meaningful, evidence-backed change to what is known. The snapshot diff
is only the *detection mechanism*; a DiscoveryCandidate must describe the **epistemic change
and its justification**, and promotion to a reviewed ``Discovery`` is a separate, reviewed
step (nothing here commits one).

Four levels are kept distinct (architectural feedback, 2026-12-23):
  computational state change (a diff)  ->  assessment change (a revised judgment)
  ->  proposed knowledge edit (a candidate, here)  ->  reviewed scientific commitment.

Scope for A8 (approved with amendments): **two** change kinds only —
  * ``claim_revised``          — the existing verified verdict flip, preserved byte-for-byte
                                 (legacy ``finding_candidate`` payload + id, adapted).
  * ``hypothesis_discriminated`` — NEW: competing hypotheses are distinguished (``favored``
                                 moves from ambiguous to a specific hypothesis, or from one to
                                 another) on NEW comparable evidence — a knowledge change that
                                 is *not* a verdict flip. ``favored`` does not mean *proven*.

The remaining kinds (support_revised, hypothesis_refuted, relation_established, …) are
DEFERRED until their evidence/scope semantics are defined; this module mints neither.

This module is pure: deterministic for the same canonical edit, side-effect free, and it
never promotes a Discovery. Detection cannot bypass review.
"""
from __future__ import annotations

import hashlib

# The change kinds A8 actually mints. A drift test pins this to what detection produces; the
# deferred kinds live in the proposal/ADR, not here, so none is minted before its semantics
# (evidence, scope, comparability) are defined.
CHANGE_KINDS = ("claim_revised", "hypothesis_discriminated")

#: ``favored`` sentinel: no single hypothesis is distinguished yet.
AMBIGUOUS = None

#: Why a favored change is admissible as evidence of discrimination (vs a re-grade).
BASIS_NEW_OBSERVATION = "new_observation"
BASIS_REASSESSMENT = "reassessment"      # same evidence, changed method — NOT an empirical discovery


def _dc_id(subject: str, after_favored: str, fingerprint: str | None) -> str:
    """Content-addressed id for a discrimination candidate. Deterministic for the same
    canonical edit (subject + the distinguished hypothesis + the evidence fingerprint), so a
    replay is idempotent. The ``dc:`` prefix never collides with a legacy ``fc:`` verdict id."""
    h = hashlib.sha1(f"{subject}|{after_favored}|{fingerprint or ''}".encode()).hexdigest()[:12]
    return f"dc:{subject}:{h}"


def _versions(snapshot: dict | None) -> tuple:
    v = (snapshot or {}).get("versions") or {}
    return (v.get("grader"), v.get("resolver"))


def _basis_of_change(prev_snapshot: dict | None, new_snapshot: dict | None) -> str | None:
    """Classify WHY the assessment changed, so a methodological re-grade is never minted as a
    new empirical discovery (the non-negotiable distinction).

    * method (grader/resolver version) changed  -> ``reassessment`` — BLOCK as a discovery.
    * measured evidence (``inputs_hash``) changed, same method  -> ``new_observation`` — admit.
    * neither changed  -> ``None`` — nothing new; a deterministic recompute, not a change.
    """
    if _versions(prev_snapshot) != _versions(new_snapshot):
        return BASIS_REASSESSMENT
    prev_h = (prev_snapshot or {}).get("inputs_hash")
    new_h = (new_snapshot or {}).get("inputs_hash")
    if prev_h != new_h:
        return BASIS_NEW_OBSERVATION
    return None


def _hypothesis_refs(study_spec: dict | None) -> list[str]:
    """The registered set of competing hypotheses for the subject — explicit membership, so a
    reader sees the alternatives the preference is scoped against (interpretation guard)."""
    hyps = (study_spec or {}).get("hypotheses") or []
    out = []
    for h in hyps:
        hid = h.get("id") if isinstance(h, dict) else h
        if hid:
            out.append(str(hid))
    return out


def discrimination_guard(subject: str, before_favored, after_favored,
                         study_spec: dict | None, prev_snapshot: dict | None,
                         new_snapshot: dict | None) -> tuple[bool, str]:
    """The semantic guards for a hypothesis-discrimination candidate (review feedback §02).
    Returns ``(admissible, reason)``. A blocked case is returned with an explicit reason, never
    silently dropped — so the caller can surface *why* no discovery was minted.

    Guards:
      * **Subject/scope + membership** — a specific hypothesis is now favored, drawn from a
        registered set of >= 2 competing hypotheses.
      * **Comparability / basis** — the change rests on NEW comparable evidence, not a changed
        grading method (``_basis_of_change``); a re-grade is a reassessment, not a discovery.
      * **Change** — ``favored`` actually moved to a *specific* hypothesis (ambiguous->specific
        or one->another). Losing discrimination (specific->ambiguous) is not a discovery.
    """
    if after_favored in (AMBIGUOUS, "", None):
        return False, "no specific hypothesis is favored after the change"
    if after_favored == before_favored:
        return False, "favored hypothesis is unchanged"
    refs = _hypothesis_refs(study_spec)
    if len(refs) < 2:
        return False, "fewer than two registered competing hypotheses — nothing to discriminate"
    if str(after_favored) not in refs:
        return False, "favored hypothesis is not in the registered hypothesis set"
    basis = _basis_of_change(prev_snapshot, new_snapshot)
    if basis == BASIS_REASSESSMENT:
        return False, "grading method changed — a methodological reassessment, not new evidence"
    if basis is None:
        return False, "no new evidence and no method change — not a knowledge change"
    return True, basis


def build_discrimination_candidate(subject: str, before_favored, after_favored,
                                   study_spec: dict | None, *, basis: str,
                                   scope: str | None = None, fingerprint: str | None = None,
                                   model_versions=None, method=None, at: str | None = None) -> dict:
    """One ``hypothesis_discriminated`` DiscoveryCandidate — a typed payload (not accumulated
    optional verdict fields). Describes the epistemic edit from K to K': the before/after
    favored assessment, the competing hypotheses it distinguishes, and the evidence + method it
    rests on. Carries NO proof claim — favoring is scoped preference under reported uncertainty,
    and the alternatives stay visible. Pure."""
    from discovery_engine.phases.discovery_record import _evidence_refs, _now
    claim = (study_spec or {}).get("claim") or (study_spec or {}).get("question") or subject
    return {
        "id": _dc_id(subject, str(after_favored), fingerprint),
        "kind": "finding_candidate",            # legacy container kind (ledger/schema compat)
        "change_kind": "hypothesis_discriminated",
        "study": subject,
        "subject": subject,
        "scope": scope or (study_spec or {}).get("scope"),
        "claim": str(claim)[:400],
        "change": {"before": {"favored": before_favored},
                   "after": {"favored": after_favored}},
        "hypothesis_refs": _hypothesis_refs(study_spec),
        "evidence_refs": _evidence_refs(study_spec),
        "model_versions": list(model_versions or []),
        "assessment_method": method,
        "basis": basis,                         # new_observation (admitted); never a reassessment
        "interpretation": "scoped preference under uncertainty; favoring is not proof",
        "validation_status": "verified",
        "fingerprint": fingerprint,
        "status": "candidate",
        "review_status": "pending",
        "at": at or _now(),
    }


def detect_hypothesis_discriminations(prev_snapshot: dict | None, new_snapshot: dict | None,
                                      studies: dict | None, *,
                                      fingerprint: str | None = None) -> list[dict]:
    """Candidates for every subject whose ``favored`` hypothesis became distinguished since
    ``prev_snapshot``, on new comparable evidence. Pure, side-effect free, deterministic:
    identical inputs give identical candidates, and no candidate is minted on an irrelevant
    diff (a verdict-only change, a re-grade, or no change). Diffs the snapshots' ``by_study``
    ``favored`` — both snapshots already carry it, so no live recompute is needed."""
    prev_by = (prev_snapshot or {}).get("by_study") or {}
    new_by = (new_snapshot or {}).get("by_study") or {}
    fp = fingerprint if fingerprint is not None else (new_snapshot or {}).get("fingerprint")
    method = (new_snapshot or {}).get("versions", {}).get("resolver")
    out: list[dict] = []
    for slug, new_c in sorted(new_by.items()):
        before = (prev_by.get(slug) or {}).get("favored", AMBIGUOUS)
        after = new_c.get("favored", AMBIGUOUS)
        spec = (studies or {}).get(slug)
        ok, basis = discrimination_guard(slug, before, after, spec, prev_snapshot, new_snapshot)
        if not ok:
            continue
        mv = [new_c.get("model_version")] if new_c.get("model_version") else []
        out.append(build_discrimination_candidate(
            slug, before, after, spec, basis=basis, fingerprint=fp,
            model_versions=mv, method=method))
    return out


def detect_discovery_candidates(prev_snapshot: dict | None, new_snapshot: dict | None,
                                studies: dict | None, *, fingerprint: str | None = None) -> list[dict]:
    """The generalized A8 entry: every traceable knowledge change this cycle — verified verdict
    flips (``claim_revised``, the legacy path, byte-for-byte) PLUS hypothesis discriminations
    (``hypothesis_discriminated``). Co-occurring changes on one subject+fingerprint are LINKED
    (``co_changes``) rather than minted as independent discoveries, so one scientific insight
    is not double-counted. Pure."""
    from discovery_engine.phases.discovery_record import detect_finding_candidates
    claim_revised = detect_finding_candidates(prev_snapshot, new_snapshot, studies,
                                              fingerprint=fingerprint)
    for c in claim_revised:
        c.setdefault("change_kind", "claim_revised")   # additive tag; legacy id/fields unchanged
    discriminated = detect_hypothesis_discriminations(prev_snapshot, new_snapshot, studies,
                                                      fingerprint=fingerprint)
    _link_co_changes(claim_revised + discriminated)
    return claim_revised + discriminated


def successor_admissibility(discovery: dict) -> tuple[bool, str]:
    """Whether an accepted knowledge change may nominate a successor Question (Master Blueprint
    Increment 3, Step 4: harden A8). A candidate is admissible ONLY for a subject-scoped evidence
    change with a valid prior/current comparable pair — never for a cosmetic or source-less edit.
    Returns ``(ok, reason)``; ``reason`` names the inadmissibility. Pure."""
    d = discovery or {}
    if d.get("change_kind") != "hypothesis_discriminated":
        return False, f"change_kind {d.get('change_kind')!r} has no defined successor"
    # an accepted change only: a present validation_status must be verified (absent ⇒ the ledger
    # filter already admitted it — don't re-reject on a missing field).
    if d.get("validation_status") not in (None, "verified"):
        return False, f"validation_status {d.get('validation_status')!r} is not verified"
    # the change must rest on admitted NEW comparable evidence — never a reassessment (an absent
    # basis ⇒ the discrimination_guard already admitted it; don't re-reject on a missing field).
    if d.get("basis") not in (None, "new_observation"):
        return False, f"basis {d.get('basis')!r} is not an admitted new-observation discrimination"
    subject = d.get("subject") or d.get("study")
    if not subject:
        return False, "no subject (study) to scope the successor to"
    change = d.get("change") or {}
    before = (change.get("before") or {}).get("favored")
    after = (change.get("after") or {}).get("favored")
    if not after or after == before:
        return False, "no real prior→current discrimination (after absent or unchanged)"
    return True, ""


def successor_question_from_discovery(discovery: dict) -> dict | None:
    """Expose an ACCEPTED knowledge change to the next scientific operation (the A8
    definition-of-done handoff; review Fig. 1 — Synthesize feeds Question), HARDENED (Increment 3,
    Step 4). A ``hypothesis_discriminated`` discovery nominates a successor question — the favored
    hypothesis is a scoped preference, so the engine asks whether it fully accounts for the
    observations or a residual remains — but ONLY when :func:`successor_admissibility` passes
    (a subject-scoped evidence change with a valid comparable prior/current pair). The generated
    Question is typed as a real ``supported_result`` gap (not an ad-hoc kind) and is validated
    through the SAME schema as every other Question (:func:`question.validate_question`); an
    unvalidatable or inadmissible successor yields ``None``, never a malformed agenda item. Pure."""
    ok, _why = successor_admissibility(discovery)
    if not ok:
        return None
    study = discovery.get("subject") or discovery.get("study")
    favored = ((discovery.get("change") or {}).get("after") or {}).get("favored")
    text = (f"Does {favored} fully account for the observations in {study}, "
            f"or does a residual remain under stronger conditions?")
    qid = "q:" + hashlib.sha1(f"discriminated|{study}|{favored}".encode()).hexdigest()[:12]
    q = {
        "id": qid,
        "question": text,
        "gap_type": "supported_result",          # a real schema gap type — favoring is scoped support
        "target_system": str(study),
        "scope": str(discovery.get("scope") or ""),
        "estimand": "whether the favored hypothesis fully accounts for the observations, "
                    "or a residual remains beyond its established scope",
        "resolution_criterion": "a registered test under stronger/boundary conditions that "
                                "closes the residual or exposes one",
        "motivating_evidence_refs": list(discovery.get("evidence_refs") or []),
        "source_discovery": discovery.get("id"),
        "priority": 33,
        "status": "open",
    }
    # Validate the generated Question (and its carried source refs) through the same schema.
    from discovery_engine.phases.question import validate_question
    try:
        return validate_question(q)
    except ValueError:
        return None


def _link_co_changes(candidates: list[dict]) -> None:
    """Cross-link candidates that share a subject + fingerprint: one insight may revise a claim
    AND discriminate its hypotheses. They stay typed, separate edits, but each records the
    others' ids so a reviewed promotion can group them under one discovery (no duplicates)."""
    by_subject: dict = {}
    for c in candidates:
        by_subject.setdefault((c.get("study"), c.get("fingerprint")), []).append(c)
    for group in by_subject.values():
        if len(group) < 2:
            continue
        ids = [c["id"] for c in group]
        for c in group:
            c["co_changes"] = [i for i in ids if i != c["id"]]
