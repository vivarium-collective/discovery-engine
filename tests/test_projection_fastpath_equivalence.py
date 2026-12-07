"""Guard: the frontier/opportunities fast-path args never change a result.

`closure`, `opportunities`, `next_action` and `diagnose` take internal `_frontier`/`_opps`
params so an aggregator (`crank`, `build_cycle_state`) can compute the frontier + the
value-ranked opportunities ONCE and thread them in, instead of each view rebuilding the
same pure projection (frontier was recomputed ~8× per `build_cycle_state`). The args are a
performance fast-path ONLY — passing the correctly-derived values must yield a result
byte-identical to omitting them. This test pins that invariant.
"""
from __future__ import annotations

import discovery_engine as de
from discovery_engine.projection import engine as eng


def _fixture():
    n = 8
    studies = {
        f"s{i}": {"name": f"s{i}",
                  "behavior_tests": [{"name": f"b{i}", "measure": {"observable": "x"},
                                      "pass_if": {"op": ">=", "value": 0.0}}],
                  "runs": []}
        for i in range(n)
    }
    inv = {"name": "inv", "studies": list(studies),
           "acceptance_criteria": [{"study": f"s{i}", "behavior": f"b{i}"} for i in range(n)]}
    return de.run_cycle(inv, studies), inv


def test_fastpath_args_are_byte_identical_to_recompute():
    result, inv = _fixture()
    f = eng.frontier(result, inv)
    opps = eng.opportunities(result, inv)

    assert eng.opportunities(result, inv, _frontier=f) == opps
    assert eng.closure(result, inv, _frontier=f) == eng.closure(result, inv)
    assert eng.next_action(result, inv, _opps=opps) == eng.next_action(result, inv)
    assert eng.diagnose(result, inv, _frontier=f, _opps=opps) == eng.diagnose(result, inv)


def test_build_cycle_state_computes_frontier_once_per_aggregator_pass():
    """Regression on the fan-out: build_cycle_state must not rebuild the frontier the
    old 8×. It threads one frontier into closure/next_action/opportunities/diagnose, so
    the direct frontier builds drop to a small constant (≤ 3 here, well under the old 8)."""
    from discovery_engine.discover import cycle as cyc
    result, inv = _fixture()
    studies = {s: {"name": s, "behavior_tests": [], "runs": []} for s in inv["studies"]}

    calls = {"frontier": 0}
    real = eng.frontier

    def counting(*a, **k):
        calls["frontier"] += 1
        return real(*a, **k)

    eng.frontier = counting
    try:
        cyc.build_cycle_state(result, inv, studies=studies)
    finally:
        eng.frontier = real
    assert calls["frontier"] <= 3, f"frontier rebuilt {calls['frontier']}× — fan-out regressed"
