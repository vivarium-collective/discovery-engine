"""Pure emission projection: the engine's frontier opportunities -> typed
GenerationRequests (Phase 1 of docs/specs/2026-10-30-ai-drivable-discovery-cycle.md).

This is a projection, not an action. It reads the already-derived
``discovery_engine.opportunities(...)`` list (which the frontier builds from the
cycle result + inv_spec, folding in decisions, capability gaps, and viz state)
and returns the typed request envelope the workbench panel renders and a filler
(a /viva-* skill, or an AI filler) consumes. No disk I/O, no LLM, no writes —
the engine stays pure; filling happens across the seam.
"""
from __future__ import annotations

from discovery_engine.phases.generation import (
    GateConfig, GenerationRequest, acceptance_check_for, route_for, skill_for)

# Frontier op (opportunity["action_type"]) -> request kind. Ops deliberately
# absent are NOT generative acts: ``revalidate`` (stale validation) is a
# deterministic re-run on the existing spine, not something a filler authors.
_OP_TO_KIND = {
    "branch": "propose_study",       # unaddressed_criterion -> a new study
    "test": "author_tests",          # pending_gate / open_question -> author the gate's tests
    "steer": "resolve_decision",     # open_decision -> the expert/AI decides
    "synthesize": "interpret_finding",   # open_challenge -> adjudicate into a finding
    "reconcile": "interpret_finding",    # divergence -> reconcile into a finding
    "revise": "interpret_finding",       # validation_finding -> revise the interpretation
    "revise_model": "acquire_model",     # revision_proposed / model_disagreement / anomaly
    "build_process": "acquire_model",    # capability_gap -> build a process/model
    "build_viz": "visualize",
    "refine_viz": "visualize",
    "relocate_viz": "visualize",
    "hypothesize": "hypothesize",    # E1.1: question_only / hypotheses_without_predictions
    "interpret": "interpret_finding",  # E1.1: graded_run_without_finding
    "author_arms": "author_design_arms",  # E1.1/E1.4: arms_need_author
}

# The contract each kind's filled artifact must satisfy (written back into the
# existing structured fields by the apply step; Phase 1 only emits).
_PRODUCES = {
    "propose_study": "study.yaml/v4",
    "acquire_model": "model_spec/v1",
    "author_tests": "behavior_tests[]",
    "interpret_finding": "finding/v1",
    "resolve_decision": "decision/v1",
    "explain": "explanation/v1",
    "visualize": "viz_spec/v1",
    "hypothesize": "hypothesis_proposal/v1",
    "critique": "critique_report/v1",
    "author_design_arms": "study.yaml/variants",
}

_CONTEXT_KEYS = ("kind", "competing_predictions", "unknowns", "confidence", "state", "priority")


def _request_kind(opp: dict) -> str | None:
    op = opp.get("action_type")
    # A ``branch`` that fills a missing narrative is an ``explain`` (write the
    # prose for a promoted claim), not a proposal for a new study.
    if op == "branch" and opp.get("kind") == "narrative_gap":
        return "explain"
    # The anomaly's observed value rides in the request rationale (the
    # opportunity question); richer trigger enrichment is the coordinator's job.
    # A raw surprise (anomaly / models disagreeing) is first a hypothesis to
    # generate, not yet a model to acquire; revision_proposed stays acquire_model.
    # A proactive `coverage_gap` (a fundamental dimension no study probes, #2) is
    # also authored as a hypothesis — the agent writes the forward prediction about
    # what SHOULD happen on that dimension (trigger: coverage_gap), rather than the
    # engine proposing a bare study. The hypothesis then drives a discriminating
    # study via the existing suggest/discriminating path.
    if opp.get("kind") in ("anomaly", "model_disagreement", "coverage_gap"):
        return "hypothesize"
    if opp.get("kind") == "verdict_overreach":
        return "critique"
    return _OP_TO_KIND.get(op)


def _discrepancies_by_target(discrepancies) -> dict:
    """Index discrepancies by the ``study:observable`` key the anomaly / model_disagreement
    frontier items use as their target, so a hypothesize request can carry the typed surprise."""
    out: dict = {}
    for d in discrepancies or []:
        if isinstance(d, dict) and d.get("study") and d.get("observable"):
            out[f"{d['study']}:{d['observable']}"] = d
    return out


def _baseline_composite(spec: dict) -> str | None:
    """The study's declared baseline composite id — v4 ``conditions.baseline.composite`` first,
    else the first ``baseline``/``arms`` entry. Pure: reads only declared fields."""
    cond = (spec.get("conditions") or {}).get("baseline") or {}
    if isinstance(cond, dict) and cond.get("composite"):
        return str(cond["composite"])
    for arm in (spec.get("baseline") or spec.get("arms") or []):
        if isinstance(arm, dict) and arm.get("composite"):
            return str(arm["composite"])
    return None


