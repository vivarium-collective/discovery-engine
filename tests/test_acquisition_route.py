"""E2.1 (a): the reuse/wrap route is a structured, installable descriptor.

build-model named the right parts but its route was just a composite-id string — nothing
to install. The reuse/wrap route now carries ``acquire: {dist, component, version, tier}``,
and ``acquisition_plan`` collects the distinct distributions to install with the gate
(auto for a curated tier, review otherwise). A local-composite reuse carries no acquire.
"""
from __future__ import annotations

from discovery_engine.phases import model_architect as M


def _eco(id, pkg, caps, *, tier="ecosystem", version=None, dist=None):
    return {"id": id, "composite": f"{pkg}::{id}", "source": "ecosystem", "package": pkg,
            "kind": "process", "capability": caps, "observables": [], "fidelity": None,
            "fidelities": [], "builds": [], "studies": [], "study": None, "resolves": False,
            "install_hint": pkg, "dist": dist or pkg, "version": version, "tier": tier}


def _local(id, caps):
    return {"id": id, "composite": f"local.{id}", "source": "campaign", "package": None,
            "kind": "composite", "capability": caps, "observables": [], "fidelity": "ode",
            "fidelities": ["ode"], "builds": [], "studies": [], "study": "s", "resolves": True}


def _routes(catalog, mechs):
    return M.choose_acquisition_route({"required_mechanisms": mechs}, catalog)


def test_reuse_route_carries_a_structured_acquire_descriptor():
    cat = [_eco("dfba", "spatio-flux", ["dfba", "flux", "balance", "metabolic"],
               tier="curated", version="0.3.1")]
    r = _routes(cat, ["dfba flux balance metabolic"])["dfba flux balance metabolic"]
    assert r["route"] in (M.REUSE, M.WRAP)
    assert r["acquire"] == {"dist": "spatio-flux", "component": "dfba",
                            "version": "0.3.1", "tier": "curated"}


def test_a_local_composite_reuse_has_no_acquire():
    cat = [_local("colony", ["colony", "growth", "edge", "core"])]
    r = _routes(cat, ["colony growth edge core"])["colony growth edge core"]
    assert r["route"] in (M.REUSE, M.WRAP)
    assert r["acquire"] is None                         # already in the workspace


def test_acquire_descriptor_directly():
    assert M.acquire_descriptor(_eco("k", "eco-disp", ["x"])) == {
        "dist": "eco-disp", "component": "k", "version": None, "tier": "ecosystem"}
    assert M.acquire_descriptor(_local("c", ["x"])) is None
    assert M.acquire_descriptor(None) is None
    assert M.acquire_descriptor({"source": "ecosystem"}) is None   # no dist → not installable


def test_plan_gates_curated_auto_and_other_review():
    cat = [_eco("dfba", "spatio-flux", ["dfba", "flux", "balance"], tier="curated", version="0.3.1"),
           _eco("diff", "spatio-flux", ["diffusion", "spatial", "transport"], tier="curated", version="0.3.1"),
           _eco("kern", "eco-disp", ["dispersal", "kernel", "colonization"], tier="ecosystem")]
    routes = _routes(cat, ["dfba flux balance", "diffusion spatial transport",
                           "dispersal kernel colonization"])
    plan = M.acquisition_plan(routes, installed=lambda d: False)
    by = {e["dist"]: e for e in plan}
    assert by["spatio-flux"]["gate"] == "auto" and by["spatio-flux"]["tier"] == "curated"
    assert len(by["spatio-flux"]["mechanisms"]) == 2        # two mechanisms, one install
    assert by["eco-disp"]["gate"] == "review"


def test_plan_marks_an_already_installed_dist():
    cat = [_eco("dfba", "spatio-flux", ["dfba", "flux", "balance"], tier="curated")]
    routes = _routes(cat, ["dfba flux balance"])
    plan = M.acquisition_plan(routes, installed=lambda d: d == "spatio-flux")
    assert plan[0]["installed"] is True


def test_plan_is_empty_when_everything_is_local_or_build():
    routes = _routes([_local("c", ["colony", "growth"])], ["colony growth"])
    assert M.acquisition_plan(routes) == []
    # a pure build (no catalog) also installs nothing
    assert M.acquisition_plan(_routes([], ["unmatched mechanism token"])) == []


def test_dist_installed_probe_handles_hyphen_underscore():
    assert M._dist_installed("discovery_engine") is True
    assert M._dist_installed("viva-discovery-engine") is False  # dist name, not import name
    assert M._dist_installed("definitely-not-a-real-dist-xyz") is False
    assert M._dist_installed("") is False
