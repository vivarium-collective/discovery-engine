"""One autonomy policy for every consequential cycle op.

PR 1 of the generative-cycle completion. Before this, autonomy was two disconnected
things:

- a bare ``autonomous: bool`` threaded through :func:`execute_action` /
  :func:`advance_cycle` — the *live* gate, but narrow (it cannot express "run only
  this one approved item"); and
- :func:`discovery_engine.growth.seeding.select_for_launch`'s
  ``human_in_the_loop`` / ``autonomous`` / ``approved_ids`` policy — richer, but with
  **no production caller** (referenced only in a comment).

This module unifies them into a single :class:`AutonomyPolicy` that every consequential
op (run / seed / build / render / reopen) passes through, plus the per-decision log
record the roadmap specifies (``{policy_version, actor, input_hashes, rationale,
consequence, result}``).

Back-compat: :meth:`AutonomyPolicy.resolve` turns the legacy ``autonomous`` bool into a
policy, so every existing caller (``autonomous=True`` / ``False``) keeps working unchanged.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Iterable

HUMAN_IN_THE_LOOP = "human_in_the_loop"
AUTONOMOUS = "autonomous"
POLICY_VERSION = "1"


@dataclass(frozen=True)
class AutonomyPolicy:
    """How much the engine may do without a human — one object, consulted by every
    consequential op.

    - ``mode`` — ``human_in_the_loop`` (default) or ``autonomous``.
    - ``approved_ids`` — frontier-item targets a human has pre-approved; they run even in
      HITL mode (this is what makes per-item approval expressible, which the bare bool
      could not).
    - ``allowlist`` — the consequence tiers permitted to run (``None`` = all). Lets a
      policy say e.g. "autonomous, but only renders" or "autonomous, but never authoring".
    - ``budget`` — max consequential actions this policy authorizes (``None`` = unbounded);
      :func:`advance_cycle` treats it as its run cap.
    - ``policy_version`` — stamped into every decision record for provenance.
    """

    mode: str = HUMAN_IN_THE_LOOP
    approved_ids: frozenset = field(default_factory=frozenset)
    allowlist: frozenset | None = None
    budget: int | None = None
    policy_version: str = POLICY_VERSION

    @property
    def is_autonomous(self) -> bool:
        return self.mode == AUTONOMOUS

    @classmethod
    def resolve(cls, policy: "AutonomyPolicy | None" = None, autonomous: bool = False,
                approved_ids: Iterable[str] | None = None) -> "AutonomyPolicy":
        """Coerce the legacy ``(policy | autonomous bool)`` pair into an AutonomyPolicy.

        An explicit :class:`AutonomyPolicy` wins (with any extra ``approved_ids`` merged in);
        otherwise the bool maps to ``autonomous`` / ``human_in_the_loop``.
        """
        if isinstance(policy, cls):
            if approved_ids:
                return replace(policy, approved_ids=policy.approved_ids | frozenset(approved_ids))
            return policy
        return cls(mode=AUTONOMOUS if autonomous else HUMAN_IN_THE_LOOP,
                   approved_ids=frozenset(approved_ids or ()))

    def allows(self, *, consequence: str, target: str | None = None) -> bool:
        """May a CONSEQUENTIAL action (run / seed / build / render) run now?

        ``auto_safe`` actions never consult the policy. Autonomous mode runs anything on the
        allowlist; human-in-the-loop mode runs only a pre-approved ``target``.
        """
        if self.allowlist is not None and consequence not in self.allowlist:
            return False
        if self.is_autonomous:
            return True
        return target is not None and target in self.approved_ids


def decision_record(policy: AutonomyPolicy, *, actor: str, consequence: str, target,
                    rationale: str, result, input_hashes: Iterable[str] | None = None,
                    filler_provenance: dict | None = None) -> dict:
    """The per-decision provenance record the roadmap specifies:
    ``{policy_version, actor, input_hashes, target, consequence, rationale, result}``.

    Attached to each executed consequential action so the audit trail records *why* the
    engine was allowed to run it, not just that it ran. I3.5: when a generated artifact was
    applied, ``filler_provenance`` (who filled it + who approved, from
    :func:`generation_apply.filler_provenance`) is carried too, so the content traces to its
    filler and approver — not just ``actor``.
    """
    rec = {"policy_version": policy.policy_version, "actor": actor,
           "input_hashes": list(input_hashes or []), "target": target,
           "consequence": consequence, "rationale": rationale, "result": result}
    if filler_provenance:
        rec["filler_provenance"] = filler_provenance
    return rec


# --- bounded-run stop reasons ------------------------------------------------
# The plan's explicit NO-EXPERIMENT outcomes: a bounded run may legitimately halt
# (not fail) when it is out of budget, under-evidenced, has no discriminating move
# left, or needs real-world data. A `stop` is a first-class decision, not an error.
BUDGET_EXHAUSTED = "budget_exhausted"
INSUFFICIENT_EVIDENCE = "insufficient_evidence"
NO_INFORMATIVE_EXPERIMENT = "no_informative_experiment"
STOP_REASONS = (BUDGET_EXHAUSTED, INSUFFICIENT_EVIDENCE,
                NO_INFORMATIVE_EXPERIMENT)

# ---------------------------------------------------------------------------
# Honest-stop taxonomy (Regeneration R3)
# ---------------------------------------------------------------------------
# The autonomous loop collapsed distinct halt causes into coarse/overlapping
# reasons — a stall read as "closed" (resolution), a missing filler as
# "budget_exhausted". These six MUTUALLY EXCLUSIVE primary states say WHY the
# loop stopped; ``classify_stop`` picks exactly one by a fixed precedence. The
# breakdown (which bottlenecks co-occurred) rides a separate ``stop_detail`` —
# never a second primary.
GENUINE_RESOLUTION = "genuine_resolution"        # resolved AND settled (not a stall)
# BUDGET_EXHAUSTED (above) is reused as a primary state.
UNAVAILABLE_REASONING = "unavailable_reasoning"  # reasoning-stage: no Reasoner/filler configured
UNAVAILABLE_METHODS = "unavailable_methods"      # execution-stage: no runnable study/method
MISSING_APPROVAL = "missing_approval"            # engine ready; only a human gate blocks

# A note on an ABSENT sixth state: a "non_discriminating" (undiscriminated-frontier)
# stall is NOT reachable as a binding primary under current behavior — ``opportunities``
# tie-breaks deterministically (score → priority → id), so the engine ALWAYS has a unique
# top pick and never halts at selection; a tied top band only changes WHICH item is picked,
# never WHETHER one is, and the loop proceeds to the real downstream blocker (fill / method /
# approval / budget). The tie + edgelessness ride in ``stop_detail`` as diagnostic
# contributors (planner_limited / argument_disconnected), not as a primary. (It would become
# reachable only if the engine were made to HALT-on-degenerate-value — a separate behavioral
# feature, not this classification.)

#: primary stop states in precedence order (first match wins). Capability gaps
#: (no Reasoner, no method) and the human gate rank ABOVE ``budget_exhausted`` —
#: a budget cap is the honest reason only when nothing else was actually blocking
#: (a no-Reasoner / no-method / pending-approval stop must never be masked as "budget").
PRIMARY_STOP_STATES = (
    GENUINE_RESOLUTION, UNAVAILABLE_REASONING, UNAVAILABLE_METHODS,
    MISSING_APPROVAL, BUDGET_EXHAUSTED,
)


def classify_stop(*, resolved_and_settled: bool = False, had_auto_reqs: bool = False,
                  filler_unavailable: bool = False, no_runnable_method: bool = False,
                  approval_pending: bool = False, budget_bound: bool = False) -> str:
    """Pick the ONE primary stop state from the gathered stop-time signals, by a
    fixed precedence (mutually exclusive — exactly one state per stop):

    1. ``genuine_resolution``   — ``resolved_and_settled`` (resolved AND not a stall).
    2. ``unavailable_reasoning``— a discriminable auto-gated request exists but the
       Reasoner/filler is unavailable: NOT configured, OR configured-but-broken (attempted
       and produced nothing on every attempt, with budget headroom — so the emptiness is
       the filler's, not the budget's). This closes the missing/broken-filler↔budget
       conflation — a Reasoner that can't produce is the binding constraint, so it outranks
       ``budget_exhausted``. (Caller keys ``filler_unavailable`` on config + broken-with-
       headroom; a configured filler that simply hit the budget cap is NOT unavailable.)
    3. ``unavailable_methods``  — a request was filled but no runnable study/method exists.
       A capability gap, so it also outranks a budget cap (a genuine no-method stop is never
       masked as budget).
    4. ``missing_approval``     — the engine is otherwise ready and only a human
       review/expert-input gate blocks.
    5. ``budget_exhausted``     — a budget cap bound with a configured, functional filler
       and no capability gap or gate: the honest resource cap (survives even if nothing
       applied yet, or the remaining frontier is tied).

    Residual (none of the above): ``insufficient_evidence`` — genuinely nothing
    informative to do, no capability limit.
    """
    if resolved_and_settled:
        return GENUINE_RESOLUTION
    if had_auto_reqs and filler_unavailable:
        return UNAVAILABLE_REASONING
    if no_runnable_method:
        return UNAVAILABLE_METHODS
    if approval_pending:
        return MISSING_APPROVAL
    if budget_bound:
        return BUDGET_EXHAUSTED
    return INSUFFICIENT_EVIDENCE


def stop(reason: str, *, detail: str = "", target=None) -> dict:
    """A typed stop decision — a legitimate halt, never a failure. Raises ``ValueError``
    on an unknown reason so a bounded run can only stop for a named cause."""
    if reason not in STOP_REASONS:
        raise ValueError(f"stop reason must be one of {STOP_REASONS}, got {reason!r}")
    d = {"outcome": "stop", "reason": reason, "detail": detail}
    if target is not None:
        d["target"] = target
    return d
