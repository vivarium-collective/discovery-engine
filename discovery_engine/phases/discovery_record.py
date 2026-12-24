"""FR-08.02 — a Discovery record on a verdict flip (PR 5).

Passing a gate is not a discovery. A *scientific* discovery is a claim verdict that
FLIPS to a settled outcome on VERIFIED evidence: a claim newly established
(``supported``) or overturned (``contested``). This module diffs the persisted
evaluation snapshot against the freshly computed one via :func:`_verdict_flips`.

Pure. The cycle records each flip as a **FindingCandidate**
(:func:`detect_finding_candidates`) — an evidence fact carrying the claim, its
``evidence_refs`` and ``counterevidence`` but no novelty claim. A candidate becomes a
first-class ``Discovery`` only through a *reviewed* promotion
(:func:`promote_finding_candidate`, wired to ``discover review-findings``), which attaches
a novelty/significance assessment. ``persist_cycle`` appends the candidates to the
``discovery_ledger`` container (idempotent by content id); nothing writes a Discovery
directly from a flip.
"""
from __future__ import annotations

import datetime as _dt
import hashlib

from discovery_engine.phases.evaluation import CONTESTED, SUPPORTED
from discovery_engine.phases.evidence_integrity import VERIFIED

# A flip TO one of these settled verdicts, on verified evidence, is a discovery.
# `provisionally-supported` (unverified), `unresolved` and `gated` are not.
_DISCOVERY_VERDICTS = (SUPPORTED, CONTESTED)

_REFUTING = {"contradicts", "refutes", "refuted", "contradicted"}


def _now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")


def _novelty_text(to_verdict: str) -> str:
    return ("claim overturned on verified counterevidence" if to_verdict == CONTESTED
            else "claim newly established on verified evidence")


def _discovery_id(study: str, to_verdict: str, fingerprint: str | None) -> str:
    h = hashlib.sha1(f"{study}|{to_verdict}|{fingerprint or ''}".encode()).hexdigest()[:12]
    return f"disc:{study}:{h}"


def _counterevidence(study_spec: dict | None) -> list[dict]:
    """The refuting findings behind a ``contested`` flip (statement + observed value)."""
    out: list[dict] = []
    for f in (study_spec or {}).get("findings") or []:
        if isinstance(f, dict) and str(f.get("status") or "").strip().lower() in _REFUTING:
            out.append({"finding": f.get("id"), "statement": f.get("statement"),
                        "observed": (f.get("evidence") or {}).get("observed")})
    return out


def _evidence_refs(study_spec: dict | None) -> list[str]:
    """Finding ids + graded-run ids backing the verdict."""
    refs: list[str] = []
    for f in (study_spec or {}).get("findings") or []:
        if isinstance(f, dict) and f.get("id"):
            refs.append(f"finding:{f['id']}")
    for r in (study_spec or {}).get("runs") or []:
        if isinstance(r, dict) and r.get("computed_outcomes") and r.get("run_id"):
            refs.append(f"run:{r['run_id']}")
    return refs


def _verdict_flips(prev_snapshot: dict | None, new_snapshot: dict | None):
    """Yield ``(slug, from_verdict, to_verdict)`` for every study whose claim verdict
    FLIPPED to a settled outcome (``supported``/``contested``) on VERIFIED evidence.

    A flip to ``unresolved``/``gated``/``provisionally-supported``, a settled verdict on
    evidence that is not ``verified`` (passing a gate), or a verdict that did not change,
    is not yielded. Pure. The single source of truth for "what moved this cycle" — both
    the FindingCandidate detector and the (back-compat) Discovery detector build on it."""
    prev_by = (prev_snapshot or {}).get("by_study") or {}
    new_by = (new_snapshot or {}).get("by_study") or {}
    for slug, nb in sorted(new_by.items()):
        if not isinstance(nb, dict):
            continue
        to_v = nb.get("status")
        if to_v not in _DISCOVERY_VERDICTS:
            continue
        if nb.get("evidence") != VERIFIED:          # passing a gate != a settled result
            continue
        from_v = (prev_by.get(slug) or {}).get("status")
        if from_v == to_v:                          # no flip
            continue
        yield slug, from_v, to_v


# ---------------------------------------------------------------------------
# FindingCandidate → (reviewed) → Discovery
#
# A verified verdict flip is an evidence fact, not yet a Discovery. The cycle records
# it as a FindingCandidate (what the evidence now supports/contests, with its refs and
# counterevidence). A Discovery is minted only by a *reviewed* promotion that attaches a
# DiscoveryAssessment (novelty / significance / validation / decision) — deterministic
# first-pass by the engine, overridable by a human or the DiscoveryAgent. Nothing writes
# a Discovery directly from a flip.
# ---------------------------------------------------------------------------

