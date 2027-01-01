"""Task 1 — the pure evidence-sufficiency rule (M3 quantitative autonomy, A1).

The rule decides, from the investigation's pursued comparisons alone (no ground
truth), whether the loop should stop early (``sufficient``), keep going, or label a
tie-halt an honest abstention. Its load-bearing quantity is normalized decisiveness
(``separation / tolerance``), rival-gated. The anti-goal — stopping early on weak
evidence — is pinned by three regressions.
"""
import math

from discovery_engine.phases.evidence_sufficiency import (
    DECISIONS,
    MIN_DECISIVE_DEFAULT,
    Sufficiency,
    assess_sufficiency,
)


def FAV(sep, tol=1.0):
    return {"outcome": "favored", "favored": "P:x", "separation": sep, "tolerance": tol}


TIE = {"outcome": "indistinguishable", "favored": None}


def test_decisions_and_default_bar_exist():
    assert DECISIONS == {"sufficient", "insufficient_get_more", "insufficient_abstain", "undetermined"}
    assert MIN_DECISIVE_DEFAULT == 3.0


def test_sufficient_when_all_targets_decisive():
    s = assess_sufficiency([FAV(6.0, 2.0)], min_decisive=3.0)  # 6/2 = 3.0
    assert isinstance(s, Sufficiency)
    assert s.decision == "sufficient" and s.decisiveness == 3.0 and s.n_targets == 1


def test_below_bar_is_get_more():
    assert assess_sufficiency([FAV(2.0, 2.0)], min_decisive=3.0).decision == "insufficient_get_more"


def test_indistinguishable_never_sufficient():  # anti-goal (a)
    assert assess_sufficiency([TIE], min_decisive=3.0).decision != "sufficient"


def test_uncontested_inf_never_sufficient():  # anti-goal (b)
    assert assess_sufficiency([FAV(math.inf, 2.0)], min_decisive=3.0).decision == "undetermined"


def test_missing_tolerance_is_undetermined():
    assert assess_sufficiency([{"outcome": "favored", "separation": 9.0}], min_decisive=3.0).decision == "undetermined"


def test_one_undecided_target_blocks_sufficient():  # conservative aggregation
    assert assess_sufficiency([FAV(9.0, 2.0), FAV(1.0, 2.0)], min_decisive=3.0).decision == "insufficient_get_more"


def test_abstain_only_with_no_moves_left():
    assert assess_sufficiency([TIE], min_decisive=3.0, no_moves_left=True).decision == "insufficient_abstain"
    assert assess_sufficiency([TIE], min_decisive=3.0, no_moves_left=False).decision == "insufficient_get_more"


def test_empty_is_undetermined():
    assert assess_sufficiency([], min_decisive=3.0).decision == "undetermined"


def test_decisiveness_is_normalized():
    # same separation, different tolerance -> different decisiveness
    assert assess_sufficiency([FAV(6.0, 1.0)], min_decisive=3.0).decisiveness == 6.0


def test_aggregate_decisiveness_is_the_minimum():
    s = assess_sufficiency([FAV(8.0, 2.0), FAV(9.0, 2.0)], min_decisive=3.0)  # 4.0 and 4.5
    assert s.decision == "sufficient" and s.decisiveness == 4.0


def test_anomaly_outcome_is_undetermined():
    assert assess_sufficiency([{"outcome": "anomaly"}], min_decisive=3.0).decision == "undetermined"


def test_open_targets_unmet_blocks_sufficient():  # I1: a decisive measured subset is not the whole set
    # Every comparison the rule SEES is decisive, but the investigation still has an open acceptance
    # criterion with no comparison yet -> must not stop early.
    s = assess_sufficiency([FAV(9.0, 2.0)], min_decisive=3.0, open_targets_unmet=True)
    assert s.decision == "insufficient_get_more"
    # and without the flag the same evidence IS sufficient (the flag is the only difference)
    assert assess_sufficiency([FAV(9.0, 2.0)], min_decisive=3.0, open_targets_unmet=False).decision == "sufficient"


def test_open_targets_unmet_does_not_disturb_abstain():
    s = assess_sufficiency([TIE], min_decisive=3.0, no_moves_left=True, open_targets_unmet=True)
    assert s.decision == "insufficient_abstain"
