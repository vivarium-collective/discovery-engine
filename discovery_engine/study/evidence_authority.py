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
