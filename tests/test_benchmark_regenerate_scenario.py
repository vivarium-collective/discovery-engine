"""The Increment-6 regenerate loop, driven on the sealed concealed-mechanism benchmark.

``benchmark_regenerate_plan`` turns a benchmark ``Scenario`` into a real ``regenerate_plan`` the
live campaign consumes. These prove the dormant runtime now does end-to-end science on the sealed
case: it realizes the concealed mechanism, finds the discriminating condition, and COMMITS the
supported scoped conclusion — and, on the negative control where nothing discriminates, ABSTAINS.
"""
from discovery_engine.benchmark.regenerate_scenario import (
    benchmark_regenerate_plan,
    regenerate_jobs,
)
from discovery_engine.benchmark.scenario import build_scenario
from discovery_engine.discover.campaign import ActionRecord, _run_regenerate_plan
from discovery_engine.phases.regenerate import regenerate_model


def _collector():
    recs: list[ActionRecord] = []
    return recs, (lambda r: recs.append(r) or r)


# ── The job builds a complete, realizable regenerate cycle ──────────────────────────────────────

def test_job_runs_the_full_cycle_and_commits_the_concealed_mechanism(tmp_path):
    scenario = build_scenario(tmp_path)
    (job,) = regenerate_jobs(scenario, discriminating=True)
    out = regenerate_model(**job)
    assert out["status"] == "complete" and out["stage"] == "synthesize"
    assert out["realization"]["status"] == "realized"
    # the candidate is the concealed mechanism, committed; the live rivals are residuals
    committed = [c["hypothesis"] for c in out["synthesis"]["committed"]]
    assert committed == [scenario.ground_truth.concealed_mechanism]
    residuals = {r["hypothesis"] for r in out["synthesis"]["residuals"]}
    assert residuals == {"h-low", "h-mid"}
    assert out["synthesis"]["successor_question"] is not None       # the next cycle is justified


def test_negative_control_abstains_when_no_condition_discriminates(tmp_path):
    scenario = build_scenario(tmp_path)
    (job,) = regenerate_jobs(scenario, discriminating=False)
    out = regenerate_model(**job)
    assert out["status"] == "no_experiment" and out["stage"] == "select"
    assert out["synthesis"] is None                                 # nothing committed — abstained


def test_cycle_is_deterministic_under_replay(tmp_path):
    scenario = build_scenario(tmp_path)
    (job,) = regenerate_jobs(scenario, discriminating=True)
    a, b = regenerate_model(**job), regenerate_model(**job)
    assert [x["id"] for x in a["evaluation"]["assessments"]] == \
           [x["id"] for x in b["evaluation"]["assessments"]]
    assert a["synthesis"]["successor_question"]["id"] == b["synthesis"]["successor_question"]["id"]


# ── Through the live campaign seam (_run_regenerate_plan) ────────────────────────────────────────

def test_campaign_plan_commits_and_counts_progress(tmp_path):
    scenario = build_scenario(tmp_path)
    plan = benchmark_regenerate_plan(scenario, discriminating=True)
    recs, record = _collector()
    n, _ = _run_regenerate_plan(plan, scenario.ws_root, scenario.inv_slug, {}, {},
                             smoke_run=None, record=record, cycle_index=0)
    assert n == 1                                                   # one committed regenerate cycle
    assert len(recs) == 1 and recs[0].execution_status == "executed"
    assert recs[0].artifacts == [scenario.ground_truth.concealed_mechanism]


def test_campaign_plan_abstains_on_negative_control(tmp_path):
    scenario = build_scenario(tmp_path)
    plan = benchmark_regenerate_plan(scenario, discriminating=False)
    recs, record = _collector()
    n, _ = _run_regenerate_plan(plan, scenario.ws_root, scenario.inv_slug, {}, {},
                             smoke_run=None, record=record, cycle_index=0)
    assert n == 0                                                   # abstained — no commit
    assert len(recs) == 1 and recs[0].execution_status == "no_experiment"


def test_plan_is_one_shot(tmp_path):
    scenario = build_scenario(tmp_path)
    plan = benchmark_regenerate_plan(scenario, discriminating=True)
    assert len(plan(scenario.ws_root, scenario.inv_slug, {}, {})) == 1
    assert plan(scenario.ws_root, scenario.inv_slug, {}, {}) == []   # yields the cycle once
