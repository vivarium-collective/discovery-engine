"""Experiment budget allocation + typed stops (Master Blueprint Increment 4, Step 4: Budget).

A plan reserves budget for its required runs/replicates, or is marked explicitly PARTIAL — it never
overspends and never fabricates an arm to fit. Each actual effect is charged exactly once: a
completed arm is not recharged on resume (only missing/failed arms resume), and a reused observation
is charged zero with that reuse made explicit. The five typed stops an experiment plan can emit
REUSE the engine's existing stop vocabulary (`discover._policy`), adding only the one planning
distinction it lacks — *no admissible experiment* (nothing runnable) vs *no informative experiment*
(runnable, but nothing discriminates).

Pure; AI-free.
"""
from __future__ import annotations

from discovery_engine.discover._policy import (BUDGET_EXHAUSTED, GENUINE_RESOLUTION,
                                               MISSING_APPROVAL, NO_INFORMATIVE_EXPERIMENT)

#: The one planning-specific stop the shared taxonomy lacks: there is nothing ADMISSIBLE to run at
#: all (every candidate arm is blocked), distinct from a runnable-but-undiscriminating plan.
NO_ADMISSIBLE_EXPERIMENT = "no_admissible_experiment"

# The five typed experiment-plan stops — four reuse the engine's constants, one is new.
RESOLVED = GENUINE_RESOLUTION
AWAITING_AUTHOR_REVIEW = MISSING_APPROVAL
INSUFFICIENT_BUDGET = BUDGET_EXHAUSTED
# NO_INFORMATIVE_EXPERIMENT reused as-is.


def _spec_cost(spec: dict, cost_of) -> float:
    """The budget cost of one run spec: an explicit ``cost_of(spec)``, else one unit per replicate
    (a single deterministic run costs 1; N stochastic replicates cost N)."""
    if cost_of is not None:
        return float(cost_of(spec))
    return float(len(spec.get("replicates") or []) or 1)


def allocate_budget(specs: list, *, budget: float | None = None, completed_spec_ids=None,
                    reuse_spec_ids=None, cost_of=None) -> dict:
    """Reserve budget for a ranked list of canonical run specs.

    Returns ``{reserved, deferred, reused, already_complete, required_cost, reserved_cost, partial,
    budget}``. A spec in ``completed_spec_ids`` is already done — skipped, never recharged (resume
    only missing/failed). A spec in ``reuse_spec_ids`` is satisfied by an existing observation —
    charged 0 with ``reused: True``. Of the rest, specs are reserved in the order given (rank them
    first) until the budget is spent; any that do not fit are ``deferred`` and the plan is
    ``partial`` — never dropped silently, never fabricated to fit. ``budget=None`` is unbounded.
    Pure; each actual effect is counted once."""
    completed = set(completed_spec_ids or [])
    reuse = set(reuse_spec_ids or [])
    reserved: list = []
    deferred: list = []
    reused: list = []
    done: list = []
    remaining = budget
    required_cost = 0.0
    reserved_cost = 0.0
    for spec in specs or []:
        if not isinstance(spec, dict):
            continue
        sid = spec.get("spec_id")
        if sid in completed:
            done.append(spec)
            continue
        if sid in reuse:
            reused.append({**spec, "cost": 0.0, "reused": True})
            continue
        cost = _spec_cost(spec, cost_of)
        required_cost += cost
        if remaining is None:
            reserved.append({**spec, "cost": cost})
            reserved_cost += cost
        elif cost <= remaining:
            reserved.append({**spec, "cost": cost})
            reserved_cost += cost
            remaining -= cost
        else:
            deferred.append({**spec, "cost": cost})
    return {"reserved": reserved, "deferred": deferred, "reused": reused,
            "already_complete": done, "required_cost": required_cost,
            "reserved_cost": reserved_cost, "partial": bool(deferred), "budget": budget}


def plan_stop(*, resolved: bool = False, any_admissible: bool = True, awaiting_author: bool = False,
              any_informative: bool = True, within_budget: bool = True) -> str | None:
    """The ONE typed stop for an experiment plan, by a fixed precedence (first match wins), or
    ``None`` to proceed. Precedence: resolved → no admissible experiment → awaiting author/review →
    no informative experiment → insufficient budget. Mutually exclusive — a plan stops for exactly
    one named cause. Pure."""
    if resolved:
        return RESOLVED
    if not any_admissible:
        return NO_ADMISSIBLE_EXPERIMENT
    if awaiting_author:
        return AWAITING_AUTHOR_REVIEW
    if not any_informative:
        return NO_INFORMATIVE_EXPERIMENT
    if not within_budget:
        return INSUFFICIENT_BUDGET
    return None
