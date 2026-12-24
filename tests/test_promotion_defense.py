"""Increment 1 / Safety patch, Step 4 (Master Blueprint): promotion defense.

A verdict-flip FindingCandidate is stamped a verified Discovery only on ADMISSIBLE evidence —
nonempty evidence refs, a verified validation status, and a valid before/after delta. An uncertain
candidate (provisional or empty-evidence), such as one arriving from an agent/external path, is
conservatively HELD with an explicit reason, never promoted. "Provisional or empty evidence
candidate -> held; explicit reason."
"""
from __future__ import annotations

from discovery_engine.phases.discovery_record import (assess_finding_candidate,
                                                      build_finding_candidate)


def _verified_candidate():
    c = build_finding_candidate("s1", "unresolved", "supported",
                                {"claim": "X", "findings": [{"id": "f1"}]}, fingerprint="fp")
    assert c["evidence_refs"] == ["finding:f1"]
    return c


def test_verified_candidate_with_evidence_promotes():
    a = assess_finding_candidate(_verified_candidate(), [])
    assert a["review_decision"] == "promote"


def test_provisional_candidate_is_held_with_reason():
    c = _verified_candidate()
    c["validation_status"] = "provisional"
    a = assess_finding_candidate(c, [])
    assert a["review_decision"] == "hold"
    assert a["novelty"] == "inadmissible"
    assert "not verified" in a["rationale"]


def test_empty_evidence_candidate_is_held_with_reason():
    c = _verified_candidate()
    c["evidence_refs"] = []
    a = assess_finding_candidate(c, [])
    assert a["review_decision"] == "hold"
    assert "evidence" in a["rationale"]


def test_no_before_after_delta_is_held():
    c = _verified_candidate()
    c["from_verdict"] = c["to_verdict"]   # nothing settled changed
    a = assess_finding_candidate(c, [])
    assert a["review_decision"] == "hold"
    assert "delta" in a["rationale"]


def test_unsettled_to_verdict_is_held():
    c = _verified_candidate()
    c["to_verdict"] = "unresolved"        # not a settled discovery verdict
    a = assess_finding_candidate(c, [])
    assert a["review_decision"] == "hold"
