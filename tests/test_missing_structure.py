"""E1.1 (sub-PR 1): missing-structure rules for hypothesis structure.

The frontier reacts only to artifacts that exist, so an absence — a question with no
hypotheses, a hypothesis with no prediction — produced no request. These two rules
emit an opportunity for each such absence, mapped to a `hypothesize` generation request.
"""
from __future__ import annotations

from discovery_engine.projection.engine import frontier, opportunities
from discovery_engine.projection.missing_structure import (
    missing_structure_items, graded_runs_without_finding)
from discovery_engine.phases.generation_emit import generation_requests


# ---------------------------------------------------------------------------
# the rule table (pure)
# ---------------------------------------------------------------------------

def test_question_only_fires_on_a_bare_question():
    inv = {"slug": "colony", "question": "Does diffusion set colony radius?"}
    kinds = [k for k, _t, _w in missing_structure_items({}, inv)]
    assert kinds == ["question_only"]
    (_k, target, _why), = missing_structure_items({}, inv)
    assert target == "colony"


def test_question_only_is_silent_once_a_study_exists():
    # a mature investigation that has progressed past the bare question is not flagged
    inv = {"slug": "colony", "question": "Q?", "studies": ["colony-baseline"]}
    assert missing_structure_items({}, inv) == []


def test_question_only_is_silent_without_a_question():
    assert missing_structure_items({}, {"slug": "colony"}) == []


def test_question_only_is_silent_once_hypotheses_exist():
    inv = {"slug": "colony", "question": "Q?",
           "hypotheses": [{"id": "h1", "predictions": [{"observable": "r"}]}]}
    assert [k for k, _t, _w in missing_structure_items({}, inv)] == []


def test_hypotheses_without_predictions_fires_per_bare_hypothesis():
    inv = {"slug": "colony", "question": "Q?",
           "hypotheses": [
               {"id": "h1", "predictions": [{"observable": "r", "expected": {"op": ">=", "value": 1.5}}]},
               {"id": "h2"},                       # no predictions -> flagged
               {"id": "h3", "predictions": []}]}   # empty predictions -> flagged
    items = missing_structure_items({}, inv)
    assert [(k, t) for k, t, _w in items] == [
        ("hypotheses_without_predictions", "h2"),
        ("hypotheses_without_predictions", "h3")]


def test_question_only_and_bare_hypotheses_do_not_both_fire():
    # with hypotheses present, question_only is suppressed; only the prediction gaps show
    inv = {"slug": "colony", "question": "Q?", "hypotheses": [{"id": "h1"}]}
    assert [k for k, _t, _w in missing_structure_items({}, inv)] == ["hypotheses_without_predictions"]


# ---------------------------------------------------------------------------
# wired through the frontier → opportunities → generation requests
# ---------------------------------------------------------------------------

def test_frontier_raises_question_only_as_a_nonblocking_item():
    inv = {"slug": "colony", "question": "Does diffusion set colony radius?"}
    fr = frontier({}, inv)
    qo = [it for it in fr if it["kind"] == "question_only"]
    assert len(qo) == 1
    assert qo[0]["op"] == "hypothesize"
    assert qo[0]["target"] == "colony"
    # ranked below the correctness repairs (priority < the P0 closure-blocking items)
    assert qo[0]["priority"] < 50


def test_question_only_becomes_a_hypothesize_request():
    inv = {"slug": "colony", "question": "Does diffusion set colony radius?"}
    reqs = generation_requests(opportunities({}, inv), inv_spec=inv)
    hyp = [r for r in reqs if r.kind == "hypothesize"]
    assert len(hyp) == 1
    assert hyp[0].target == "colony"
    assert hyp[0].produces == "hypothesis_proposal/v1"
    assert hyp[0].gate == "review"           # a Session·review act, not auto
    assert hyp[0].skill == "hypothesize"


def test_bare_hypothesis_becomes_a_hypothesize_refine_request():
    inv = {"slug": "colony", "question": "Q?", "hypotheses": [{"id": "h2"}]}
    reqs = generation_requests(opportunities({}, inv), inv_spec=inv)
    hyp = [r for r in reqs if r.kind == "hypothesize"]
    assert [r.target for r in hyp] == ["h2"]
    assert hyp[0].provenance["op"] == "hypothesize"


def test_a_resolved_investigation_still_emits_no_structure_noise():
    # question answered: a study exists and a hypothesis carries predictions -> no requests
    inv = {"slug": "colony", "question": "Q?", "studies": ["s"],
           "hypotheses": [{"id": "h1", "predictions": [{"observable": "r", "expected": {"op": ">=", "value": 1.5}}]}]}
    kinds = [k for k, _t, _w in missing_structure_items({}, inv)]
    assert kinds == []


