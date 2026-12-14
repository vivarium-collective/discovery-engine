"""I3.1: the routed request envelope.

A GenerationRequest said WHAT was needed but not WHO should do it or HOW success is checked.
It now carries route (tool|session|subagent|human), acceptance_check (a validator id),
context_bundle, and budget — default-stamped per kind at emit, overridable per investigation.
Done when: every request carries a route and an acceptance check.
"""
from __future__ import annotations

import pytest

from discovery_engine.phases.generation import (
    ROUTES, GenerationRequest, acceptance_check_for, route_for)
from discovery_engine.phases.generation_emit import generation_requests


# --- helpers ---

def test_default_routes_per_kind():
    assert route_for("visualize") == "tool"            # E2.4 renders template figures in-engine
    assert route_for("resolve_decision") == "human"    # an expert decides
    assert route_for("interpret_finding") == "session"
    assert route_for("acquire_model") == "subagent"
    assert route_for("unknown_kind") == "subagent"      # safe fallback


def test_default_acceptance_checks_name_this_programs_validators():
    assert acceptance_check_for("acquire_model") == "smoke_run:units+conservation"   # E2.1c
    assert acceptance_check_for("interpret_finding") == "finding_has_statement"       # E1.5
    assert acceptance_check_for("visualize") == "figure_renders"                      # E2.4
    assert acceptance_check_for("propose_study") == "schema:study.yaml/v4"


def test_overrides_win_and_bad_values_fall_back():
    assert route_for("visualize", {"visualize": "subagent"}) == "subagent"
    assert route_for("visualize", {"visualize": "bogus"}) == "tool"      # invalid route ignored
    assert acceptance_check_for("visualize", {"visualize": "my_check"}) == "my_check"


def test_request_validates_route():
    r = GenerationRequest(kind="explain", target="claim:s1", produces="explanation/v1", route="session")
    assert r.route == "session"
    with pytest.raises(ValueError):
        GenerationRequest(kind="explain", target="claim:s1", produces="explanation/v1", route="bogus")
    # default empty route is always valid (an unstamped request)
    assert GenerationRequest(kind="explain", target="c", produces="explanation/v1").route == ""


def test_all_routes_constructible():
    for route in ROUTES:
        assert GenerationRequest(kind="explain", target="c", produces="explanation/v1", route=route).route == route


# --- emit stamps the envelope on every request (the Done-when) ---

def _opps():
    return [
        {"action_type": "branch", "source": "crit:1", "value": {}, "id": "o1"},         # propose_study
        {"action_type": "build_viz", "source": "vp:1", "value": {}, "id": "o2"},         # visualize
        {"action_type": "steer", "source": "dec:1", "value": {}, "id": "o3"},            # resolve_decision
        {"action_type": "revise_model", "source": "s1", "value": {}, "id": "o4"},        # acquire_model
    ]


def test_every_emitted_request_carries_a_route_and_an_acceptance_check():
    reqs = generation_requests(_opps())
    assert reqs, "expected requests"
    for r in reqs:
        assert r.route in ROUTES and r.route != "", f"{r.kind} has no route"
        assert r.acceptance_check, f"{r.kind} has no acceptance check"
        assert r.context_bundle.get("schema") == r.produces
        assert "generation_calls" in r.budget


def test_budget_is_zero_for_tool_and_human_routes():
    by_kind = {r.kind: r for r in generation_requests(_opps())}
    assert by_kind["visualize"].route == "tool" and by_kind["visualize"].budget["generation_calls"] == 0
    assert by_kind["resolve_decision"].route == "human" and by_kind["resolve_decision"].budget["generation_calls"] == 0
    assert by_kind["propose_study"].route == "subagent" and by_kind["propose_study"].budget["generation_calls"] == 1


def test_per_investigation_route_and_acceptance_overrides():
    inv = {"discovery": {"routes": {"visualize": "subagent"},
                         "acceptance": {"visualize": "my_figure_check"}}}
    v = next(r for r in generation_requests(_opps(), inv_spec=inv) if r.kind == "visualize")
    assert v.route == "subagent"
    assert v.acceptance_check == "my_figure_check"
    assert v.budget["generation_calls"] == 1              # subagent now, so one call
