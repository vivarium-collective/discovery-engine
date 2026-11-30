"""P2 — require typed findings (close the activation gap).

A1.2/A1.3/A1.4/P1 all fire only on DECLARED fields, so a necessity/contribution/
superiority claim written in prose with no ``claim_kind`` / ``evidence.estimand``
slips every guard. This check flags such an untyped claim (warning; error under
``--strict``), so the typed guards actually bind on real records. A descriptive
finding with no such claim never fires, so existing studies are nudged, not broken.
"""
from pathlib import Path

from discovery_engine.study.estimand import validate_finding_typing
from discovery_engine.reporting.linter.checks_findings import _check_finding_untyped_claim
from discovery_engine.reporting.linter.context import _LintContext


# -- the helper -------------------------------------------------------------

def test_necessity_claim_untyped_flagged():
    assert validate_finding_typing({"statement": "M is necessary for B."})


def test_contribution_claim_untyped_flagged():
    assert validate_finding_typing({"statement": "The X-route contributes ~51% of B production."})


def test_superiority_claim_untyped_flagged():
    assert validate_finding_typing({"statement": "Strain B is competitively superior."})


def test_typed_via_claim_kind_passes():
    assert validate_finding_typing({"statement": "M is necessary for B.", "claim_kind": "necessity"}) == []


def test_typed_via_estimand_passes():
    assert validate_finding_typing(
        {"statement": "X-route contributes.", "evidence": {"estimand": "flux_attribution"}}) == []


def test_descriptive_finding_without_claim_passes():
    assert validate_finding_typing(
        {"statement": "Butyrate reached 8.4 mM, within the expected band."}) == []


def test_incidental_required_word_does_not_fire():
    # "required" without a copula + "for <outcome>" construction is methods prose
    assert validate_finding_typing(
        {"statement": "The simulation required 48 h to reach steady state."}) == []


# -- precision: analyst's realistic incidental-prose false positives (must NOT fire) --

_INCIDENTAL_PROSE = [
    "Sufficient biomass accumulated by 24 h.",
    "The necessary controls were included in every run.",
    "Cells were grown in essential medium at 37 C.",
    "Author contribution: all authors reviewed the manuscript.",
    "The lab responsible for the assay reported the values.",
    "This accounts for the observed lag in the growth curve.",
    "A sufficient number of replicates (n=6) were performed.",
    "It is essential to note the single-seed caveat.",
]


def test_incidental_prose_does_not_false_positive():
    for s in _INCIDENTAL_PROSE:
        assert validate_finding_typing({"statement": s}) == [], f"false positive on: {s!r}"


# -- recall: genuine claims by construction (must fire when untyped) --------

_CLAIM_PROSE = [
    "M is necessary for B.",
    "M is essential for butyrate formation.",
    "The X-route contributes ~51% of B production.",
    "The acetate route is responsible for 61% of the stimulation.",
    "Strain B is competitively superior.",
    "F. prausnitzii outcompetes B. adolescentis on glucose.",
]


def test_genuine_claims_fire_when_untyped():
    for s in _CLAIM_PROSE:
        assert validate_finding_typing({"statement": s}), f"missed claim: {s!r}"


# -- the linter check (level + strict promotion) ----------------------------

def _ctx(spec, strict=False):
    return _LintContext(ws_root=Path("/x"), slug="s", spec=spec, strict=strict)


def test_check_warns_by_default_and_errors_under_strict():
    spec = {"name": "s", "findings": [{"id": "f1", "statement": "M is necessary for B."}]}
    ctx = _ctx(spec)
    _check_finding_untyped_claim(ctx)
    hits = [f for f in ctx.findings if f.check == "finding_untyped_claim"]
    assert len(hits) == 1 and hits[0].level == "warning"

    ctx_s = _ctx(spec, strict=True)
    _check_finding_untyped_claim(ctx_s)
    hits_s = [f for f in ctx_s.findings if f.check == "finding_untyped_claim"]
    assert len(hits_s) == 1 and hits_s[0].level == "error"


def test_check_silent_on_typed_and_descriptive():
    spec = {"name": "s", "findings": [
        {"id": "typed", "statement": "M is necessary.", "claim_kind": "necessity"},
        {"id": "desc", "statement": "Butyrate reached 8.4 mM within band."},
    ]}
    ctx = _ctx(spec)
    _check_finding_untyped_claim(ctx)
    assert not [f for f in ctx.findings if f.check == "finding_untyped_claim"]


def test_registered():
    from discovery_engine.reporting.linter.engine import CHECKS, _CHECK_FUNCTIONS
    assert "finding_untyped_claim" in CHECKS
    assert _check_finding_untyped_claim in _CHECK_FUNCTIONS
