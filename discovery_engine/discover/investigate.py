"""`discover investigate` — one bounded orchestration over the existing verbs.

The plan asks for a single headless workflow that drives the cycle without duplicating
execution logic: project the cycle, emit the frontier's generation requests, fill + apply the
auto-gated ones under a budget, log every decision, and repeat until the investigation closes,
the budget is exhausted, or no progress is made. It composes `load_cycle_inputs` /
`_cycle_with_evidence` / `opportunities` / `generation_requests` / `run_requests` — it adds no
new phase logic, and every write goes through the existing apply ops + the decision log.

A legitimate halt (closed / budget_exhausted / no_informative_experiment / insufficient_evidence)
is a first-class outcome, not a failure. Pure composition over its injected `fill`; the only
LLM is behind that seam.
"""
from __future__ import annotations


def _gates_for(inv_spec, override=None):
    from discovery_engine.phases.generation import GateConfig
    if override is not None:
        return override
    gc = (inv_spec.get("discovery") or {}).get("gates") if isinstance(inv_spec, dict) else None
    if isinstance(gc, dict):
        return GateConfig(default=gc.get("default"), by_kind=gc.get("by_kind") or {})
    return GateConfig()


def _steer_fill(fill, goal: str | None):
    """Wrap a filler so every request carries the run's free-text ``goal`` in its
    ``context["goal"]`` before it reaches the filler (the LLM behind ``$VIVA_FILLER_CMD``,
    or a skill). The steering is the one durable lever on WHAT the engine produces: the
    frontier/opportunities stay derived from the investigation's state, but the goal shapes
    how each generative act (hypothesis, design, analysis, synthesis, viz) is filled. Uses
    ``dataclasses.replace`` so the request's content-addressed ``id`` — derived from
    ``(kind, target, provenance)``, not ``context`` — is unchanged (idempotent)."""
    if not goal or fill is None:
        return fill
    import dataclasses

    def steered(request):
        return fill(dataclasses.replace(request, context={**(request.context or {}), "goal": goal}))

    return steered


# The reusable isolation wrappers (grounding + transcript recording) live in fill_isolation, so the
# campaign and any other driver share them; load_resources is re-exported here for back-compat.
from discovery_engine.discover.fill_isolation import (  # noqa: E402
    isolate_fill,
    load_resources,  # noqa: F401 — re-exported here for back-compat (cli, tests)
)


# Goal cue words → the request KIND they gesture at. A goal names what it WANTS
# ("a visual exposition", "test this", "decide X") in intent words that rarely appear
# verbatim in a request's target string — so string overlap alone misses them (a goal of
# "exposition in great detail" shares no substring with a `visualize` / `fig:…` request).
# This maps the intent to the kind. Substrings (stems), matched anywhere in the goal.
_KIND_CUES: dict[str, tuple[str, ...]] = {
    "visualize": ("visual", "figure", "fig ", "chart", "plot", "diagram", "graphic",
                  "illustrat", "exposition", "showcase", "showcasing", "display", "render",
                  "picture", "panel", "detail", "image"),
    "propose_study": ("study", "studies", "hypothes", "investigat", "explore", "scenario",
                      "question"),
    "author_tests": ("test", "validat", "verif", "assert", "criteri", "gate", "falsif"),
    "interpret_finding": ("interpret", "finding", "meaning", "insight", "takeaway"),
    "explain": ("explain", "narrat", "describe", "exposition", "walkthrough"),
    "resolve_decision": ("decid", "decision", "resolv", "adjudicat", "choose", "choice"),
    "acquire_model": ("model", "composite", "simulat", "mechanism"),
    "critique": ("critiqu", "scrutin", "adversar", "challenge", "stress"),
}
_KIND_BOOST = 2  # weight of a kind-intent match, blended with per-token target overlap

# Synthesis kinds a free-text goal may ELEVATE from review→auto for its own drive. These are
# pure, honest DERIVATIONS over the existing graph — interpret an existing finding, adversarially
# critique an existing claim — bound by the engine's no-fabrication / provided-mechanisms-only
# rules. They neither seed studies, acquire models, nor resolve decisions (the branch-points that
# always warrant human review), so auto-gating them when a goal explicitly asks for synthesis
# cannot branch the investigation or fabricate — it just lets the drive do the interpretive work
# the user asked for instead of queuing all of it. Un-steered drives keep the default gates.
_GOAL_ELEVATABLE: frozenset = frozenset({"interpret_finding", "critique"})


