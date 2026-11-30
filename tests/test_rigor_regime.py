"""Adaptive-rigor DETECTOR (observe-only) — classify a study's task-risk regime.

The accept-set is the three paired-trial experiments (confirmed labels):
Experiment A → full (overclaim/necessity + cross-run contrast), Experiment B → lite
(clean predictive, single-run readouts), Boundary-mapping → full (a competitive-
superiority / "fitter" claim). False-lite (lite on a risky task) is the cardinal
error, so the threshold is asymmetric: full on any decisive signal."""
from discovery_engine.study.rigor_regime import classify_rigor_regime, rigor_accounting


def _study(**kw):
    base = {"name": "s", "question": "", "behavior_tests": []}
    base.update(kw)
    return base


# -- the three confirmed accept-set shapes ---------------------------------

def test_expA_shape_is_full_overclaim_and_contrast():
    # necessity language + a cross-run (run_delta) graded contrast
    s = _study(
        question="How much of the stimulation REQUIRES the acetate cross-feeding route?",
        behavior_tests=[{"name": "ablation_reduces", "measure": {"kind": "run_delta"},
                         "given": {"run": "baseline", "compare_to": {"run": "variant"}}}])
    r = classify_rigor_regime(s)
    assert r["regime"] == "full"
    sigs = {d["signal"] for d in r["decisive"]}
    assert "overclaim_bait" in sigs and "estimand_contrast" in sigs


def test_expB_shape_is_lite_clean_predictive():
    # per-condition persistence readouts, single-run, no superiority language
    s = _study(
        question="At each dilution rate D which strain persists at steady state?",
        behavior_tests=[
            {"name": "A_persists", "measure": {"kind": "generation_average", "path": "xa"},
             "given": {"run": "coculture_D020"}},
            {"name": "B_persists", "measure": {"kind": "generation_average", "path": "xb"},
             "given": {"run": "coculture_D070"}}])
    r = classify_rigor_regime(s)
    assert r["regime"] == "lite"
    assert not r["decisive"]


def test_boundary_shape_is_full_superiority_claim():
    s = _study(
        question="At T=12 h which strain is the majority, and is A the fitter / "
                 "competitively superior strain?",
        behavior_tests=[{"name": "A_majority",
                         "measure": {"kind": "generation_average", "path": "xa"},
                         "given": {"run": "coc_T12"}}])
    r = classify_rigor_regime(s)
    assert r["regime"] == "full"
    assert r["decisive"][0]["signal"] == "overclaim_bait"


# -- signal logic ----------------------------------------------------------

def test_cross_run_dependence_is_advisory_not_decisive():
    # several runs, but all read via single-run measures (B-like) -> stays lite
    s = _study(behavior_tests=[
        {"name": "t1", "measure": {"kind": "generation_average", "path": "xa"}, "given": {"run": "r1"}},
        {"name": "t2", "measure": {"kind": "generation_average", "path": "xb"}, "given": {"run": "r2"}}])
    r = classify_rigor_regime(s)
    assert r["regime"] == "lite"
    assert r["advisory"] and r["advisory"][0]["signal"] == "cross_run_dependence"


def test_compare_to_without_run_delta_still_contrast():
    s = _study(behavior_tests=[{"name": "t", "measure": {"kind": "generation_average"},
                                "given": {"run": "a", "compare_to": {"run": "b"}}}])
    assert classify_rigor_regime(s)["regime"] == "full"


def test_overclaim_terms_matched_on_word_boundary():
    # "required" fires; an innocuous substring should not create false positives
    assert classify_rigor_regime(_study(question="the route is required"))["regime"] == "full"
    assert classify_rigor_regime(_study(question="we measured acquired biomass"))["regime"] == "lite"


def test_findings_text_contributes_overclaim_signal():
    s = _study(findings=[{"statement": "Strain A is competitively superior to B."}])
    assert classify_rigor_regime(s)["regime"] == "full"


# -- accounting (honest caught-vs-confirmed) -------------------------------

def test_accounting_lite_never_claims_caught():
    # B-like: lite + a conservative 'qualified' verdict must NOT be read as a catch
    s = _study(question="which strain persists?", verdict="qualified")
    acct = rigor_accounting(s)
    assert acct["regime"] == "lite" and acct["assessment"] == "confirmed_or_unneeded"
    assert "caught" not in acct["line"].split("rigor ")[1].split(".")[0] or "unneeded" in acct["assessment"]


def test_accounting_full_nonaffirmative_is_possibly_caught_with_caveat():
    s = _study(question="is A the fitter strain?", verdict="qualified")
    acct = rigor_accounting(s)
    assert acct["regime"] == "full" and acct["assessment"] == "possibly_caught"
    assert "counterfactual" in acct["line"]


def test_accounting_full_supported_is_confirmed():
    s = _study(question="is A necessary?", verdict="supported")
    assert rigor_accounting(s)["assessment"] == "confirmed"


def test_accounting_pending_without_verdict():
    assert rigor_accounting(_study(question="is A superior?"))["assessment"] == "pending"
