"""E1.1 capstone — colony-replay integration (the roadmap's "Done when").

The 13-Dec colony run needed 11 manual hand-offs because the frontier reacts only
to artifacts that exist: an *absence* produced no request. E1.1's missing-structure
rules close that. This test replays the colony investigation from the bare question
through its lifecycle states and asserts that at each checkpoint where a human acted
by hand, the engine now emits the matching typed `GenerationRequest` — through the
FULL seam: ``run_cycle`` (signals) → ``opportunities`` (frontier) → ``generation_requests``.

Scope (per the Dec-13 decision): the six missing-structure rules E1.1 owns, plus the
acquire-model checkpoint, which is served by the pre-existing ``capability_gap`` path
(``build_process`` → ``acquire_model``) rather than a duplicate rule. The two
install/compose rules (``component_not_installed`` / ``components_without_composite``)
are E2.1's lane and are not asserted here.
"""
from __future__ import annotations

from discovery_engine.discover.cycle import run_cycle
from discovery_engine.projection.engine import frontier, opportunities
from discovery_engine.phases.generation_emit import generation_requests


def _seam(inv_spec, studies=None, capability_gaps=None):
    """Run the real seam and return (request kinds by target, frontier item kinds)."""
    cr = run_cycle(inv_spec, studies or {})
    if capability_gaps is not None:
        cr["capability_gaps"] = capability_gaps
    reqs = generation_requests(opportunities(cr, inv_spec), inv_spec=inv_spec)
    req_by_target = {(r.kind, r.target) for r in reqs}
    fr_kinds = {it["kind"] for it in frontier(cr, inv_spec)}
    return req_by_target, fr_kinds, reqs


_Q = "Does wave signaling set the colony's final radius?"
_OBS = "final_radius"
# two live hypotheses, disjoint predicted bands on one observable → discriminable
_HYPS = [
    {"id": "h-wave", "study": "radius-study", "status": "open",
     "predictions": [{"observable": _OBS, "expected": {"low": 400, "high": 600}}]},
    {"id": "h-diffusion", "study": "radius-study", "status": "open",
     "predictions": [{"observable": _OBS, "expected": {"low": 50, "high": 200}}]},
]


# C1 — the bare question: no hypotheses, no studies → hypothesize (question_only)
def test_c1_bare_question_emits_hypothesize():
    reqs, _fr, _ = _seam({"slug": "colony", "question": _Q})
    assert ("hypothesize", "colony") in reqs


# C2 — hypotheses authored but without predictions → hypothesize (refine)
def test_c2_hypotheses_without_predictions_emits_hypothesize():
    inv = {"slug": "colony", "question": _Q,
           "hypotheses": [{"id": "h-wave", "study": "radius-study", "status": "open"},
                          {"id": "h-diffusion", "study": "radius-study", "status": "open"}]}
    reqs, _fr, _ = _seam(inv)
    assert ("hypothesize", "h-wave") in reqs and ("hypothesize", "h-diffusion") in reqs


# C3 — discriminable hypotheses but no study to run them → propose_study
def test_c3_discriminable_without_study_emits_propose_study():
    inv = {"slug": "colony", "question": _Q, "hypotheses": _HYPS}
    reqs, _fr, _ = _seam(inv)
    assert any(k == "propose_study" for k, _t in reqs)


# C4 — the discriminating study exists but has only a baseline arm → author_design_arms
def test_c4_arms_need_author_emits_author_design_arms():
    inv = {"slug": "colony", "question": _Q, "hypotheses": _HYPS,
           "studies": ["radius-study"]}
    studies = {"radius-study": {"name": "radius-study"}}   # baseline only, no variants
    reqs, _fr, _ = _seam(inv, studies)
    assert ("author_design_arms", "radius-study") in reqs


# C5 — a study with tests but missing the observables a run needs → a deterministic
#      fix_readiness frontier item (E2.2), NOT a generation request.
def test_c5_readiness_missing_declarations_is_a_frontier_item_not_a_request():
    inv = {"slug": "colony", "question": _Q, "studies": ["radius-study"]}
    studies = {"radius-study": {
        "name": "radius-study",
        "behavior_tests": [{"name": "radius_band", "measure": {"path": _OBS},
                            "pass_if": {"op": ">=", "value": 400}}],
        "observables": []}}
    reqs, fr, _ = _seam(inv, studies)
    assert "readiness_missing_declarations" in fr
    assert not any(t == "radius-study" and k == "fix_readiness" for k, t in reqs)


# C6 — a code-graded run that no finding interprets → interpret_finding
def test_c6_graded_run_without_finding_emits_interpret_finding():
    inv = {"slug": "colony", "question": _Q, "studies": ["radius-study"]}
    studies = {"radius-study": {
        "name": "radius-study",
        "runs": [{"name": "r1", "computed_outcomes": {
            "radius_band": {"evaluated_by": "code", "result": "PASS", "measured_value": 512}}}],
        "findings": []}}
    reqs, _fr, _ = _seam(inv, studies)
    assert ("interpret_finding", "radius-study") in reqs


# C7 — a required mechanism with no component (BUILD route) → acquire_model,
#      served by the existing capability_gap path (build_process → acquire_model).
def test_c7_mechanism_without_component_emits_acquire_model():
    inv = {"slug": "colony", "question": _Q, "studies": ["radius-study"]}
    gaps = [{"id": "cg:wave_signaling", "status": "proposed",
             "mechanism": "wave_signaling", "derivable": False}]
    reqs, fr, _ = _seam(inv, {"radius-study": {"name": "radius-study"}}, capability_gaps=gaps)
    assert "capability_gap" in fr
    assert any(k == "acquire_model" for k, _t in reqs)


# The replay as a whole: each hand-off checkpoint emits its request.
def test_colony_replay_emits_a_request_at_every_shipped_checkpoint():
    seen = set()
    seen |= {k for k, _t in _seam({"slug": "colony", "question": _Q})[0]}
    seen |= {k for k, _t in _seam(
        {"slug": "colony", "question": _Q, "hypotheses": _HYPS})[0]}
    seen |= {k for k, _t in _seam(
        {"slug": "colony", "question": _Q, "hypotheses": _HYPS, "studies": ["radius-study"]},
        {"radius-study": {"name": "radius-study"}})[0]}
    seen |= {k for k, _t in _seam(
        {"slug": "colony", "question": _Q, "studies": ["radius-study"]},
        {"radius-study": {"name": "radius-study",
                          "runs": [{"name": "r1", "computed_outcomes": {
                              "t": {"evaluated_by": "code", "result": "PASS"}}}],
                          "findings": []}})[0]}
    seen |= {k for k, _t in _seam(
        {"slug": "colony", "question": _Q, "studies": ["radius-study"]},
        {"radius-study": {"name": "radius-study"}},
        capability_gaps=[{"id": "cg:m", "status": "proposed", "mechanism": "m"}])[0]}
    # the E1.1-owned generative hand-offs, all now engine-emitted
    assert {"hypothesize", "propose_study", "author_design_arms",
            "interpret_finding", "acquire_model"} <= seen
