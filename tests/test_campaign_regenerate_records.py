"""The campaign surfaces each cycle's full regenerate_model record on its result (M5 §1b)."""
from discovery_engine.benchmark.scenario import build_scenario
from discovery_engine.benchmark.regenerate_scenario import benchmark_regenerate_plan
from discovery_engine.discover.budget import Budget
from discovery_engine.discover.campaign import run_discovery_campaign


def test_regenerate_records_exposed_on_result(tmp_path):
    sc = build_scenario(tmp_path)
    res = run_discovery_campaign(
        sc.ws_root, sc.inv_slug,
        regenerate_plan=benchmark_regenerate_plan(sc, discriminating=True),
        budget=Budget(simulation_runs=0), max_iterations=1)
    recs = res["regenerate_records"]
    assert len(recs) == 1
    assert recs[0]["status"] == "complete" and recs[0]["synthesis"]["committed"]


def test_no_regenerate_plan_empty_records(tmp_path):
    sc = build_scenario(tmp_path)
    res = run_discovery_campaign(sc.ws_root, sc.inv_slug, max_iterations=1)
    assert res["regenerate_records"] == []