def _declared_model_contract(study_spec) -> "dict | None":
    """A compact, HONEST summary of a study's model interface for the generation context, built
    ONLY from DECLARED fields — the baseline composite id, the study's declared observables, and
    any authored ``contracts`` / ``process_contracts``. It resolves/imports nothing and fabricates
    nothing, so surfacing it into a request's context lets the filler author tests / interpret a
    finding / acquire a model against the ports the model actually declares, instead of guessing,
    while staying inside the no-fabrication rule. Returns ``None`` when the study declares no
    model interface."""
    if not isinstance(study_spec, dict):
        return None
    out: dict = {}
    comp = _baseline_composite(study_spec)
    if comp:
        out["composite"] = comp
    obs = [o for o in (study_spec.get("observables") or []) if isinstance(o, str)]
    if obs:
        out["observables"] = obs
    contracts = study_spec.get("contracts") or study_spec.get("process_contracts")
    if contracts:
        out["contracts"] = contracts
    return out or None


def _declared_parameters(study_spec) -> "dict | None":
    """The study's DECLARED baseline parameters + their defaults — the knobs a design arm
    may override, read from the baseline arm's ``params`` (v4 ``conditions.baseline.params``
    first). Declared fields only; resolves/imports no composite, so it never fabricates a
    parameter the model does not already name."""
    if not isinstance(study_spec, dict):
        return None
    cond = (study_spec.get("conditions") or {}).get("baseline")
    if isinstance(cond, dict) and isinstance(cond.get("params"), dict) and cond["params"]:
        return dict(cond["params"])
    for arm in (study_spec.get("baseline") or study_spec.get("arms") or []):
        if isinstance(arm, dict) and isinstance(arm.get("params"), dict) and arm["params"]:
            return dict(arm["params"])
    return None


_ARMS_RETIRED = {"retired", "rejected", "refuted", "withdrawn", "superseded"}


def _design_arms_context(inv_spec, study_spec, target: str) -> dict:
    """Context for an ``author_design_arms`` request (E1.4): what the filler needs to
    author real arms that discriminate — the declared composite + its parameters/defaults
    to vary, the live hypotheses on this study (each statement + its predicted observable
    band), and a reminder to include a control arm. Declared fields only; no fabrication —
    the filler chooses parameter VALUES, never invents a parameter or a measured number."""
    ctx: dict = {}
    comp = _baseline_composite(study_spec) if isinstance(study_spec, dict) else None
    if comp:
        ctx["composite"] = comp
    params = _declared_parameters(study_spec)
    if params:
        ctx["parameters"] = params
    hyps: list = []
    for h in (inv_spec or {}).get("hypotheses") or []:
        if not isinstance(h, dict) or h.get("study") != target:
            continue
        if str(h.get("status", "open")).strip().lower() in _ARMS_RETIRED:
            continue
        preds = [{"observable": p.get("observable"), "expected": p.get("expected")}
                 for p in (h.get("predictions") or []) if isinstance(p, dict) and p.get("observable")]
        hyps.append({"id": h.get("id"),
                     "statement": h.get("statement") or h.get("claim"),
                     "predictions": preds})
    if hyps:
        ctx["hypotheses"] = hyps
    ctx["control_hint"] = ("include a control arm (e.g. a well-mixed / null condition) so the "
                           "contrast between the hypotheses' arms is interpretable")
    return ctx


def _gate_for(rkind: str, gates: GateConfig, *, resolved: bool) -> str:
    """The gate for ``rkind``, with the §7 resolved-investigation rule applied.

    On a GENUINELY-resolved investigation (``resolved``), don't AUTO-propose
    authoring new behavior tests: a resolved/model-adequate investigation needs no
    more tests authored, so emitting ``author_tests`` as ``auto`` just pays a
    generation call for the filler to (correctly) abstain. Flip it to ``review`` so
    it is QUEUED rather than auto-filled — nothing is lost (a human can still
    approve it), it is simply no longer autonomous work. Every other kind keeps its
    configured gate; interpreting findings / resolving decisions on a resolved
    investigation is still valid. ``resolved`` is supplied by the caller from its
    closure signal (see ``investigate`` / ``campaign``).

    The §7 rule is a DEFAULT, not a mandate: an EXPLICIT per-investigation gate for
    ``author_tests`` (``gates.by_kind["author_tests"]``) still wins — an author who
    deliberately set it ``auto`` knows their investigation, so we don't override it."""
    if (resolved and rkind == "author_tests"
            and "author_tests" not in (gates.by_kind or {})):
        return "review"
    return gates.resolve(rkind)


