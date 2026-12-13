"""E0.5: convergence gate before a value is graded as final.

A graded scalar still drifting at the end of the run is not yet final: compute
its change over the last k% of steps relative to its range; above a threshold the
outcome is marked ``unsettled`` (no verdict → excluded from evidence), not graded.
A measure may declare itself intentionally transient to opt out.
"""
from __future__ import annotations

import polars as pl

from discovery_engine.study import evaluator as se
from discovery_engine.study.evaluator.measures import _series_convergence


def _series(values):
    rows = [{"generation": 1, "time": float(i), "abs_time": float(i), "value": float(v)}
            for i, v in enumerate(values)]
    return pl.DataFrame(rows, schema={"generation": pl.Int64, "time": pl.Float64,
                                      "abs_time": pl.Float64, "value": pl.Float64})


class _Reader:
    def __init__(self, df):
        self._df = df

    def series(self, name):
        return self._df

    def observables(self):
        return ["ratio"]


_MEASURE = {"path": "ratio"}
_PASS_IF = {"op": ">=", "value": 1.5}


def test_still_rising_series_is_unsettled():
    # a steeply-rising ratio (1.40 -> ~1.91): the last 20% of steps still move a
    # large fraction of the full range — not converged.
    rising = [1.40 + 0.013 * i for i in range(40)]
    out = se.evaluate_test({"name": "t", "measure": _MEASURE, "pass_if": _PASS_IF},
                           _Reader(_series(rising)))
    assert out["evaluated_by"] == "unsettled"
    assert out.get("result") is None               # no verdict → not counted as evidence
    assert out["convergence"]["ratio"] > 0.15


def test_settled_tail_is_graded():
    # rose early then flat: by step 80 it plateaus near 1.93, so the last 20 steps
    # barely move relative to the range — converged, graded as final.
    settled = [1.40 + 0.53 * min(i, 80) / 80 for i in range(100)]
    out = se.evaluate_test({"name": "t", "measure": _MEASURE, "pass_if": _PASS_IF},
                           _Reader(_series(settled)))
    assert out["evaluated_by"] == "code"
    assert out["result"] in ("PASS", "FAIL")


def test_transient_measure_opts_out():
    rising = [1.40 + 0.013 * i for i in range(40)]
    m = dict(_MEASURE, transient=True)
    out = se.evaluate_test({"name": "t", "measure": m, "pass_if": _PASS_IF},
                           _Reader(_series(rising)))
    assert out["evaluated_by"] == "code"           # intentionally-transient measure skips the gate


def test_convergence_pure_function():
    assert _series_convergence(_series([1.0] * 5), 0.2)["ratio"] == 0.0     # flat = converged
    c = _series_convergence(_series(list(range(10))), 0.2)
    assert c is not None and c["ratio"] > 0                                 # monotone climb = drifting
    assert _series_convergence(_series([1.0, 2.0]), 0.2) is None            # too short to judge
