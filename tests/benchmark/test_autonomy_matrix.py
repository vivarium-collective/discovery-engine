"""Task 4 — the benchmark --autonomy track (M3 quantitative autonomy).

Scores the evidence-sufficiency rule over three representative pursued-comparison sets — decisively
settled (stop early), an unresolvable tie (abstain), not-yet-decisive (keep going) — through the
public benchmark path, so a regression in the rule's regime classification is caught here. The live
budget-sparing early stop is proven separately by the campaign-loop test. No ground truth.
"""
from __future__ import annotations

from discovery_engine.benchmark.autonomy_metrics import AutonomyMetrics, score_autonomy
from discovery_engine.benchmark.report import render_autonomy_matrix, run_autonomy_matrix


def test_score_autonomy_reads_the_rule():
    m = score_autonomy([{"outcome": "favored", "favored": "P:x", "separation": 0.65, "tolerance": 0.05}])
    assert isinstance(m, AutonomyMetrics)
    assert m.decision == "sufficient" and m.early_stopped is True and m.abstained is False


def test_matrix_decisive_early_stops():
    assert run_autonomy_matrix()["decisive"].early_stopped is True


def test_matrix_null_abstains():
    m = run_autonomy_matrix()["null"]
    assert m.abstained is True and m.early_stopped is False


def test_matrix_borderline_keeps_going():
    m = run_autonomy_matrix()["borderline"]
    assert m.early_stopped is False and m.abstained is False


def test_render_lists_every_config():
    out = render_autonomy_matrix(run_autonomy_matrix())
    for name in ("decisive", "null", "borderline"):
        assert name in out