def _uninterpreted_skeleton(study_spec) -> dict | None:
    """The first finding SKELETON (E1.5) still awaiting its statement — a finding that
    carries the measured numbers (``evidence.from_test`` + ``observed``) but no authored
    ``statement``. Returns ``{finding, observed, from_test}`` for the interpret_finding
    context (so the filler writes prose onto it), or ``None`` when the study has none.
    """
    if not isinstance(study_spec, dict):
        return None
    for f in study_spec.get("findings") or []:
        if not isinstance(f, dict):
            continue
        if isinstance(f.get("statement"), str) and f["statement"].strip():
            continue                        # already interpreted
        ev = f.get("evidence") if isinstance(f.get("evidence"), dict) else {}
        fid = f.get("id") or f.get("name")
        if fid and ev.get("from_test") and ev.get("observed") is not None:
            return {"finding": str(fid), "observed": ev["observed"],
                    "from_test": str(ev["from_test"])}
    return None


def _behavior_test_band(study_spec, test_name) -> dict | None:
    """The declared ``pass_if`` band of a study's named behavior test — surfaced alongside a
    recorded ``observed`` value so an interpretation can name the threshold it cleared or missed."""
    for t in (study_spec or {}).get("behavior_tests") or []:
        if isinstance(t, dict) and t.get("name") == test_name and isinstance(t.get("pass_if"), dict):
            return t["pass_if"]
    return None


def _graded_run_evidence(study_spec) -> dict | None:
    """For an interpret_finding target that has NO finding skeleton: the recorded value + verdict
    of the first code-graded test no finding interprets, read from ``runs[].computed_outcomes``.

    This is the ``graded_run_without_finding`` twin of :func:`_uninterpreted_skeleton`: that path
    already carries ``observed`` when a numbers-only finding exists, but the no-finding case carried
    only the observable NAMES (the model contract), leaving the request non-self-contained — the
    filler had to re-fetch the recorded number from the workspace. Surfacing the recorded
    ``measured_value`` + ``detail`` here makes BOTH interpret_finding paths carry the evidence they
    concern, so the filler cites the number from the request rather than re-deriving it (and a filler
    that cannot read the workspace is not pushed toward guessing). Reuses
    :func:`graded_runs_without_finding`'s detection (one study) so the uninterpreted-test rule is
    never re-implemented. Returns ``{from_test, observed, graded_result, detail?, band?}``
    (``observed`` matching :func:`_uninterpreted_skeleton`'s key), or ``None``."""
    if not isinstance(study_spec, dict):
        return None
    from discovery_engine.projection.missing_structure import graded_runs_without_finding
    hits = graded_runs_without_finding({"_": study_spec})
    if not hits:
        return None
    test = hits[0].get("test")
    for r in study_spec.get("runs") or []:
        ent = (r.get("computed_outcomes") or {}).get(test) if isinstance(r, dict) else None
        if isinstance(ent, dict) and ent.get("measured_value") is not None:
            out = {"from_test": str(test), "observed": ent.get("measured_value"),
                   "graded_result": ent.get("result")}
            if ent.get("detail"):
                out["detail"] = ent["detail"]
            band = _behavior_test_band(study_spec, test)
            if band is not None:
                out["band"] = band
            return {k: v for k, v in out.items() if v is not None}
    return None


