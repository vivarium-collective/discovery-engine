"""Autonomy-track configs + runner (M3 quantitative autonomy).

Each config is a representative pursued-comparison set standing for one evidential regime, paired
with whether the loop has run out of informative moves. ``run_autonomy_benchmark`` scores the rule
on it. Deterministic and pure — no workspace, no live loop, no ground truth. The live loop's
budget-sparing early stop is covered by ``tests/test_campaign_evidence_sufficient_stop.py``.
"""
from __future__ import annotations

from discovery_engine.benchmark.autonomy_metrics import AutonomyMetrics, score_autonomy


def _fav(separation: float, tolerance: float) -> dict:
    return {"outcome": "favored", "favored": "P:x", "separation": separation, "tolerance": tolerance}


_TIE = {"outcome": "indistinguishable", "favored": None}

#: config name -> (pursued comparisons, no_moves_left). ``decisive`` clears the bar (0.65 / 0.05 =
#: 13 tolerances ≥ 3); ``borderline`` is favored but below it (0.04 / 0.05 = 0.8); ``null`` is a tie
#: reached with no informative move remaining.
AUTONOMY_CONFIGS = {
    "decisive": ([_fav(0.65, 0.05)], False),
    "null": ([_TIE], True),
    "borderline": ([_fav(0.04, 0.05)], False),
}


def run_autonomy_benchmark(config: tuple) -> AutonomyMetrics:
    """Score one autonomy config ``(comparisons, no_moves_left)`` by the evidence-sufficiency rule."""
    comparisons, no_moves_left = config
    return score_autonomy(comparisons, no_moves_left=no_moves_left)
