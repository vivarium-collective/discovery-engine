"""Regenerate-track runner: drive the LIVE campaign's Increment-6 regenerate loop on the sealed
concealed-mechanism benchmark and read back what it committed.

The recovery track drives the engine's ``capability_gap`` build+run loop (``recovery_runner``); this
is its generative sibling — it injects a real ``regenerate_plan`` (derived from the sealed
``Scenario`` by :func:`~discovery_engine.benchmark.regenerate_scenario.benchmark_regenerate_plan`)
into :func:`~discovery_engine.discover.campaign.run_discovery_campaign`, so the dormant Increment-6
runtime runs end-to-end inside the real loop. It commits nothing itself: the plan's seams are the
benchmark's sealed measurement of record, and the campaign's own recorded result is what we score.

A zero simulation budget keeps the run PROJECTION-ONLY: the regenerate seam fires (it runs before
advance in the loop), while the advance/grade machinery is skipped — the benchmark scores the
generative cycle, not an executed study run. Deterministic (no filler, no runner, one iteration).
"""
from __future__ import annotations

from discovery_engine.benchmark.regenerate_scenario import benchmark_regenerate_plan
from discovery_engine.benchmark.scenario import Scenario


def run_regenerate_benchmark(scenario: Scenario, *, discriminating: bool = True) -> dict:
    """Drive one live-campaign regenerate cycle for ``scenario`` and return the campaign result.

    ``discriminating`` selects the positive case (one condition separates the rivals → the concealed
    mechanism commits) or the negative control (nothing discriminates → the cycle abstains). The
    returned dict is :func:`run_discovery_campaign`'s own — its ``models_regenerated`` count and
    typed ``regenerate`` action records are what :func:`score_regenerate` reads.
    """
    from discovery_engine.discover.budget import Budget
    from discovery_engine.discover.campaign import run_discovery_campaign

    plan = benchmark_regenerate_plan(scenario, discriminating=discriminating)
    return run_discovery_campaign(
        scenario.ws_root, scenario.inv_slug,
        regenerate_plan=plan,
        budget=Budget(simulation_runs=0),   # projection-only: regenerate fires, advance is skipped
        max_iterations=1)
