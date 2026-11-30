"""P2 — require typed findings (close the activation gap), STRUCTURAL trigger.

A1.2/A1.3/A1.4/P1 fire only on DECLARED fields, so an effect/contribution finding with
no ``evidence.estimand`` slips every guard. Prose NLP can't separate a genuine claim
from methods/stats prose ("essential for contamination-free culture", "accounts for
60% of the variance") — it won't converge — so the trigger is STRUCTURAL: a finding
backed by a cross-run comparison (``run_delta`` / ``compare_to``) or carrying a
secondary estimand without a primary, and declaring no estimand. Prose never fires.
"""
from pathlib import Path

from discovery_engine.study.estimand import validate_finding_typing
from discovery_engine.reporting.linter.checks_findings import _check_finding_untyped_claim
from discovery_engine.reporting.linter.context import _LintContext

_RUN_DELTA_TESTS = [{"name": "t_delta", "measure": {"kind": "run_delta"},
                     "given": {"run": "baseline", "compare_to": {"run": "variant"}}}]
_SINGLE_RUN_TESTS = [{"name": "t_single", "measure": {"kind": "generation_average", "path": "xb"}}]


# -- POSITIVE: structured effect/contribution finding, untyped -> fire -------

def test_compare_to_on_evidence_untyped_fires():
    f = {"id": "f", "statement": "The X-route contribution.",
         "evidence": {"compare_to": {"run": "x_deleted"}}}
    assert validate_finding_typing(f)


def test_from_test_run_delta_untyped_fires():
    f = {"id": "f", "statement": "FOS exceeds starch.", "evidence": {"from_test": "t_delta"}}
    assert validate_finding_typing(f, _RUN_DELTA_TESTS)


def test_embedded_run_delta_measure_untyped_fires():
    f = {"id": "f", "evidence": {"measure": {"kind": "run_delta"}}}
    assert validate_finding_typing(f)


def test_secondary_estimand_without_primary_fires():
    f = {"id": "f", "evidence": {"secondary": [{"estimand": "incremental_effect", "observed": 0.6}]}}
    assert validate_finding_typing(f)


# -- NEGATIVE: typed, single-run, or prose-only -> never fire ----------------

def test_already_typed_passes():
    f = {"id": "f", "evidence": {"from_test": "t_delta", "estimand": "incremental_effect"}}
    assert validate_finding_typing(f, _RUN_DELTA_TESTS) == []


def test_single_run_measurement_passes():
    # a plain single-run readout vs a band is a measurement, not a contribution claim
    f = {"id": "f", "statement": "Butyrate reached 8.4 mM within the expected band.",
         "evidence": {"from_test": "t_single", "observed": 8.4}}
    assert validate_finding_typing(f, _SINGLE_RUN_TESTS) == []


def test_prose_only_claim_without_structure_does_not_fire():
    # the whole point of the structural pivot: prose with no structured effect is out of
    # scope (not what the downstream guards act on), so it never fires.
    f = {"id": "f", "statement": "M is necessary for B and strain B is competitively superior."}
    assert validate_finding_typing(f) == []


def test_analyst_incidental_prose_never_fires():
    # the realistic non-claim sentences that broke the prose detector — all have NO
    # structured cross-run signal, so the structural trigger is silent on every one.
    incidental = [
        "Sterile technique is essential for contamination-free culture.",
        "The buffer is essential for maintaining pH.",
        "Replicates are necessary for a reliable estimate.",
        "Incubation was required for 48 h before harvest.",
        "These results contribute to our understanding of the pathway.",
        "The authors are responsible for the final analysis.",
        "The first principal component accounts for 60% of the variance.",
        "A sufficient number of replicates (n=6) were performed.",
    ]
    for s in incidental:
        assert validate_finding_typing({"id": "f", "statement": s}) == [], f"fired on: {s!r}"


# -- linter check: level + strict promotion + wiring ------------------------

def _ctx(spec, strict=False):
    return _LintContext(ws_root=Path("/x"), slug="s", spec=spec, strict=strict)


def test_check_warns_by_default_errors_under_strict():
    spec = {"name": "s", "behavior_tests": _RUN_DELTA_TESTS,
            "findings": [{"id": "f1", "statement": "effect", "evidence": {"from_test": "t_delta"}}]}
    ctx = _ctx(spec)
    _check_finding_untyped_claim(ctx)
    hits = [f for f in ctx.findings if f.check == "finding_untyped_claim"]
    assert len(hits) == 1 and hits[0].level == "warning"

    ctx_s = _ctx(spec, strict=True)
    _check_finding_untyped_claim(ctx_s)
    hits_s = [f for f in ctx_s.findings if f.check == "finding_untyped_claim"]
    assert len(hits_s) == 1 and hits_s[0].level == "error"


def test_check_silent_on_typed_and_single_run():
    spec = {"name": "s", "behavior_tests": _RUN_DELTA_TESTS + _SINGLE_RUN_TESTS, "findings": [
        {"id": "typed", "evidence": {"from_test": "t_delta", "estimand": "incremental_effect"}},
        {"id": "single", "evidence": {"from_test": "t_single", "observed": 8.4}},
        {"id": "prose", "statement": "M is necessary for B."},
    ]}
    ctx = _ctx(spec)
    _check_finding_untyped_claim(ctx)
    assert not [f for f in ctx.findings if f.check == "finding_untyped_claim"]


def test_registered():
    from discovery_engine.reporting.linter.engine import CHECKS, _CHECK_FUNCTIONS
    assert "finding_untyped_claim" in CHECKS
    assert _check_finding_untyped_claim in _CHECK_FUNCTIONS
