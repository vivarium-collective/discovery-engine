"""P3 — numeric-sanity under an estimand label.

A1.3 validates the estimand LABEL + necessity-support but never re-derives the NUMBER,
so a wrong value under a correct label passes. P3 recomputes what is cleanly
run-derivable (incremental_effect from the ablation run; a share only when the finding
declares component+total) and flags a material disagreement. Skips when not
recomputable (back-compat, no false flag)."""
from pathlib import Path

from discovery_engine.study.estimand import validate_finding_numeric_sanity
from discovery_engine.reporting.linter.checks_findings import _check_finding_numeric_sanity
from discovery_engine.reporting.linter.context import _LintContext

_RUNS = [{"name": "wt", "canonical": True, "outcomes": {"total_B": 2.041}},
         {"name": "x_deleted", "outcomes": {"total_B": 0.786}}]  # incremental = 0.615


# -- incremental_effect recomputed from the ablation run --------------------

def test_wrong_incremental_value_flagged():
    f = {"id": "f", "evidence": {"estimand": "incremental_effect", "observed": 0.40,
                                 "readout": "total_B"}}
    msgs = validate_finding_numeric_sanity(f, _RUNS)
    assert msgs and "numeric mismatch" in msgs[0] and "0.614" in msgs[0]  # recomputed 0.6149


def test_correct_incremental_value_passes():
    f = {"id": "f", "evidence": {"estimand": "incremental_effect", "observed": 0.615,
                                 "readout": "total_B"}}
    assert validate_finding_numeric_sanity(f, _RUNS) == []


# -- share recomputed only when component+total are declared ----------------

def test_wrong_share_with_declared_component_flagged():
    f = {"id": "f", "evidence": {"estimand": "flux_attribution", "observed": 0.90,
                                 "component": 1.036, "total": 2.041}}  # true share 0.508
    assert validate_finding_numeric_sanity(f, [])


def test_correct_share_with_declared_component_passes():
    f = {"id": "f", "evidence": {"estimand": "flux_attribution", "observed": 0.508,
                                 "component": 1.036, "total": 2.041}}
    assert validate_finding_numeric_sanity(f, []) == []


# -- back-compat / scope (skip = no false flag) -----------------------------

def test_incremental_without_ablation_run_skips():
    f = {"id": "f", "evidence": {"estimand": "incremental_effect", "observed": 0.40,
                                 "readout": "total_B"}}
    assert validate_finding_numeric_sanity(f, [_RUNS[0]]) == []


def test_share_without_declared_component_skips():
    f = {"id": "f", "evidence": {"estimand": "flux_attribution", "observed": 0.90}}
    assert validate_finding_numeric_sanity(f, _RUNS) == []


def test_untyped_or_nonnumeric_skips():
    assert validate_finding_numeric_sanity({"evidence": {"observed": 0.9}}, _RUNS) == []
    assert validate_finding_numeric_sanity(
        {"evidence": {"estimand": "incremental_effect"}}, _RUNS) == []  # no observed


def test_within_tolerance_passes():
    f = {"id": "f", "evidence": {"estimand": "incremental_effect", "observed": 0.70,
                                 "readout": "total_B"}}  # 0.70 vs 0.615 = 0.085 <= 0.1
    assert validate_finding_numeric_sanity(f, _RUNS) == []


# -- linter check: level + strict + wiring ----------------------------------

def _ctx(spec, strict=False):
    return _LintContext(ws_root=Path("/x"), slug="s", spec=spec, strict=strict)


def test_check_warns_then_errors_under_strict():
    spec = {"name": "s", "runs": _RUNS, "findings": [
        {"id": "f1", "evidence": {"estimand": "incremental_effect", "observed": 0.40,
                                  "readout": "total_B"}}]}
    ctx = _ctx(spec)
    _check_finding_numeric_sanity(ctx)
    hits = [f for f in ctx.findings if f.check == "finding_estimand_numeric_mismatch"]
    assert len(hits) == 1 and hits[0].level == "warning"
    ctx_s = _ctx(spec, strict=True)
    _check_finding_numeric_sanity(ctx_s)
    assert [f for f in ctx_s.findings if f.check == "finding_estimand_numeric_mismatch"][0].level == "error"


def test_registered():
    from discovery_engine.reporting.linter.engine import CHECKS, _CHECK_FUNCTIONS
    assert "finding_estimand_numeric_mismatch" in CHECKS
    assert _check_finding_numeric_sanity in _CHECK_FUNCTIONS
