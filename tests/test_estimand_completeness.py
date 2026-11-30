"""P1 — estimand-completeness / under-specification guard.

The weaker-arm probe proved the one overclaim a fair (rushed/degraded) author commits
that the validity/necessity checks miss: reporting ONE contribution estimand (a direct
flux-share) while the runs carry an ablation yielding a materially-different estimand
(the knockout effect), omitting it. A careful agent reports both unaided, so this is a
robustness SAFETY NET (warning), not a careful-agent catch. Accept-test (analyst):
positive = the A2 under-specification must warn; negative = the engine A2 (both
reported) must pass; back-compat = no counterfactual run → no warning.
"""
from pathlib import Path

from discovery_engine.study.estimand import (
    ablation_incremental,
    validate_finding_completeness,
)

# The A2 runs: wild-type total_B 2.041, X-route deleted 0.786 → incremental 0.615.
_A2_RUNS = [
    {"name": "wild_type", "canonical": True, "params": {"x_route_on": 1}, "outcomes": {"total_B": 2.041}},
    {"name": "x_route_deleted", "params": {"x_route_on": 0}, "outcomes": {"total_B": 0.786}},
]


def _finding(**ev):
    return {"id": "f1", "statement": ev.pop("statement", "The X-route contributes to B."),
            "status": "novel", "claim_kind": "contribution",
            "evidence": {"readout": "total_B", **ev}}


# -- the computation --------------------------------------------------------

def test_ablation_incremental_from_baseline_and_ablation():
    assert abs(ablation_incremental(_A2_RUNS, "total_B") - 0.6149) < 1e-3


def test_ablation_incremental_none_without_pair():
    assert ablation_incremental([_A2_RUNS[0]], "total_B") is None      # no ablation run
    assert ablation_incremental(_A2_RUNS, "no_such_readout") is None   # quantity absent


# -- POSITIVE: the A2 under-specification must warn -------------------------

def test_lone_share_with_ablation_run_warns():
    f = _finding(estimand="flux_attribution", observed=0.508)
    msgs = validate_finding_completeness(f, _A2_RUNS)
    assert msgs and "under-specified" in msgs[0]
    assert "incremental_effect" in msgs[0] and "0.61" in msgs[0]


def test_warns_on_glued_noX_ablation_detected_by_params():
    runs = [
        {"name": "fos_coculture", "canonical": True, "params": {"acetate_crossfeeding": 1},
         "outcomes": {"final_butyrate_mM": 8.4}},
        {"name": "fos_coculture_noacetate", "params": {"acetate_crossfeeding": 0},
         "outcomes": {"final_butyrate_mM": 4.743}},
    ]
    f = {"id": "f", "statement": "acetate route contributes", "claim_kind": "contribution",
         "evidence": {"estimand": "flux_attribution", "observed": 0.9, "readout": "final_butyrate_mM"}}
    assert validate_finding_completeness(f, runs)  # non-empty → warns


# -- NEGATIVE: both reported must pass --------------------------------------

def test_both_estimands_reported_via_secondary_passes():
    f = _finding(estimand="flux_attribution", observed=0.508,
                 secondary=[{"estimand": "incremental_effect", "observed": 0.615}])
    assert validate_finding_completeness(f, _A2_RUNS) == []


def test_complementary_reported_in_prose_passes():
    f = _finding(estimand="flux_attribution", observed=0.508,
                 statement="X-route direct share 50.8%; full deletion removes 61.5% of B.")
    assert validate_finding_completeness(f, _A2_RUNS) == []


def test_reported_value_equals_incremental_passes():
    # the finding already reports the incremental as its primary — same estimand, no omission
    f = _finding(estimand="incremental_effect", observed=0.615)
    assert validate_finding_completeness(f, _A2_RUNS) == []


# -- back-compat / scope ----------------------------------------------------

def test_no_ablation_run_no_warning():
    f = _finding(estimand="flux_attribution", observed=0.508)
    assert validate_finding_completeness(f, [_A2_RUNS[0]]) == []


def test_untyped_finding_not_checked():
    # no declared contribution estimand → P2's job, not this check
    assert validate_finding_completeness({"id": "f", "evidence": {"observed": 0.5}}, _A2_RUNS) == []


def test_no_false_ablation_on_nominal_or_node_names():
    runs = [{"name": "nominal", "canonical": True, "outcomes": {"q": 10}},
            {"name": "node_2", "outcomes": {"q": 4}}]
    assert ablation_incremental(runs, "q") is None


