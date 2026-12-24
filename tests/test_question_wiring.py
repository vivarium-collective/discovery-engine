"""A4 wiring: the Formulate operator fires in the live cycle (ADR-0002).

`questions_from_cycle` is the seam that turns a cycle's measured gaps (its derived
`discrepancies`) into successor Questions, deduped against what a human already authored.
`run_cycle` calls it and attaches the result as `bundle["questions"]`, so the regenerated
agenda is a derived projection field like every other — visible, never hand-written.
"""
from __future__ import annotations

from discovery_engine.phases.discrepancy import build_discrepancy
from discovery_engine.phases.question import authored_questions, questions_from_cycle


def test_authored_questions_collects_top_question_and_decisions_needed() -> None:
    inv = {
        "question": "What limits growth?",
        "executive": {"decisions_needed": [
            {"question": "Which medium is limiting?"},
            "Is the model identifiable?",  # a bare-string decision is tolerated
        ]},
    }
    got = authored_questions(inv)
    assert "What limits growth?" in got
    assert {"question": "Which medium is limiting?"} in got
    assert "Is the model identifiable?" in got


def test_questions_from_cycle_formulates_from_discrepancies() -> None:
    discrepancies = [
        build_discrepancy("s1", "growth.rate", kind="anomaly", observed=0.95),
        build_discrepancy("s1", "yield", kind="model_disagreement", arms={"a": 1, "b": 2}),
    ]
    out = questions_from_cycle(discrepancies, {"question": "What limits growth?"})
    assert len(out) == 2
    assert all(q["id"].startswith("q:") and q["status"] == "open" for q in out)
    assert {q["gap_type"] for q in out} == {"anomaly", "indistinguishable_alternatives"}


def test_questions_from_cycle_dedupes_against_an_authored_decision() -> None:
    dc = build_discrepancy("s1", "growth.rate", kind="anomaly", observed=0.95)
    # pre-compute the exact question the gap would raise, and author it as a decision_needed
    already = questions_from_cycle([dc], {})[0]["question"]
    inv = {"executive": {"decisions_needed": [{"question": already}]}}
    assert questions_from_cycle([dc], inv) == []  # nothing re-raised


def test_questions_from_cycle_is_empty_without_gaps() -> None:
    assert questions_from_cycle([], {"question": "q"}) == []
    assert questions_from_cycle(None, None) == []


def test_run_cycle_attaches_a_questions_field() -> None:
    # the projection always carries the field, even if empty, so consumers can rely on it
    import inspect

    from discovery_engine.discover import cycle as cyc
    src = inspect.getsource(cyc)
    assert 'bundle["questions"]' in src, "run_cycle must attach bundle['questions']"
    # the questions come from the unioned regenerator (gap-Formulate + the A8 discovery handoff)
    assert "all_regenerated_questions" in src
