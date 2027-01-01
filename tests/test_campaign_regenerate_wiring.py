"""Increment 6 runtime wired into the campaign loop (Master Blueprint).

The campaign composes a regenerative-model-search cycle per job an injected `regenerate_plan` yields,
using the campaign's own smoke_run where the job doesn't override it, and records each as a typed
`regenerate` ActionRecord. Proofs: a committed cycle is recorded `executed` with the conclusion as its
artifact and counts as progress; a typed early stop is recorded without counting; a per-job error is a
`failed_execution` record; and with no plan the step is a no-op (byte-identical).
"""
from discovery_engine.discover.campaign import ActionRecord, _run_regenerate_plan

_BASELINE = {
    "state": {"acetate_flux": {"_value": 1.0}},
    "processes": {"metabolism": {"_type": "process", "address": "local:Metabolism",
                                 "inputs": {"glucose": ["state", "glucose"]},
                                 "outputs": {"acetate": ["state", "acetate_flux"]}}},
    "version": "v1",
}
_CANDIDATE = {
    "id": "H_up",
    "predictions": [{"observable": "acetate_flux", "expected": {"low": 2.0, "high": 3.0}}],
    "provenance": {"mechanism_motif": "add_process+rewire_port:overflow_feedback",
                   "source": "overflow_feedback"},
}
_COMPETING = [{"id": "H_up"}, {"id": "H_down"}]
_CONDITIONS = [{"name": "low_carbon"}, {"name": "rich"}]
_BANDS = {"low_carbon": {"H_up": (2.0, 3.0), "H_down": (0.0, 1.0)},
          "rich":       {"H_up": (1.0, 2.0), "H_down": (1.0, 2.0)}}


def _predict(h, condition):
    lo, hi = _BANDS[condition["name"]][h["id"]]
    return {"observable": "acetate_flux", "low": lo, "high": hi, "hypothesis": h["id"]}


def _observe(_condition):
    return {"id": "obs:1", "observable": "acetate_flux", "value": 2.5, "status": "ok",
            "authority": "verified_trace"}


def _job(**over):
    j = dict(candidate_proposal=_CANDIDATE, baseline=_BASELINE, competing=_COMPETING,
             conditions=_CONDITIONS, predict=_predict, observe=_observe)
    j.update(over)
    return j


def _collector():
    recs: list[ActionRecord] = []
    return recs, (lambda r: recs.append(r) or r)


def test_no_plan_is_a_noop():
    recs, record = _collector()
    # the campaign uses its own smoke_run; a None plan records nothing and reports no progress
    n, _ = _run_regenerate_plan(None, "ws", "inv", {}, {}, smoke_run=lambda c: {}, record=record,
                             cycle_index=1)
    assert n == 0 and recs == []


def test_committed_cycle_is_recorded_executed_and_counts():
    recs, record = _collector()
    # the job overrides smoke_run; the candidate runs to 2.5 -> supports H_up, refutes H_down
    plan = lambda ws, inv, spec, cyc: [_job(smoke_run=lambda c: {"acetate_flux": 2.5})]
    n, _ = _run_regenerate_plan(plan, "ws", "inv", {}, {}, smoke_run=None, record=record, cycle_index=1)
    assert n == 1
    assert len(recs) == 1 and recs[0].kind == "regenerate" and recs[0].target == "H_up"
    assert recs[0].execution_status == "executed"
    assert recs[0].artifacts == ["H_up"]                 # the committed scoped conclusion


def test_campaign_smoke_run_is_used_when_the_job_omits_one():
    recs, record = _collector()
    # the job has no smoke_run; the campaign's injected smoke_run drives the realization
    plan = lambda ws, inv, spec, cyc: [_job()]
    n, _ = _run_regenerate_plan(plan, "ws", "inv", {}, {}, smoke_run=lambda c: {"acetate_flux": 2.5},
                             record=record, cycle_index=2)
    assert n == 1 and recs[0].execution_status == "executed"


def test_typed_early_stop_is_recorded_without_counting():
    recs, record = _collector()
    # only the non-discriminating condition -> no_experiment stop at the select stage
    plan = lambda ws, inv, spec, cyc: [_job(conditions=[{"name": "rich"}],
                                            smoke_run=lambda c: {"acetate_flux": 2.5})]
    n, _ = _run_regenerate_plan(plan, "ws", "inv", {}, {}, smoke_run=None, record=record, cycle_index=1)
    assert n == 0                                        # nothing committed
    assert recs[0].execution_status == "no_experiment" and recs[0].artifacts == []


def test_a_broken_job_is_a_typed_failed_execution():
    recs, record = _collector()
    def _broken(_c):
        raise RuntimeError("runner died")
    plan = lambda ws, inv, spec, cyc: [_job(smoke_run=_broken)]
    n, _ = _run_regenerate_plan(plan, "ws", "inv", {}, {}, smoke_run=None, record=record, cycle_index=1)
    # a smoke-run failure inside regenerate_model is the typed status smoke_failed, still recorded
    assert n == 0 and recs[0].execution_status == "smoke_failed"


def test_a_broken_plan_never_breaks_the_loop():
    recs, record = _collector()
    def _plan(*a):
        raise RuntimeError("plan blew up")
    n, _ = _run_regenerate_plan(_plan, "ws", "inv", {}, {}, smoke_run=None, record=record, cycle_index=1)
    assert n == 0 and recs == []
