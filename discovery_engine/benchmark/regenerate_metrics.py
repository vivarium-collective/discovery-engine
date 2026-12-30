"""Pure scoring for the regenerate track: did the live campaign's Increment-6 loop commit the
concealed mechanism, and did it do so by running the realize -> select -> evaluate -> synthesize
cycle (not by asserting a name)?

Reads ONLY the campaign result's ``models_regenerated`` count and its typed ``regenerate`` action
records (each ``{kind, execution_status, artifacts}``), plus the ground-truth concealed mechanism.
Never reads a config name or any band value — a pass is earned by the recorded commit, exactly as
``score_recovery`` earns recovery from the built model's measured output.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RegenerateMetrics:
    mechanism_regenerated: bool   # the concealed mechanism was committed by a regenerate cycle
    committed: int                # regenerative-search cycles that committed a scoped conclusion
    ran: bool                     # the live campaign produced a regenerate record at all


def _regenerate_actions(result) -> list:
    return [a for a in (result.get("actions") or []) if a.get("kind") == "regenerate"]


def score_regenerate(result: dict, ground_truth) -> RegenerateMetrics:
    """Score one ``run_discovery_campaign`` result against the sealed ground truth.

    ``result`` is the campaign's return dict; its ``regenerate`` action records carry the committed
    hypotheses in ``artifacts``. The mechanism is "regenerated" only when a cycle that EXECUTED
    committed the ground-truth concealed mechanism — the sealed, held-out-supported conclusion.
    """
    regen = _regenerate_actions(result)
    concealed = ground_truth.concealed_mechanism
    regenerated = any(a.get("execution_status") == "executed"
                      and concealed in (a.get("artifacts") or [])
                      for a in regen)
    return RegenerateMetrics(mechanism_regenerated=bool(regenerated),
                             committed=int(result.get("models_regenerated") or 0),
                             ran=bool(regen))
