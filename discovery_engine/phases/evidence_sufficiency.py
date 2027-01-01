"""Evidence sufficiency — the engine sizes its own evidential effort per claim (M3, A1).

The campaign loop spends to a fixed budget cap and stops for one of four fixed reasons; it never
asks whether the claims it is pursuing are *already* decisively settled (so it could stop early and
spare budget) or whether a tie-halt is an honest abstention. This module is that missing judgement,
as one pure, ground-truth-free, AI-free rule.

Its load-bearing quantity is **normalized decisiveness**: the margin by which the nearest real
failed rival missed (`compare_alternatives`' ``separation`` = ``nearest_fail``), divided by the
favored prediction's own band tolerance (attached to the comparison by
``assessment_view.assess_against_observation``). Dividing by the tolerance makes it dimensionless —
"how many tolerances the nearest rival missed by" — so one bar is meaningful across observables in
different units, which a raw residual float could never be.

The single failure mode to prevent is stopping early on weak evidence. Three guards, all tested:
a ``sufficient`` verdict requires ``outcome == "favored"`` (never a tie), a **finite** separation
from a real failed rival (never the uncontested ``inf`` / no-rival case), and normalized
decisiveness at or above the bar (never a barely-separated claim). Aggregation is conservative —
every pursued comparison must clear the bar — so one undecided target keeps the loop going. When the
inputs cannot support a decision the rule returns ``undetermined`` and the loop is left exactly as it
is today. Consults no ground truth (no ``ground_truth`` symbol appears here, by design).
"""
from __future__ import annotations

from dataclasses import dataclass

#: The one decisive-margin constant, in tolerances: the nearest rival must have missed by at least
#: this many favored-band tolerances for a claim to count as decisively settled. A single
#: interpretable bar the benchmark validates, not a per-call knob.
MIN_DECISIVE_DEFAULT = 3.0

SUFFICIENT = "sufficient"
INSUFFICIENT_GET_MORE = "insufficient_get_more"
INSUFFICIENT_ABSTAIN = "insufficient_abstain"
UNDETERMINED = "undetermined"

DECISIONS = {SUFFICIENT, INSUFFICIENT_GET_MORE, INSUFFICIENT_ABSTAIN, UNDETERMINED}


@dataclass(frozen=True)
class Sufficiency:
    """The rule's verdict over the investigation's pursued comparisons.

    - ``decision`` — one of :data:`DECISIONS`.
    - ``decisiveness`` — the minimum normalized decisiveness across targets when every pursued
      comparison is decisively computable, else ``None``.
    - ``n_targets`` — how many pursued comparisons were weighed.
    - ``reason`` — a short, sentence-case explanation.
    """

    decision: str
    decisiveness: float | None
    n_targets: int
    reason: str


def _is_number(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _decisiveness(comparison: dict) -> float | None:
    """Normalized decisiveness of one comparison, or ``None`` when it is not decisively computable.

    Computable only for a contested favored outcome with a positive resolvable tolerance: a finite
    ``separation`` (the ``inf`` / no-failed-rival case is uncontested, not decisive) divided by the
    favored band's half-width ``tolerance``.
    """
    if (comparison or {}).get("outcome") != "favored":
        return None
    sep = comparison.get("separation")
    tol = comparison.get("tolerance")
    if not _is_number(sep) or sep == float("inf") or not _is_number(tol) or tol <= 0:
        return None
    return float(sep) / float(tol)


def _is_clean_tie(comparison: dict) -> bool:
    return (comparison or {}).get("outcome") == "indistinguishable"


def assess_sufficiency(comparisons: list, *, min_decisive: float,
                       no_moves_left: bool = False, open_targets_unmet: bool = False) -> Sufficiency:
    """Decide whether the pursued evidence is sufficient, improvable, exhausted, or undetermined.

    ``comparisons`` are the ``compare_alternatives``-shaped dicts for the investigation's open
    targets. ``open_targets_unmet`` says the investigation still has an open acceptance criterion
    that has produced no comparison yet — the measured comparisons are then only a subset of the
    pursued claims, so the set cannot be declared decisively settled however good that subset looks
    (the central anti-goal: never stop early while a pursued claim is still unaddressed). Fixed
    precedence, first match wins:

    - ``undetermined`` — no comparisons, or any one is neither a clean tie nor decisively computable
      (missing tolerance, uncontested ``inf``, or a non-favored/non-tie outcome). The loop is left
      unchanged.
    - ``insufficient_abstain`` — ``no_moves_left`` and at least one pursued comparison is a clean
      tie. (An honest label for a halt the loop is already taking.)
    - ``sufficient`` — ``open_targets_unmet`` is false AND every pursued comparison is decisively
      computable at or above ``min_decisive``.
    - ``insufficient_get_more`` — otherwise.
    """
    comps = list(comparisons or [])
    if not comps:
        return Sufficiency(UNDETERMINED, None, 0, "no pursued comparison to weigh")

    scores: list[float] = []
    saw_tie = False
    saw_uncomputable = False
    for c in comps:
        d = _decisiveness(c)
        if d is not None:
            scores.append(d)
        elif _is_clean_tie(c):
            saw_tie = True
        else:
            saw_uncomputable = True

    # A comparison we cannot read (missing tolerance, uncontested inf, anomaly/inconclusive) means we
    # cannot honestly judge the whole set: stay inert. A clean tie is a *readable* state, not a gap.
    if saw_uncomputable:
        return Sufficiency(UNDETERMINED, None, len(comps),
                           "a pursued comparison has no decisive reading — staying out of the way")

    if no_moves_left and saw_tie:
        return Sufficiency(INSUFFICIENT_ABSTAIN, None, len(comps),
                           "a pursued comparison is a tie and no informative experiment remains — abstaining")

    # Conservative aggregation: every pursued target must be decisive to stop early. One tie, one
    # favored-but-below-bar target, or an open criterion with no comparison yet (``open_targets_unmet``
    # — the measured set is only a subset of the pursued claims) keeps the loop going.
    if scores and not saw_tie and not open_targets_unmet and min(scores) >= min_decisive:
        worst = min(scores)
        return Sufficiency(SUFFICIENT, worst, len(comps),
                           f"every pursued claim is decisively separated (min {worst:.2f} tolerances)")

    return Sufficiency(INSUFFICIENT_GET_MORE, None, len(comps),
                       "a pursued claim is not yet decisively settled — more evidence is worth it")
