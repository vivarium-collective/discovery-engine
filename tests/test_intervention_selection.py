"""Increment 6 / Regenerative model search, Step 4 (Master Blueprint): intervention selection.

Compose the design kernel (discrimination) + the inference kernel (precommitted assess / compare) to
choose a discriminating condition + registered control + held-out observable, evaluate the held-out
observation WITHOUT altering predictions, and record supported conclusions + residuals.
"""
from discovery_engine.phases.intervention_selection import (
    conclusions_and_residuals,
    evaluate_held_out,
    select_intervention,
)
from discovery_engine.phases.prediction_registry import register_prediction

_HYPS = [{"id": "H_up"}, {"id": "H_down"}]
_CONDITIONS = [{"name": "low_carbon"}, {"name": "rich"}]

# bands: low_carbon separates the hypotheses (disjoint); rich does not (identical)
_BANDS = {"low_carbon": {"H_up": (2.0, 3.0), "H_down": (0.0, 1.0)},
          "rich":       {"H_up": (1.0, 2.0), "H_down": (1.0, 2.0)}}


def _predict(h, condition):
    lo, hi = _BANDS[condition["name"]][h["id"]]
    # the discrimination scorer reads a top-level {low, high} band; observable rides for the held-out
    return {"observable": "acetate_flux", "low": lo, "high": hi, "hypothesis": h["id"]}


def _obs(value):
    return {"id": "obs:1", "observable": "acetate_flux", "value": value, "status": "ok",
            "authority": "verified_trace"}


# --- selection: the discriminating condition, a control, and the held-out observable ----

def test_selects_the_discriminating_condition_with_a_control():
    sel = select_intervention(_HYPS, _CONDITIONS, predict=_predict, min_score=0.5)
    assert sel["selected"] is True
    assert sel["condition"]["name"] == "low_carbon"       # the disjoint-band condition, not 'rich'
    assert sel["control"]["role"] == "control" and sel["control"]["intervention"] == {}
    assert sel["held_out_observable"] == "acetate_flux"


def test_abstains_when_no_condition_discriminates():
    sel = select_intervention(_HYPS, [{"name": "rich"}], predict=_predict, min_score=0.5)
    assert sel["selected"] is False and sel["condition"] is None
    assert sel["control"]["role"] == "control"             # a control is still named


# --- held-out evaluation: precommitted predictions, not altered after the observation ---

def _registered():
    return [register_prediction("H_up", {"observable": "acetate_flux", "expected": {"low": 2.0, "high": 3.0}}),
            register_prediction("H_down", {"observable": "acetate_flux", "expected": {"low": 0.0, "high": 1.0}})]


def test_held_out_evaluation_scores_precommitted_predictions():
    ev = evaluate_held_out(_registered(), _obs(2.5), min_separation=0.0)
    assert ev["integrity_ok"] is True
    verdicts = {a["hypothesis"]: a["legacy_verdict"] for a in ev["assessments"]}
    assert verdicts["H_up"] == "supported" and verdicts["H_down"] != "supported"


def test_refuses_to_score_a_post_hoc_prediction():
    # a prediction with an inlined observed value is post-hoc (precommitted False) -> refused
    posthoc = register_prediction("H_x", {"observable": "acetate_flux",
                                          "expected": {"low": 2.0, "high": 3.0}, "observed": 2.5})
    ev = evaluate_held_out([posthoc], _obs(2.5))
    assert ev["integrity_ok"] is False and ev["assessments"] == []   # not scored


# --- conclusions + residuals -------------------------------------------------------

def test_records_supported_conclusions_and_residuals():
    ev = evaluate_held_out(_registered(), _obs(2.5))
    cr = conclusions_and_residuals(ev)
    assert [c["hypothesis"] for c in cr["conclusions"]] == ["H_up"]   # supported
    assert [r["hypothesis"] for r in cr["residuals"]] == ["H_down"]   # still unexplained
    assert cr["integrity_ok"] is True


def test_a_residual_persists_when_the_observation_matches_no_hypothesis():
    # the observation (5.0) falls outside BOTH predicted bands -> no false resolution; all residual
    ev = evaluate_held_out(_registered(), _obs(5.0))
    cr = conclusions_and_residuals(ev)
    assert cr["conclusions"] == []                          # nothing supported — no false resolution
    assert len(cr["residuals"]) == 2
