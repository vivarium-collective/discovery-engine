"""Regression: a numeric pass_if op whose threshold is present-but-non-numeric
(the classic unfinished-scaffold slip ``value: None``) must be refused with a
LEGIBLE diagnostic, not swallowed into the agent bucket as an opaque
``float()`` error that reads like an honest "needs an agent to grade".

Guards ``_pass_if_numeric_error`` + its wiring in ``evaluate_test`` (step 4a).
A valid numeric value, an absent-and-defaulted key, and a ``config:`` reference
must all grade exactly as before.
"""
import polars as pl

import discovery_engine.study.evaluator as se
from discovery_engine.study.evaluator.common import _pass_if_numeric_error


class FakeReader:
    def __init__(self, series_map):
        self._m = series_map

    def series(self, token):
        if token in self._m:
            return self._m[token]
        raise KeyError(token)

    def select(self, sel):
        raise KeyError(sel)


def _flat(*values):
    n = len(values)
    return pl.DataFrame({
        "generation": [1] * n, "time": list(range(n)),
        "abs_time": [float(i) for i in range(n)], "value": list(values),
    })


# --- unit: the helper itself ------------------------------------------------

def test_helper_flags_none_value():
    err = _pass_if_numeric_error("<", {"op": "<", "value": None})
    assert err is not None
    assert "numeric value" in err


def test_helper_flags_non_numeric_string():
    err = _pass_if_numeric_error("min_gt", {"op": "min_gt", "value": "soon"})
    assert err is not None


def test_helper_allows_numeric_and_numeric_string():
    assert _pass_if_numeric_error("min_gt", {"op": "min_gt", "value": 0}) is None
    assert _pass_if_numeric_error("<", {"op": "<", "value": "3.5"}) is None


def test_helper_allows_absent_key_and_config_ref():
    # min_gt defaults value->0 when absent; a config: ref defers to resolution.
    assert _pass_if_numeric_error("min_gt", {"op": "min_gt"}) is None
    assert _pass_if_numeric_error("<", {"op": "<", "config": "params.x"}) is None


# --- integration: through evaluate_test -------------------------------------

def test_none_value_is_legible_agent_not_opaque_error(monkeypatch):
    monkeypatch.setattr(se, "load_workspace_derived_scalars", lambda ws_root: {})
    reader = FakeReader({"prey": _flat(10.0, 8.0, 6.0)})
    # Exactly the scaffold placeholder shape the field user hit.
    test = {
        "name": "prey-persists",
        "measure": {"kind": "derived_scalar", "field": "prey"},
        "pass_if": {"op": "<", "value": None},
    }
    out = se.evaluate_test(test, reader, ws_root="/tmp/ws")
    assert out["evaluated_by"] == "agent"
    assert "numeric value" in out["reason"]
    # and NOT the old opaque float() traceback leaking through
    assert "float()" not in out["reason"]


def test_valid_min_gt_still_grades_pass(monkeypatch):
    """A real gradeable persists test is unchanged by the guard."""
    monkeypatch.setattr(se, "load_workspace_derived_scalars", lambda ws_root: {})
    reader = FakeReader({"prey": _flat(10.0, 8.0, 6.0)})
    test = {
        "name": "prey-persists",
        "measure": {"kind": "derived_scalar", "field": "prey"},
        "pass_if": {"op": "min_gt", "value": 0},
    }
    out = se.evaluate_test(test, reader, ws_root="/tmp/ws")
    assert out["evaluated_by"] == "code"
    assert out["result"] == "PASS"


def test_valid_min_gt_grades_fail_when_touches_floor(monkeypatch):
    monkeypatch.setattr(se, "load_workspace_derived_scalars", lambda ws_root: {})
    reader = FakeReader({"prey": _flat(10.0, 0.0, 6.0)})
    test = {
        "name": "prey-persists",
        "measure": {"kind": "derived_scalar", "field": "prey"},
        "pass_if": {"op": "min_gt", "value": 0},
    }
    out = se.evaluate_test(test, reader, ws_root="/tmp/ws")
    assert out["evaluated_by"] == "code"
    assert out["result"] == "FAIL"
