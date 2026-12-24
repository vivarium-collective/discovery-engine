"""DiscoveryCandidate — generalized knowledge-change detection (ADR-0002 A8, review §10).

Covers the feedback's acceptance evidence + regression/counterexample suite: legacy verdict
flips are preserved byte-for-byte; a hypothesis discrimination is detected WITHOUT a verdict
flip; a re-grade is never minted as empirical discovery; replay is idempotent; guards block
unsupported candidates with explicit reasons; and one insight that both revises a claim and
discriminates its hypotheses is linked, not double-counted.
"""
from __future__ import annotations

from discovery_engine.phases import discovery_candidate as dc
from discovery_engine.phases.discovery_record import detect_finding_candidates

# --- snapshot fixtures ------------------------------------------------------------

STUDY = {"claim": "growth is transport-limited",
         "hypotheses": [{"id": "H_A"}, {"id": "H_B"}]}


def _snap(favored, *, verdict="supported", fp="f1", resolver="r1", inputs="e1"):
    return {"fingerprint": fp,
            "by_study": {"s1": {"status": verdict, "favored": favored,
                                "evidence": "verified", "model_version": "mv1"}},
            "model_versions": ["mv1"],
            "versions": {"grader": "g1", "resolver": resolver},
            "inputs_hash": inputs}


# --- step 1: legacy behavior preserved --------------------------------------------

def test_claim_revised_preserves_legacy_ids_and_fields() -> None:
    prev = _snap("H_A", verdict="unresolved")
    new = _snap("H_A", verdict="contested", fp="f2", inputs="e2")
    legacy = detect_finding_candidates(prev, new, {"s1": STUDY})
    generalized = [c for c in dc.detect_discovery_candidates(prev, new, {"s1": STUDY})
                   if c["change_kind"] == "claim_revised"]
    assert len(legacy) == len(generalized) == 1
    # same id, and every legacy field is unchanged (change_kind is purely additive)
    assert generalized[0]["id"] == legacy[0]["id"]
    for k, v in legacy[0].items():
        assert generalized[0][k] == v


# --- step 3: detect a discrimination purely, no verdict flip -----------------------

def test_discrimination_detected_without_a_verdict_flip() -> None:
    # verdict stays 'supported'; favored moves ambiguous -> H_A on NEW evidence
    prev = _snap(dc.AMBIGUOUS, inputs="e1")
    new = _snap("H_A", inputs="e2", fp="f2")
    cands = dc.detect_hypothesis_discriminations(prev, new, {"s1": STUDY})
    assert len(cands) == 1
    c = cands[0]
    assert c["change_kind"] == "hypothesis_discriminated"
    assert c["change"] == {"before": {"favored": None}, "after": {"favored": "H_A"}}
    assert c["basis"] == dc.BASIS_NEW_OBSERVATION
    assert c["hypothesis_refs"] == ["H_A", "H_B"]
    assert "not proof" in c["interpretation"]
    assert c["status"] == "candidate" and c["review_status"] == "pending"  # no Discovery write


def test_detection_is_deterministic_and_idempotent() -> None:
    prev, new = _snap(dc.AMBIGUOUS, inputs="e1"), _snap("H_A", inputs="e2", fp="f2")
    a = dc.detect_hypothesis_discriminations(prev, new, {"s1": STUDY})
    b = dc.detect_hypothesis_discriminations(prev, new, {"s1": STUDY})
    assert a == b                                   # identical inputs -> identical candidates
    assert a[0]["id"] == dc._dc_id("s1", "H_A", "f2")


def test_favored_rival_flip_is_a_discrimination() -> None:
    prev, new = _snap("H_A", inputs="e1"), _snap("H_B", inputs="e2", fp="f2")
    cands = dc.detect_hypothesis_discriminations(prev, new, {"s1": STUDY})
    assert [c["change"]["after"]["favored"] for c in cands] == ["H_B"]


# --- regression / counterexample suite --------------------------------------------

def test_unchanged_snapshot_mints_nothing() -> None:
    s = _snap("H_A")
    assert dc.detect_hypothesis_discriminations(s, s, {"s1": STUDY}) == []


def test_regrade_is_not_an_empirical_discovery() -> None:
    # SAME evidence, favored changed because the grading method (resolver) changed -> blocked
    prev = _snap(dc.AMBIGUOUS, resolver="r1", inputs="e1")
    new = _snap("H_A", resolver="r2", inputs="e1", fp="f2")
    assert dc.detect_hypothesis_discriminations(prev, new, {"s1": STUDY}) == []
    ok, why = dc.discrimination_guard("s1", None, "H_A", STUDY, prev, new)
    assert not ok and "method changed" in why


