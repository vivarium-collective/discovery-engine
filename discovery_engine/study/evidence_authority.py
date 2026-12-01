"""Evidence authority (A1.4).

A model run produces a PREDICTION. Calling it "empirically validated" requires a
compatible EMPIRICAL observation to validate the prediction against — otherwise
it stays a prediction. The motivating case (03 audit): the glucose-coculture
prediction has no matching empirical coculture observation, so it must NOT be
promoted to a validated result; it stays a prediction.

This gates the promotion: a finding that asserts empirical validation
(``status: confirms``, an explicit ``validated`` flag, or
``evidence.authority: empirically_validated``) must carry a real empirical
observation (a ``calibration_anchor.literature_target``, an ``expert_reference``
citing a source, or an ``expected`` block with ``cites``). Without one, the claim
is unsound and the finding stays a prediction.
"""
from __future__ import annotations

#: finding.status values that assert empirical validation (the model matches a
#: real-world expectation), as opposed to a bare prediction / novel result.
VALIDATION_STATUSES = frozenset({"confirms"})


def _evidence(finding: dict) -> dict:
    ev = finding.get("evidence")
    return ev if isinstance(ev, dict) else {}


def has_empirical_observation(finding: dict) -> bool:
    """True when a finding carries a real empirical anchor it can be validated
    against: a ``calibration_anchor.literature_target``, an ``expert_reference``
    that cites a source, or an ``expected`` block carrying ``cites``."""
    if not isinstance(finding, dict):
        return False
    ev = _evidence(finding)
    anchor = finding.get("calibration_anchor") or ev.get("calibration_anchor") or {}
    if isinstance(anchor, dict) and anchor.get("literature_target") is not None:
        return True
    ref = finding.get("expert_reference") or ev.get("expert_reference") or {}
    if isinstance(ref, dict) and (ref.get("doc") or ref.get("quote")):
        return True
    expected = finding.get("expected") or {}
    if isinstance(expected, dict) and expected.get("cites"):
        return True
    return False


def claims_empirical_validation(finding: dict) -> bool:
    """True when a finding asserts it is empirically validated — ``status``
    confirms, an explicit ``validated: true``, or ``evidence.authority`` set to an
    empirical-validated value."""
    if not isinstance(finding, dict):
        return False
    if str(finding.get("status") or "") in VALIDATION_STATUSES:
        return True
    if finding.get("validated") is True:
        return True
    return _evidence(finding).get("authority") in ("empirical", "empirically_validated")


def validate_evidence_authority(finding: dict) -> list[str]:
    """Return evidence-authority issues for one finding (empty = sound).

    A run-backed prediction may not be promoted to empirically validated without a
    compatible empirical observation; without one it stays a prediction.
    """
    if not isinstance(finding, dict):
        return []
    if claims_empirical_validation(finding) and not has_empirical_observation(finding):
        return [
            "a run-backed prediction cannot be promoted to empirically validated without a "
            "compatible empirical observation — it stays a prediction; add a matching "
            "expert_reference or calibration_anchor.literature_target, or set status to a "
            "prediction/novel status rather than 'confirms'"
        ]
    return []


# ---------------------------------------------------------------------------
# Generalized evidence authority (Round-3 P0) — one contract, multiple admissible
# sources. Additive: the A1.4 guard above is unchanged; these build on the typed
# evidence source (``evidence_source.py``) + the compatibility gate
# (``evidence_compat.py``) so empirical / literature observations are first-class
# grounding, never masquerading as runs, and never validating across an
# incompatible context.
# ---------------------------------------------------------------------------

def admissible_compatible_evidence(finding: dict, claim_context: "dict | None" = None) -> bool:
    """True when the finding carries an admissible evidence source that is
    COMPATIBLE with the claim it grounds. Generalizes
    :func:`has_empirical_observation`: a simulation run, an empirical observation,
    or a literature citation all count — provided the evidence's measurement
    semantics do not conflict with ``claim_context`` (quantity / units / context).
    A claim_context of ``None`` skips the compatibility check (grounding presence
    only)."""
    if not isinstance(finding, dict):
        return False
    from discovery_engine.study.evidence_source import evidence_source, measurement_semantics
    src = evidence_source(finding)
    # a source is admissible grounding if it is run-backed OR carries an anchor.
    grounded = _evidence(finding).get("from_test") or _evidence(finding).get("from_run") \
        or has_empirical_observation(finding) \
        or bool((finding.get("provenance") or {}).get("run_ids")) \
        or src.get("kind") in ("empirical", "literature", "simulation") and not src.get("inferred") is True
    # a declared (non-inferred) source is itself the grounding claim.
    if isinstance(_evidence(finding).get("source"), dict):
        grounded = True
    if not grounded:
        return False
    if claim_context is None:
        return True
    from discovery_engine.study.evidence_compat import evidence_compatible
    ok, _ = evidence_compatible(claim_context, measurement_semantics(finding))
    return ok


def validate_evidence_source(finding: dict, claim_context: "dict | None" = None) -> list[str]:
    """Return evidence-SOURCE issues for one finding (empty = sound). Two rules:

    1. **Anti-masquerade** — a source may not claim more authority than its kind
       allows (literature can never be ``measured``). (The typed-source accessor
       already caps this, so this flags an *authored* over-claim before capping.)
    2. **Incompatible validation** — a finding that claims empirical validation
       while its evidence's measurement semantics CONFLICT with the claim context
       is validating across an incompatible condition; it stays a prediction.
    """
    if not isinstance(finding, dict):
        return []
    from discovery_engine.study.evidence_source import (
        AUTHORITY_RANK, MAX_AUTHORITY_BY_KIND, EVIDENCE_KINDS, measurement_semantics,
    )
    issues: list[str] = []
    declared = _evidence(finding).get("source")
    if isinstance(declared, dict) and declared.get("kind") in EVIDENCE_KINDS:
        kind, auth = declared["kind"], declared.get("authority")
        cap = MAX_AUTHORITY_BY_KIND[kind]
        if auth and AUTHORITY_RANK.get(auth, 0) > AUTHORITY_RANK[cap]:
            issues.append(
                f"evidence.source.authority={auth!r} exceeds what a {kind!r} source can claim "
                f"(max {cap!r}); a {kind} source cannot be treated as {auth}")
    if claim_context is not None and claims_empirical_validation(finding):
        from discovery_engine.study.evidence_compat import evidence_compatible
        ok, why = evidence_compatible(claim_context, measurement_semantics(finding))
        if not ok:
            issues.append(
                f"finding claims empirical validation but its evidence is incompatible with the "
                f"claim ({why}) — it validates across an incompatible condition; it stays a prediction")
    return issues
