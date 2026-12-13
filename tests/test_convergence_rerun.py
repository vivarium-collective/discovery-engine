"""E0.5 (part 2): the convergence auto-rerun.

Part 1 (the grading gate) marks a still-drifting level-graded scalar ``unsettled``
(``evaluated_by="unsettled"``, ``result=None``) instead of grading it final. This half
wires ADVANCE to re-run such a study at a LONGER length (double the last run) until it
settles or a per-model-version cap of unsettled runs is hit — so a 40-step run graded
``unsettled`` is re-run at 80 automatically, within the same run budget.
"""
from __future__ import annotations

import pytest

from discovery_engine import discover
from discovery_engine.discover import cycle
from discovery_engine.study.io import load_yaml, save_yaml_atomic


# ---------------------------------------------------------------------------
# pure helpers (no composite -> arms unbound -> every run counts as current mv)
# ---------------------------------------------------------------------------

def _run(name, grade, steps=None, test="t1"):
    r = {"name": name,
         "computed_outcomes": {test: {"evaluated_by": grade,
                                      "result": None if grade == "unsettled" else "PASS"}}}
    if steps is not None:
        r["run_steps"] = steps
    return r


def _spec(runs, **extra):
    s = {"name": "a", "claim": "a holds", "runtime": {"default_n_steps": 40}, "runs": runs}
    s.update(extra)
    return s


@pytest.fixture(autouse=True)
def _reset_cap():
    cycle.set_max_unsettled_runs(None)        # restore default before AND after each test
    yield
    cycle.set_max_unsettled_runs(None)


def test_run_graded_unsettled_detects_the_bucket():
    assert cycle._run_graded_unsettled(_run("r1", "unsettled"))
    assert not cycle._run_graded_unsettled(_run("r1", "code"))
    assert not cycle._run_graded_unsettled({"name": "r1"})            # no outcomes


def test_runs_at_current_mv_is_every_run_without_a_composite():
    spec = _spec([_run("r1", "unsettled"), _run("r2", "code")])
    assert [r["name"] for r in cycle._runs_at_current_mv("a", spec)] == ["r1", "r2"]
    assert cycle._runs_at_current_mv("a", _spec([])) == []


def test_a_single_unsettled_run_is_due_for_rerun():
    assert cycle._unsettled_rerun_due("a", _spec([_run("r1", "unsettled")]))


def test_a_never_run_study_is_not_a_rerun():
    assert not cycle._unsettled_rerun_due("a", _spec([]))


def test_a_settled_study_is_not_due():
    assert not cycle._unsettled_rerun_due("a", _spec([_run("r1", "code")]))


def test_a_later_longer_run_that_settles_ends_the_rerun():
    # r1 drifted (unsettled) but the longer r2 graded it -> latest wins -> accept, not due
    spec = _spec([_run("r1", "unsettled", steps=40), _run("r2", "code", steps=80)])
    assert not cycle._unsettled_rerun_due("a", spec)


def test_the_cap_stops_the_rerun_when_it_keeps_drifting():
    # default cap = 2 unsettled runs tolerated
    one = _spec([_run("r1", "unsettled", steps=40)])
    two = _spec([_run("r1", "unsettled", steps=40), _run("r2", "unsettled", steps=80)])
    assert cycle._unsettled_rerun_due("a", one)         # 1 < 2 -> rerun
    assert not cycle._unsettled_rerun_due("a", two)     # 2 >= 2 -> accept the unsettled verdict


def test_the_cap_is_configurable():
    two = _spec([_run("r1", "unsettled", steps=40), _run("r2", "unsettled", steps=80)])
    cycle.set_max_unsettled_runs(3)
    assert cycle._unsettled_rerun_due("a", two)         # now 2 < 3 -> keep re-running
    cycle.set_max_unsettled_runs(1)
    assert not cycle._unsettled_rerun_due("a", _spec([_run("r1", "unsettled", steps=40)]))


def test_next_steps_doubles_the_last_recorded_length():
    assert cycle._unsettled_next_steps("a", _spec([_run("r1", "unsettled", steps=40)])) == 80
    # last-wins: an already-escalated run doubles again, not from the declared base
    spec = _spec([_run("r1", "unsettled", steps=40), _run("r2", "unsettled", steps=80)])
    assert cycle._unsettled_next_steps("a", spec) == 160


def test_next_steps_falls_back_to_the_declared_base_when_unstamped():
    assert cycle._unsettled_next_steps("a", _spec([_run("r1", "unsettled")])) == 80  # 40 declared


def test_next_steps_is_none_when_no_base_length_is_known():
    spec = {"name": "a", "runs": [_run("r1", "unsettled")]}   # no declared steps, no run_steps
    assert cycle._unsettled_next_steps("a", spec) is None


# ---------------------------------------------------------------------------
# dispatch gate: an unsettled study stays "run", a settled one skips
# ---------------------------------------------------------------------------

def _p(slug):
    return {"action_type": "test", "source": slug, "consequence": "simulation"}


