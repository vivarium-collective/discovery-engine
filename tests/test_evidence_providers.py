"""Round-3 P0 — generalized evidence providers: typed sources, compatibility gate,
and the generalized evidence authority. The A1.4 guard (validate_evidence_authority)
must remain unchanged."""
from discovery_engine.study import evidence_authority as ea
from discovery_engine.study import evidence_compat as ec
from discovery_engine.study import evidence_source as es


# --- typed evidence source: inference + declared + anti-masquerade cap ---

def test_source_inferred_simulation_from_run_backing():
    f = {"evidence": {"from_test": "t1"}}
    src = es.evidence_source(f)
    assert src["kind"] == es.SIMULATION and src["authority"] == "measured"


def test_source_inferred_literature_from_anchor():
    f = {"calibration_anchor": {"literature_target": 0.5}}
    assert es.evidence_source(f)["kind"] == es.LITERATURE


def test_source_declared_is_respected():
    f = {"evidence": {"source": {"kind": "empirical", "authority": "measured"}}}
    src = es.evidence_source(f)
    assert src["kind"] == "empirical" and src["authority"] == "measured"


def test_literature_cannot_reach_measured_anti_masquerade():
    f = {"evidence": {"source": {"kind": "literature", "authority": "measured"}}}
    # the accessor caps it to the max a literature source may claim.
    assert es.evidence_source(f)["authority"] == "reported"
    assert es.source_authority(f) == "reported"


# --- compatibility gate ---

def test_compat_undeclared_is_compatible():
    ok, why = ec.evidence_compatible({}, {})
    assert ok and why == ""


def test_compat_quantity_mismatch_rejected():
    ok, why = ec.evidence_compatible({"quantity": "butyrate_flux"}, {"quantity": "growth_rate"})
    assert not ok and "quantity" in why


def test_compat_context_mismatch_rejected():
    ok, why = ec.evidence_compatible(
        {"context": {"carbon_source": "glucose"}},
        {"context": {"carbon_source": "FOS"}})
    assert not ok and "carbon_source" in why


def test_compat_disjoint_context_keys_ok():
    ok, _ = ec.evidence_compatible({"context": {"pH": 7}}, {"context": {"carbon_source": "FOS"}})
    assert ok  # no shared key disagrees


# --- generalized authority: empirical admitted without runs.db; compat enforced ---

def test_empirical_evidence_admitted_without_a_run():
    f = {"evidence": {"source": {"kind": "empirical", "authority": "measured",
                                 "measurement_semantics": {"quantity": "butyrate", "context": {"carbon_source": "FOS"}}}}}
    assert ea.admissible_compatible_evidence(f) is True
    # compatible claim context → still admitted
    assert ea.admissible_compatible_evidence(f, {"quantity": "butyrate", "context": {"carbon_source": "FOS"}}) is True


def test_admissible_rejected_on_incompatible_context():
    f = {"evidence": {"source": {"kind": "empirical", "authority": "measured",
                                 "measurement_semantics": {"context": {"carbon_source": "FOS"}}}}}
    assert ea.admissible_compatible_evidence(f, {"context": {"carbon_source": "glucose"}}) is False


def test_validate_source_flags_authored_authority_overclaim():
    f = {"evidence": {"source": {"kind": "literature", "authority": "measured"}}}
    issues = ea.validate_evidence_source(f)
    assert any("exceeds what a 'literature'" in i for i in issues)


def test_validate_source_flags_incompatible_validation():
    f = {"status": "confirms",
         "evidence": {"source": {"kind": "empirical",
                                 "measurement_semantics": {"context": {"carbon_source": "FOS"}}}}}
    issues = ea.validate_evidence_source(f, {"context": {"carbon_source": "glucose"}})
    assert any("incompatible" in i for i in issues)


# --- A1.4 unchanged (the existing guard + its behavior) ---

def test_a14_unchanged_overclaim_still_flagged():
    f = {"status": "confirms"}  # claims validation, no empirical anchor
    assert ea.validate_evidence_authority(f)  # still flags


def test_a14_unchanged_with_anchor_clean():
    f = {"status": "confirms", "calibration_anchor": {"literature_target": 0.5}}
    assert ea.validate_evidence_authority(f) == []


# --- linter wiring: the anti-masquerade check fires + is registered ---

def _ctx(spec):
    from pathlib import Path
    from discovery_engine.reporting.linter.context import _LintContext
    return _LintContext(ws_root=Path("/x"), slug="s", spec=spec, strict=False)


def test_linter_flags_authority_overclaim():
    from discovery_engine.reporting.linter.checks_findings import _check_finding_evidence_source
    spec = {"name": "s", "findings": [
        {"id": "f1", "evidence": {"source": {"kind": "literature", "authority": "measured"}}}]}
    ctx = _ctx(spec)
    _check_finding_evidence_source(ctx)
    hits = [f for f in ctx.findings if f.check == "finding_evidence_source_unsound"]
    assert len(hits) == 1 and hits[0].level == "error"


def test_linter_clean_source_no_hit():
    from discovery_engine.reporting.linter.checks_findings import _check_finding_evidence_source
    spec = {"name": "s", "findings": [
        {"id": "f1", "evidence": {"source": {"kind": "literature", "authority": "reported"}}}]}
    ctx = _ctx(spec)
    _check_finding_evidence_source(ctx)
    assert [f for f in ctx.findings if f.check == "finding_evidence_source_unsound"] == []


def test_evidence_source_check_registered():
    from discovery_engine.reporting.linter.engine import CHECKS, _CHECK_FUNCTIONS
    from discovery_engine.reporting.linter.checks_findings import _check_finding_evidence_source
    assert "finding_evidence_source_unsound" in CHECKS
    assert _check_finding_evidence_source in _CHECK_FUNCTIONS