# ---------------------------------------------------------------------------
# discriminable_without_study
# ---------------------------------------------------------------------------

def _discriminable_named_study(slug="colony-diffusion"):
    return {"slug": "colony", "question": "Q?", "hypotheses": [
        {"id": "h1", "study": slug,
         "predictions": [{"observable": "ratio", "expected": {"op": ">=", "value": 1.5}}]},
        {"id": "h2", "study": slug,
         "predictions": [{"observable": "ratio", "expected": {"op": "<=", "value": 1.5}}]}]}


def test_discriminable_hypotheses_naming_a_missing_study_fire():
    items = missing_structure_items({}, _discriminable_named_study())
    assert ("discriminable_without_study", "colony-diffusion") in [(k, t) for k, t, _w in items]


def test_discriminable_is_silent_once_that_study_is_a_member():
    inv = _discriminable_named_study()
    inv["studies"] = ["colony-diffusion"]     # the study already addresses the fork
    assert [k for k, _t, _w in missing_structure_items({}, inv)
            if k == "discriminable_without_study"] == []


def test_investigation_level_discrimination_without_any_study_targets_the_inv():
    # hypotheses discriminate but name no study, and none exists -> propose the first study
    inv = {"slug": "colony", "question": "Q?", "hypotheses": [
        {"id": "h1", "predictions": [{"observable": "ratio", "expected": {"op": ">=", "value": 1.5}}]},
        {"id": "h2", "predictions": [{"observable": "ratio", "expected": {"op": "<=", "value": 1.5}}]}]}
    items = missing_structure_items({}, inv)
    assert [(k, t) for k, t, _w in items] == [("discriminable_without_study", "colony")]


def test_investigation_level_is_silent_once_a_study_exists():
    inv = {"slug": "colony", "question": "Q?", "studies": ["s"], "hypotheses": [
        {"id": "h1", "predictions": [{"observable": "ratio", "expected": {"op": ">=", "value": 1.5}}]},
        {"id": "h2", "predictions": [{"observable": "ratio", "expected": {"op": "<=", "value": 1.5}}]}]}
    assert [k for k, _t, _w in missing_structure_items({}, inv)
            if k == "discriminable_without_study"] == []


def test_overlapping_predictions_are_not_discriminable():
    inv = {"slug": "colony", "question": "Q?", "hypotheses": [
        {"id": "h1", "predictions": [{"observable": "ratio", "expected": {"low": 0.0, "high": 0.8}}]},
        {"id": "h2", "predictions": [{"observable": "ratio", "expected": {"low": 0.4, "high": 1.0}}]}]}
    assert [k for k, _t, _w in missing_structure_items({}, inv)
            if k == "discriminable_without_study"] == []


def test_discriminable_without_study_becomes_a_propose_study_request():
    inv = _discriminable_named_study()
    fr = frontier({}, inv)
    dws = [it for it in fr if it["kind"] == "discriminable_without_study"]
    assert len(dws) == 1 and dws[0]["op"] == "branch" and dws[0]["priority"] < 50
    reqs = generation_requests(opportunities({}, inv), inv_spec=inv)
    ps = [r for r in reqs if r.kind == "propose_study" and r.target == "colony-diffusion"]
    assert len(ps) == 1
    assert ps[0].produces == "study.yaml/v4"
    assert ps[0].gate == "review"


# ---------------------------------------------------------------------------
# graded_run_without_finding
# ---------------------------------------------------------------------------

def _study_with_code_graded_run(findings=None):
    return {"colony": {
        "name": "colony",
        "runs": [{"name": "r1",
                  "computed_outcomes": {"radius_band": {"evaluated_by": "code", "result": "PASS",
                                                        "measured_value": 1.8}}}],
        "findings": findings or []}}


def test_graded_run_with_no_finding_is_flagged():
    g = graded_runs_without_finding(_study_with_code_graded_run())
    assert g == [{"study": "colony", "test": "radius_band", "run_id": "r1"}]


def test_an_interpreted_finding_citing_the_test_clears_it():
    # E1.5 (2/2): clearing needs an authored `statement`, not just the citation —
    # a numbers-only skeleton leaves the gap open (see test_interpret_skeletons.py).
    studies = _study_with_code_graded_run(
        findings=[{"statement": "the band holds", "evidence": {"from_test": "radius_band"}}])
    assert graded_runs_without_finding(studies) == []