def test_fewer_than_two_hypotheses_blocks() -> None:
    prev, new = _snap(dc.AMBIGUOUS, inputs="e1"), _snap("H_A", inputs="e2", fp="f2")
    one = {"claim": "c", "hypotheses": [{"id": "H_A"}]}
    assert dc.detect_hypothesis_discriminations(prev, new, {"s1": one}) == []


def test_favored_not_in_registered_set_blocks() -> None:
    prev, new = _snap(dc.AMBIGUOUS, inputs="e1"), _snap("H_Z", inputs="e2", fp="f2")
    assert dc.detect_hypothesis_discriminations(prev, new, {"s1": STUDY}) == []


def test_losing_discrimination_is_not_a_discovery() -> None:
    prev, new = _snap("H_A", inputs="e1"), _snap(dc.AMBIGUOUS, inputs="e2", fp="f2")
    assert dc.detect_hypothesis_discriminations(prev, new, {"s1": STUDY}) == []


def test_no_new_evidence_and_no_method_change_mints_nothing() -> None:
    # favored differs but inputs_hash + versions identical -> not a knowledge change
    prev = _snap(dc.AMBIGUOUS, inputs="e1")
    new = _snap("H_A", inputs="e1", fp="f1")
    assert dc.detect_hypothesis_discriminations(prev, new, {"s1": STUDY}) == []


# --- one insight, two typed edits: linked, not duplicated --------------------------

def test_verdict_change_and_discrimination_are_linked_not_duplicated() -> None:
    # same cycle: the claim is revised AND its hypotheses are discriminated
    prev = _snap(dc.AMBIGUOUS, verdict="unresolved", inputs="e1")
    new = _snap("H_A", verdict="contested", inputs="e2", fp="f2")
    cands = dc.detect_discovery_candidates(prev, new, {"s1": STUDY})
    kinds = sorted(c["change_kind"] for c in cands)
    assert kinds == ["claim_revised", "hypothesis_discriminated"]
    # each records the other as a co-change (groupable under one reviewed discovery)
    for c in cands:
        assert len(c["co_changes"]) == 1 and c["co_changes"][0] != c["id"]


# --- drift gate -------------------------------------------------------------------

def test_every_minted_candidate_has_a_known_change_kind() -> None:
    prev = _snap(dc.AMBIGUOUS, verdict="unresolved", inputs="e1")
    new = _snap("H_A", verdict="contested", inputs="e2", fp="f2")
    for c in dc.detect_discovery_candidates(prev, new, {"s1": STUDY}):
        assert c["change_kind"] in dc.CHANGE_KINDS


# --- step 4/6: review handles the variant; accepted change reaches the next inquiry --

def test_discrimination_assesses_and_promotes_as_a_scoped_preference() -> None:
    from discovery_engine.phases.discovery_record import (assess_finding_candidate,
                                                          promote_finding_candidate)
    prev, new = _snap(dc.AMBIGUOUS, inputs="e1"), _snap("H_A", inputs="e2", fp="f2")
    cand = dc.detect_hypothesis_discriminations(prev, new, {"s1": STUDY})[0]
    assessment = assess_finding_candidate(cand, [])
    assert assessment["review_decision"] == "promote"
    assert assessment["significance"] == "hypothesis-discriminated"
    disc = promote_finding_candidate(cand, assessment)
    assert disc["change_kind"] == "hypothesis_discriminated"
    assert "not proof" in disc["novelty"]
    assert disc["finding_candidate_id"] == cand["id"]
    # redundant on replay: a second promotion of the same discrimination is held
    assert assess_finding_candidate(cand, [disc])["review_decision"] == "hold"


def test_accepted_discrimination_nominates_a_successor_question() -> None:
    prev, new = _snap(dc.AMBIGUOUS, inputs="e1"), _snap("H_A", inputs="e2", fp="f2")
    cand = dc.detect_hypothesis_discriminations(prev, new, {"s1": STUDY})[0]
    from discovery_engine.phases.discovery_record import (assess_finding_candidate,
                                                          promote_finding_candidate)
    disc = promote_finding_candidate(cand, assess_finding_candidate(cand, []))
    q = dc.successor_question_from_discovery(disc)
    assert q is not None and q["gap_type"] == "supported_result"   # hardened: a real schema gap type
    assert q["target_system"] == "s1" and "H_A" in q["question"]
    assert q["source_discovery"] == disc["id"] and q["status"] == "open"
    # the generated Question validates through the SAME schema as every other Question
    from discovery_engine.phases.question import validate_question
    assert validate_question(q) is q
    # a claim_revised discovery has no discrimination successor
    assert dc.successor_question_from_discovery({"change_kind": "claim_revised"}) is None
