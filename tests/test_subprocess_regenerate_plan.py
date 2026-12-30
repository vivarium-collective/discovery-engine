"""The $VIVA_REGENERATE_PLAN_CMD subprocess seam — the regenerative half of the loop's impure
boundary, the counterpart to subprocess_smoke_runner.

A subprocess carries data, not Python callables, so the command emits a DECLARATIVE plan
(``{"jobs": [...]}`` with ``predictions`` / ``observations`` maps) and the engine binds the
``predict`` / ``observe`` seams back over it. These prove: the seam is dormant (None) when the
command is unset — the production default that keeps the campaign's regenerate loop a byte-identical
no-op; a command emitting the sealed scenario's declarative jobs drives the LIVE campaign to commit
the concealed mechanism (and abstains on the negative control); and a misbehaving command yields no
jobs rather than a crash.
"""
import json

from discovery_engine.benchmark.regenerate_scenario import declarative_regenerate_jobs
from discovery_engine.benchmark.scenario import build_scenario
from discovery_engine.discover.budget import Budget
from discovery_engine.discover.campaign import run_discovery_campaign
from discovery_engine.phases.generation_apply import (
    _bind_regenerate_job,
    subprocess_regenerate_plan,
)
from discovery_engine.phases.regenerate import regenerate_model


def _emit_cmd(tmp_path, scenario, *, discriminating=True):
    """A command that emits the scenario's declarative jobs on stdout (a stand-in for a workbench
    $VIVA_REGENERATE_PLAN_CMD that would run the real composite)."""
    jobs = declarative_regenerate_jobs(scenario, discriminating=discriminating)
    jf = tmp_path / "jobs.json"
    jf.write_text(json.dumps({"jobs": jobs}), encoding="utf-8")
    return f"cat {jf}"


def test_unset_command_is_dormant(monkeypatch):
    monkeypatch.delenv("VIVA_REGENERATE_PLAN_CMD", raising=False)
    assert subprocess_regenerate_plan() is None          # no seam → campaign no-op (production default)


def test_bind_reconstructs_predict_and_observe(tmp_path):
    scenario = build_scenario(tmp_path)
    (decl,) = declarative_regenerate_jobs(scenario, discriminating=True)
    kw = _bind_regenerate_job(decl)
    # the bound job runs the full cycle and commits the concealed mechanism, exactly like the
    # in-process plan — predict/observe were reconstructed from the declarative maps
    out = regenerate_model(**kw)
    assert out["status"] == "complete"
    committed = [c["hypothesis"] for c in out["synthesis"]["committed"]]
    assert committed == [scenario.ground_truth.concealed_mechanism]


def test_seam_drives_the_live_campaign_to_commit(tmp_path):
    scenario = build_scenario(tmp_path)
    plan = subprocess_regenerate_plan(cmd=_emit_cmd(tmp_path, scenario, discriminating=True))
    res = run_discovery_campaign(scenario.ws_root, scenario.inv_slug, regenerate_plan=plan,
                                 budget=Budget(simulation_runs=0), max_iterations=1)
    assert res["models_regenerated"] == 1
    regen = [a for a in res["actions"] if a["kind"] == "regenerate"]
    assert len(regen) == 1 and regen[0]["execution_status"] == "executed"
    assert regen[0]["artifacts"] == [scenario.ground_truth.concealed_mechanism]


def test_seam_abstains_on_the_negative_control(tmp_path):
    scenario = build_scenario(tmp_path)
    plan = subprocess_regenerate_plan(cmd=_emit_cmd(tmp_path, scenario, discriminating=False))
    res = run_discovery_campaign(scenario.ws_root, scenario.inv_slug, regenerate_plan=plan,
                                 budget=Budget(simulation_runs=0), max_iterations=1)
    assert res["models_regenerated"] == 0
    regen = [a for a in res["actions"] if a["kind"] == "regenerate"]
    assert len(regen) == 1 and regen[0]["execution_status"] == "no_experiment"


def test_misbehaving_command_yields_no_jobs_not_a_crash(tmp_path):
    scenario = build_scenario(tmp_path)
    for bad in ("echo not-json; exit 1", "exit 3", "true"):   # nonzero exit, empty output, no output
        plan = subprocess_regenerate_plan(cmd=bad)
        assert plan(scenario.ws_root, scenario.inv_slug, {}, {}) == []


def test_env_var_configures_the_command(tmp_path, monkeypatch):
    scenario = build_scenario(tmp_path)
    monkeypatch.setenv("VIVA_REGENERATE_PLAN_CMD", _emit_cmd(tmp_path, scenario, discriminating=True))
    plan = subprocess_regenerate_plan()                  # reads $VIVA_REGENERATE_PLAN_CMD
    assert plan is not None
    jobs = plan(scenario.ws_root, scenario.inv_slug, {}, {})
    assert len(jobs) == 1 and callable(jobs[0]["predict"]) and callable(jobs[0]["observe"])
