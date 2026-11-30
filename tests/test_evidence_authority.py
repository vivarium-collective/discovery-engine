"""A1.4 — evidence authority.

A run-backed prediction cannot be promoted to empirically validated without a
compatible empirical observation. The glucose-coculture prediction (no matching
empirical coculture observation) stays a prediction, not a validated result.
"""
from __future__ import annotations

from pathlib import Path

from discovery_engine.study.evidence_authority import (
    claims_empirical_validation,
    has_empirical_observation,
    validate_evidence_authority,
)


# ── helpers ──────────────────────────────────────────────────────────────────

def _prediction():
    # status 'confirms' but backed only by a run — no empirical anchor
    return {"id": "glucose-coculture", "status": "confirms",
            "evidence": {"from_run": "glucose_coculture", "observed": -0.3}}


def _validated_anchor():
    return {"id": "f", "status": "confirms",
            "evidence": {"from_run": "r", "observed": 0.5},
            "calibration_anchor": {"literature_target": 0.5}}


def _validated_ref():
    return {"id": "f", "status": "confirms",
            "evidence": {"from_run": "r", "expert_reference": {"doc": "rioscovian2015.pdf"}}}


# ── claims / observation detection ───────────────────────────────────────────

def test_claims_empirical_validation():
    assert claims_empirical_validation(_prediction()) is True
    assert claims_empirical_validation({"status": "novel"}) is False
    assert claims_empirical_validation({"status": "partial"}) is False
    assert claims_empirical_validation({"validated": True}) is True
    assert claims_empirical_validation({"evidence": {"authority": "empirically_validated"}}) is True


def test_has_empirical_observation():
    assert has_empirical_observation(_prediction()) is False
    assert has_empirical_observation(_validated_anchor()) is True
    assert has_empirical_observation(_validated_ref()) is True
    assert has_empirical_observation({"expected": {"cites": ["duncan2004"]}}) is True


# ── validation ───────────────────────────────────────────────────────────────

def test_prediction_without_observation_rejected():
    issues = validate_evidence_authority(_prediction())
    assert issues and "stays a prediction" in issues[0]


def test_validated_with_anchor_ok():
    assert validate_evidence_authority(_validated_anchor()) == []


def test_validated_with_expert_reference_ok():
    assert validate_evidence_authority(_validated_ref()) == []


def test_novel_prediction_not_flagged():
    # a prediction that doesn't CLAIM validation (status novel) is fine
    assert validate_evidence_authority(
        {"status": "novel", "evidence": {"from_run": "r"}}) == []


# ── linter integration + scoping ─────────────────────────────────────────────

def test_linter_warns_on_unvalidated_promotion(monkeypatch):
    import discovery_engine.study.verdict as verdict
    from discovery_engine.reporting.linter.checks_findings import _check_finding_unvalidated_promotion
    from discovery_engine.reporting.linter.context import _LintContext

    monkeypatch.setattr(verdict, "study_accepted_on_verdict", lambda spec: False)
    spec = {"findings": [_prediction(), _validated_anchor()]}
    ctx = _LintContext(ws_root=Path("/x"), slug="s", spec=spec)
    _check_finding_unvalidated_promotion(ctx)
    hits = [f for f in ctx.findings if f.check == "finding_unvalidated_promotion"]
    assert len(hits) == 1 and hits[0].level == "warning" and "glucose-coculture" in hits[0].message


def test_linter_errors_on_accepted_study(monkeypatch):
    import discovery_engine.study.verdict as verdict
    from discovery_engine.reporting.linter.checks_findings import _check_finding_unvalidated_promotion
    from discovery_engine.reporting.linter.context import _LintContext

    monkeypatch.setattr(verdict, "study_accepted_on_verdict", lambda spec: True)
    ctx = _LintContext(ws_root=Path("/x"), slug="s", spec={"findings": [_prediction()]})
    _check_finding_unvalidated_promotion(ctx)
    hits = [f for f in ctx.findings if f.check == "finding_unvalidated_promotion"]
    assert len(hits) == 1 and hits[0].level == "error"


def test_evidence_authority_check_registered():
    from discovery_engine.reporting.linter.engine import CHECKS, _CHECK_FUNCTIONS
    from discovery_engine.reporting.linter.checks_findings import _check_finding_unvalidated_promotion
    assert "finding_unvalidated_promotion" in CHECKS
    assert _check_finding_unvalidated_promotion in _CHECK_FUNCTIONS
