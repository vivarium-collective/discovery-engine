"""A1.3 — quantitative interpretation (estimands).

The three contribution estimands (total_fraction / incremental_effect /
flux_attribution) are distinct quantities and must never be conflated, and a
necessity claim must be explicitly supported — a contribution estimand (even a
large one, with a residual) shows contribution, not necessity.
"""
from __future__ import annotations

from pathlib import Path

from discovery_engine.study.estimand import (
    ALL_ESTIMANDS,
    CONTRIBUTION_ESTIMANDS,
    estimands_comparable,
    finding_estimand,
    validate_finding_estimand,
)


# ── vocabulary + comparability ───────────────────────────────────────────────

def test_estimands_are_distinct():
    assert CONTRIBUTION_ESTIMANDS == {"total_fraction", "incremental_effect", "flux_attribution"}
    assert "necessity" in ALL_ESTIMANDS and "necessity" not in CONTRIBUTION_ESTIMANDS


def test_estimands_comparable_only_when_identical():
    # S3 ablation vs S6 flux — different estimands, NOT comparable
    assert estimands_comparable("incremental_effect", "flux_attribution") is False
    assert estimands_comparable("total_fraction", "incremental_effect") is False
    assert estimands_comparable("flux_attribution", "flux_attribution") is True
    # undeclared is not comparable to a declared estimand
    assert estimands_comparable(None, "total_fraction") is False


def test_finding_estimand_reads_evidence():
    assert finding_estimand({"evidence": {"estimand": "flux_attribution"}}) == "flux_attribution"
    assert finding_estimand({"evidence": {}}) is None
    assert finding_estimand({}) is None


# ── validation ───────────────────────────────────────────────────────────────

def test_unknown_estimand_rejected():
    issues = validate_finding_estimand({"evidence": {"estimand": "handwave"}})
    assert any("unknown estimand" in i for i in issues)


def test_valid_contribution_estimand_ok():
    assert validate_finding_estimand(
        {"evidence": {"estimand": "total_fraction", "observed": 0.44}}) == []


def test_necessity_claim_without_support_rejected():
    # ablation shows ~63% contribution with a residual — claims necessity → rejected
    issues = validate_finding_estimand({
        "claim_kind": "necessity",
        "evidence": {"estimand": "incremental_effect", "observed": 0.63, "residual": 2.2},
    })
    assert any("unsupported necessity claim" in i for i in issues)
    assert any("residual 2.2" in i for i in issues)
    assert any("contribution estimand" in i for i in issues)


def test_necessity_claim_with_support_ok():
    # necessity is allowed only when the outcome reaches ~0 without the factor
    assert validate_finding_estimand({
        "claim_kind": "necessity",
        "evidence": {"estimand": "necessity", "necessity_support": True, "residual": 0.0},
    }) == []


def test_estimand_necessity_via_estimand_field_also_guarded():
    issues = validate_finding_estimand({"evidence": {"estimand": "necessity"}})
    assert any("unsupported necessity claim" in i for i in issues)


# ── linter integration ───────────────────────────────────────────────────────

def test_linter_flags_unsound_estimand():
    from discovery_engine.reporting.linter.checks_findings import _check_finding_estimand
    from discovery_engine.reporting.linter.context import _LintContext

    spec = {"findings": [
        {"id": "f-ok", "evidence": {"estimand": "flux_attribution", "observed": 0.51}},
        {"id": "f-bad", "claim_kind": "necessity",
         "evidence": {"estimand": "total_fraction", "observed": 0.44, "residual": 2.2}},
    ]}
    ctx = _LintContext(ws_root=Path("/x"), slug="s", spec=spec)
    _check_finding_estimand(ctx)
    checks = [f.check for f in ctx.findings]
    assert checks.count("finding_estimand_unsound") == 1
    bad = next(f for f in ctx.findings if f.check == "finding_estimand_unsound")
    assert bad.level == "error" and "f-bad" in bad.message


def test_estimand_check_registered():
    from discovery_engine.reporting.linter.engine import CHECKS, _CHECK_FUNCTIONS
    from discovery_engine.reporting.linter.checks_findings import _check_finding_estimand
    assert "finding_estimand_unsound" in CHECKS
    assert _check_finding_estimand in _CHECK_FUNCTIONS