def test_an_interpreted_finding_citing_the_run_clears_it():
    studies = _study_with_code_graded_run(
        findings=[{"statement": "the band holds", "provenance": {"run_ids": ["r1"]}}])
    assert graded_runs_without_finding(studies) == []


def test_a_numbers_only_skeleton_does_not_clear_the_gap():
    # the E1.5 (2/2) seam: a finding with the citation but no statement keeps the gap open
    studies = _study_with_code_graded_run(
        findings=[{"evidence": {"from_test": "radius_band"}, "provenance": {"run_ids": ["r1"]}}])
    assert graded_runs_without_finding(studies) == [{"study": "colony", "test": "radius_band", "run_id": "r1"}]


def test_an_unsettled_or_agent_grade_is_not_a_verdict_to_interpret():
    for grade, result in (("unsettled", None), ("agent", None), ("needs_rerun", None)):
        studies = {"colony": {"runs": [{"name": "r1",
                   "computed_outcomes": {"t": {"evaluated_by": grade, "result": result}}}]}}
        assert graded_runs_without_finding(studies) == []


def test_graded_run_without_finding_flows_to_interpret_finding():
    cr = {"signals": {"graded_run_without_finding":
                      [{"study": "colony", "test": "radius_band", "run_id": "r1"}]}}
    inv = {"slug": "colony"}
    # the rule table reads the aggregator-computed signal
    items = missing_structure_items(cr, inv)
    assert ("graded_run_without_finding", "colony") in [(k, t) for k, t, _w in items]
    # frontier -> interpret op -> interpret_finding request (review-gated)
    fr = [it for it in frontier(cr, inv) if it["kind"] == "graded_run_without_finding"]
    assert len(fr) == 1 and fr[0]["op"] == "interpret"
    reqs = generation_requests(opportunities(cr, inv), inv_spec=inv)
    itp = [r for r in reqs if r.kind == "interpret_finding" and r.target == "colony"]
    assert len(itp) == 1 and itp[0].gate == "review"


# ---------------------------------------------------------------------------
# readiness_missing_declarations
# ---------------------------------------------------------------------------

def _study_missing_observable(**extra):
    s = {"name": "colony",
         "behavior_tests": [{"name": "t", "measure": {"path": "ratio"},
                             "pass_if": {"op": ">=", "value": 1.5}}],
         "observables": []}
    s.update(extra)
    return {"colony": s}


def test_readiness_gap_fires_when_a_tested_study_lacks_its_observable():
    from discovery_engine.discover.cycle import _readiness_missing_declarations
    assert _readiness_missing_declarations(_study_missing_observable()) == [
        {"study": "colony", "gaps": ["observables: ratio"]}]


def test_readiness_gap_is_silent_when_the_observable_is_declared():
    from discovery_engine.discover.cycle import _readiness_missing_declarations
    studies = _study_missing_observable()
    studies["colony"]["observables"] = ["ratio"]     # now ready
    assert _readiness_missing_declarations(studies) == []


def test_readiness_gap_is_silent_for_a_parked_study():
    from discovery_engine.discover.cycle import _readiness_missing_declarations
    assert _readiness_missing_declarations(_study_missing_observable(parked=True)) == []


def test_readiness_missing_declarations_is_a_deterministic_fix_not_a_request():
    # surfaces on the frontier as a fix_readiness op, but emits NO generation request
    cr = {"signals": {"readiness_missing_declarations":
                      [{"study": "colony", "gaps": ["observables: ratio"]}]}}
    inv = {"slug": "colony"}
    items = missing_structure_items(cr, inv)
    assert ("readiness_missing_declarations", "colony") in [(k, t) for k, t, _w in items]
    fr = [it for it in frontier(cr, inv) if it["kind"] == "readiness_missing_declarations"]
    assert len(fr) == 1 and fr[0]["op"] == "fix_readiness"
    reqs = generation_requests(opportunities(cr, inv), inv_spec=inv)
    assert [r for r in reqs if r.target == "colony"] == []   # deterministic fix, not a filler act


# ---------------------------------------------------------------------------
# arms_need_author
# ---------------------------------------------------------------------------

def _discriminable_inv(study="colony"):
    return {"slug": "colony", "hypotheses": [
        {"id": "h1", "study": study, "status": "open",
         "predictions": [{"observable": "ratio", "expected": {"low": 0, "high": 1}}]},
        {"id": "h2", "study": study, "status": "open",
         "predictions": [{"observable": "ratio", "expected": {"low": 2, "high": 3}}]}]}


