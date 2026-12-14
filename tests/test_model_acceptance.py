"""E2.1 (c): emit acquire_model for components-without-composite, accept only after a smoke run.

The engine authors nothing: a subagent fills the model_spec/v1 (the composite wiring) from the
components' port/config schemas; the engine then runs the static coupling gate AND a smoke run
(units + conservation) and accepts the composite only if both pass. The smoke run is an injected
seam (the impure build-and-run), so the gate logic is pure and testable with stubs.
"""
from __future__ import annotations

import pytest

from discovery_engine.phases import model_architect as MA
from discovery_engine.phases import model_inspect as MI


SPEC = {"name": "colony-dfba-diffusion",
        "components": {"dfba": "spatio_flux.dfba.DynamicFBA", "diffusion": "spatio_flux.diffusion.Diffusion"},
        "wiring": [{"source": ["dfba", "fields"], "target": ["diffusion", "fields"]}]}


@pytest.fixture
def static_ok(monkeypatch):
    """Force a clean static coupling gate (components aren't installed in CI)."""
    monkeypatch.setattr(MI, "compose_and_validate_model",
                        lambda comps, wiring, ws=None: {"runnable": True, "issues": [], "model": {}})


# --- model_spec contract ---

def test_validate_model_spec():
    assert MI.validate_model_spec(SPEC) is SPEC
    with pytest.raises(ValueError):
        MI.validate_model_spec({"components": {}})
    with pytest.raises(ValueError):
        MI.validate_model_spec({"components": {"a": "p.A"}, "wiring": "nope"})


# --- accept gate ---

def test_invalid_spec_is_rejected():
    r = MI.accept_model_spec({"components": {}})
    assert r["accepted"] is False and "invalid model_spec" in r["reason"]


def test_static_coupling_failure_is_rejected():
    # real components that don't import → static gate fails, no smoke run attempted
    r = MI.accept_model_spec(SPEC, smoke_run=lambda s: {"ran": True, "conservation_ok": True})
    assert r["accepted"] is False
    assert "static coupling gate failed" in r["reason"] and r["smoke"] is None


def test_static_ok_but_no_smoke_seam_is_not_accepted(static_ok):
    r = MI.accept_model_spec(SPEC)
    assert r["accepted"] is False and "smoke run is required" in r["reason"]


def test_accepted_after_a_passing_smoke_run(static_ok):
    r = MI.accept_model_spec(SPEC, smoke_run=lambda s: {"ran": True, "units_ok": True, "conservation_ok": True})
    assert r["accepted"] is True and "passing smoke run" in r["reason"]


def test_conservation_failure_is_rejected(static_ok):
    r = MI.accept_model_spec(SPEC, smoke_run=lambda s: {"ran": True, "units_ok": True, "conservation_ok": False})
    assert r["accepted"] is False and "conservation" in r["reason"]


def test_runtime_unit_failure_is_rejected(static_ok):
    r = MI.accept_model_spec(SPEC, smoke_run=lambda s: {"ran": True, "units_ok": False, "conservation_ok": True})
    assert r["accepted"] is False and "unit" in r["reason"]


def test_a_run_that_did_not_complete_is_rejected(static_ok):
    r = MI.accept_model_spec(SPEC, smoke_run=lambda s: {"ran": False, "error": "crashed at step 3"})
    assert r["accepted"] is False and "did not complete" in r["reason"]


def test_a_smoke_run_that_raises_is_a_rejection_not_a_crash(static_ok):
    def boom(_s):
        raise RuntimeError("build failed")
    r = MI.accept_model_spec(SPEC, smoke_run=boom)
    assert r["accepted"] is False and "boom" not in r["reason"] and "build failed" in r["reason"]
    assert r["smoke"] == {"ran": False, "error": "build failed"}


# --- components_without_composite + context ---

def _acq(dist, comp):
    return {"dist": dist, "component": comp, "version": None, "tier": "curated"}


def test_components_without_composite_needs_two_reused():
    routes = {"m1": {"route": MA.REUSE, "component": "spatio_flux::dfba", "acquire": _acq("spatio-flux", "dfba")},
              "m2": {"route": MA.WRAP, "component": "spatio_flux::diffusion", "acquire": _acq("spatio-flux", "diffusion")}}
    comps = MA.components_without_composite(routes)
    assert {c["component"] for c in comps} == {"dfba", "diffusion"}
    # a single reuse is already its own model — nothing to compose
    assert MA.components_without_composite({"m1": routes["m1"]}) == []


def test_components_without_composite_ignores_build_and_dedups():
    routes = {"m1": {"route": MA.REUSE, "component": "p::a", "acquire": _acq("p", "a")},
              "m2": {"route": MA.REUSE, "component": "p::a", "acquire": _acq("p", "a")},   # dup
              "m3": {"route": MA.BUILD, "component": None}}
    assert MA.components_without_composite(routes) == []   # one distinct reuse + a build → <2


def test_acquire_model_context_carries_schemas_or_names():
    comps = [{"dist": "spatio-flux", "component": "dfba", "composite": "spatio_flux::dfba"},
             {"dist": "spatio-flux", "component": "diffusion", "composite": "spatio_flux::diffusion"}]
    ctx = MA.acquire_model_components_context(comps)
    assert len(ctx["components"]) == 2
    e = ctx["components"][0]
    assert e["id"] == "dfba" and e["dist"] == "spatio-flux" and e["path"] == "spatio_flux.dfba"
    # not installed in CI → importable False, schemas None (the subagent inspects post-install)
    assert e["importable"] is False and e["input_ports"] is None
