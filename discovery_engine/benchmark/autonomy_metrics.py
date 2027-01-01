"""Pure scoring for the AUTONOMY track (M3 quantitative autonomy).

Does the evidence-sufficiency rule size the loop's effort correctly across the three evidential
regimes — decisively settled (stop early), an unresolvable tie (abstain), not-yet-decisive (keep
going) — WITHOUT any ground truth? The live budget-sparing early stop is proven by the campaign-loop
test; this track scores the rule itself through the public benchmark path over representative
pursued-comparison sets, so a regression in the rule's regime classification is caught here too.
The absence of any ``ground_truth`` parameter is deliberate and asserted by a test.
"""
from __future__ import annotations

from dataclasses import dataclass

from discovery_engine.phases.evidence_sufficiency import MIN_DECISIVE_DEFAULT, assess_sufficiency


@dataclass(frozen=True)
class AutonomyMetrics:
    decision: str              # the sufficiency decision for this config
    decisiveness: float | None  # the normalized min decisiveness, when every target is decisive
    early_stopped: bool        # the loop would stop early (decision == "sufficient")
    abstained: bool            # the halt is an honest abstention (decision == "insufficient_abstain")


def score_autonomy(comparisons: list, *, no_moves_left: bool = False,
                   min_decisive: float = MIN_DECISIVE_DEFAULT) -> AutonomyMetrics:
    """Score one pursued-comparison set by the evidence-sufficiency rule. No ground truth."""
    s = assess_sufficiency(comparisons, min_decisive=min_decisive, no_moves_left=no_moves_left)
    return AutonomyMetrics(decision=s.decision, decisiveness=s.decisiveness,
                           early_stopped=s.decision == "sufficient",
                           abstained=s.decision == "insufficient_abstain")
