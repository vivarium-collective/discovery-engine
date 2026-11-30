"""Tests for the adaptive-rigor LITE path in the per-study rigor scorecard
(discovery_engine.reporting.rigor.study_rigor).

PR-2 (the behaviour change) wires the now-cleared regime detector into the
scorecard: a study the detector reads as a LITE task AND that carries the audited
core (findings + a run + an acceptance bar) skips the heavy contrast / robustness
grading, while the audited core still scores. A FULL study (any decisive risk
signal) and a thin / incomplete study are both left on full grading. The
finding-estimand guards (P1/P2/P3) + promotion validation (A1.4) live in the
report linter and are untouched by the regime — they are not exercised here.
"""
from discovery_engine.reporting.rigor import study_rigor, GAP, NA, OK


def _sev(scorecard, dim_id):
    return next(d["severity"] for d in scorecard["dimensions"] if d["id"] == dim_id)


# A clean predictive study with the audited core and NO risk language. The
# detector reads this as a lite task (no overclaim / contribution / promotion
# language, no cross-run contrast), so the heavy design dims are not required.
_LITE = {
    "name": "predict-growth",
    "runs": [{"name": "nominal", "emitter": "sqlite"}],
    "tests": [{"name": "t1", "pass_if": {"metric": "mu", "gt": 0.3}}],
    "findings": [{"tier": "observation",
                  "statement": "Growth rate settles near 0.4 per hour.",
                  "evidence": {"from_test": "t1"}}],
}


# ---------------------------------------------------------------------------
# Lite-eligible study: heavy contrast/robustness dims are relabelled NA.
# ---------------------------------------------------------------------------

def test_lite_study_skips_heavy_contrast_robustness_dims():
    sc = study_rigor(_LITE)
    assert sc["regime"] == "lite"
    # Heavy experimental-design rigor is not required for a lite task.
    for dim in ("replication", "negative_control", "alternatives",
                "mechanism_origin", "metric_calibration", "generality"):
        assert _sev(sc, dim) == NA, dim
    assert "lite rigor regime" in sc["summary"]


def test_lite_is_not_unaudited_core_dims_still_score():
    """lite != unaudited: run-backing, acceptance and claim discipline still grade."""
    sc = study_rigor(_LITE)
    # The run is emitter-backed, so persistence passes — but it is SCORED, not NA.
    assert _sev(sc, "run_persistence") == OK
    # The acceptance / threshold-provenance dim is kept (scored), not skipped.
    assert _sev(sc, "threshold_provenance") != NA
    # claim_discipline is kept (scored), not skipped.
    assert _sev(sc, "claim_discipline") != NA


def test_lite_run_without_emitter_still_gaps_persistence():
    """A lite study whose run is not persisted still flags the run-backing gap —
    the audited core survives the lite down-tier."""
    spec = dict(_LITE, runs=[{"name": "nominal"}])  # no emitter
    sc = study_rigor(spec)
    assert sc["regime"] == "lite"
    assert _sev(sc, "run_persistence") == GAP


# ---------------------------------------------------------------------------
# Full-classified study: scorecard is unchanged (heavy dims still graded).
# ---------------------------------------------------------------------------

def test_full_study_is_unchanged_contribution_language():
    """Contribution language ('accounts for … %') is a decisive risk signal →
    FULL regime → the heavy dims grade exactly as before."""
    spec = dict(_LITE, findings=[{
        "tier": "interpretation",
        "statement": "The glycolysis route accounts for 60% of ATP production.",
        "evidence": {"from_test": "t1"}}])
    sc = study_rigor(spec)
    assert sc["regime"] == "full"
    assert _sev(sc, "replication") == GAP          # single run → still a gap
    assert _sev(sc, "negative_control") == GAP     # no controls → still a gap
    assert "lite rigor regime" not in sc["summary"]


# ---------------------------------------------------------------------------
# Eligibility gate: a lite classification alone does NOT down-tier.
# ---------------------------------------------------------------------------

def test_incomplete_study_without_acceptance_stays_full():
    """Findings + a run but NO acceptance bar is an *incomplete* study, not a
    low-stakes completed one — it keeps full grading so its gaps still flag."""
    spec = {
        "name": "half-authored",
        "runs": [{"name": "r1", "emitter": "sqlite"}],
        "findings": [{"tier": "observation", "statement": "It runs.",
                      "evidence": {"from_test": "t1"}}],
        # no tests / behavior_tests / acceptance_criteria
    }
    sc = study_rigor(spec)
    assert sc["regime"] == "full"
    assert _sev(sc, "replication") == GAP
    assert _sev(sc, "negative_control") == GAP


def test_study_with_no_runs_stays_full():
    spec = {
        "name": "no-runs",
        "tests": [{"name": "t1", "pass_if": {"metric": "mu", "gt": 0.3}}],
        "findings": [{"tier": "observation", "statement": "x",
                      "evidence": {"from_test": "t1"}}],
    }
    sc = study_rigor(spec)
    assert sc["regime"] == "full"
    assert _sev(sc, "replication") == GAP


def test_empty_spec_is_unchanged_backcompat():
    """study_rigor({}) must be byte-for-byte the pre-lite behaviour: it is not
    lite-eligible (no findings / runs / acceptance), so it keeps full grading."""
    sc = study_rigor({})
    assert sc["regime"] == "full"
    assert sc["score"]["total"] == 13
    assert _sev(sc, "replication") == GAP


def test_regime_field_always_present():
    assert study_rigor({})["regime"] == "full"
    assert study_rigor(_LITE)["regime"] == "lite"
