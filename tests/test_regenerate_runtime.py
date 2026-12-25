"""Increment 6 runtime (Master Blueprint): the regenerative-model-search cycle composed end-to-end.

regenerate_model composes realize -> select -> evaluate -> synthesize through three injected seams
(smoke_run / predict / observe). Proofs: the whole cycle runs for an accepted candidate and commits the
supported conclusion + derives a successor; it is deterministic under replay (identical content-addressed
records); and it stops with a typed stage when the graph does not run or nothing discriminates.
"""
from discovery_engine.phases.regenerate import regenerate_model

_BASELINE = {
    "state": {"acetate_flux": {"_value": 1.0}},
    "processes": {"metabolism": {"_type": "process", "address": "local:Metabolism",
                                 "inputs": {"glucose": ["state", "glucose"]},
                                 "outputs": {"acetate": ["state", "acetate_flux"]}}},
    "version": "v1",
}
_CANDIDATE = {
    "id": "H_up",
    "mechanism": "An overflow branch diverts carbon to acetate once the TCA cycle saturates.",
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


def _smoke_run(_candidate):
    return {"acetate_flux": 2.5}                              # the executed candidate's output


def _observe(_condition):
    return {"id": "obs:1", "observable": "acetate_flux", "value": 2.5, "status": "ok",
            "authority": "verified_trace"}


def _run(**over):
    kw = dict(candidate_proposal=_CANDIDATE, baseline=_BASELINE, competing=_COMPETING,
              conditions=_CONDITIONS, predict=_predict, smoke_run=_smoke_run, observe=_observe)
    kw.update(over)
    return regenerate_model(**kw)


def test_full_cycle_realizes_discriminates_evaluates_and_synthesizes():
    out = _run()
    assert out["status"] == "complete" and out["stage"] == "synthesize"
    assert out["realization"]["status"] == "realized" and out["realization"]["version"] == "v2"
    assert out["selection"]["condition"]["name"] == "low_carbon"       # the discriminating condition
    syn = out["synthesis"]
    assert [c["hypothesis"] for c in syn["committed"]] == ["H_up"]      # candidate supported, committed
    assert [r["hypothesis"] for r in syn["residuals"]] == ["H_down"]   # rival a residual
    assert syn["successor_question"] is not None                       # the next cycle is justified
    assert syn["false_resolution_guarded"] is True


def test_cycle_is_deterministic_under_replay():
    a, b = _run(), _run()
    assert [x["id"] for x in a["evaluation"]["assessments"]] == \
           [x["id"] for x in b["evaluation"]["assessments"]]           # identical content-addressed refs
    assert a["synthesis"]["successor_question"]["id"] == b["synthesis"]["successor_question"]["id"]
    assert a["realization"]["predictions"][0]["ref"] == b["realization"]["predictions"][0]["ref"]


def test_stops_at_realize_when_the_candidate_does_not_run():
    def _broken(_c):
        raise RuntimeError("solver did not converge")
    out = _run(smoke_run=_broken)
    assert out["status"] == "smoke_failed" and out["stage"] == "realize"
    assert out["selection"] is None and out["synthesis"] is None       # never selected or synthesized


def test_stops_at_select_when_nothing_discriminates():
    out = _run(conditions=[{"name": "rich"}])                          # only the non-separating condition
    assert out["status"] == "no_experiment" and out["stage"] == "select"
    assert out["evaluation"] is None and out["synthesis"] is None


def test_stops_at_realize_when_the_mechanism_is_unrealizable():
    bad = {**_CANDIDATE, "predictions": [{"observable": "not_in_model"}]}
    out = _run(candidate_proposal=bad)
    assert out["status"] == "invalid" and out["stage"] == "realize"