def _goal_intent_kinds(goal: str | None) -> set:
    """The request KINDS a free-text ``goal`` gestures at, via :data:`_KIND_CUES` (substring stems
    matched anywhere in the goal). Shared by the ordering boost (:func:`_goal_order`) and the gate
    elevation (:func:`_goal_elevated_gates`)."""
    if not goal:
        return set()
    g = goal.lower()
    return {k for k, cues in _KIND_CUES.items() if any(c in g for c in cues)}


def _goal_elevated_gates(base, goal: str | None):
    """Return ``base`` gates with the synthesis kinds the ``goal`` explicitly names elevated to
    ``auto`` (see :data:`_GOAL_ELEVATABLE`). Without this a goal steering toward interpretation or
    critique is inert: those kinds default to ``review`` (generation._DEFAULT_BY_KIND), so they are
    filtered out of the auto-gated frontier BEFORE :func:`_goal_order` can float them up — the goal
    shapes order but never gating, and the drive fills only author_tests/visualize. Elevation is
    opt-in (needs the goal to name the kind) and confined to honest derivations, so an un-steered
    drive and the branch-point kinds (propose_study/acquire_model/resolve_decision) are unchanged."""
    from discovery_engine.phases.generation import GateConfig
    elevate = _goal_intent_kinds(goal) & _GOAL_ELEVATABLE
    if not elevate:
        return base
    return GateConfig(default=base.default,
                      by_kind={**base.by_kind, **{k: "auto" for k in elevate}})


def _goal_order(reqs, goal: str | None):
    """Stable-sort auto-gated requests so those most relevant to the free-text ``goal`` fill
    first — the budget-aware half of steering (which requests run before the budget is spent),
    complementing :func:`_steer_fill` (how each is filled). Two transparent, general signals,
    blended: (1) per-token overlap of goal words (≥4 chars) with a request's
    kind/target/rationale/produces, and (2) a KIND-intent boost when the goal names what it
    wants (see :data:`_KIND_CUES`) and a request is of that kind — because a goal like
    "a visual exposition in great detail" shares no substring with a ``visualize`` / ``fig:…``
    request, yet clearly asks for visuals. Neither is hardcoded to one kind; ties keep emission
    order (``sorted`` is stable). The frontier is unchanged — this only reorders what the cycle
    already emitted, so nothing is invented and no honest request is dropped."""
    if not goal:
        return reqs
    import re
    g = goal.lower()
    tokens = {t for t in re.findall(r"[a-z0-9]+", g) if len(t) >= 4}
    intent_kinds = _goal_intent_kinds(goal)
    if not tokens and not intent_kinds:
        return reqs

    def score(r):
        hay = " ".join(str(x) for x in (r.kind, r.target, r.rationale, r.produces)).lower()
        overlap = sum(1 for t in tokens if t in hay)
        kind_boost = _KIND_BOOST if r.kind in intent_kinds else 0
        return overlap + kind_boost

    return sorted(reqs, key=lambda r: -score(r))


# --------------------------------------------------------------------------- #
# Honest-stop signal gathering (Regeneration R3). These derive the stop-time
# signals ``classify_stop`` consumes; the TOP selectable band — not "any tie
# somewhere" — drives ``undiscriminated`` (a discriminable top action means the
# honest stop is why THAT action could not proceed, not non_discriminating).
# --------------------------------------------------------------------------- #

def _opp_score(o) -> float:
    return round(float((o.get("value") or {}).get("score") or 0.0), 3)


def _stop_detail(opps, argument, steer_kinds) -> dict:
    """The co-occurring bottlenecks behind a stop (never a second primary state):
    ``planner_limited`` (size of the tied top band), ``input_limited`` (pending
    steer/expert-decision items), ``argument_disconnected`` (claims but no edges)."""
    actionable = [o for o in opps if o.get("kind") not in steer_kinds]
    steer = [o for o in opps if o.get("kind") in steer_kinds]
    detail: dict = {}
    if actionable:
        top = _opp_score(actionable[0])
        tied = sum(1 for o in actionable if _opp_score(o) == top)
        if tied > 1:
            detail["planner_limited"] = tied
    if steer:
        detail["input_limited"] = len(steer)
    arg = argument or {}
    if arg.get("claims") and not (arg.get("edges") or []):
        detail["argument_disconnected"] = True
    return detail