def generation_requests(opportunities, *, gates: GateConfig | None = None,
                        inv_spec: dict | None = None,
                        discrepancies: list | None = None,
                        studies: dict | None = None,
                        resolved: bool = False) -> list[GenerationRequest]:
    """Project the frontier ``opportunities`` into typed :class:`GenerationRequest`s.

    Pure. ``opportunities`` is the list from ``discovery_engine.opportunities``.
    Each maps by its frontier op to one request kind; ops that are deterministic
    re-runs (``revalidate``) or unknown emit nothing. ``gates`` (default
    :class:`GateConfig`) stamps each request's gate. ``inv_spec`` is accepted for
    forward context enrichment. ``discrepancies`` (the cycle's typed anomaly /
    model-disagreement triggers) enrich each ``hypothesize`` request's context with
    the exact measured surprise it must explain, so a generated alternative is tied
    to evidence, not a prompt. ``studies`` (slug -> study spec) enriches a request
    that targets a study with that study's DECLARED model contract (baseline
    composite, observables, authored process contracts), so the filler reasons from
    the model's real interface rather than guessing — declared fields only, nothing
    resolved or fabricated. ``resolved`` (the caller's genuinely-resolved closure
    signal) flips ``author_tests`` from ``auto`` to ``review`` so a resolved
    investigation no longer auto-proposes authoring new tests (see :func:`_gate_for`);
    it never changes any other kind. Order follows the opportunities' own ranking.
    """
    gates = gates or GateConfig()
    # Per-workspace skill-map override (inv_spec["discovery"]["skill_map"]); falls
    # back to the _KIND_TO_SKILL default per kind when absent.
    skill_overrides = ((inv_spec or {}).get("discovery") or {}).get("skill_map") \
        if isinstance(inv_spec, dict) else None
    # I3.1: per-investigation route / acceptance overrides (inv_spec["discovery"]["routes"]
    # / ["acceptance"]), falling back to the per-kind default tables.
    _disc = (inv_spec or {}).get("discovery") if isinstance(inv_spec, dict) else None
    route_overrides = _disc.get("routes") if isinstance(_disc, dict) else None
    acceptance_overrides = _disc.get("acceptance") if isinstance(_disc, dict) else None
    disc_by_target = _discrepancies_by_target(discrepancies)
    out: list[GenerationRequest] = []
    for opp in opportunities or []:
        if not isinstance(opp, dict):
            continue
        rkind = _request_kind(opp)
        if rkind is None:
            continue
        target = opp.get("source") or opp.get("id") or ""
        if not target:
            continue
        context = {k: opp[k] for k in _CONTEXT_KEYS if opp.get(k) is not None}
        if rkind == "hypothesize":
            disc = disc_by_target.get(str(target))
            if disc is not None:
                context["discrepancy"] = disc
        # E1.5 (2/2): an interpret_finding request for a study carrying a numbers-only
        # skeleton (a graded finding with no statement) names that skeleton + its measured
        # value, so the filler authors the statement ONTO the existing finding (never a new
        # one, never the numbers) and _apply_interpret_finding targets it by id.
        if rkind == "interpret_finding" and studies:
            sk = _uninterpreted_skeleton((studies or {}).get(str(target)))
            if sk is not None:
                context.update(sk)
            else:
                # No finding skeleton, but the target may carry a code-graded run no finding
                # interprets (graded_run_without_finding). Surface its RECORDED value + verdict so
                # the request is self-contained — the filler cites the number from the request
                # rather than re-fetching it from the workspace (matching the skeleton path above).
                ge = _graded_run_evidence((studies or {}).get(str(target)))
                if ge is not None:
                    context.update(ge)
        # Surface the target study's DECLARED model contract (ports/observables the model
        # actually declares) so the filler reasons from the real interface, not a guess.
        if studies:
            mc = _declared_model_contract(studies.get(str(target)))
            if mc:
                context["model_contract"] = mc
        # E1.4: an author_design_arms request carries the declared parameters to vary, the
        # live hypotheses it must discriminate, and a control reminder, so the filler authors
        # real arm values instead of the empty materialized arms.
        if rkind == "author_design_arms":
            context.update(_design_arms_context(inv_spec, (studies or {}).get(str(target)), str(target)))
        _route = route_for(rkind, route_overrides)
        out.append(GenerationRequest(
            kind=rkind,
            target=str(target),
            produces=_PRODUCES[rkind],
            rationale=opp.get("question") or "",
            context=context,
            value=opp["value"] if isinstance(opp.get("value"), dict) else {},
            provenance={"source": "opportunities", "op": opp.get("action_type") or "",
                        "opportunity_id": opp.get("id") or ""},
            gate=_gate_for(rkind, gates, resolved=resolved),
            skill=skill_for(rkind, skill_overrides),
            route=_route,
            acceptance_check=acceptance_check_for(rkind, acceptance_overrides),
            context_bundle={"schema": _PRODUCES[rkind]},
            # I3.1 budget: a deterministic (tool) or expert (human) act spends no LLM call;
            # a session/subagent fill is charged one, matching run_requests' accounting.
            budget={"generation_calls": 0 if _route in ("tool", "human") else 1},
        ))
    return out


def summarize_requests(requests) -> str:
    """A human-readable listing for the ``discover requests`` CLI."""
    reqs = list(requests)
    if not reqs:
        return "generation requests: none (frontier has no generative work)"
    lines = [f"generation requests: {len(reqs)}"]
    for r in reqs:
        score = ""
        if isinstance(r.value, dict) and r.value.get("score") is not None:
            score = f"  value={r.value['score']}"
        sk = f" ->{r.skill}" if getattr(r, "skill", "") else ""
        lines.append(f"  [{r.gate:6}] {r.kind:17}{sk:22} {r.target}{score}")
        if r.rationale:
            lines.append(f"            {r.rationale[:100]}")
    return "\n".join(lines)
