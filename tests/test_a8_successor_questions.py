"""A8 handoff, live: an accepted discovery drives the next question (ADR-0002 A8 + A4).

The A8 PR demonstrated the contract (successor_question_from_discovery); this wires it into
the cycle's regenerated questions, so a promoted hypothesis-discrimination discovery actually
surfaces a successor question on the scientific agenda / action frontier — closing the loop the
feedback insists on: a discovery should change the engine's future questions, not just its record.
"""
from __future__ import annotations

from discovery_engine.phases.question import (all_regenerated_questions,
                                              successor_questions_from_discoveries)


def _inv_with_discovery(favored="H_A", study="s1"):
    disc = {"id": f"disc:{study}:x", "study": study,
            "change_kind": "hypothesis_discriminated",
            "change": {"before": {"favored": None}, "after": {"favored": favored}},
            "evidence_refs": ["finding:f1"]}
    return {"discovery_ledger": [{"id": "dc:s1:x", "phase": "promoted", "discovery": disc}]}


def test_accepted_discovery_yields_a_successor_question() -> None:
    qs = successor_questions_from_discoveries(_inv_with_discovery())
    assert len(qs) == 1
    q = qs[0]
    assert q["gap_type"] == "supported_result"       # a real schema gap type (hardened; validates)
    assert q["source_discovery"] == "disc:s1:x"       # traceable to the accepted change
    assert q["target_system"] == "s1" and "H_A" in q["question"]
    assert q["status"] == "open" and q["motivating_evidence_refs"] == ["finding:f1"]


def test_no_discoveries_means_no_successor_questions() -> None:
    assert successor_questions_from_discoveries({}) == []
    assert successor_questions_from_discoveries({"discovery_ledger": []}) == []


def test_successor_is_deduped_against_an_authored_question() -> None:
    inv = _inv_with_discovery()
    text = successor_questions_from_discoveries(inv)[0]["question"]
    inv["question"] = text                       # a human already asked it
    assert successor_questions_from_discoveries(inv) == []


def test_all_regenerated_unions_gaps_and_discoveries() -> None:
    from discovery_engine.phases.discrepancy import build_discrepancy
    inv = _inv_with_discovery()
    gaps = [build_discrepancy("s1", "growth.rate", kind="anomaly", observed=0.95)]
    qs = all_regenerated_questions(gaps, inv)
    assert any(q.get("source_discovery") for q in qs)           # the discovery successor
    assert any(q["gap_type"] == "anomaly" for q in qs)          # the gap question too
    # no duplicate ids
    ids = [q["id"] for q in qs]
    assert len(ids) == len(set(ids))


def test_build_cycle_wires_the_union() -> None:
    import inspect

    from discovery_engine.discover import cycle as cyc
    src = inspect.getsource(cyc)
    assert "all_regenerated_questions" in src