def _ws_with_study(tmp_path, runs):
    (tmp_path / "workspace.yaml").write_text("name: t\n", encoding="utf-8")
    inv = tmp_path / "investigations" / "og"
    inv.mkdir(parents=True)
    save_yaml_atomic(inv / "investigation.yaml", {"studies": ["a"]})
    sdir = tmp_path / "studies" / "a"
    sdir.mkdir(parents=True)
    spec = _spec(runs, emitter={"kind": "sqlite"})
    save_yaml_atomic(sdir / "study.yaml", spec)
    return {"a": spec}


def test_dispatch_classify_reruns_an_unsettled_already_run_study(tmp_path):
    studies = _ws_with_study(tmp_path, [_run("r1", "unsettled", steps=40)])
    state, slug, _ = discover._dispatch_classify(_p("a"), studies, tmp_path, "og")
    assert (state, slug) == ("run", "a")


def test_dispatch_classify_skips_a_settled_already_run_study(tmp_path):
    studies = _ws_with_study(tmp_path, [_run("r1", "code", steps=40)])
    state, slug, _ = discover._dispatch_classify(_p("a"), studies, tmp_path, "og")
    assert (state, slug) == ("skip", "a")


# ---------------------------------------------------------------------------
# end-to-end: advance runs @40, then auto-reruns @80, then accepts at the cap
# ---------------------------------------------------------------------------

def _persisting_unsettled_runner(sdir):
    """A runner that records a run graded ``unsettled`` into study.yaml (as a real
    unsettled sim would after the convergence gate), parsing its length from --steps."""
    calls: list[str] = []

    def runner(cmd, ws, **_kw):
        calls.append(cmd)
        import re as _re
        m = _re.search(r"--steps (\d+)", cmd)
        n = int(m.group(1)) if m else None
        doc = load_yaml(sdir / "study.yaml")
        runs = list(doc.get("runs") or [])
        rid = f"run-{len(calls)}"
        # computed_outcomes present -> _post_run_sync skips the runs.db sync and keeps this
        runs.append({"name": rid, "params": {},
                     "computed_outcomes": {"t1": {"evaluated_by": "unsettled", "result": None}}})
        doc["runs"] = runs
        save_yaml_atomic(sdir / "study.yaml", doc)
        return {"ok": True, "returncode": 0, "run_id": rid, "tail": f"sim complete ({n} steps)",
                "steps": n}

    return runner, calls


def test_advance_auto_reruns_an_unsettled_study_at_double_length_then_accepts(tmp_path):
    (tmp_path / "workspace.yaml").write_text("name: t\n", encoding="utf-8")
    inv = tmp_path / "investigations" / "og"
    inv.mkdir(parents=True)
    save_yaml_atomic(inv / "investigation.yaml", {"studies": ["a"]})
    sdir = tmp_path / "studies" / "a"
    sdir.mkdir(parents=True)
    save_yaml_atomic(sdir / "study.yaml",
                     {"name": "a", "claim": "a holds", "emitter": {"kind": "sqlite"},
                      "runtime": {"default_n_steps": 40}})

    runner, calls = _persisting_unsettled_runner(sdir)

    # 1st advance: never-run study -> runs at the declared 40 steps.
    discover.advance_cycle(tmp_path, "og", autonomous=True, runner=runner)
    assert len(calls) == 1 and "--steps 40" in calls[0]
    # the dispatched length is stamped so the next escalation can double it
    assert any(r.get("run_steps") == 40 for r in load_yaml(sdir / "study.yaml")["runs"])

    # 2nd advance: still unsettled -> auto-rerun at DOUBLE (80), within budget.
    discover.advance_cycle(tmp_path, "og", autonomous=True, runner=runner)
    assert len(calls) == 2 and "--steps 80" in calls[1]
    assert any(r.get("run_steps") == 80 for r in load_yaml(sdir / "study.yaml")["runs"])

    # 3rd advance: the cap (2 unsettled runs) is reached -> accept, no further run.
    res3 = discover.advance_cycle(tmp_path, "og", autonomous=True, runner=runner)
    assert len(calls) == 2
    assert not any(r.get("status") == "executed" for r in res3["runs"])


def test_advance_does_not_rerun_a_settled_study(tmp_path):
    """Control: a study whose single run graded by code (not unsettled) is never re-run —
    the escalation is specific to the convergence `unsettled` bucket."""
    (tmp_path / "workspace.yaml").write_text("name: t\n", encoding="utf-8")
    inv = tmp_path / "investigations" / "og"
    inv.mkdir(parents=True)
    save_yaml_atomic(inv / "investigation.yaml", {"studies": ["a"]})
    sdir = tmp_path / "studies" / "a"
    sdir.mkdir(parents=True)
    save_yaml_atomic(sdir / "study.yaml",
                     {"name": "a", "claim": "a holds", "emitter": {"kind": "sqlite"},
                      "runtime": {"default_n_steps": 40},
                      "runs": [{"name": "r1", "params": {},
                                "computed_outcomes": {"t1": {"evaluated_by": "code",
                                                             "result": "PASS"}}}]})
    calls: list[str] = []

    def runner(cmd, ws, **_kw):
        calls.append(cmd)
        return {"ok": True, "returncode": 0, "run_id": "x", "tail": "sim complete"}

    discover.advance_cycle(tmp_path, "og", autonomous=True, runner=runner)
    assert calls == []
