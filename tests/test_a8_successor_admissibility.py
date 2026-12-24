"""Increment 3 / Inference kernel, Step 4 (Master Blueprint): harden A8.

A knowledge change nominates a successor Question ONLY when it is a subject-scoped evidence change
with a valid prior→current comparable pair, and the generated Question must validate through the
SAME schema as every other Question. No cosmetic, source-less, or schema-invalid successor.
"""
from __future__ import annotations

from discovery_engine.phases.discovery_candidate import (successor_admissibility,
                                                         successor_question_from_discovery)
from discovery_engine.phases.question import GAP_TYPES, validate_question


def _disc(**over):
    d = {"id": "disc:s1:x", "subject": "s1", "study": "s1",
         "change_kind": "hypothesis_discriminated", "validation_status": "verified",
         "change": {"before": {"favored": None}, "after": {"favored": "H_A"}},
         "evidence_refs": ["finding:f1"]}
    d.update(over)
    return d


def test_admissible_discovery_yields_a_schema_valid_question():
    ok, why = successor_admissibility(_disc())
    assert ok and why == ""
    q = successor_question_from_discovery(_disc())
    assert q is not None
    assert q["gap_type"] in GAP_TYPES              # a real schema gap type
    assert validate_question(q) is q               # validates through the same schema


def test_reassessment_basis_is_inadmissible():
    # a change that rests on a reassessment (not admitted new evidence) nominates no successor
    assert successor_admissibility(_disc(basis="reassessment"))[0] is False
    assert successor_question_from_discovery(_disc(basis="reassessment")) is None
    # an admitted new-observation discrimination is fine
    assert successor_admissibility(_disc(basis="new_observation"))[0] is True


def test_no_real_discrimination_is_inadmissible():
    # after unchanged from before → no prior→current comparable discrimination
    same = _disc(change={"before": {"favored": "H_A"}, "after": {"favored": "H_A"}})
    assert successor_admissibility(same)[0] is False
    assert successor_question_from_discovery(same) is None
    # after absent → inadmissible
    assert successor_question_from_discovery(
        _disc(change={"before": {"favored": "H_A"}, "after": {}})) is None


def test_unverified_change_is_inadmissible():
    assert successor_admissibility(_disc(validation_status="unverified"))[0] is False
    assert successor_question_from_discovery(_disc(validation_status="unverified")) is None


def test_non_discrimination_change_kind_has_no_successor():
    assert successor_admissibility({"change_kind": "claim_revised"})[0] is False
    assert successor_question_from_discovery({"change_kind": "claim_revised"}) is None


def test_ambiguous_to_favored_is_a_valid_discrimination():
    # before=None (AMBIGUOUS) → favored IS the canonical discrimination, and is admissible
    assert successor_admissibility(_disc())[0] is True
