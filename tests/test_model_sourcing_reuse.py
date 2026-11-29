"""Ecosystem-module reuse is first-class in model sourcing (paired-trial reuse-gate).

The cycle's reuse/wrap/build router used to see only the campaign's own composites, so it
hand-rolled (BUILD) mechanisms that an EXISTING ecosystem module (e.g. viva-tellurium) already
provides. build_catalog now also sources the viva- ecosystem-index, and a BUILD route surfaces
ecosystem reuse candidates behind a reuse-preference gate.
"""
import json

import pytest

from discovery_engine.phases.model_architect import (
    BUILD, REUSE, WRAP, build_catalog, choose_acquisition_route, clear_synonyms,
    ecosystem_catalog, reuse_candidates, register_synonyms,
)

_INDEX = {"repos": [
    {"name": "viva-tellurium",
     "description": "Process-bigraph wrapper for Tellurium / libroadrunner SBML & Antimony simulation",
     "processes": [{"name": "TelluriumProcess", "description": "Bridge Process wrapping a Tellurium SBML simulation."}],
     "steps": [{"name": "TelluriumUTCStep", "description": "One-shot UTC simulation returning a dense trajectory."}],
     "composites": []},
    {"name": "viva-cobra", "description": "COBRApy FBA",
     "processes": [{"name": "FBAStep", "description": "COBRApy FBA as a reactive Step."}],
     "steps": [], "composites": []},
]}


@pytest.fixture
def index(tmp_path):
    p = tmp_path / "ecosystem-index.json"
    p.write_text(json.dumps(_INDEX))
    return str(p)


@pytest.fixture(autouse=True)
def _clean_synonyms():
    clear_synonyms()
    yield
    clear_synonyms()


def test_ecosystem_catalog_builds_components_with_capability(index):
    cat = ecosystem_catalog(index)
    ids = {c["id"] for c in cat}
    assert {"TelluriumProcess", "TelluriumUTCStep", "FBAStep"} <= ids
    tell = next(c for c in cat if c["id"] == "TelluriumProcess")
    assert tell["source"] == "ecosystem" and tell["package"] == "viva-tellurium"
    assert {"tellurium", "sbml", "simulation"} <= set(tell["capability"])


def test_build_catalog_includes_ecosystem_only_when_asked(index):
    with_eco = build_catalog({}, include_ecosystem=True, ecosystem_index=index)
    without = build_catalog({}, include_ecosystem=False, ecosystem_index=index)
    assert any(c.get("source") == "ecosystem" for c in with_eco)
    assert not any(c.get("source") == "ecosystem" for c in without)


def test_route_wraps_a_fully_covered_ecosystem_module(index):
    routes = choose_acquisition_route(
        {"required_mechanisms": ["tellurium simulation"]}, ecosystem_catalog(index))
    r = routes["tellurium simulation"]
    assert r["route"] == WRAP and "viva-tellurium" in r["component"]


def test_route_reuses_on_a_registered_synonym_strong_match(index):
    register_synonyms({"odesim": ("tellurium", "sbml")})  # >=2 capability hits -> reuse
    routes = choose_acquisition_route(
        {"required_mechanisms": ["odesim"]}, ecosystem_catalog(index))
    assert routes["odesim"]["route"] == REUSE and "viva-tellurium" in routes["odesim"]["component"]


def test_build_route_surfaces_reuse_candidates_behind_the_gate(index):
    # 'flux' is provided by nothing here, but 'sbml'/'antimony' overlap viva-tellurium:
    routes = choose_acquisition_route(
        {"required_mechanisms": ["sbml antimony flux"]}, ecosystem_catalog(index))
    r = routes["sbml antimony flux"]
    assert r["route"] == BUILD
    assert r.get("gate") == "reuse_preference"
    assert any(c["package"] == "viva-tellurium" for c in r["reuse_candidates"])


def test_pure_build_when_no_ecosystem_overlap(index):
    routes = choose_acquisition_route(
        {"required_mechanisms": ["zzz_nonexistent_mechanism"]}, ecosystem_catalog(index))
    r = routes["zzz_nonexistent_mechanism"]
    assert r["route"] == BUILD and "gate" not in r


def test_graceful_when_no_index(monkeypatch):
    import discovery_engine.phases.model_architect as ma
    monkeypatch.setattr(ma, "_resolve_ecosystem_index", lambda explicit=None: None)
    assert ma.ecosystem_catalog() == []
    assert not any(c.get("source") == "ecosystem" for c in build_catalog({}))


def test_reuse_candidates_ranks_by_overlap(index):
    cat = ecosystem_catalog(index)
    cands = reuse_candidates("tellurium sbml", cat)
    assert cands and all(c["source"] == "ecosystem" for c in cands)
    assert cands[0]["package"] == "viva-tellurium"
