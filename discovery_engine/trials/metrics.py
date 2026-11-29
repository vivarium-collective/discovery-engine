"""Process metrics — measure the *process* of discovery, not the science.

The engine's `benchmark/` metrics score scenario outcomes (held-out error, rubric,
framework coverage). They do NOT measure the efficiency/friction of a live investigation's
process — that is the analyst's job and a genuine gap. This module derives a process
scorecard from a reconstructed `Trajectory` (+ optional recorded budget), serving the
ultimate goal: turn a discovery trajectory into measured effectiveness/efficiency signals
that can themselves become observations in a meta-investigation of discovery.

Discipline (Agent-3 brief, WP-D "Measure scientific value"):
- Separate **cumulative counts** from **rates** (never report a raw count as a quality).
- Every rate carries its **denominator**.
- **Report unknowns explicitly** — a metric with no inputs yet is `None` + listed in
  ``unknowns``, never silently 0.
- Process friction ⊥ science: a ``refuted`` run is the science speaking (not friction);
  ``blocked``/``failed_execution`` are process friction. Counted separately.
"""
from __future__ import annotations

import dataclasses

from discovery_engine.trials.trajectory import Trajectory

# execution_status buckets (discover.campaign.EXECUTION_STATES)
_FRICTION = {"blocked", "failed_execution"}     # the run itself did not produce a result
_SCIENCE_NEGATIVE = {"refuted"}                 # executed fine; prediction wrong (NOT friction)
_PRODUCTIVE = {"completed", "applied", "executed"}
_GENERATE_PREFIX = "generate:"


@dataclasses.dataclass
class ProcessMetrics:
    investigation: str
    # --- cumulative counts (never a quality on their own) ---
    counts: dict
    # --- rates, each {value, numerator, denominator} or None when undefined ---
    rates: dict
    # --- efficiency ---
    efficiency: dict
    # --- effectiveness proxies (process-level; scientific scoring stays in the engine) ---
    effectiveness: dict
    # --- metrics we could not compute yet, with why ---
    unknowns: list

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)

    def render(self) -> str:
        c, r, e = self.counts, self.rates, self.efficiency
        L = [f"PROCESS METRICS — {self.investigation}",
             f"  actions={c['n_actions']} cycles={c['n_cycles']} "
             f"(runs={c['n_runs']} generations={c['n_generations']} captures={c['n_captures']})",
             f"  friction: blocked={c['n_blocked']} failed_exec={c['n_failed_execution']} "
             f"| science-negative (refuted)={c['n_refuted']} | gated={c['n_gated']}"]
        for name, rr in r.items():
            if rr is None:
                continue
            L.append(f"  rate.{name} = {rr['value']:.3f}  ({rr['numerator']}/{rr['denominator']})")
        L.append(f"  efficiency: actions/cycle={e['actions_per_cycle']} "
                 f"duplicate_compute={e['duplicate_compute_actions']} "
                 f"budget_spent={e['budget_spent']}")
        L.append(f"  effectiveness: closure={self.effectiveness['closure_states']} "
                 f"completed={self.effectiveness['n_completed']} "
                 f"lineage_gaps={self.effectiveness['lineage_gaps']}")
        if self.unknowns:
            L.append(f"  unknowns: {self.unknowns}")
        return "\n".join(L)


def _rate(num: int, den: int, label_num: str, label_den: str):
    if den <= 0:
        return None
    return {"value": num / den, "numerator": num, "denominator": den,
            "of": f"{label_num}/{label_den}"}


def process_metrics(traj: Trajectory, *, budget: dict | None = None) -> ProcessMetrics:
    """Compute the process scorecard from a reconstructed trajectory.

    ``budget`` is the engine's ``Budget.as_dict()`` ({caps, spent}) when a campaign recorded
    one; omitted → budget efficiency is reported as unknown, not zero.
    """
    ts = traj.transitions
    n = len(ts)
    by_status = traj.by_status()
    by_kind = traj.by_kind()

    n_blocked = by_status.get("blocked", 0)
    n_failed = by_status.get("failed_execution", 0)
    n_refuted = by_status.get("refuted", 0)
    n_gated = by_status.get("gated", 0)
    n_completed = by_status.get("completed", 0)
    n_runs = by_kind.get("run", 0)
    n_generations = sum(v for k, v in by_kind.items() if k.startswith(_GENERATE_PREFIX))
    n_cycles = traj.cycle_summary()["n_cycles"]

    # duplicate compute: the same input_hash charged by >1 action = redundant recomputation
    # (the caching-optimization signal). Count the surplus (occurrences beyond the first).
    seen: dict = {}
    for t in ts:
        if t.input_hash:
            seen[t.input_hash] = seen.get(t.input_hash, 0) + 1
    duplicate_compute = sum(v - 1 for v in seen.values() if v > 1)

    counts = {
        "n_actions": n, "n_cycles": n_cycles, "n_runs": n_runs,
        "n_generations": n_generations, "n_captures": traj.coverage.n_captures,
        "n_decisions": traj.coverage.n_decisions,
        "n_blocked": n_blocked, "n_failed_execution": n_failed,
        "n_refuted": n_refuted, "n_gated": n_gated, "n_completed": n_completed,
        "by_status": by_status, "by_kind": by_kind,
    }

    friction = n_blocked + n_failed
    rates = {
        # process friction: NOTE denominator excludes nothing — friction per attempted action
        "friction": _rate(friction, n, "blocked+failed_execution", "actions"),
        "gated_fraction": _rate(n_gated, n, "gated", "actions"),
        # completion among actions that actually executed (executed-ish), not all actions
        "completion": _rate(
            n_completed,
            sum(by_status.get(s, 0) for s in ("completed", "refuted", "inconclusive")),
            "completed", "executed_actions"),
    }

    unknowns: list = []
    budget_spent = None
    if budget and isinstance(budget.get("spent"), dict):
        budget_spent = dict(budget["spent"])
    else:
        unknowns.append("budget_spent: no Budget.as_dict() recorded for this trajectory")

    efficiency = {
        "actions_per_cycle": round(n / n_cycles, 3) if n_cycles else None,
        "duplicate_compute_actions": duplicate_compute,
        "budget_spent": budget_spent,
    }

    # effectiveness proxies are process-level; the engine owns scientific verdicts/rubric/holdout
    effectiveness = {
        "closure_states": traj.cycle_summary().get("closure_states"),
        "n_completed": n_completed,
        "n_refuted": n_refuted,          # science said no — a real, acceptable outcome
        "lineage_gaps": traj.coverage.lineage_gaps,
    }
    for miss in ("held_out_accuracy", "rubric_score"):
        unknowns.append(f"{miss}: scored by the engine (benchmark/holdout|rubric), not derivable "
                        "from the process trajectory alone")

    return ProcessMetrics(
        investigation=traj.investigation, counts=counts, rates=rates,
        efficiency=efficiency, effectiveness=effectiveness, unknowns=unknowns)