CANDIDATE = "candidate"
PROMOTED = "promoted"
HELD = "held"
_NOVELTY_ESTABLISHED = "established"
_NOVELTY_OVERTURNED = "overturned"
_NOVELTY_REDUNDANT = "redundant"
_NOVELTY_INADMISSIBLE = "inadmissible"


def _promotion_defense(candidate: dict) -> str | None:
    """Promotion defense (Master Blueprint Increment 1, Step 4): a verdict-flip candidate may be
    stamped a verified Discovery only on admissible evidence. Returns a hold-reason, or ``None``
    when the candidate is admissible. Conservatively HOLD rather than promote an uncertain one.

    Guards, in order: (1) a verified validation status — a provisional/unverified candidate is never
    promoted; (2) a valid scoped before/after delta — a real settled verdict that actually changed;
    (3) nonempty admissible evidence refs. The real detector only emits verified-with-evidence
    candidates (``_verdict_flips`` requires VERIFIED evidence), so this fires only on an uncertain
    candidate arriving from an agent/external path — exactly where the defense is needed."""
    if candidate.get("validation_status") != "verified":
        return (f"evidence is {candidate.get('validation_status') or 'unverified'!r}, not verified — "
                "held pending a verified comparable assessment")
    to_v = candidate.get("to_verdict")
    if to_v not in _DISCOVERY_VERDICTS or candidate.get("from_verdict") == to_v:
        return "no valid before/after verdict delta — nothing settled changed"
    if not (candidate.get("evidence_refs") or []):
        return "no admissible evidence refs — cannot stamp a verified discovery without evidence"
    return None


def _candidate_id(study: str, to_verdict: str, fingerprint: str | None) -> str:
    h = hashlib.sha1(f"{study}|{to_verdict}|{fingerprint or ''}".encode()).hexdigest()[:12]
    return f"fc:{study}:{h}"


def build_finding_candidate(study: str, from_verdict, to_verdict: str, study_spec: dict | None,
                            *, fingerprint: str | None, at: str | None = None) -> dict:
    """One FindingCandidate for a verified verdict flip. Pure. Carries the evidence the
    flip rests on (claim, evidence_refs, counterevidence) but makes NO novelty claim —
    that is the reviewer's job (:func:`assess_finding_candidate`)."""
    claim = (study_spec or {}).get("claim") or (study_spec or {}).get("question") or study
    cand = {
        "id": _candidate_id(study, to_verdict, fingerprint),
        "kind": "finding_candidate",
        "study": study,
        "from_verdict": from_verdict,
        "to_verdict": to_verdict,
        "claim": str(claim)[:400],
        "validation_status": "verified",
        "evidence_refs": _evidence_refs(study_spec),
        "counterevidence": _counterevidence(study_spec) if to_verdict == CONTESTED else [],
        "fingerprint": fingerprint,
        "status": CANDIDATE,
        "at": at or _now(),
    }
    # §4: carry the claim's declared required mechanisms (opt-in), so the reviewed promotion can
    # gate on model adequacy — a candidate whose claim overreaches is not minted as a Discovery.
    requires = (study_spec or {}).get("requires")
    if requires:
        cand["requires"] = [str(m) for m in requires]
    return cand


def detect_finding_candidates(prev_snapshot: dict | None, new_snapshot: dict | None,
                              studies: dict | None, *, fingerprint: str | None = None) -> list[dict]:
    """FindingCandidates for every verified verdict flip since ``prev_snapshot``. Pure.
    This is the cycle's discovery-side output; promotion to a Discovery is a separate,
    reviewed step."""
    fp = fingerprint if fingerprint is not None else (new_snapshot or {}).get("fingerprint")
    return [build_finding_candidate(slug, from_v, to_v, (studies or {}).get(slug), fingerprint=fp)
            for slug, from_v, to_v in _verdict_flips(prev_snapshot, new_snapshot)]


