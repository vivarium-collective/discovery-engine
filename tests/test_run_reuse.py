"""A1.8 — shared runs and evidence.

Two studies may reference one compatible execution, but reuse is valid only when
model + seed + solver match; an altered model/seed/solver invalidates the reuse
and forces a fresh run.
"""
from __future__ import annotations

from pathlib import Path

from discovery_engine.study.run_reuse import (
    reuse_mismatch,
    run_reuse_identity,
    runs_compatible,
    validate_run_reuse,
)


def _run(**over):
    base = {"name": "r", "spec_id": "viva_x.composites.community", "seeds": 7, "simulator": "tellurium"}
    base.update(over)
    return base


# ── identity + compatibility ─────────────────────────────────────────────────

def test_run_reuse_identity():
    # a config-less run has params=None (matched on model/seed/solver alone)
    assert run_reuse_identity(_run()) == {
        "model": "viva_x.composites.community", "params": None, "seeds": 7, "solver": "tellurium"}
    # seed (singular) and solver aliases are honored
    assert run_reuse_identity({"composite": "m", "seed": 3, "solver": "roadrunner"}) == {
        "model": "m", "params": None, "seeds": 3, "solver": "roadrunner"}
    # params/variant are folded into the identity (TRACE-011): same config → same
    # fingerprint; a changed param or variant → a different one.
    fp = run_reuse_identity(_run(params={"D": 0.2}))["params"]
    assert fp is not None
    assert run_reuse_identity(_run(params={"D": 0.2}))["params"] == fp          # stable
    assert run_reuse_identity(_run(params={"D": 0.7}))["params"] != fp          # param change
    assert run_reuse_identity(_run(params={"D": 0.2}, variant="v2"))["params"] != fp  # variant change


def test_runs_compatible_requires_model_seed_solver():
    a = _run()
    assert runs_compatible(a, _run()) is True
    assert runs_compatible(a, _run(seeds=8)) is False          # seed change
    assert runs_compatible(a, _run(spec_id="other")) is False  # model change
    assert runs_compatible(a, _run(simulator="copasi")) is False  # solver change


def test_runs_incompatible_without_model():
    assert runs_compatible({"seeds": 1, "simulator": "t"}, _run()) is False


def test_reuse_mismatch_names_the_field():
    issues = reuse_mismatch(_run(seeds=8, simulator="copasi"), _run())
    assert any("seed differs" in i for i in issues)
    assert any("solver/simulator differs" in i for i in issues)
    assert all("fresh run is required" in i for i in issues)


# ── parameters/variant are part of the identity (TRACE-011) ──────────────────

def test_same_composite_different_params_not_reusable():
    # The under-specification: same model+seed+solver but a different operating point
    # (e.g. dilution rate) is NOT interchangeable — the over-counting bug.
    a = _run(params={"S0": 100, "D": 0.20})
    assert runs_compatible(a, _run(params={"S0": 100, "D": 0.20})) is True   # identical config
    assert runs_compatible(a, _run(params={"S0": 100, "D": 0.70})) is False  # different D
    issues = reuse_mismatch(a, _run(params={"S0": 100, "D": 0.70}))
    assert any("parameters/variant differ" in i for i in issues)


def test_params_order_insensitive_and_json_form_parsed():
    a = _run(params={"S0": 100, "D": 0.20})
    assert runs_compatible(a, _run(params={"D": 0.20, "S0": 100})) is True    # key order
    assert runs_compatible(a, _run(params_json='{"D": 0.2, "S0": 100}')) is True  # json string form


def test_variant_difference_breaks_reuse():
    a = _run(params={"D": 0.2}, variant="coculture")
    assert runs_compatible(a, _run(params={"D": 0.2}, variant="mono_a")) is False


def test_old_snapshot_without_params_stays_backward_compatible():
    # a pre-TRACE-011 reuse_of snapshot has no `params` key → matched on
    # model/seed/solver alone, so an existing reuse is not spuriously invalidated.
    run = _run(params={"D": 0.2},
               reuse_of={"study": "s1", "run": "baseline",
                         "identity": {"model": "viva_x.composites.community",
                                      "seeds": 7, "solver": "tellurium"}})
    assert validate_run_reuse(run) == []


def test_new_snapshot_with_params_enforces_param_drift():
    # a snapshot that DOES carry params invalidates when the run's params drift
    run = _run(params={"D": 0.7},
               reuse_of={"study": "s1", "run": "baseline",
                         "identity": run_reuse_identity(_run(params={"D": 0.2}))})
    issues = validate_run_reuse(run)
    assert issues and any("parameters/variant differ" in i for i in issues)


# ── validate_run_reuse (reuse_of snapshot) ───────────────────────────────────

def test_validate_run_reuse_matching_snapshot_ok():
    run = _run(reuse_of={"study": "s1", "run": "baseline",
                         "identity": {"model": "viva_x.composites.community",
                                      "seeds": 7, "solver": "tellurium"}})
    assert validate_run_reuse(run) == []


def test_validate_run_reuse_drifted_snapshot_flagged():
    # the run's own solver drifted from what it reused
    run = _run(simulator="copasi",
               reuse_of={"study": "s1", "run": "baseline",
                         "identity": {"model": "viva_x.composites.community",
                                      "seeds": 7, "solver": "tellurium"}})
    issues = validate_run_reuse(run)
    assert issues and "solver/simulator differs" in issues[0] and "baseline" in issues[0]


def test_validate_run_reuse_no_snapshot_flagged():
    assert validate_run_reuse(_run(reuse_of={"study": "s1", "run": "baseline"})) != []


def test_validate_run_reuse_no_reuse_is_noop():
    assert validate_run_reuse(_run()) == []


# ── linter integration ───────────────────────────────────────────────────────

def test_linter_flags_invalidated_reuse():
    from discovery_engine.reporting.linter.checks_structure import _check_run_reuse_invalidated
    from discovery_engine.reporting.linter.context import _LintContext

    spec = {"runs": [
        _run(name="ok", reuse_of={"run": "a", "identity": run_reuse_identity(_run())}),
        _run(name="bad", seeds=99, reuse_of={"run": "a", "identity": run_reuse_identity(_run())}),
    ]}
    ctx = _LintContext(ws_root=Path("/x"), slug="s", spec=spec)
    _check_run_reuse_invalidated(ctx)
    hits = [f for f in ctx.findings if f.check == "run_reuse_invalidated"]
    assert len(hits) == 1 and hits[0].level == "error" and "bad" in hits[0].message


def test_reuse_check_registered():
    from discovery_engine.reporting.linter.engine import CHECKS, _CHECK_FUNCTIONS
    from discovery_engine.reporting.linter.checks_structure import _check_run_reuse_invalidated
    assert "run_reuse_invalidated" in CHECKS
    assert _check_run_reuse_invalidated in _CHECK_FUNCTIONS
