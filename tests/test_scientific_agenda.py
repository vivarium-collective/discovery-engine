"""Durable scientific agenda (ADR-0002, roadmap §9 / A7 groundwork).

The regenerated questions (`bundle["questions"]`) are persisted into `cycle_state` as a
`scientific_agenda` — a derive-first cache recomputed each cycle — so the dashboard, the
CLI, and the next cycle can read the open questions without rebuilding the full projection.
It is the first of the roadmap's separated queues: the scientific agenda, distinct from the
action frontier.
"""
from __future__ import annotations

from discovery_engine.discover.actions import _validate_extensions
from discovery_engine.phases.discrepancy import build_discrepancy
from discovery_engine.phases.question import questions_from_cycle, scientific_agenda_from_result


def test_agenda_slims_the_cycle_questions() -> None:
    qs = questions_from_cycle(
        [build_discrepancy("s1", "growth.rate", kind="anomaly", observed=0.95)], {})
    agenda = scientific_agenda_from_result({"questions": qs})
    assert len(agenda) == 1
    item = agenda[0]
    # the slim agenda keeps identity, the question, its provenance, and its status
    assert set(item) == {"id", "question", "gap_type", "target_system",
                         "motivating_evidence_refs", "priority", "status"}
    assert item["id"].startswith("q:")
    assert item["status"] == "open"


def test_agenda_is_empty_without_questions() -> None:
    assert scientific_agenda_from_result({}) == []
    assert scientific_agenda_from_result({"questions": []}) == []


def test_agenda_passes_the_cycle_state_schema_gate() -> None:
    qs = questions_from_cycle(
        [build_discrepancy("s1", "growth.rate", kind="anomaly", observed=0.95),
         build_discrepancy("s1", "yield", kind="model_disagreement", arms={"a": 1, "b": 2})], {})
    cycle_state = {"generated_at": "2026-12-23T00:00:00+00:00",
                   "scientific_agenda": scientific_agenda_from_result({"questions": qs})}
    _validate_extensions({"cycle_state": cycle_state})  # must not raise


def test_build_cycle_state_attaches_the_agenda() -> None:
    import inspect

    from discovery_engine.discover import cycle as cyc
    src = inspect.getsource(cyc.build_cycle_state)
    assert "scientific_agenda" in src
    assert "scientific_agenda_from_result" in src
