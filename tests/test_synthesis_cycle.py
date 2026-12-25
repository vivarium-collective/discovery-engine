"""Increment 6 / Regenerative model search, Step 5 (Master Blueprint): synthesis — close Increment 6.

From a held-out evaluation, commit the supported scoped conclusion, DERIVE a successor question (q2)
from the residual (not prewritten — refs q1's assessment), name the justified second step, and preserve
the negative result so an inadequate model never gets a false resolution — the two-cycle closure.
"""
from discovery_engine.phases.intervention_selection import evaluate_held_out
from discovery_engine.phases.prediction_registry import register_prediction
from discovery_engine.phases.synthesis import synthesize

_HELD_OUT = {"id": "obs:1", "study": "s1", "observable": "acetate_flux", "value": 2.5,
             "status": "ok", "authority": "verified_trace"}


def _registered():
    return [register_prediction("H_up", {"observable": "acetate_flux", "expected": {"low": 2.0, "high": 3.0}}),
            register_prediction("H_down", {"observable": "acetate_flux", "expected": {"low": 0.0, "high": 1.0}})]


def test_improved_but_inadequate_commits_conclusion_and_derives_a_successor():
    # H_up supported, H_down a residual -> improved (a conclusion) but a residual persists
    ev = evaluate_held_out(_registered(), _HELD_OUT)
    syn = synthesize(ev, _HELD_OUT, candidate_version="v2", hypotheses=None)
    assert [c["hypothesis"] for c in syn["committed"]] == ["H_up"]   # the reviewed scoped change
    assert syn["committed"][0]["model_version"] == "v2"
    assert syn["improved_but_inadequate"] is True
    assert syn["residual_persists"] is True and syn["false_resolution_guarded"] is True


def test_successor_question_is_derived_and_refs_q1_assessment():
    ev = evaluate_held_out(_registered(), _HELD_OUT)
    syn = synthesize(ev, _HELD_OUT, candidate_version="v2")
    q2 = syn["successor_question"]
    assert q2 is not None and q2["status"] == "open"                 # q2 generated, not prewritten
    # q2 references q1's assessment (the residual's assessment id), per the registered rule
    residual_assessment = syn["residuals"][0]["assessment"]
    assert residual_assessment in q2["motivating_evidence_refs"]
    assert syn["second_step"] == "Hypothesize"                       # no hypothesis bears on the new residual


def test_no_false_resolution_when_the_observation_matches_no_hypothesis():
    # observation 5.0 is outside both bands -> nothing supported, all residual -> no false resolution
    ev = evaluate_held_out(_registered(), {**_HELD_OUT, "value": 5.0})
    syn = synthesize(ev, {**_HELD_OUT, "value": 5.0}, candidate_version="v2")
    assert syn["committed"] == []                                    # nothing marked resolved
    assert syn["improved_but_inadequate"] is False
    assert syn["false_resolution_guarded"] is True
    assert syn["successor_question"] is not None                     # the residual still drives q2


def test_clean_resolution_commits_without_a_successor():
    # only one hypothesis, supported, no residual -> a clean scoped change, nothing left to ask
    ev = evaluate_held_out(
        [register_prediction("H_up", {"observable": "acetate_flux", "expected": {"low": 2.0, "high": 3.0}})],
        _HELD_OUT)
    syn = synthesize(ev, _HELD_OUT, candidate_version="v2")
    assert [c["hypothesis"] for c in syn["committed"]] == ["H_up"]
    assert syn["residual_persists"] is False and syn["successor_question"] is None
    assert syn["improved_but_inadequate"] is False


def test_integrity_failure_commits_nothing():
    posthoc = register_prediction("H_x", {"observable": "acetate_flux",
                                          "expected": {"low": 2.0, "high": 3.0}, "observed": 2.5})
    ev = evaluate_held_out([posthoc], _HELD_OUT)                     # integrity_ok False
    syn = synthesize(ev, _HELD_OUT)
    assert syn["committed"] == [] and syn["successor_question"] is None
    assert "integrity" in syn["reason"]
