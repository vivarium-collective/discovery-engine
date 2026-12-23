"""The regenerative-closure acceptance test (ADR-0002 A5 / review §13).

The North-star: a discovery engine must *regenerate the conditions for further inquiry* —
produce the next question from a measured outcome, not from a human pre-writing it. This
test walks two cycles of the growth-limitation fixture and asserts that q2 and q3 are
produced by the registered `Formulate` transformation from the prior cycle's evidence, and
differ from the authored seed question. It fails if a successor question is hand-authored
(hard-coded equal to the seed) or is not evidence-linked.

Only the QUESTIONS are produced by the engine operator here; the per-cycle assessment ->
gap derivation stands in for Evaluate and is kept explicit so the chain is auditable. The
growth numbers are computed by the fixture, never written down.
"""
from __future__ import annotations

from discovery_engine.benchmark.growth_limitation import Hypothesis, growth_rate, saturates_below
from discovery_engine.phases.discrepancy import build_discrepancy
from discovery_engine.phases.question import formulate_question


# The authored seed — the ONE question a human supplies. Everything after must be derived.
SEED_QUESTION = "What limits growth?"


def _cycle1_gap() -> dict:
    """Study 1: compare H1=(1,2.4) vs H2=(2.4,1); baseline (1,1); e1=(2,1).

    H1 gains relative support, but at a higher-substrate condition the capacity term caps
    growth below the substrate-linear reference — a measured early-saturation anomaly no
    live hypothesis flagged. The gap is derived from computed values, not authored."""
    h1 = Hypothesis("H1", s=1.0, b=2.4)
    e1 = (2.0, 1.0)
    observed = growth_rate(*e1, h1.s, h1.b)            # = min(2.0, 2.4) = 2.0
    linear_ref = e1[0] * h1.s                          # substrate-linear expectation = 2.0
    e_sat = (3.0, 1.0)
    assert saturates_below(h1, *e_sat, linear_ref=e_sat[0] * h1.s)  # min(3.0,2.4)=2.4 < 3.0
    observed_sat = growth_rate(*e_sat, h1.s, h1.b)     # = 2.4
    return build_discrepancy("growth-s1", "growth.rate", kind="anomaly",
                             observed=observed_sat, source_evidence_ref="growth-s1#growth.rate")


def _cycle2_gap() -> dict:
    """Study 2 addresses q2 with H3 (a capacity-rescue mechanism). It fits the saturation
    point, which raises the next gap: does a specific component realize the rescue role?
    (review §13's proposed study 3 — the selective capacity rescue). A missing-mechanism gap."""
    return build_discrepancy("growth-s2", "growth.rate", kind="coverage_gap",
                             source_evidence_ref="growth-s2#growth.rate")


def test_two_cycle_regeneration_produces_derived_successor_questions() -> None:
    open_questions = [SEED_QUESTION]

    # --- cycle 1 -> q2 -------------------------------------------------------------
    q2 = formulate_question(_cycle1_gap(), existing_questions=open_questions)
    assert q2 is not None, "the engine failed to regenerate a question from cycle 1's gap"
    # DERIVED, not authored: content-addressed, evidence-linked, and NOT the seed.
    assert q2["id"].startswith("q:")
    assert q2["question"] != SEED_QUESTION
    assert q2["motivating_evidence_refs"] == ["growth-s1#growth.rate"]
    assert q2["source_gap"].startswith("dc:")
    open_questions.append(q2["question"])

    # --- cycle 2 -> q3 -------------------------------------------------------------
    q3 = formulate_question(_cycle2_gap(), existing_questions=open_questions)
    assert q3 is not None, "the engine failed to regenerate a question from cycle 2's gap"
    assert q3["question"] not in (SEED_QUESTION, q2["question"])      # genuinely new
    assert q3["motivating_evidence_refs"] == ["growth-s2#growth.rate"]  # linked to cycle 2
    assert q3["gap_type"] == "missing_mechanism"

    # three distinct questions, each successor evidence-linked to the cycle that bore it
    assert len({SEED_QUESTION, q2["question"], q3["question"]}) == 3


def test_a_resolved_cycle_does_not_re_mint_its_own_question() -> None:
    """Regeneration is not churn: once q2 is open, re-deriving the same gap yields nothing."""
    gap = _cycle1_gap()
    q2 = formulate_question(gap, existing_questions=[SEED_QUESTION])
    assert q2 is not None
    assert formulate_question(gap, existing_questions=[SEED_QUESTION, q2["question"]]) is None


def test_growth_fixture_numbers_are_computed_not_authored() -> None:
    # guards the fixture itself: mu is the capacity minimum, saturation is real
    assert growth_rate(2.0, 1.0, 1.0, 2.4) == 2.0
    assert growth_rate(3.0, 1.0, 1.0, 2.4) == 2.4   # capacity caps growth below 3.0
