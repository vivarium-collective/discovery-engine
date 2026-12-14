"""E0.4: apply the precommitted decision rule — out-of-band = anomaly.

The 40-step colony baseline (edge÷core ratio 1.40) sat between both live bands
(h-wave ≤1.2, h-diffusion ≥1.6). The design's rule calls that an anomaly, yet
hypothesize reported "no unexplained anomalies": the finding was keyed by the
behavior-TEST name, so the raw-measure band lookup found nothing and the anomaly
was never raised. E0.4 resolves the observable like `score_support` (test-name ↔
measure field), checks the value against the bands for ITS condition, and carries
the observed value, both bands, and the run id into the request context.
"""
from __future__ import annotations

from discovery_engine.phases.hypotheses import anomalies
from discovery_engine.phases.discrepancy import discrepancies_from_cycle, ANOMALY


def _colony_inv(iv_wave=None, iv_diff=None):
    return {"hypotheses": [
        {"id": "h-wave", "study": "colony", "status": "open",
         "predictions": [{"observable": "ratio", "expected": {"op": "<=", "value": 1.2},
                          "intervention": iv_wave}]},
        {"id": "h-diff", "study": "colony", "status": "open",
         "predictions": [{"observable": "ratio", "expected": {"op": ">=", "value": 1.6},
                          "intervention": iv_diff}]},
    ]}


def _colony_study(observed, params=None, run_id="run-40", measure="edge_core"):
    f = {"evidence": {"from_test": measure, "observed": observed}}
    if params is not None:
        f["evidence"]["params"] = params
    if run_id:
        f["provenance"] = {"run_ids": [run_id]}
    return {"name": "colony",
            "behavior_tests": [{"name": "edge_core", "measure": {"field": "ratio"}}],
            "findings": [f]}


def test_out_of_band_finding_keyed_by_test_name_is_an_anomaly():
    # the colony miss: raw measure "edge_core" ≠ observable "ratio" → old code found no
    # bands → no anomaly. Resolving via behavior_tests now catches the between-bands value.
    a = anomalies(_colony_inv(iv_wave={}, iv_diff={}), [_colony_study(1.40, params={})])
    assert len(a) == 1
    assert a[0]["study"] == "colony" and a[0]["observable"] == "edge_core"
    assert a[0]["observed"] == 1.40


def test_anomaly_carries_both_bands_and_the_run_id():
    a = anomalies(_colony_inv(iv_wave={}, iv_diff={}), [_colony_study(1.40, params={})])[0]
    assert a["bands"] == [{"op": "<=", "value": 1.2}, {"op": ">=", "value": 1.6}]
    assert a["run_id"] == "run-40"


def test_discrepancy_from_the_anomaly_carries_observed_bands_and_run_id():
    a = anomalies(_colony_inv(iv_wave={}, iv_diff={}), [_colony_study(1.40, params={})])
    discs = discrepancies_from_cycle({"signals": {"anomalies": a}})
    assert len(discs) == 1 and discs[0]["kind"] == ANOMALY
    d = discs[0]
    assert d["observed"] == 1.40
    assert d["live_bands"] == [{"op": "<=", "value": 1.2}, {"op": ">=", "value": 1.6}]
    assert d["run_id"] == "run-40"


def test_in_band_value_is_not_an_anomaly():
    # a baseline value satisfying h-diffusion's ≥1.6 band is explained, not a surprise
    assert anomalies(_colony_inv(iv_wave={}, iv_diff={}), [_colony_study(1.93, params={})]) == []


def test_value_is_checked_against_its_own_conditions_bands_only():
    # both bands are predicted FOR the glucose=0.1 arm; the SAME 1.40 is an anomaly under
    # that arm (2 bands target it) but not under glucose=0.9 (no band targets it → no pooling)
    inv = _colony_inv(iv_wave={"glucose": 0.1}, iv_diff={"glucose": 0.1})
    assert len(anomalies(inv, [_colony_study(1.40, params={"glucose": 0.1})])) == 1
    assert anomalies(inv, [_colony_study(1.40, params={"glucose": 0.9})]) == []


def test_legacy_anomaly_detection_without_interventions_unchanged():
    # no intervention on either prediction → pooled against the observable (prior behavior)
    inv = _colony_inv()   # both interventions None
    study = {"name": "colony", "findings": [{"evidence": {"measure": "ratio", "observed": 1.40}}]}
    assert len(anomalies(inv, [study])) == 1
