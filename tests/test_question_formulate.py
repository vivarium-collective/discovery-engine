"""Contract for the Formulate operator (ADR-0002 A4): Gap -> typed Question.

The engine can detect gaps but, before this, could not *construct* a question — the
`Question: 0` hole the architecture inventory found. `formulate_question` is the
deterministic, AI-free operator that turns a typed gap (a Discrepancy, or an
assessment-derived gap) into a first-class Question with the review's §7 structure, using
the gap-type -> question-generation rules. It never fabricates a mechanism or a number, and
a non-redundancy guard stops it re-raising a question already open.
"""
from __future__ import annotations

import pytest

from discovery_engine.phases.discrepancy import build_discrepancy
from discovery_engine.phases.question import (
    GAP_TYPES,
    formulate_question,
    formulate_questions,
    validate_question,
)


# --- the three Discrepancy kinds map onto three review gap types ------------------

def test_anomaly_asks_for_a_mechanism() -> None:
    dc = build_discrepancy("s1", "growth.rate", kind="anomaly", observed=0.95,
                           source_evidence_ref="s1#growth.rate")
    q = formulate_question(dc)
    assert q is not None
    assert q["gap_type"] == "anomaly"
    assert q["status"] == "open"
    assert q["target_system"] == "s1#growth.rate"
    # the anomaly rule asks what mechanism/assumption explains the mismatch
    assert "mechanism" in q["question"].lower()
    assert "growth.rate" in q["question"]
    assert q["motivating_evidence_refs"] == ["s1#growth.rate"]
    validate_question(q)  # must satisfy its own contract


def test_model_disagreement_asks_what_distinguishes() -> None:
    dc = build_discrepancy("s1", "yield", kind="model_disagreement",
                           arms={"a": 1.0, "b": 2.0})
    q = formulate_question(dc)
    assert q is not None
    assert q["gap_type"] == "indistinguishable_alternatives"
    assert "distinguish" in q["question"].lower()


def test_coverage_gap_asks_which_component_realizes_the_role() -> None:
    dc = build_discrepancy("s1", "atp.flux", kind="coverage_gap")
    q = formulate_question(dc)
    assert q is not None
    assert q["gap_type"] == "missing_mechanism"
    assert "realize" in q["question"].lower() or "component" in q["question"].lower()


# --- the two assessment-derived gap types (not Discrepancy-backed) -----------------

def test_supported_result_asks_about_generalization() -> None:
    gap = {"gap_type": "supported_result", "target_system": "clm-7",
           "claim": "factor X raises growth", "scope": "glucose media",
           "source_evidence_ref": "s2#finding.1"}
    q = formulate_question(gap)
    assert q is not None
    assert q["gap_type"] == "supported_result"
    txt = q["question"].lower()
    assert "generaliz" in txt or "boundary" in txt or "beyond" in txt


def test_conflicting_evidence_asks_what_must_change() -> None:
    gap = {"gap_type": "conflicting_evidence", "target_system": "s3#obs",
           "observable": "obs", "source_evidence_ref": "s3#obs"}
    q = formulate_question(gap)
    assert q is not None
    assert q["gap_type"] == "conflicting_evidence"
    txt = q["question"].lower()
    assert "condition" in txt or "measurement" in txt or "model" in txt


# --- honesty + determinism + non-redundancy ---------------------------------------

def test_unknown_gap_type_is_not_fabricated() -> None:
    assert formulate_question({"gap_type": "banana", "target_system": "x"}) is None
    assert formulate_question({"target_system": "x"}) is None  # no kind, no gap_type


def test_same_gap_is_content_addressed_deterministically() -> None:
    dc = build_discrepancy("s1", "growth.rate", kind="anomaly", observed=0.95)
    a = formulate_question(dc)
    b = formulate_question(dc)
    assert a["id"] == b["id"]
    assert a["id"].startswith("q:")


def test_non_redundancy_guard_skips_an_already_open_question() -> None:
    dc = build_discrepancy("s1", "growth.rate", kind="anomaly", observed=0.95)
    q = formulate_question(dc)
    # re-formulating against a world where that question is already open -> None
    assert formulate_question(dc, existing_questions=[q]) is None
    # existing questions may be plain strings (authored decisions_needed) or dicts
    assert formulate_question(dc, existing_questions=[{"question": q["question"]}]) is None


def test_formulate_questions_dedupes_within_a_batch_and_against_existing() -> None:
    dc1 = build_discrepancy("s1", "growth.rate", kind="anomaly", observed=0.95)
    dc1b = build_discrepancy("s1", "growth.rate", kind="anomaly", observed=0.95)  # same
    dc2 = build_discrepancy("s1", "yield", kind="model_disagreement", arms={"a": 1, "b": 2})
    out = formulate_questions([dc1, dc1b, dc2])
    ids = {q["id"] for q in out}
    assert len(out) == len(ids) == 2  # the duplicate collapsed
    # and nothing already-open comes back
    out2 = formulate_questions([dc1, dc2], existing_questions=out)
    assert out2 == []


def test_every_gap_type_has_a_rule() -> None:
    # the five review §7 gap types are all covered
    assert set(GAP_TYPES) == {
        "anomaly", "indistinguishable_alternatives", "missing_mechanism",
        "supported_result", "conflicting_evidence",
    }
