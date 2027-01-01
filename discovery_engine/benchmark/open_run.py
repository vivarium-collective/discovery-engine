"""Open-track runner: drive the LIVE campaign's Increment-6 regenerate loop on the scenario and
return the per-cycle records for the trace-integrity certifier (M5 empirically-open).

The regenerate track (:mod:`regenerate_run`) scores what the loop committed against the sealed
ground truth. The OPEN track is its empirically-open sibling: it drives the same live loop but
returns the cycle's full ``regenerate_model`` records (surfaced on the campaign result by M5 §1b),
which :func:`~discovery_engine.benchmark.open_metrics.score_open` certifies WITHOUT consulting the
ground truth. Deterministic: no filler, no runner, one iteration, projection-only budget.
"""
from __future__ import annotations

from discovery_engine.benchmark.regenerate_scenario import benchmark_regenerate_plan
from discovery_engine.benchmark.scenario import Scenario


def run_open_benchmark(scenario: Scenario, *, discriminating: bool = True) -> list[dict]:
    """Drive one live-campaign regenerate cycle for ``scenario`` and return its records.

    ``discriminating`` selects the positive case (the concealed mechanism commits) or the negative
    control (the cycle abstains). Returns the campaign result's ``regenerate_records`` — the per-cycle
    ``regenerate_model`` outputs the certifier reads. No ground truth is consulted.
    """
    from discovery_engine.discover.budget import Budget
    from discovery_engine.discover.campaign import run_discovery_campaign

    plan = benchmark_regenerate_plan(scenario, discriminating=discriminating)
    result = run_discovery_campaign(
        scenario.ws_root, scenario.inv_slug,
        regenerate_plan=plan,
        budget=Budget(simulation_runs=0),   # projection-only: regenerate fires, advance is skipped
        max_iterations=1)
    return result.get("regenerate_records") or []
