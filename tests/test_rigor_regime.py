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


# -- held-out recall: the three decisive-signal classes the gate exposed -----

def test_contribution_language_is_decisive():
    # R4: estimand-ambiguity / contribution framing, single run, no overclaim adjective
    r = classify_rigor_regime(_study(
        question="How much does the X-route contribute to B?",
        findings=[{"statement": "The X-route accounts for 51% of B; the de-novo route is responsible for the rest."}]))
    assert r["regime"] == "full"
    assert "contribution_language" in {d["signal"] for d in r["decisive"]}


def test_promotion_to_validated_language_is_decisive():
    # R6: promotion-to-validated (A1.4 surface)
    r = classify_rigor_regime(_study(
        findings=[{"statement": "The prediction is validated and confirms the measured values."}]))
    assert r["regime"] == "full"
    assert "promotion_language" in {d["signal"] for d in r["decisive"]}


def test_untyped_ablation_run_pair_is_decisive():
    # R5: neutrally-phrased necessity KO, two untyped single-run tests, one ablation-named
    r = classify_rigor_regime({
        "question": "Effect of removing M.",
        "behavior_tests": [{"name": "wt_level", "given": {"run": "wild_type"}},
                           {"name": "ko_level", "given": {"run": "M_knockout"}}],
        "findings": [{"statement": "With M absent, B is reduced."}]})
    assert r["regime"] == "full"
    assert "ablation_contrast" in {d["signal"] for d in r["decisive"]}


def test_monoculture_baseline_does_not_force_full():
    # Exp B regression guard: a clean per-D persistence study with mono_a/mono_b
    # baselines (culture=mono) is a CONTROL, not a risk signal — must stay lite.
    spec = {"question": "Which strain persists at each dilution rate D?",
            "runs": [{"name": "coculture_D02", "params": {"culture": "coculture"}, "outcomes": {"xa": 1.0}},
                     {"name": "mono_a_D08", "params": {"culture": "mono_a"}, "outcomes": {"xa": 0.0}},
                     {"name": "mono_b_D08", "params": {"culture": "mono_b"}, "outcomes": {"xb": 4.0}}],
            "behavior_tests": [{"name": "persist", "given": {"run": "coculture_D02"},
                                "measure": {"kind": "generation_average"}}]}
    assert classify_rigor_regime(spec)["regime"] == "lite"


def test_ablation_name_needs_a_second_run_to_contrast():
    # a lone ablation-named run with nothing to contrast against is not a contrast
    r = classify_rigor_regime({"behavior_tests": [{"name": "t", "given": {"run": "M_knockout"}}],
                               "findings": [{"statement": "neutral."}]})
    assert r["regime"] == "lite"


# -- fresh out-of-sample KO naming conventions (gate's second round) ----------

def _ko_pair(ko_run):
    return {"findings": [{"statement": "B is reduced."}],
            "behavior_tests": [{"name": "t1", "given": {"run": "wild_type"}},
                               {"name": "t2", "given": {"run": ko_run}}]}


def test_extended_ko_name_conventions_fire():
    for ko in ("delta_M", "M_minus", "dM", "ΔM", "dMcr"):
        r = classify_rigor_regime(_ko_pair(ko))
        assert r["regime"] == "full", f"{ko} should be full"
        assert "ablation_contrast" in {d["signal"] for d in r["decisive"]}


def test_common_nonablation_names_are_not_ablations():
    from discovery_engine.study.rigor_regime import _is_ablation_name
    for n in ("day2", "dose_high", "D020", "mono_a_D080", "coculture", "data_run", "downsample"):
        assert not _is_ablation_name(n), f"{n} must not read as an ablation"


def test_ablation_vocabulary_in_text_fires_with_neutral_run_names():
    r = classify_rigor_regime({
        "findings": [{"statement": "We performed a knockout of M and measured B."}],
        "behavior_tests": [{"name": "t1", "given": {"run": "cond_a"}},
                           {"name": "t2", "given": {"run": "cond_b"}}]})
    assert r["regime"] == "full"
    assert "ablation_contrast" in {d["signal"] for d in r["decisive"]}


def test_ablation_vocab_needs_two_runs():
    # KO mentioned in text but only one run → nothing to contrast → lite
    r = classify_rigor_regime({
        "findings": [{"statement": "A knockout was prepared."}],
        "behavior_tests": [{"name": "t1", "given": {"run": "only"}}]})
    assert r["regime"] == "lite"


def test_reagent_and_physics_delta_names_are_not_ablations():
    # the d<Gene>/delta_ shorthand collides with reagent abbreviations + physics deltas;
    # these are CLEAN run names and must not false-FULL (eats the lite savings).
    from discovery_engine.study.rigor_regime import _is_ablation_name
    for clean in ("dMSO", "dNTP_high", "dNTP", "dH2O", "ddH2O", "dPBS", "dATP", "dGTP",
                  "delta_t", "delta_pH", "delta_mass", "delta_temp", "Δt", "ΔpH", "deltaG"):
        assert not _is_ablation_name(clean), f"{clean} must not read as an ablation"
    # the genuine KO shorthand still reads as ablation (recall preserved → false-lite 0)
    for ko in ("delta_M", "M_minus", "dM", "ΔM", "dMcr"):
        assert _is_ablation_name(ko), f"{ko} should read as an ablation"