def assess_finding_candidate(candidate: dict, existing_discoveries=None, *,
                             reviewer: str = "engine", at: str | None = None) -> dict:
    """A deterministic first-pass DiscoveryAssessment over a candidate. Pure.

    Novelty is ``redundant`` (→ hold) when a Discovery already stands for this study's
    flip to the same verdict; otherwise ``established`` (supported) / ``overturned``
    (contested) → promote. ``significance`` and ``external_validity`` are deterministic
    placeholders a human or the DiscoveryAgent can sharpen before promotion."""
    if candidate.get("change_kind") == "hypothesis_discriminated":
        return _assess_discrimination(candidate, existing_discoveries, reviewer=reviewer, at=at)
    inadmissible = _promotion_defense(candidate)
    if inadmissible:
        return {
            "novelty": _NOVELTY_INADMISSIBLE,
            "significance": "unverified",
            "external_validity": "single-investigation",
            "review_decision": "hold",
            "reviewed_by": reviewer,
            "rationale": inadmissible,
            "at": at or _now(),
        }
    study, to_v = candidate.get("study"), candidate.get("to_verdict")
    already = any(isinstance(d, dict) and d.get("study") == study and d.get("to_verdict") == to_v
                  for d in (existing_discoveries or []))
    if already:
        novelty, decision, why = _NOVELTY_REDUNDANT, "hold", "a Discovery already records this verdict flip"
    else:
        novelty = _NOVELTY_OVERTURNED if to_v == CONTESTED else _NOVELTY_ESTABLISHED
        decision, why = "promote", "a settled verdict change on verified evidence, not previously recorded"
    return {
        "novelty": novelty,
        "significance": "settled-verdict-change",      # deterministic placeholder
        "external_validity": "single-investigation",   # deterministic placeholder
        "review_decision": decision,                   # promote | hold
        "reviewed_by": reviewer,
        "rationale": why,
        "at": at or _now(),
    }


def _discrimination_discovery_id(study: str, after_favored: str, fingerprint: str | None) -> str:
    h = hashlib.sha1(f"{study}|hypothesis_discriminated|{after_favored}|{fingerprint or ''}"
                     .encode()).hexdigest()[:12]
    return f"disc:{study}:{h}"


def _assess_discrimination(candidate: dict, existing_discoveries=None, *,
                           reviewer: str = "engine", at: str | None = None) -> dict:
    """A deterministic first-pass assessment for a ``hypothesis_discriminated`` candidate.
    Novelty is ``redundant`` (→ hold) when a Discovery already records this study's
    discrimination to the same favored hypothesis; otherwise ``discriminated`` → promote. The
    judgment is explicitly a scoped preference, never a proof-of-mechanism."""
    study = candidate.get("study")
    after = ((candidate.get("change") or {}).get("after") or {}).get("favored")
    already = any(isinstance(d, dict) and d.get("study") == study
                  and d.get("change_kind") == "hypothesis_discriminated"
                  and ((d.get("change") or {}).get("after") or {}).get("favored") == after
                  for d in (existing_discoveries or []))
    if already:
        novelty, decision, why = (_NOVELTY_REDUNDANT, "hold",
                                  "a Discovery already records this hypothesis discrimination")
    else:
        novelty, decision, why = ("discriminated", "promote",
                                  "competing hypotheses distinguished on new comparable evidence")
    return {
        "novelty": novelty,
        "significance": "hypothesis-discriminated",
        "external_validity": "single-investigation",
        "review_decision": decision,
        "reviewed_by": reviewer,
        "rationale": why,
        "at": at or _now(),
    }


def _promote_discrimination(candidate: dict, assessment: dict, *, at: str | None = None) -> dict:
    study = candidate["study"]
    after = ((candidate.get("change") or {}).get("after") or {}).get("favored")
    return {
        "id": _discrimination_discovery_id(study, str(after), candidate.get("fingerprint")),
        "study": study,
        "change_kind": "hypothesis_discriminated",
        "scope": candidate.get("claim"),
        "change": candidate.get("change"),
        "hypothesis_refs": candidate.get("hypothesis_refs") or [],
        "evidence_refs": candidate.get("evidence_refs") or [],
        "basis": candidate.get("basis"),
        "novelty": "competing hypotheses distinguished on new evidence (a scoped preference, not proof)",
        "co_changes": candidate.get("co_changes") or [],
        "fingerprint": candidate.get("fingerprint"),
        "finding_candidate_id": candidate.get("id"),
        "assessment": assessment,
        "schema": "reviewed-0.6",
        "at": at or _now(),
    }


def promote_finding_candidate(candidate: dict, assessment: dict, *, at: str | None = None) -> dict:
    """Build the Discovery a reviewed candidate promotion yields. Pure. The Discovery
    carries its ``assessment`` and links back to the ``finding_candidate_id`` it came
    from; its id is content-addressed (:func:`_discovery_id`) so re-promotion is idempotent."""
    if candidate.get("change_kind") == "hypothesis_discriminated":
        return _promote_discrimination(candidate, assessment, at=at)
    study, to_v = candidate["study"], candidate["to_verdict"]
    return {
        "id": _discovery_id(study, to_v, candidate.get("fingerprint")),
        "study": study,
        "from_verdict": candidate.get("from_verdict"),
        "to_verdict": to_v,
        "scope": candidate.get("claim"),
        "novelty": _novelty_text(to_v),
        "counterevidence": candidate.get("counterevidence") or [],
        "evidence_refs": candidate.get("evidence_refs") or [],
        "fingerprint": candidate.get("fingerprint"),
        "finding_candidate_id": candidate.get("id"),
        "assessment": assessment,
        "schema": "reviewed-0.6",
        "at": at or _now(),
    }
