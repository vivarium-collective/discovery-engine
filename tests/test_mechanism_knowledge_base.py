"""Increment 6: the LEARNING mechanism knowledge base.

The mechanism library is not fixed — a mechanism the engine CONFIRMS (supported by registered
evidence) is posted back into the knowledge base, so a future anomaly on the same observable is
proposed from the engine's own confirmed knowledge first. The regenerative loop: use → confirm →
learn → better hypotheses next time. Only evidence-backed mechanisms are ever learned.
"""
import pytest

from discovery_engine.phases.hypothesis_proposal import validate_hypothesis_proposal
from discovery_engine.phases.mechanism_library import (
    learn_from_supported_hypothesis,
    learned_mechanisms,
    mechanism_from_supported_hypothesis,
    mechanism_record,
    propose_from_library,
    record_mechanism,
)

_TRIGGER = {"study": "s1", "observable": "acetate_flux", "observed": 3.0, "kind": "anomaly"}

_SUPPORTED_HYP = {
    "id": "H_overflow", "statement": "Acetate overflow sets the flux.",
    "mechanism": "An overflow branch diverts carbon to acetate once the TCA cycle saturates.",
    "predictions": [{"observable": "acetate_flux", "expected": {"low": 2.5, "high": 3.5}}],
    "provenance": {"mechanism_motif": "add_process+rewire_port:overflow_feedback"},
}


def test_only_evidence_backed_mechanisms_are_learned():
    with pytest.raises(ValueError):
        mechanism_record(observable="x", statement="s", mechanism="m", motif="",
                         source="H1", evidence_ref="")           # no evidence -> refused
    with pytest.raises(ValueError):
        mechanism_from_supported_hypothesis(_SUPPORTED_HYP, evidence_ref="")


def test_record_is_append_only_and_idempotent(tmp_path):
    kb = tmp_path / "mechanism_library.jsonl"
    rec = mechanism_record(observable="acetate_flux", statement="Overflow.", mechanism="overflow branch",
                           motif="m", source="H1", evidence_ref="A:123")
    record_mechanism(kb, rec)
    record_mechanism(kb, rec)                                    # retry -> idempotent
    assert len(learned_mechanisms(kb)) == 1
    assert learned_mechanisms(kb)[0]["evidence_ref"] == "A:123"
    # refuse to record a mechanism with no supporting evidence
    with pytest.raises(ValueError):
        record_mechanism(kb, {**rec, "id": "mech:other", "evidence_ref": ""})


def test_learned_mechanism_is_preferred_over_the_seed_catalog(tmp_path):
    kb = tmp_path / "mechanism_library.jsonl"
    # before learning: the seed catalog proposes overflow_feedback for a flux anomaly
    seed = propose_from_library(_TRIGGER)
    assert seed["provenance"]["source"] == "overflow_feedback"
    # the engine confirms a hypothesis and learns its mechanism
    learn_from_supported_hypothesis(kb, _SUPPORTED_HYP, evidence_ref="A:987")
    learned = learned_mechanisms(kb)
    # now the SAME anomaly is proposed from the confirmed, evidence-backed mechanism
    p = propose_from_library(_TRIGGER, learned=learned)
    validate_hypothesis_proposal(p)                             # still a valid falsifiable hypothesis
    assert p["provenance"]["source"].startswith("mech:")        # a learned record, not the seed id
    assert p["provenance"]["supporting_evidence_ref"] == "A:987"
    assert p["provenance"]["learned_from"] == "H_overflow"
    assert "overflow branch diverts carbon" in p["mechanism"]
    # the prediction is still grounded in the NEW anomaly's measured value
    assert p["predictions"][0]["expected"]["low"] <= 3.0 <= p["predictions"][0]["expected"]["high"]


def test_learned_mechanism_matches_by_capability_when_observable_differs(tmp_path):
    kb = tmp_path / "mechanism_library.jsonl"
    learn_from_supported_hypothesis(kb, _SUPPORTED_HYP, evidence_ref="A:1")
    # a different-but-related observable (shares 'acetate') still finds the learned mechanism by tokens
    related = {"study": "s2", "observable": "acetate_secretion", "observed": 1.2}
    p = propose_from_library(related, learned=learned_mechanisms(kb))
    assert p["provenance"]["source"].startswith("mech:")


def test_no_learned_match_falls_back_to_seed_catalog(tmp_path):
    kb = tmp_path / "mechanism_library.jsonl"
    learn_from_supported_hypothesis(kb, _SUPPORTED_HYP, evidence_ref="A:1")
    unrelated = {"study": "s3", "observable": "ph_level", "observed": 7.0}
    p = propose_from_library(unrelated, learned=learned_mechanisms(kb))
    assert p["provenance"]["source"] == "limiting_cofactor"      # seed fallback, no learned match
