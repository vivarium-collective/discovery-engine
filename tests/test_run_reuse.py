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
    assert run_reuse_identity(_run()) == {
        "model": "viva_x.composites.community", "seeds": 7, "solver": "tellurium"}
    # seed (singular) and solver aliases are honored
    assert run_reuse_identity({"composite": "m", "seed": 3, "solver": "roadrunner"}) == {
        "model": "m", "seeds": 3, "solver": "roadrunner"}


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