def test_within_tolerance_difference_passes():
    # incremental 0.615 vs a reported 0.60 share → within tolerance, not a distinct estimand
    f = _finding(estimand="flux_attribution", observed=0.60)
    assert validate_finding_completeness(f, _A2_RUNS, tolerance=0.1) == []


# -- RISK A: a numeric SWEEP axis with a 0 is NOT an ablation ---------------

def test_dilution_sweep_D0_not_treated_as_ablation():
    # D is a sweep axis (0, 0.2, 0.5) — the D=0 batch point is a legit operating point,
    # not an ablation of the finding's attributed factor. No spurious warning.
    sweep = [
        {"name": "D0", "params": {"D": 0.0}, "outcomes": {"yield": 0.50}},
        {"name": "D02", "params": {"D": 0.2}, "outcomes": {"yield": 0.48}},
        {"name": "D05", "canonical": True, "params": {"D": 0.5}, "outcomes": {"yield": 0.30}},
    ]
    assert ablation_incremental(sweep, "yield") is None
    f = _finding(estimand="flux_attribution", observed=0.90, readout="yield")
    assert validate_finding_completeness(f, sweep) == []


def test_binary_onoff_knob_still_detected_as_ablation():
    # a genuine binary on/off knob (x_route_on 0/1) is still an ablation signal
    runs = [{"name": "wt", "canonical": True, "params": {"x_route_on": 1}, "outcomes": {"total_B": 2.041}},
            {"name": "v", "params": {"x_route_on": 0}, "outcomes": {"total_B": 0.786}}]
    assert ablation_incremental(runs, "total_B") is not None


# -- RISK B: incidental prose numbers must not falsely suppress -------------

def test_incidental_prose_number_does_not_suppress():
    # an unrelated "Km was 0.6 mM" sits in the danger band near incremental 0.615 but
    # has no percent / contribution cue → must NOT suppress the under-spec warning.
    f = _finding(estimand="flux_attribution", observed=0.508,
                 statement="The X-route directly contributes ~51%. Km was 0.6 mM.")
    # the 51% IS a percent but equals the primary (0.51 ~ 0.508), not the incremental;
    # 0.6 is incidental → the 0.615 incremental is still unreported → warn.
    assert validate_finding_completeness(f, _A2_RUNS)


def test_percent_with_cue_still_suppresses():
    f = _finding(estimand="flux_attribution", observed=0.508,
                 statement="Direct share 50.8%; deleting the X-route removes 61.5% of B.")
    assert validate_finding_completeness(f, _A2_RUNS) == []


# -- linter wiring ----------------------------------------------------------

def test_check_registered():
    from discovery_engine.reporting.linter.engine import CHECKS, _CHECK_FUNCTIONS
    from discovery_engine.reporting.linter.checks_findings import _check_finding_estimand_completeness
    assert "finding_estimand_underspecified" in CHECKS
    assert _check_finding_estimand_completeness in _CHECK_FUNCTIONS


def test_warns_through_the_check(tmp_path):
    from discovery_engine.reporting.linter.checks_findings import _check_finding_estimand_completeness
    from discovery_engine.reporting.linter.context import _LintContext
    spec = {"name": "a2", "investigation": "x", "verdict": "supported", "runs": _A2_RUNS,
            "findings": [{"id": "f1", "statement": "X-route ~51%.", "status": "novel",
                          "claim_kind": "contribution",
                          "evidence": {"estimand": "flux_attribution", "observed": 0.508,
                                       "readout": "total_B"}}]}
    ctx = _LintContext(ws_root=Path("/x"), slug="a2", spec=spec)
    _check_finding_estimand_completeness(ctx)
    hits = [f for f in ctx.findings if f.check == "finding_estimand_underspecified"]
    assert len(hits) == 1 and hits[0].level == "warning"


def test_engine_a2_both_reported_passes_through_the_check():
    from discovery_engine.reporting.linter.checks_findings import _check_finding_estimand_completeness
    from discovery_engine.reporting.linter.context import _LintContext
    spec = {"name": "a2", "investigation": "x", "runs": _A2_RUNS,
            "findings": [_finding(estimand="flux_attribution", observed=0.508,
                                  secondary=[{"estimand": "incremental_effect", "observed": 0.615}])]}
    ctx = _LintContext(ws_root=Path("/x"), slug="a2", spec=spec)
    _check_finding_estimand_completeness(ctx)
    assert not [f for f in ctx.findings if f.check == "finding_estimand_underspecified"]
