"""A1.2 — typed empirical evidence.

A measure and its pass_if band must agree on value_type (absolute vs delta) and
units before any scalar comparison, so an absolute value is never silently
compared against a delta. Declared-only + back-compat: the reject fires when the
band DECLARES a conflicting value_type/units; an undeclared band grades as before.
"""
from __future__ import annotations

import polars as pl

from discovery_engine.study import evaluator as se
from discovery_engine.study.evaluator.grading import _evidence_compat, _measure_value_type


class FakeReader:
    def __init__(self, data):
        self._data = data

    def series(self, name):
        if name not in self._data:
            raise KeyError(name)
        return self._data[name]

    def observables(self):
        return sorted(self._data)


def _series(times, values):
    return pl.DataFrame(
        [{"generation": 0, "time": float(t), "abs_time": float(t), "value": float(v)}
         for t, v in zip(times, values)],
        schema={"generation": pl.Int64, "time": pl.Float64,
                "abs_time": pl.Float64, "value": pl.Float64},
    )


# ── _measure_value_type (inference) ──────────────────────────────────────────

def test_measure_value_type_inference():
    assert _measure_value_type({"kind": "run_delta"}) == "delta"
    assert _measure_value_type({"kind": "config_value"}) == "absolute"
    assert _measure_value_type({}) == "absolute"
    # explicit value_type always wins over the kind inference
    assert _measure_value_type({"kind": "run_delta", "value_type": "absolute"}) == "absolute"


# ── _evidence_compat (pure guard, both directions) ───────────────────────────

def test_evidence_compat_delta_measure_vs_absolute_band_rejected():
    r = _evidence_compat({"kind": "run_delta"}, {"value_type": "absolute", "value": 1.0})
    assert r is not None and "typed-evidence mismatch" in r


def test_evidence_compat_absolute_measure_vs_delta_band_rejected():
    r = _evidence_compat({"kind": "cohort_fraction"}, {"value_type": "delta", "value": 1.0})
    assert r is not None and "typed-evidence mismatch" in r


def test_evidence_compat_unit_mismatch_rejected():
    r = _evidence_compat({"kind": "run_delta", "units": "mM"},
                         {"units": "mM/h", "value": 1.0})
    assert r is not None and "mM" in r and "mM/h" in r


def test_evidence_compat_matching_type_and_units_ok():
    assert _evidence_compat({"kind": "run_delta", "units": "mM"},
                            {"value_type": "delta", "units": "mM", "value": 1.0}) is None


def test_evidence_compat_undeclared_band_passes_through():
    # No value_type / units on the band → back-compat, grades as before.
    assert _evidence_compat({"kind": "run_delta"}, {"op": ">=", "value": 1.0}) is None
    assert _evidence_compat({"kind": "run_delta", "units": "mM"}, {"value": 1.0}) is None


# ── evaluate_test integration ────────────────────────────────────────────────

def _xrun(metric="final_abs_diff", pass_if=None):
    return {
        "name": "treatment-vs-reference",
        "given": {"compare_to": {"run": "reference"}},
        "measure": {"kind": "run_delta", "of": {"readout": "obs.y"},
                    "align": "index", "metric": metric, "units": "mM"},
        "pass_if": pass_if or {"op": ">=", "value": 1.0},
    }


def test_evaluate_rejects_delta_measure_against_absolute_band():
    treat = FakeReader({"obs.y": _series([0, 1, 2], [1.0, 2.0, 5.0])})
    ref = FakeReader({"obs.y": _series([0, 1, 2], [1.0, 1.0, 1.0])})
    t = _xrun(pass_if={"op": ">=", "value": 1.0, "value_type": "absolute"})
    out = se.evaluate_test(t, treat, run_opener=lambda sel: ref)
    assert out["evaluated_by"] == "agent" and "typed-evidence mismatch" in out.get("reason", "")


def test_evaluate_grades_when_band_type_matches():
    treat = FakeReader({"obs.y": _series([0, 1, 2], [1.0, 2.0, 5.0])})
    ref = FakeReader({"obs.y": _series([0, 1, 2], [1.0, 1.0, 1.0])})
    t = _xrun(pass_if={"op": ">=", "value": 1.0, "value_type": "delta", "units": "mM"})
    out = se.evaluate_test(t, treat, run_opener=lambda sel: ref)
    assert out["result"] == "PASS" and out["evaluated_by"] == "code"


def test_evaluate_undeclared_band_still_grades():
    treat = FakeReader({"obs.y": _series([0, 1, 2], [1.0, 2.0, 5.0])})
    ref = FakeReader({"obs.y": _series([0, 1, 2], [1.0, 1.0, 1.0])})
    out = se.evaluate_test(_xrun(), treat, run_opener=lambda sel: ref)
    assert out["result"] == "PASS" and out["evaluated_by"] == "code"
