"""Increment 3 / Inference kernel, Step 3 (Master Blueprint): compare alternatives, abstain honestly.

`compare_alternatives` adjudicates competing hypotheses from their per-prediction Assessments:
exactly one supported → favored; a tie or weak separation → indistinguishable (abstain); all fail →
anomaly. A positive tally alone never implies the favored hypothesis, and the result is
order-independent with a digest over the full assessment refs.
"""
from __future__ import annotations

from discovery_engine.phases.assessment import (ANOMALY, FAVORED, INCONCLUSIVE, INDISTINGUISHABLE,
                                                OUTSIDE_TOLERANCE, SUPPORTED, compare_alternatives)


def _a(aid, verdict, residual, pred, method="interval_compare@1"):
    return {"id": aid, "verdict": verdict, "residual": residual,
            "prediction_ref": pred, "method": method}


def test_one_supported_rest_failed_is_favored():
    r = compare_alternatives([_a("A:1", SUPPORTED, 0.01, "P:H1"),
                              _a("A:2", OUTSIDE_TOLERANCE, 0.9, "P:H2")])
    assert r["outcome"] == FAVORED and r["favored"] == "P:H1"


def test_two_supported_is_indistinguishable():
    r = compare_alternatives([_a("A:1", SUPPORTED, 0.01, "P:H1"),
                              _a("A:2", SUPPORTED, 0.02, "P:H2")])
    assert r["outcome"] == INDISTINGUISHABLE and r["favored"] is None


def test_all_failed_is_anomaly():
    r = compare_alternatives([_a("A:1", OUTSIDE_TOLERANCE, 0.8, "P:H1"),
                              _a("A:2", OUTSIDE_TOLERANCE, 0.9, "P:H2")])
    assert r["outcome"] == ANOMALY and r["favored"] is None


def test_nothing_admissible_is_inconclusive():
    r = compare_alternatives([{"id": "A:1", "verdict": "not_comparable"}])
    assert r["outcome"] == INCONCLUSIVE


def test_weak_separation_abstains():
    # one supported, but a rival failed by only 0.05 — below the required separation → abstain
    r = compare_alternatives([_a("A:1", SUPPORTED, 0.01, "P:H1"),
                              _a("A:2", OUTSIDE_TOLERANCE, 0.05, "P:H2")], min_separation=0.1)
    assert r["outcome"] == INDISTINGUISHABLE
    # with a clearly separated rival, the same call favors
    r2 = compare_alternatives([_a("A:1", SUPPORTED, 0.01, "P:H1"),
                               _a("A:2", OUTSIDE_TOLERANCE, 0.9, "P:H2")], min_separation=0.1)
    assert r2["outcome"] == FAVORED


def test_order_independent_and_digest_stable():
    xs = [_a("A:1", SUPPORTED, 0.01, "P:H1"), _a("A:2", OUTSIDE_TOLERANCE, 0.9, "P:H2")]
    a = compare_alternatives(xs)
    b = compare_alternatives(list(reversed(xs)))
    assert a["outcome"] == b["outcome"] and a["favored"] == b["favored"]
    assert a["digest"] == b["digest"]            # order-independent identity


def test_digest_changes_when_evidence_changes():
    base = compare_alternatives([_a("A:1", SUPPORTED, 0.01, "P:H1"),
                                 _a("A:2", OUTSIDE_TOLERANCE, 0.9, "P:H2")])
    # a different underlying assessment id (evidence/model/scope changed) → different digest
    changed = compare_alternatives([_a("A:1b", SUPPORTED, 0.01, "P:H1"),
                                    _a("A:2", OUTSIDE_TOLERANCE, 0.9, "P:H2")])
    assert base["digest"] != changed["digest"]


def test_mixed_methods_are_not_comparable():
    r = compare_alternatives([_a("A:1", SUPPORTED, 0.01, "P:H1", method="interval@1"),
                              _a("A:2", OUTSIDE_TOLERANCE, 0.9, "P:H2", method="bayes@1")])
    assert r["outcome"] == INCONCLUSIVE