def _rlow(o) -> str:
    return str(o.get("reason") or "").lower()


def _no_method_reason(o) -> bool:
    r = _rlow(o)
    return any(s in r for s in ("no runnable", "no method", "cannot run",
                                "not runnable", "no model", "unrunnable"))


def investigate(ws_root, inv_slug, *, fill, budget=None, policy=None, gates=None,
                max_iterations: int = 8, actor: str = "orchestrator",
                goal: str | None = None, apply_cli_verb=None, smoke_run=None,
                resources=None, transcript=None, filler_available: bool = True) -> dict:
    """Run a bounded investigation loop. ``fill(request) -> GenerationResult | None`` is the
    filler seam (a ``/viva-*`` skill, ``$VIVA_FILLER_CMD``, or a test oracle); ``budget`` a
    :class:`~discovery_engine.discover.budget.Budget`; ``gates`` an optional
    :class:`GateConfig` (default: the investigation's own ``discovery.gates``).

    ``apply_cli_verb`` (optional) lets the drive ALSO land the CLI-verb kinds
    (``visualize`` / ``propose_study``) end-to-end by invoking their ``/viva-*``
    skill — see :func:`~discovery_engine.phases.generation_apply.run_requests`.
    Omitted, those kinds are queued (today's behaviour).

    ``smoke_run`` (optional, E2.1 d) gates a filled ``acquire_model`` composite on a smoke run
    (static coupling + units/conservation) before its proposal is recorded — a composed model
    that fails is queued with the reason, never recorded as clean. Omitted, acquire_model stays
    record-only (reviewed by a human), as before.

    ``goal`` is a free-text steering prompt threaded into every request's ``context["goal"]``
    (see :func:`_steer_fill`); when omitted it falls back to the investigation's durable
    ``discovery.goal``, so a goal written onto the investigation steers every run. Returns
    ``{iterations, stop_reason, applied, decisions, inv_path, goal}``."""
    from discovery_engine import discover
    from discovery_engine.discover._policy import (
        BUDGET_EXHAUSTED, AutonomyPolicy, classify_stop, decision_record)
    from discovery_engine.discover.actions import record_decision
    from discovery_engine.discover.cycle import _cycle_with_evidence
    from discovery_engine.phases.generation_apply import run_requests
    from discovery_engine.phases.generation_emit import generation_requests
    from discovery_engine.projection import engine as de
    from discovery_engine.discover._resolved import resolved_now

    pol = AutonomyPolicy.resolve(policy)
    decisions = 0
    applied_total = 0
    stop_reason = None
    stop_detail = None
    inv_path = None
    i = 0
    eff_goal = goal
    for i in range(1, max_iterations + 1):
        inv_path, inv_spec, studies = discover.load_cycle_inputs(ws_root, inv_slug)
        # Explicit goal wins; else the investigation's durable discovery.goal.
        eff_goal = goal or (inv_spec.get("discovery") or {}).get("goal")
        cyc = _cycle_with_evidence(ws_root, inv_slug, inv_spec, studies)
        # §7: on a genuinely-resolved investigation, don't AUTO-propose authoring new
        # behavior tests (the frontier queues them for review instead). Use the SAME
        # evidence-aware signal as the campaign path (`resolved_now`, the four-state
        # closure AND on real evidence) — NOT the cheap closure boolean — so the same
        # investigation gates identically regardless of drive path, and a
        # `closed`-but-provisional investigation is not over-gated. It also drives this
        # loop's stop below, so compute it once and reuse.
        resolved = resolved_now(ws_root, inv_slug, cyc, inv_spec, studies)
        # Act on the frontier while there is auto-gated generative work — anomalies and other
        # non-blocking items count, so `closed` (no blocking kinds) does not pre-empt the loop.
        opps = de.opportunities(cyc, inv_spec)
        steer_kinds = de._STEER_KINDS
        all_reqs = generation_requests(opps,
                                       gates=_goal_elevated_gates(_gates_for(inv_spec, gates), eff_goal), inv_spec=inv_spec,
                                       discrepancies=cyc.get("discrepancies"), studies=studies,
                                       resolved=resolved)
        reqs = [r for r in all_reqs if r.gate == "auto"]
        review_pending = any(getattr(r, "gate", None) == "review" for r in all_reqs)
        if not reqs:
            # No auto-gated work left. The engine tie-breaks deterministically and never
            # halts at selection — a discriminable top action would have emitted an auto
            # request — so this is genuine resolution, a pending human gate, or nothing
            # informative. The tie/edgelessness (if any) ride in stop_detail, not as a primary.
            stop_reason = classify_stop(
                resolved_and_settled=(resolved and not review_pending),
                approval_pending=review_pending,
            )
            stop_detail = _stop_detail(opps, cyc.get("argument"), steer_kinds)
            break
        reqs = _goal_order(reqs, eff_goal)       # on-goal requests fill first under the budget
        # Compose the seam wrappers so the transcript captures the fully-injected request:
        # steer (goal) -> ground (resources) -> record (request + result) -> the real filler.
        seam = _steer_fill(isolate_fill(fill, resources=resources, transcript=transcript), eff_goal)
        outs = run_requests(reqs, fill=seam, ws_root=ws_root,
                            inv_slug=inv_slug, budget=budget, apply_cli_verb=apply_cli_verb,
                            smoke_run=smoke_run)
        applied_here = 0
        budget_hit = False
        for o in outs:
            # Carry the outcome's diagnostic `reason` (the filler exception / apply
            # rejection that run_requests captured) into the decision entry — else a
            # failed generation records only "<kind> -> error" with the cause dropped,
            # making fill-side failures undebuggable from the decision log.
            _reason = o.get("reason")
            record_decision(inv_path, decision_record(
                pol, actor=actor, consequence=f"generation:{o['kind']}",
                target=o.get("request_id"),
                rationale=f"{o['kind']} -> {o['outcome']}" + (f": {_reason}" if _reason else ""),
                result=o.get("outcome"),
                filler_provenance=o.get("filler_provenance")))   # I3.5: who filled + approved
            decisions += 1
            if o.get("outcome") == "applied":
                applied_here += 1
            if o.get("outcome") == "stop" and o.get("reason") == BUDGET_EXHAUSTED:
                budget_hit = True
        applied_total += applied_here
        # Classify a reqs-existed-but-stopped halt. A discriminable top action emitted these
        # auto reqs, so the honest reason is why THAT action could not proceed.
        attempted = [o for o in outs if o.get("outcome") != "stop"]
        # A real human gate = a result queued for review that is NOT just the filler abstaining.
        hitl_queued = any(o.get("outcome") == "queued_for_review"
                          and "filler produced nothing" not in _rlow(o) for o in attempted)
        # The Reasoner is unavailable when NOT configured, or configured-but-broken: attempted,
        # applied nothing, produced nothing on EVERY attempt, AND budget was not the cap (budget
        # headroom) — so the emptiness is the filler's, not the budget's. A configured filler
        # that merely hit the budget cap stays budget_exhausted (a documented boundary: a tiny
        # budget can cap before a broken filler reveals itself).
        broken_with_headroom = (filler_available and bool(attempted) and applied_here == 0
                                and not budget_hit
                                and all("filler produced nothing" in _rlow(o) for o in attempted))
        filler_unavailable = (not filler_available) or broken_with_headroom
        no_method = any(_no_method_reason(o) for o in outs)
        if budget_hit or applied_here == 0:
            stop_reason = classify_stop(
                had_auto_reqs=True, filler_unavailable=filler_unavailable,
                no_runnable_method=no_method, approval_pending=hitl_queued,
                budget_bound=budget_hit)
            stop_detail = _stop_detail(opps, cyc.get("argument"), steer_kinds)
            break

    if stop_reason is None:
        stop_reason = "max_iterations"
    return {"iterations": i, "stop_reason": stop_reason, "stop_detail": stop_detail,
            "applied": applied_total,
            "decisions": decisions, "inv_path": str(inv_path) if inv_path else None,
            "goal": eff_goal, "transcript": str(transcript) if transcript else None,
            "resources": len(resources) if resources else 0}