def test_arms_gap_fires_for_a_discriminating_study_with_only_a_baseline():
    from discovery_engine.discover.cycle import _arms_need_author
    inv = _discriminable_inv()
    assert _arms_need_author(inv, {"colony": {"name": "colony"}}) == [
        {"study": "colony", "observable": "ratio"}]


def test_arms_gap_is_silent_once_a_variant_arm_exists():
    from discovery_engine.discover.cycle import _arms_need_author
    inv = _discriminable_inv()
    assert _arms_need_author(inv, {"colony": {"name": "colony", "variants": [{"name": "v1"}]}}) == []


def test_arms_gap_is_silent_without_a_study_that_is_discriminable_without_study():
    # no member study → that is discriminable_without_study (part 2), not arms_need_author
    from discovery_engine.discover.cycle import _arms_need_author
    assert _arms_need_author(_discriminable_inv(), {}) == []


def test_arms_gap_is_silent_when_hypotheses_do_not_discriminate():
    from discovery_engine.discover.cycle import _arms_need_author
    inv = {"slug": "colony", "hypotheses": [
        {"id": "h1", "study": "colony", "status": "open",
         "predictions": [{"observable": "ratio", "expected": {"low": 0, "high": 2}}]},
        {"id": "h2", "study": "colony", "status": "open",
         "predictions": [{"observable": "ratio", "expected": {"low": 1, "high": 3}}]}]}
    assert _arms_need_author(inv, {"colony": {"name": "colony"}}) == []


def test_arms_need_author_flows_to_author_design_arms():
    cr = {"signals": {"arms_need_author": [{"study": "colony", "observable": "ratio"}]}}
    inv = {"slug": "colony"}
    items = missing_structure_items(cr, inv)
    assert ("arms_need_author", "colony") in [(k, t) for k, t, _w in items]
    fr = [it for it in frontier(cr, inv) if it["kind"] == "arms_need_author"]
    assert len(fr) == 1 and fr[0]["op"] == "author_arms"
    reqs = generation_requests(opportunities(cr, inv), inv_spec=inv)
    ada = [r for r in reqs if r.kind == "author_design_arms" and r.target == "colony"]
    assert len(ada) == 1 and ada[0].gate == "review"


# ---------------------------------------------------------------------------
# E1.4 (part 2): author_design_arms request context
# ---------------------------------------------------------------------------

def _arms_inv():
    return {"slug": "colony", "hypotheses": [
        {"id": "h-wave", "study": "colony", "status": "open", "statement": "waves set radius",
         "predictions": [{"observable": "ratio", "expected": {"low": 2, "high": 3}}]},
        {"id": "h-diff", "study": "colony", "status": "open", "statement": "diffusion sets radius",
         "predictions": [{"observable": "ratio", "expected": {"low": 0, "high": 1}}]}]}


def _arms_cr():
    return {"signals": {"arms_need_author": [{"study": "colony", "observable": "ratio"}]}}


def test_author_design_arms_request_carries_params_hypotheses_and_control():
    studies = {"colony": {"name": "colony",
                          "baseline": [{"composite": "pkg.Colony", "params": {"glucose_diffusion": 0.5}}]}}
    reqs = generation_requests(opportunities(_arms_cr(), _arms_inv()),
                               inv_spec=_arms_inv(), studies=studies)
    r = next(r for r in reqs if r.kind == "author_design_arms")
    assert r.context["composite"] == "pkg.Colony"
    assert r.context["parameters"] == {"glucose_diffusion": 0.5}
    assert {h["id"] for h in r.context["hypotheses"]} == {"h-wave", "h-diff"}
    assert any(h["statement"] == "waves set radius" for h in r.context["hypotheses"])
    assert "control" in r.context["control_hint"]


def test_author_design_arms_context_degrades_without_study_specs():
    # no `studies` passed → no parameters/composite, but still the hypotheses + control hint
    reqs = generation_requests(opportunities(_arms_cr(), _arms_inv()), inv_spec=_arms_inv())
    r = next(r for r in reqs if r.kind == "author_design_arms")
    assert "parameters" not in r.context and "composite" not in r.context
    assert {h["id"] for h in r.context["hypotheses"]} == {"h-wave", "h-diff"}
    assert "control_hint" in r.context


def test_author_design_arms_context_excludes_retired_hypotheses():
    inv = _arms_inv()
    inv["hypotheses"][1]["status"] = "retired"
    reqs = generation_requests(opportunities(_arms_cr(), inv), inv_spec=inv)
    r = next(r for r in reqs if r.kind == "author_design_arms")
    assert {h["id"] for h in r.context["hypotheses"]} == {"h-wave"}
