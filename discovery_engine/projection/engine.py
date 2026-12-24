"""Formal discovery engine — turn the crank on an investigation.

RFC-0005 gives the operational algebra (branch / compose / test / synthesize /
narrate / audit) and the knowledge-clock transition I_{n+1} = T(a_n, I_n, delta_n).
This module makes the CRANK explicit and robust. One turn:

1. PROJECT the cycle (``discover.run_cycle``): verdicts, argument graph, narrative,
   audit gaps, synthesis spine, open calls.
2. FRONTIER: the set of unresolved items, each typed and PRIORITIZED by leverage on
   closure, each carrying the RECOMMENDED operation to resolve it.
3. NEXT: the single highest-leverage item — what to work on now, and how.
4. CLOSURE: is the investigation settled? (every acceptance criterion met, no open
   narrative gap, no unadjudicated challenge.)
5. INVARIANTS: the RFC-0005 validity invariants that every turn must preserve
   (provenance; epistemic separation; counterevidence retention).

A human, an agent, or software EXECUTES the recommended operation (builds the model,
runs it, researches) and records the result with the ``discover`` write ops
(set_verdict / connect / persist / a new study); the engine then re-projects and
advances. The engine is pure and deterministic — same evidence yields the same
frontier — so the crank is reproducible.

Public API
----------
frontier(cycle_result, inv_spec) -> list[dict]
next_action(cycle_result, inv_spec) -> dict | None
closure(cycle_result, inv_spec) -> dict
invariants(cycle_result) -> list[dict]
crank(cycle_result, inv_spec) -> dict          # one combined report
"""
from __future__ import annotations

from discovery_engine.study.run_command import render_command, run_command
from discovery_engine.reporting.validation import epistemic_separation_violations, stale_records


# Frontier priorities (higher = more urgent; a closure-blocker outranks a polish item).
_PRIORITY = {
    "unaddressed_criterion": 90,   # an acceptance criterion not yet met — blocks closure
    "open_challenge": 80,          # an alternative/refutation not yet adjudicated
    "narrative_gap": 70,           # an unsupported transition in the reading
    "open_decision": 60,           # an authored decision awaiting a steer
    "stale_validation": 55,        # a snapshotted validation the world moved past (RFC-0007)
    "divergence": 50,              # authored verdict disagrees with the coded roll-up
    "validation_finding": 45,      # a registered validator (RFC-0007) reported a failing check
    "pending_gate": 42,            # an acceptance gate met by verdict only — behavior unrun
    "open_question": 40,           # an unassessed / inconclusive claim
    "proposed_study": 39,          # a ready, seed-bearing proposal to promote into a runnable study
                                   #   (ranks just below running existing studies — prefer test over seed)
    # Closed-loop feedback (NON-blocking, never in _CLOSURE_BLOCKING): a model revision
    # the engine proposed, or the raw signal behind one.
    "revision_proposed": 58,       # a ModelRevisionProposal awaiting review
    "model_disagreement": 48,      # arms disagree on an observable (no proposal yet)
    "anomaly": 48,                 # an observation outside every live hypothesis band
    "verdict_overreach": 46,       # a verdict/confidence that outruns its evidence (advisory critique)
    "reproducibility_gap": 44,     # a recorded run with no registered runs.db artifact (advisory)
    "study_edge_proposed": 39,     # an edge latent in claim/finding prose, proposed for accept
    # Visualization loop (NON-blocking): a declared figure that is broken/missing/stale.
    "viz_broken": 47, "viz_missing": 46, "viz_proposed": 44, "viz_stale": 38,
    # Viz appropriateness (NON-blocking, review tier): a figure shown where it does not belong.
    "viz_misplaced": 37, "viz_duplicated": 36, "viz_untied": 35,
    # Capability-gap loop (NON-blocking): a required mechanism no catalog component provides.
    "capability_gap": 43, "model_acquisition": 43,
    # Feedback loop (NON-blocking): staged human feedback that would reopen the
    # investigation — a first-class cycle move, not a side `ingest-feedback` CLI.
    "pending_feedback": 59,
    # Proactive coverage gap (#2, exploratory / NON-blocking): a configured scientific
    # dimension no study probes yet — a question the investigation has not asked.
    "coverage_gap": 34,
    # Regenerated scientific agenda (ADR-0002, NON-blocking): a question the engine
    # CONSTRUCTED from a measured gap. The newest, least-vetted inquiry — ranked at the
    # bottom of the exploratory tier so it never preempts a correctness repair or a run.
    "regenerated_question": 33,
    # E1.1 missing-structure (NON-blocking, P1 notice-gaps): an ABSENCE the frontier would
    # otherwise never raise. Ranked below the correctness repairs (never closure-blocking).
    "question_only": 36,                 # a stated question but no hypotheses to test it
    "hypotheses_without_predictions": 35,  # a hypothesis with no forward prediction to grade
    "discriminable_without_study": 38,   # discriminable hypotheses but no study to run them
    "graded_run_without_finding": 41,    # a code-graded run no finding interprets
    "readiness_missing_declarations": 43,  # a to-be-run study missing observable declarations
    "arms_need_author": 40,              # a discriminating study with only a baseline arm
}
# Recommended operation per item kind (the RFC-0005 op that resolves it).
_OP = {
    "unaddressed_criterion": "branch",   # open a study that addresses the criterion
    "open_challenge": "synthesize",      # adjudicate the alternative into a justification
    "narrative_gap": "branch",           # a follow-up study supplying the missing link
    "open_decision": "steer",            # resolve the decision and propagate
    "stale_validation": "revalidate",    # re-check and re-snapshot the drifted judgment
    "divergence": "reconcile",           # reconcile authored vs derived verdict
    "validation_finding": "revise",      # act on the validator's recommendation, then resolve
    "pending_gate": "test",              # run the gate's behavior — it is met by verdict only
    "open_question": "test",             # evaluate the claim
    "proposed_study": "seed",            # promote the proposal into a real study.yaml (authoring)
    "revision_proposed": "revise_model",  # review/apply the proposed model revision
    "model_disagreement": "revise_model",
    "anomaly": "revise_model",
    "verdict_overreach": "critique",     # author an advisory CritiqueReport; never engine-executed
    "reproducibility_gap": "revalidate",  # re-run to back the claim, or acknowledge; never auto-run
    "study_edge_proposed": "relate",      # accept the proposed edge via `discover relate`; never auto-wired
    "viz_broken": "refine_viz", "viz_missing": "build_viz",
    "viz_proposed": "build_viz", "viz_stale": "refine_viz",
    "viz_misplaced": "relocate_viz", "viz_duplicated": "relocate_viz", "viz_untied": "relocate_viz",
    "capability_gap": "build_process", "model_acquisition": "accept_model_acquisition",
    "pending_feedback": "reopen",        # apply the staged feedback and re-enter the loop
    "coverage_gap": "branch",            # propose a study to probe the uncovered dimension
    "regenerated_question": "branch",    # a question Formulate'd from a gap → propose a study
    # E1.1 missing-structure: both hypothesis-structure absences are filled by the
    # hypothesize skill across the seam (never engine-executed; a Session·review act).
    "question_only": "hypothesize",
    "hypotheses_without_predictions": "hypothesize",
    # discriminable hypotheses with no study → propose one (branch → propose_study in
    # generation_emit, the same path coverage_gap uses). A non-study target (the
    # investigation) resolves to no advance dispatch; it surfaces only as a review request.
    "discriminable_without_study": "branch",
    # a code-graded run no finding interprets → author the finding over the graded number
    # (interpret → interpret_finding in generation_emit; a Session·review act).
    "graded_run_without_finding": "interpret",
    # a to-be-run study missing observable declarations → a DETERMINISTIC fix (E2.2), not a
    # filler act: generation_emit maps `fix_readiness` to no request kind.
    "readiness_missing_declarations": "fix_readiness",
    # a discriminating study with only a baseline arm → author its design arms
    # (author_arms → author_design_arms in generation_emit; a Study·review act).
    "arms_need_author": "author_arms",
}
# open_calls kinds map straight onto frontier kinds.
_CALL_KIND = {"narrative_gap": "narrative_gap", "decision": "open_decision",
              "divergence": "divergence", "open_question": "open_question"}

# The four frontier QUEUES (ADR-0002 A7, review §9). The single action frontier conflates
# four different kinds of "open item"; naming them as distinct queues keeps the reading
# honest — above all it separates what the investigation must DISCHARGE to be scientifically
# resolved (obligations) from advisory health checks (diagnostics), so a figure defect or a
# reproducibility note never reads as a reason the science is unsettled. Every frontier kind
# belongs to exactly one queue; `test_frontier_queues` fails if a kind is unclassified, the
# same drift gate A2 applies to the crosswalk. Grouping only — closure is unchanged (the
# review's "narrative_gap is workflow-completion, not a scientific blocker" is a separate,
# closure-touching step, deliberately not taken here).
FRONTIER_QUEUES = ("scientific_agenda", "obligations", "diagnostics", "action_frontier")
_QUEUE = {
    # Scientific agenda — the forward questions the investigation should pursue.
    "regenerated_question": "scientific_agenda",
    "open_question": "scientific_agenda",
    "coverage_gap": "scientific_agenda",
    # Obligations — commitments that must be discharged for scientific resolution / closure.
    "unaddressed_criterion": "obligations",
    "open_challenge": "obligations",
    "narrative_gap": "obligations",
    "pending_gate": "obligations",
    # Diagnostics — advisory health/quality signals that never gate resolution.
    "stale_validation": "diagnostics",
    "validation_finding": "diagnostics",
    "divergence": "diagnostics",
    "verdict_overreach": "diagnostics",
    "reproducibility_gap": "diagnostics",
    "model_disagreement": "diagnostics",
    "anomaly": "diagnostics",
    "viz_broken": "diagnostics", "viz_missing": "diagnostics", "viz_stale": "diagnostics",
    "viz_proposed": "diagnostics", "viz_misplaced": "diagnostics",
    "viz_duplicated": "diagnostics", "viz_untied": "diagnostics",
    # Action frontier — concrete dispatchable moves, proposals, and structural fixes.
    "open_decision": "action_frontier",
    "pending_feedback": "action_frontier",
    "revision_proposed": "action_frontier",
    "proposed_study": "action_frontier",
    "study_edge_proposed": "action_frontier",
    "capability_gap": "action_frontier",
    "model_acquisition": "action_frontier",
    "readiness_missing_declarations": "action_frontier",
    "arms_need_author": "action_frontier",
    "graded_run_without_finding": "action_frontier",
    "question_only": "action_frontier",
    "hypotheses_without_predictions": "action_frontier",
    "discriminable_without_study": "action_frontier",
}

# The RFC-0005 op -> the 6 public discovery-cycle stages (cycle-spec.json spine). Every
# frontier item carries its `stage`, so each consumer (the workbench cycle-panel ring, the
# cycle map) groups by the SAME 6 stages with no re-derived kind->stage map to drift from.
# Hypothesize is the generation seam (emit/fill/apply) — it has no projection step but IS
# where hypothesize-op items light up.
_STAGE_BY_OP = {
    "branch": "Experiment", "seed": "Experiment", "test": "Experiment",
    "author_arms": "Experiment", "fix_readiness": "Experiment",
    "revise_model": "Model", "build_process": "Model", "accept_model_acquisition": "Model",
    "hypothesize": "Hypothesize",
    "synthesize": "Evaluate", "reconcile": "Evaluate", "revise": "Evaluate",
    "critique": "Evaluate", "revalidate": "Evaluate", "interpret": "Evaluate",
    "build_viz": "Synthesize", "refine_viz": "Synthesize", "relocate_viz": "Synthesize",
    "steer": "Synthesize", "relate": "Synthesize", "reopen": "Synthesize",
}


def _stage_for_op(op: str) -> str:
    """The cycle stage a frontier item belongs to, from its op. Default Experiment (the
    run/design stage) for any unmapped op, never empty."""
    return _STAGE_BY_OP.get(op, "Experiment")

_MET = ("supported", "qualified")


def _resolution_keys(inv_spec: dict) -> set:
    """``(kind, target)`` pairs the investigation has recorded as resolved.

    A resolution is an authored record ``{kind, target, rationale, by?}`` written by
    the op that discharged the item (e.g. an adjudicated challenge, a bridged narrative
    gap, a met criterion) — the artifact's back-reference to the frontier item it closes.
    ``frontier`` consults this one set for every item kind."""
    out: set = set()
    for r in inv_spec.get("resolutions") or []:
        if isinstance(r, dict) and r.get("kind") and r.get("target"):
            out.add((r["kind"], r["target"]))
    return out


def frontier(cycle_result: dict, inv_spec: dict) -> list[dict]:
    """The prioritized set of unresolved items. Each item is
    ``{kind, target, priority, op, rationale}``; the list is sorted by priority
    (descending), ties broken by a stable key so the crank is deterministic."""
    verdicts = (cycle_result.get("knowledge") or {}).get("verdicts") or {}
    edges = (cycle_result.get("argument") or {}).get("edges") or []
    resolved = _resolution_keys(inv_spec)
    items: list[dict] = []
    seen: set[tuple] = set()

    def add(kind, target, rationale):
        key = (kind, target)
        # Uniform resolution: one check discharges a frontier item of ANY kind. An op
        # that produced its artifact records a resolution {kind, target, …}; until then
        # the item is raised. This closes the knowledge-clock loop — the action aₙ a
        # cycle performs feeds the next frontier — for every kind, not just acceptance.
        if key in seen or key in resolved:
            return
        seen.add(key)
        op = _OP.get(kind, "test")
        items.append({"kind": kind, "target": target, "priority": _PRIORITY.get(kind, 30),
                      "op": op, "stage": _stage_for_op(op), "rationale": rationale})

    behaviors = (cycle_result.get("knowledge") or {}).get("behaviors") or {}
    # 1. acceptance criteria. A criterion {study, behavior} is MET when its NAMED
    #    behavior's test PASSED — independent of the study's roll-up verdict. This keeps
    #    the two axes (progress ⊥ verdict) orthogonal: an adversarial null control, whose
    #    designed success is a `refuted` verdict AND whose acceptance behavior passed, is a
    #    met criterion, not an open frontier item. With no behavior outcome recorded, it
    #    falls back to the verdict (a non-supported/qualified verdict is unmet).
    for c in inv_spec.get("acceptance_criteria") or []:
        study = c.get("study") if isinstance(c, dict) else (c if isinstance(c, str) else None)
        if not study:
            continue
        behavior = c.get("behavior") if isinstance(c, dict) else None
        beh_result = (behaviors.get(study) or {}).get(behavior) if behavior else None
        if beh_result == "PASS":
            continue  # the named acceptance behavior passed → criterion met
        vrec = verdicts.get(study) or {}
        v = vrec.get("verdict")
        if v not in _MET:
            if vrec.get("calibrated"):
                # The study addressing this criterion ALREADY EXISTS and is seeded/
                # calibrated (recorded findings present) but has never been run as a
                # tracked study. The resolving action is to RUN the existing study (an
                # `open_question` -> `test` op that `advance` can execute), NOT to branch
                # a brand-new one. `run_readiness` is re-checked at execution, so a
                # calibrated-but-unrunnable study simply is not dispatched — but a
                # run-ready one gets run, its outcomes write back, and the criterion is
                # re-evaluated next cycle. (Without this, a seeded/calibrated arc stalls
                # on 'planned/pending' forever: branch is a human-gated placeholder the
                # autonomous crank never executes.)
                add("open_question", study,
                    (f"{study} is calibrated/seeded but not run as a tracked study — run it "
                     f"to assess acceptance behavior '{behavior}' on tracked evidence"
                     if behavior else
                     f"{study} is calibrated/seeded but not run as a tracked study — run it"))
            else:
                # No real study behind the criterion yet (never seeded / no recorded
                # evidence): propose a new one.
                add("unaddressed_criterion", study,
                    (f"acceptance criterion '{behavior}' on {study} not met "
                     f"(behavior: {beh_result or 'no-run'}, verdict: {v or 'none'})"
                     if behavior else
                     f"acceptance criterion on {study} not met (verdict: {v or 'none'})"))
        elif behavior:
            # Met via the study's verdict, but the NAMED gate behavior never actually
            # passed (no run / not PASS). The criterion is satisfied on paper but the
            # specific gate is unverified — surface it as verification debt (it does not
            # block closure; closure counts the criterion as met).
            add("pending_gate", study,
                f"gate '{behavior}' on {study} is met by verdict ({v}) only — "
                f"behavior {beh_result or 'not run'}; run it to verify the gate on evidence")

    # 2. unadjudicated challenge edges (an alternative/refutation left open)
    for e in edges:
        if e.get("type") == "challenge":
            add("open_challenge", e.get("to"),
                f"challenge {e.get('from')} -> {e.get('to')} ({e.get('relation')}) unadjudicated")

    # 3. the derived open calls (narrative gaps, decisions, divergences, open questions)
    for call in cycle_result.get("open_calls") or []:
        kind = _CALL_KIND.get(call.get("kind"))
        if not kind:
            continue
        refs = call.get("refs") or []
        target = refs[0] if refs else (call.get("title") or kind)
        add(kind, target, call.get("title") or "")

    # 3b. proposed studies: a READY suggestion that names a PARENT becomes a frontier item,
    #     op `seed`, consequence `authoring` — promotable into a real study.yaml via
    #     write_child_study. This covers the whole "author a study to move forward" set, not
    #     just the generative loop's refuted-finding seeds: an authored `followup_proposal`
    #     and an audit-derived narrative-gap followup are promoted the same way (the proposal
    #     path seeds the study's purpose from the proposal prose). Promoting one turns
    #     "proposes the next study" into "runs the next study": once on disk + registered, the
    #     next crank raises its own `test` op and advance runs it. Non-blocking.
    #     `awaiting_expert` proposals are NOT raised here — they wait on a human decision and
    #     surface only as suggestions; a proposal with no parent (synthesis-frontier) has
    #     nothing to branch from, so it stays a suggestion too.
    for s in cycle_result.get("suggestions") or []:
        if (isinstance(s, dict) and s.get("status") == "ready"
                and s.get("parent_study") and s.get("id")):
            add("proposed_study", s["id"], s.get("title") or s.get("motivation") or s["id"])

    # 4. validator findings (RFC-0007): a registered validator reported a failing
    #    check. Records already surfaced by another path (narrative coherence is
    #    raised as a narrative_gap via open_calls) are skipped so they are not
    #    double-counted; the rest enter the frontier, resolvable like any item.
    for rec in cycle_result.get("validations") or []:
        if not isinstance(rec, dict):
            continue
        # Only frontier-surfacing validators reach the actionable crank; "standing"
        # validators (rigor, band provenance) are feedback, shown elsewhere, and never
        # flood the frontier. (A record with no surface defaults to frontier.)
        if rec.get("surfaces", "frontier") != "frontier":
            continue
        # Only failed/errored records are actionable; an `inconclusive` record is
        # standing feedback (e.g. a rigor WARN) and stays off the frontier.
        if (rec.get("result") or {}).get("execution_status") not in ("failed", "error"):
            continue
        if rec.get("type") == "narrative":
            continue
        # visual records are projected per figure as typed viz_* items in step 7
        # (build/refine ops), not as one generic validation_finding with op `revise`.
        # A crashed visual validator (status `error`) is NOT skipped: it falls through
        # to a validation_finding so a harvest bug is visible, not a silent empty frontier.
        if rec.get("type") == "visual" and (rec.get("result") or {}).get("execution_status") != "error":
            continue
        findings = rec.get("findings") or []
        add("validation_finding", rec.get("target"),
            f"[{rec.get('type')}/{rec.get('scope')}] "
            + ("; ".join(str(f) for f in findings) if findings else "validation failed"))

    # 5. stale validations (RFC-0007 Phase 4): a snapshotted validation record that a
    #    fresh re-derivation no longer matches — an accepted judgment the world moved
    #    past (an upstream model/run changed). Re-validate and re-snapshot.
    for s in stale_records(cycle_result.get("validations"), inv_spec.get("validation_snapshot")):
        add("stale_validation", s["target"],
            f"validation '{s['validator_id']}' on {s['target']} is {s['change']} since the "
            f"accepted snapshot — re-validate")

    # 6. closed-loop feedback (non-blocking). One revision_proposed per OPEN proposal; the
    #    on-disk status (a human approved/rejected it) wins over the freshly-derived copy.
    #    A raw anomaly / model_disagreement is emitted only when no proposal (of ANY status,
    #    so a rejected one is not re-raised forever) already covers its study+observable.
    #
    #    Slice ②-2 (phase F): the review-tier proposals are read through the unified
    #    `cycle_proposals` view — now the AUTHORITATIVE `cycle_proposals[]` when present, else the
    #    four legacy arrays `viz_proposals`/`capability_gaps`/`model_acquisition_proposals`/
    #    `revision_proposals` tagged by kind (the migration fallback for an un-migrated instance).
    #    The `_disk_*` dicts carry the on-disk status that WINS over the freshly-derived copy; the
    #    single emission loop (step 8) below branches on kind. (The legacy arrays are kept on disk
    #    as a deprecated shadow for the remaining un-migrated readers; their full drop is deferred.)
    from discovery_engine.discover.cycle_proposals import cycle_proposals_view, by_kind
    _cp_view = cycle_proposals_view(inv_spec)
    _disk_rev = {p.get("id"): p for p in by_kind(_cp_view, "revision")}
    _disk_viz = {p.get("id"): p for p in by_kind(_cp_view, "viz")}
    _disk_cap = {p.get("id"): p for p in by_kind(_cp_view, "capability")}
    _disk_macq = by_kind(_cp_view, "model_acquisition")
    revision_derived = [p for p in cycle_result.get("revision_proposals") or [] if isinstance(p, dict)]
    covered: set = set()
    for p in list(_disk_rev.values()) + revision_derived:
        src = p.get("source") or {}
        covered.add((src.get("study"), src.get("observable")))
    sig = cycle_result.get("signals") or {}
    for r in sig.get("model_disagreements") or []:
        if not r.get("disagreement") or (r.get("study"), r.get("observable")) in covered:
            continue
        add("model_disagreement", f"{r.get('study')}:{r.get('observable')}",
            f"arms disagree on {r.get('observable')} in {r.get('study')} (spread {r.get('spread')})")
    for a in sig.get("anomalies") or []:
        if (a.get("study"), a.get("observable")) in covered:
            continue
        add("anomaly", f"{a.get('study')}:{a.get('observable')}",
            a.get("proposed_question") or f"{a.get('observable')} outside every live hypothesis band")
    # A verdict/confidence that outruns its evidence surfaces as an ADVISORY critique trigger
    # (the counterpart to an anomaly), emitted only when no CritiqueReport (of any status) already
    # covers the study — so a recorded/dismissed critique is not re-raised forever. Op `critique`
    # is filled by the critique skill across the seam; it is never dispatched by advance and never
    # changes a verdict (non-blocking, like the other closed-loop signals).
    critiqued = {c.get("target") for c in inv_spec.get("critique_reports") or []
                 if isinstance(c, dict) and c.get("target")}
    for t in sig.get("verdict_overreach") or []:
        study = t.get("study")
        if not study or study in critiqued:
            continue
        add("verdict_overreach", study,
            t.get("note") or "a verdict/confidence outruns its evidence — critique it")

    # 6b. reproducibility gaps (non-blocking, advisory): a study records a run with no registered
    #     runs.db artifact. Surfaced so the unbacked `ran` claim is visible, never auto-re-run
    #     (a read-only snapshot legitimately lacks runs.db). Discharged by a resolution record.
    for g in sig.get("reproducibility_gap") or []:
        study = g.get("study")
        if not study:
            continue
        add("reproducibility_gap", study,
            g.get("note") or "a recorded run has no registered runs.db artifact — unreproducible")

    # 6c. study-graph edges proposed from the prose (non-blocking, advisory): a study whose
    #     claim/findings name another member study without a declared relation. One item per
    #     downstream study. Never auto-wired — a human accepts via `discover relate`; the proposal
    #     self-discharges once the edge is declared (or a resolution dismisses it).
    _edges_by_study: dict = {}
    for p in cycle_result.get("study_edge_proposals") or []:
        if isinstance(p, dict) and p.get("study") and p.get("parent"):
            _edges_by_study.setdefault(p["study"], []).append(p["parent"])
    for study, parents in _edges_by_study.items():
        add("study_edge_proposed", study,
            f"{len(parents)} edge(s) latent in the prose: builds-on {', '.join(parents)} — accept with "
            f"`discover relate {study} <upstream> --relation builds-on`, or dismiss")

    # 7. visualization loop (non-blocking): one typed item per non-fresh declared figure.
    #    fresh emits nothing (derivation discharge).
    _viz_kind = {"broken_stub": "viz_broken", "unrendered": "viz_missing", "stale": "viz_stale"}
    for rec in cycle_result.get("validations") or []:
        if not isinstance(rec, dict) or rec.get("type") != "visual" or rec.get("scope") != "figure":
            continue
        crit = (rec.get("criteria") or [None])[0]
        kind = _viz_kind.get(crit)
        if kind is None:
            continue
        text = "; ".join(str(f) for f in rec.get("findings") or [])
        fix = "; ".join(str(f) for f in rec.get("recommendations") or [] if f)
        add(kind, rec.get("target"), text + (f" — {fix}" if fix else ""))

    # 8. Unified review-tier proposal frontier (slice ②-2): ONE loop over the four proposal
    #    kinds, each read via the cycle_proposals view (DISK STATUS WINS over the derived copy).
    #    The per-kind SOURCE is preserved exactly: `viz` + `revision` are re-derived every cycle
    #    (iterate the freshly-projected list, disk overrides status); `model_acquisition` is
    #    disk-only; `capability` merges disk ∪ derived (disk wins) and is id-sorted. Each kind
    #    keeps its own emit filter + rationale + op/priority/target (all byte-identical to the
    #    four per-kind blocks this replaced): viz emits only `proposed` (accepted -> its declared
    #    entry carries the item as viz_missing; rejected/built never re-raised); revision emits
    #    `proposed`/`approved`; model_acquisition only `proposed`; capability `proposed`/
    #    `accepted`/`needs_author`/`failed` (the last two resurface like viz_missing/viz_stale).
    proposals: list[tuple] = []
    for p in cycle_result.get("viz_proposals") or []:
        if isinstance(p, dict):
            proposals.append(("viz", p, (_disk_viz.get(p.get("id")) or p).get("status", "proposed")))
    for p in revision_derived:
        proposals.append(("revision", p, (_disk_rev.get(p.get("id")) or p).get("status", "proposed")))
    for p in _disk_macq:
        proposals.append(("model_acquisition", p, p.get("status", "proposed")))
    _cap = dict(_disk_cap)                           # capability: disk ∪ derived, disk wins
    for p in cycle_result.get("capability_gaps") or []:
        if isinstance(p, dict):
            _cap.setdefault(p.get("id"), p)
    for _gid, p in sorted(_cap.items(), key=lambda kv: str(kv[0])):
        proposals.append(("capability", p, p.get("status", "proposed")))

    for kind, p, status in proposals:
        if kind == "viz":
            if status != "proposed":
                continue
            sug, src = p.get("suggested") or {}, p.get("source") or {}
            add("viz_proposed", p.get("id"),
                f"propose {sug.get('form')} for {src.get('observable')} in {p.get('study')} "
                f"({src.get('kind')}; {'needs_author' if sug.get('needs_author') else 'derivable'})")
        elif kind == "revision":
            if status not in ("proposed", "approved"):
                continue
            src = p.get("source") or {}
            add("revision_proposed", p.get("id"),
                f"revise {p.get('affected_model_version') or 'model'}: {p.get('inadequacy') or src.get('kind')} "
                f"({src.get('study')}/{src.get('observable')})")
        elif kind == "model_acquisition":
            if status != "proposed":
                continue
            add("model_acquisition", p.get("id"),
                f"accept or decline model acquisition {p.get('id')}"
                + (f" — {p.get('mechanism')}" if p.get("mechanism") else ""))
        elif kind == "capability":
            if status not in ("proposed", "accepted", "needs_author", "failed"):
                continue
            if status == "needs_author":
                why = f"needs a human to author a process providing {p.get('mechanism')!r}"
            elif status == "failed":
                why = f"build of a process providing {p.get('mechanism')!r} failed - retry"
            else:
                why = (f"{status} build of a process providing {p.get('mechanism')!r} "
                       f"({'derivable' if p.get('derivable') else 'needs_author'})")
            if p.get("detail") and status in ("needs_author", "failed"):
                why += f" ({p['detail']})"
            add("capability_gap", p.get("id"), why)

    # 8b. viz appropriateness (non-blocking, REVIEW tier, never auto-executed). Only OPEN issues
    #     project; `not_assessed` (scope unresolved / headless) is inert. `untied` is behind the
    #     `cycle_flags.viz_untied` rollout flag (off by default) so legacy studies are not flooded.
    va = cycle_result.get("viz_appropriateness") or {}
    untied_on = bool(((inv_spec or {}).get("cycle_flags") or {}).get("viz_untied"))
    _va_kind = {"misplaced_scope": "viz_misplaced", "untied": "viz_untied"}
    for study, rows in sorted((va.get("per_study") or {}).items()):
        for row in rows:
            ref = row.get("name") or row.get("address")
            for iss in row.get("issues") or []:
                kind = _va_kind.get(iss.get("kind"))
                if kind is None or not ref or (kind == "viz_untied" and not untied_on):
                    continue
                add(kind, f"fig:{study}/{ref}", iss.get("detail") or kind)
    for d in va.get("duplicated_cross_arm") or []:
        add("viz_duplicated", f"xviz:{d.get('address')}",
            f"cross-arm viz {d.get('address')} declared on {d.get('count')} studies "
            f"({', '.join(d.get('studies') or [])}) - keep one at the investigation/synthesis level")

    # (capability gaps are emitted in the unified proposal loop, step 8 above — slice ②-2)

    # Staged human feedback that would REOPEN the investigation — a first-class loop move.
    # Each entry is a CompiledRequest (compile_feedback) staged on the investigation; once
    # advance applies it (reconcile_and_reopen) its row is marked applied, so it drops out
    # here (idempotent — no re-reopen stream). Slice ②-1: read the unified cycle_feedback
    # view — pending() is the still-unapplied rows, reading the new cycle_feedback array if
    # present else the legacy pending_feedback + applied_feedback id-set (identical frontier).
    from discovery_engine.discover.cycle_feedback import cycle_feedback_view, pending
    for fb in pending(cycle_feedback_view(inv_spec)):
        fid = fb.get("id")
        if not fid:
            continue
        if any(isinstance(a, dict) and a.get("type") == "reopen" for a in fb.get("actions") or []):
            add("pending_feedback", fid, "staged human feedback would reopen the investigation")

    # 11. Proactive coverage gaps (#2): a configured scientific dimension no study
    #     probes yet — a question the investigation has not asked. Deterministic gap
    #     detection only; the question/hypothesis itself is agent-authored downstream
    #     (Phase 2), never fabricated here.
    from discovery_engine.projection.coverage import coverage_gap_items
    for target, why in coverage_gap_items(cycle_result, inv_spec):
        add("coverage_gap", target, why)

    # Regenerated scientific agenda (ADR-0002): each OPEN question the cycle constructed from
    # a measured gap surfaces as a NON-blocking, evidence-motivated item. op `branch` routes
    # it to propose_study (same path as coverage_gap), so a question the engine asked becomes
    # a study it can run. Deduped against resolutions by the question's content-addressed id.
    for q in cycle_result.get("questions") or []:
        if isinstance(q, dict) and q.get("status", "open") == "open" and q.get("id"):
            add("regenerated_question", q["id"], q.get("question") or "regenerated question")

    # 12. E1.1 missing-structure rules: opportunities for what is ABSENT (a question with
    #     no hypotheses, a hypothesis with no predictions). The frontier otherwise reacts
    #     only to artifacts that exist, so absences produced no requests — the root cause of
    #     most manual hand-offs. Non-blocking; ranked below the correctness repairs.
    from discovery_engine.projection.missing_structure import missing_structure_items
    for kind, target, why in missing_structure_items(cycle_result, inv_spec):
        add(kind, target, why)

    items.sort(key=lambda x: (-x["priority"], str(x["kind"]), str(x["target"])))
    return items


def frontier_queues(cycle_result: dict, inv_spec: dict, *,
                    _frontier: list[dict] | None = None) -> dict:
    """The frontier split into the four review §9 queues (ADR-0002 A7): ``scientific_agenda``,
    ``obligations``, ``diagnostics``, ``action_frontier``. Each is the priority-sorted subset
    of :func:`frontier` whose kind maps to that queue (:data:`_QUEUE`). A pure regrouping of
    the existing items — it adds nothing and drops nothing: the four lists partition the
    frontier. ``_frontier`` is the usual fast-path (an already-computed ``frontier`` for this
    ``(cycle_result, inv_spec)``)."""
    f = _frontier if _frontier is not None else frontier(cycle_result, inv_spec)
    queues: dict = {q: [] for q in FRONTIER_QUEUES}
    for it in f:
        queues[_QUEUE.get(it["kind"], "action_frontier")].append(it)
    return queues


def next_action(cycle_result: dict, inv_spec: dict, *,
                _opps: list[dict] | None = None) -> dict | None:
    """The single highest-leverage unresolved item (or ``None`` when closed).

    This is the TOP of the value-ranked plan (:func:`opportunities` / :func:`execute_plan`),
    not merely the highest-*priority* frontier item: priority and value-score can disagree,
    and when they did the banner's "Next:" op (read from here) and its consequence chip
    (read from ``execute_plan[0]``) described different items. Deriving both from the one
    ordered plan makes banner, CLI and executor always name the same item. Returned in the
    frontier-item shape ``{kind, target, priority, op, rationale}`` its consumers expect.

    ``_opps`` is an internal fast-path (the already-computed :func:`opportunities` for this
    ``(cycle_result, inv_spec)``); it must equal ``opportunities(cycle_result, inv_spec)``."""
    opps = _opps if _opps is not None else opportunities(cycle_result, inv_spec)
    if not opps:
        return None
    top = opps[0]
    _op = top["action_type"]
    return {"kind": top["kind"], "target": top["source"], "priority": top["priority"],
            "op": _op, "stage": _stage_for_op(_op), "rationale": top["question"]}


def _content_gaps(cycle_result: dict, inv_spec: dict) -> "tuple[list[str], list[str]]":
    """Closure's CONTENT preconditions (E0.2): ``(missing_content, unresolved_members)``.

    An empty frontier means "nothing to do" — but for a bare question that is
    "nothing done", not "resolved". Require ≥1 member study, ≥1 graded run (a study
    carrying a verdict), and ≥1 evaluated claim that is not ``unresolved``; and
    report members whose verdict is ``unresolved``/``contested`` so resolution can
    never be ticked while one is open. Without this an investigation with only a
    question — or one whose single claim is unresolved — reported CLOSED and
    "scientifically resolved".
    """
    verdicts = (cycle_result.get("knowledge") or {}).get("verdicts") or {}
    # Members: the investigation's declared studies, else the studies that have been
    # evaluated (same fallback the knowledge/argument projections use).
    members = ((inv_spec or {}).get("studies") or (inv_spec or {}).get("members")
               or list(verdicts.keys()))

    # A "graded run" is a study carrying a REAL verdict; the ``unassessed`` /
    # ``calibrated`` placeholders mean "not yet run / not yet graded".
    _NON_GRADED = {"unassessed", "calibrated", "", None}
    _RESOLVED = {"supported", "qualified", "refuted"}   # a settled outcome (refuted is still settled)
    _UNSETTLED = {"unresolved", "contested"}
    graded = {s: v.get("verdict") for s, v in verdicts.items()
              if isinstance(v, dict) and v.get("verdict") not in _NON_GRADED}
    resolved_claims = [s for s, verd in graded.items() if verd in _RESOLVED]
    unresolved_members = sorted(s for s, verd in graded.items() if verd in _UNSETTLED)

    # A pre-registered testable claim must exist before a question can be "resolved": a
    # hypothesis, or an acceptance criterion (a criteria-driven / reproduction investigation
    # frames its claim as criteria instead). A graded study with NEITHER is an un-framed run,
    # not a resolved scientific question — so it never ticks CLOSED (the audit's "an empty /
    # question-only investigation reads as finished"). Hypothesis is the primary form.
    hyps = [h for h in ((inv_spec or {}).get("hypotheses") or []) if h]
    criteria = ((inv_spec or {}).get("plan") or {}).get("acceptance_criteria") \
        or (inv_spec or {}).get("acceptance_criteria") or []

    missing: list[str] = []
    if not members:
        missing.append("no member studies")
    if not graded:
        missing.append("no graded runs")
    if not resolved_claims:
        missing.append("no evaluated claim (every claim is unresolved/contested)")
    if not hyps and not criteria:
        missing.append("no hypothesis or acceptance criterion (no testable claim was formed)")
    return missing, unresolved_members


def closure(cycle_result: dict, inv_spec: dict, *,
            _frontier: list[dict] | None = None) -> dict:
    """Is the investigation scientifically settled? Closed iff no acceptance criterion is
    unmet, no challenge is unadjudicated, AND the investigation has
    content (E0.2: ≥1 member study, ≥1 graded run, ≥1 evaluated non-``unresolved``
    claim, AND ≥1 pre-registered testable claim — a hypothesis or an acceptance
    criterion) — the machine-checkable form of the RFC-0005 closure condition. The
    testable-claim gate stops a graded run with no framed hypothesis/criterion from
    reading as "scientifically resolved" (the first-user-audit finding).

    ``_frontier`` is an internal fast-path (the already-computed :func:`frontier` for this
    ``(cycle_result, inv_spec)``); it must equal ``frontier(cycle_result, inv_spec)``."""
    f = _frontier if _frontier is not None else frontier(cycle_result, inv_spec)
    unaddressed = [i["target"] for i in f if i["kind"] == "unaddressed_criterion"]
    gaps = [i for i in f if i["kind"] == "narrative_gap"]
    challenges = [i for i in f if i["kind"] == "open_challenge"]
    missing_content, unresolved_members = _content_gaps(cycle_result, inv_spec)
    # A7 (review §9): a narrative gap is a WORKFLOW-completion obligation (the write-up's
    # missing link), not a scientific blocker. It still surfaces on the frontier (its count is
    # reported in `open_gaps`, and it gates `workflow_complete`), but scientific resolution —
    # this `closed` boolean, and `scientifically_resolved` — turns only on met criteria, no
    # open challenge, and content. The two axes stay distinct: settled science ⊥ finished prose.
    frontier_clear = not unaddressed and not challenges
    return {
        "closed": frontier_clear and not missing_content,
        "unaddressed_criteria": unaddressed,
        "open_gaps": len(gaps),
        "open_challenges": len(challenges),
        "open_items": len(f),
        "missing_content": missing_content,
        "unresolved_members": unresolved_members,
    }


def invariants(cycle_result: dict) -> list[dict]:
    """Validity-invariant violations to flag each turn (RFC-0005 §"validity invariants").

    - provenance: an assessed claim (supported/qualified/refuted) with no evidence_refs.
    - epistemic_separation (RFC-0007): a validation record whose type establishes
      execution correctness only (structural/computational/visual) yet asserts a
      scientific judgment — a passing check standing in for biological truth.
    """
    out: list[dict] = []
    claims = (cycle_result.get("argument") or {}).get("claims") or {}
    for cid, c in claims.items():
        if not isinstance(c, dict):
            continue
        v = c.get("verdict")
        if v in ("supported", "qualified", "refuted") and not (c.get("evidence_refs") or []):
            out.append({"invariant": "provenance", "target": cid,
                        "detail": f"claim is {v} but traces to no evidence"})
    out.extend(epistemic_separation_violations(cycle_result.get("validations") or []))
    return out


def crank(cycle_result: dict, inv_spec: dict) -> dict:
    """One combined crank report: the frontier, the next action, closure (+ the five explicit
    closure states), invariants.

    ``closure_states`` here is the *closure-derived* view — ``workflow_complete`` and
    ``scientifically_resolved`` are exact; the ``evidence_sufficient`` / ``model_adequate`` /
    ``discovery_active`` axes need the evidence state and are refined in the persisted
    ``cycle_state`` (``build_cycle_state`` → ``closure_states_from_cycle``)."""
    from discovery_engine.projection.closure_states import closure_states
    # Compute the frontier (and the value-ranked opportunities it feeds) ONCE and thread
    # them into closure/next_action — otherwise closure, next_action→opportunities, and the
    # frontier field each rebuild the same frontier from scratch (~4×).
    f = frontier(cycle_result, inv_spec)
    opps = opportunities(cycle_result, inv_spec, _frontier=f)
    clo = closure(cycle_result, inv_spec, _frontier=f)
    return {
        "closure": clo,
        "closure_states": closure_states(clo)["states"],
        "next_action": next_action(cycle_result, inv_spec, _opps=opps),
        "frontier": f,
        "invariant_violations": invariants(cycle_result),
        "suggestions": cycle_result.get("suggestions") or [],
    }


def summarize(report: dict) -> str:
    c = report["closure"]
    _missing = c.get("missing_content") or []
    _unresolved = c.get("unresolved_members") or []
    _content = ""
    if _missing or _unresolved:
        _parts = list(_missing) + ([f"unresolved: {', '.join(_unresolved)}"] if _unresolved else [])
        _content = "  — " + "; ".join(_parts)
    lines = [
        f"closure: {'CLOSED' if c['closed'] else 'OPEN'}  "
        f"(unaddressed criteria {len(c['unaddressed_criteria'])}, "
        f"open gaps {c['open_gaps']}, open challenges {c['open_challenges']}, "
        f"frontier {c['open_items']}){_content}",
    ]
    cs = report.get("closure_states")
    if cs:
        lines.append("states: " + " · ".join(
            f"{'✓' if v else '✗'} {k.replace('_', ' ')}" for k, v in cs.items()))
    na = report["next_action"]
    if na:
        lines.append(f"next: [{na['op']}] {na['kind']} on {na['target']}  — {na['rationale']}")
    else:
        lines.append("next: — nothing open; the investigation is settled.")
    inv = report["invariant_violations"]
    if inv:
        lines.append(f"invariant violations: {len(inv)} "
                     f"({', '.join(sorted({v['invariant'] for v in inv}))})")
    sugg = report.get("suggestions") or []
    if sugg:
        ready = sum(1 for s in sugg if s.get("status") == "ready")
        lines.append(f"suggested studies: {len(sugg)} ({ready} ready, "
                     f"{len(sugg) - ready} awaiting expert input) — run `discover suggest`")
    lines.append("top frontier:")
    for i in report["frontier"][:8]:
        lines.append(f"  {i['priority']:>3}  [{i['op']:>10}] {i['kind']:<22} {i['target']}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# diagnose — why is the cycle (not) making progress?
# ---------------------------------------------------------------------------
# A crank that reaches CLOSED, or stalls, is *productive* (items discharged) but that
# says nothing about decision value. Following the Perfect-Discovery-Engine productivity
# diagnostics (Table 2 / §11.1), classify the residual state into bottleneck categories
# from data run_cycle already produces — each with the operational signal, the evidence,
# and the next intervention. The flags are not exclusive: a cycle can be several at once.

#: frontier kinds that are expert hand-backs, not engine-actionable work.
_STEER_KINDS = frozenset({"open_decision"})


def _flag(name: str, evidence: str, intervention: str) -> dict:
    return {"flag": name, "evidence": evidence, "intervention": intervention}


def diagnose(cycle_result: dict, inv_spec: dict, *,
             _frontier: list[dict] | None = None,
             _opps: list[dict] | None = None) -> dict:
    """Diagnose the crank's productivity bottlenecks (pure; no oracle required).

    Returns ``{closed, frontier_size, validator_pass_rate, census, flags}`` where each
    flag is ``{flag, evidence, intervention}``. Flags: ``task_saturated`` (nothing worth
    doing left), ``input_limited`` (waiting on expert priors/data — steer items dominate),
    ``planner_limited`` (a cluster of equal-value opportunities the value model can't rank),
    ``validation_limited`` (low validator pass-rate / ungrounded claims), and
    ``capability_limited`` (a validator could not run).

    ``_frontier`` / ``_opps`` are internal fast-paths (the already-computed
    :func:`frontier` / :func:`opportunities` for this ``(cycle_result, inv_spec)``); each
    must equal what this function would compute, so results are identical when omitted."""
    f = _frontier if _frontier is not None else frontier(cycle_result, inv_spec)
    clo = closure(cycle_result, inv_spec, _frontier=f)
    records = cycle_result.get("validations") or []

    # The validator pass-rate measures ACTIONABLE validators (surfaces=="frontier"), not
    # `standing` feedback (rigor GAP/WARN, band provenance). A study routinely carries rigor
    # gaps; counting that feedback as "failed" washed the rate out (island: 1/27 = 3.7% where
    # only 9 records are actionable). Standing feedback is reported separately so the signal
    # isn't conflated with it.
    def _front(r):
        return r.get("surfaces", "frontier") == "frontier"
    gradeable = [r for r in records if _front(r)
                 and (r.get("result") or {}).get("execution_status") in ("passed", "failed", "error")]
    passed = sum(1 for r in gradeable
                 if (r.get("result") or {}).get("execution_status") == "passed")
    pass_rate = (passed / len(gradeable)) if gradeable else None
    standing = sum(1 for r in records if r.get("surfaces") == "standing")
    errored = [r for r in records if _front(r) and (r.get("result") or {}).get("execution_status") == "error"]
    unsupported = [r for r in records if _front(r) and r.get("type") in ("logical", "empirical")
                   and (r.get("result") or {}).get("execution_status") == "failed"]

    steer = [i for i in f if i["kind"] in _STEER_KINDS]
    # planner_limited is about VALUE non-discrimination, not priority-tier size: next_action already
    # ranks by the value score (via opportunities), so a large same-priority tier is fine as long as
    # value separates it. The real limit is a cluster of actionable opportunities that share ONE
    # value score — only there must the plan break the tie by id. Find the largest equal-value group.
    _vopps = [o for o in (_opps if _opps is not None else opportunities(cycle_result, inv_spec, _frontier=f))
              if o.get("kind") not in _STEER_KINDS]
    _by_score: dict = {}
    for _o in _vopps:
        _s = round(float((_o.get("value") or {}).get("score") or 0.0), 3)
        _by_score[_s] = _by_score.get(_s, 0) + 1
    tie_score, tie_n = (max(_by_score.items(), key=lambda kv: kv[1]) if _by_score else (0.0, 0))

    flags: list[dict] = []
    if clo["closed"] and not f:
        flags.append(_flag("task_saturated",
                            "closed with an empty frontier — no admissible action remains",
                            "stop, change the objective, or expand the action space"))
    if len(steer) >= 2:
        flags.append(_flag("input_limited",
                            f"{len(steer)} expert decision(s) pending — the residual frontier is "
                            f"dominated by steer items (the next action is 'the expert decides')",
                            "supply the requested priors / datasets / scope choices (new inputs), "
                            "not more planning"))
    if tie_n >= 3:
        flags.append(_flag("planner_limited",
                            f"{tie_n} actionable opportunities share value score {tie_score:+.2f} — "
                            f"the value model does not discriminate them, so the plan can only break "
                            f"the tie by id (next_action already ranks by value, not by priority)",
                            "strengthen the value signal (discriminate / EVSI / impact / cost) for "
                            "these items so the plan can rank within the tie"))
    if pass_rate is not None and pass_rate < 0.5:
        flags.append(_flag("validation_limited",
                            f"actionable validator pass-rate {passed}/{len(gradeable)} "
                            f"({standing} standing feedback record(s) excluded); "
                            f"{len(unsupported)} ungrounded logical/empirical claim(s)",
                            "strengthen provenance/holdouts (cite bands, back assessed claims, "
                            "fill or waive rigor dimensions)"))
    if errored:
        ids = sorted({(r.get('provenance') or {}).get('validator_id') for r in errored})
        flags.append(_flag("capability_limited",
                            f"{len(errored)} validator(s) could not run: {', '.join(str(i) for i in ids)}",
                            "fix or add the simulator / interface / validator"))
    # The argument graph's edges are the UNION of two authoring channels — investigation-level
    # `scientific_argument` and study-level `parent_studies` — so an edgeless graph means
    # NEITHER was authored. Flag that (not "author parent_studies", which names only one
    # channel): with no edges, every claim stands alone, downstream impact is 0, and the
    # value-ranking can't differentiate (observed on a small graph; a 94-edge graph is fine).
    arg = cycle_result.get("argument") or {}
    if (arg.get("claims")) and not (arg.get("edges") or []):
        flags.append(_flag("argument_disconnected",
                            "the argument graph has no epistemic edges — every claim stands "
                            "alone, so downstream impact is 0 and the value-ranking cannot "
                            "differentiate opportunities",
                            "author epistemic relations in EITHER channel: investigation "
                            "`scientific_argument` (claim→claim) or study `parent_studies` "
                            "(builds-on / refutes / qualifies)"))

    # Census split so the actionable-vs-standing weight is legible (observed on a real workspace:
    # 64 records = 3 actionable + 61 standing — the pass-rate uses only the frontier bucket).
    census: dict[str, int] = {}
    census_frontier: dict[str, int] = {}
    census_standing: dict[str, int] = {}
    for r in records:
        st = (r.get("result") or {}).get("execution_status")
        census[st] = census.get(st, 0) + 1
        bucket = census_standing if r.get("surfaces") == "standing" else census_frontier
        bucket[st] = bucket.get(st, 0) + 1

    return {"closed": clo["closed"], "frontier_size": len(f),
            "validator_pass_rate": pass_rate, "census": census,
            "census_frontier": census_frontier, "census_standing": census_standing,
            "standing_feedback": standing, "flags": flags}


# ---------------------------------------------------------------------------
# opportunities — value-aware ranking of the frontier (value-aware discovery)
# ---------------------------------------------------------------------------
# The frontier is a list of unresolved items in FIXED priority order; this layer
# re-casts each as a typed OPPORTUNITY with a transparent value estimate, so the
# question shifts from "what is unresolved?" to "what is most valuable to do next?".
# The score is a weighted heuristic (Score = w_info·Info + w_impact·Impact +
# w_enable·Enable − w_cost·Cost), NOT a calibrated Bayesian value — it is explainable
# and tunable, and it reports unknowns rather than inventing them.

_OPP_WEIGHTS = {"info": 0.30, "impact": 0.40, "enable": 0.20, "cost": 0.30, "closure": 0.35,
                # discriminate: a test/branch whose study carries competing hypotheses
                # one run would separate is worth more — the stage-3 information signal.
                "discriminate": 0.50}
# Frontier kinds that block closure (the closure() condition). They sit on the
# investigation's critical path, so they carry leverage even when the argument graph has
# no edges to compute downstream `impact` from — otherwise, on an edgeless graph, cost
# dominates and an expensive-but-closure-blocking criterion ranks below a cheap test.
_CLOSURE_BLOCKING = ("unaddressed_criterion", "narrative_gap", "open_challenge")
# Information potential by action: evidence-generating acts (run a test, open a study)
# can teach something new; reconciling/adjudicating resolves bookkeeping.
_OPP_INFO = {"test": 1.0, "branch": 1.0, "steer": 0.5, "synthesize": 0.3,
             "reconcile": 0.3, "revise": 0.3, "revalidate": 0.3, "revise_model": 0.6,
             "build_viz": 0.4, "refine_viz": 0.2, "relocate_viz": 0.1, "build_process": 0.4,
             "critique": 0.4}   # advisory: names an overclaim worth adjudicating
# Cost by action: a new study + simulation is dear; a reconcile is cheap.
_OPP_COST = {"branch": 1.0, "test": 0.6, "steer": 0.3, "synthesize": 0.2,
             "reconcile": 0.2, "revise": 0.2, "revalidate": 0.2, "revise_model": 0.4,
             "build_viz": 0.3, "refine_viz": 0.2, "relocate_viz": 0.2, "build_process": 0.5,
             "critique": 0.2}   # cheap: author one report, no simulation


def _opp_impact(target: str, edges: list) -> float:
    """Downstream scientific impact: how much of the argument builds on this target
    (0..1, capped at 5 dependents). A foundational claim scores high, a leaf low."""
    if not target:
        return 0.0
    cid = target if str(target).startswith("claim:") else f"claim:{target}"
    dependents = sum(1 for e in (edges or []) if e.get("from") == cid)
    return min(dependents / 5.0, 1.0)


def _opp_enable(item: dict, suggestions: list) -> float:
    """How many future investigations this unblocks: an expert decision that gates
    proposed studies scores by how many it would release (0..1, capped at 3)."""
    if item.get("kind") != "open_decision":
        return 0.0
    tgt = item.get("target")
    n = sum(1 for s in (suggestions or []) if tgt in (s.get("awaiting_expert") or []))
    return min(n / 3.0, 1.0)


def opportunities(cycle_result: dict, inv_spec: dict, *,
                  _frontier: list[dict] | None = None) -> list[dict]:
    """The frontier re-cast as value-ranked opportunities (value-aware discovery).

    ``_frontier`` is an internal fast-path: an aggregator that already computed
    :func:`frontier` for this ``(cycle_result, inv_spec)`` passes it in to avoid a
    redundant recompute. It must be exactly ``frontier(cycle_result, inv_spec)`` — a
    pure function of the same inputs — so the result is identical to omitting it.

    Each is a typed object — ``{id, source, action_type, question,
    competing_predictions, proposed_validator, value{info,impact,enable,cost,score},
    confidence, state, unknowns}`` — scored by the transparent heuristic above and
    sorted by score (then fixed priority, then id, so the ranking is deterministic and
    not an artifact of list order). Fields the engine cannot derive are left explicit
    (``None`` / listed in ``unknowns``), never silently defaulted."""
    from discovery_engine.phases import hypotheses as _hyp
    edges = (cycle_result.get("argument") or {}).get("edges") or []
    suggestions = cycle_result.get("suggestions") or []
    disc = _hyp.discriminating_hypotheses(inv_spec)
    w = _OPP_WEIGHTS
    opps: list[dict] = []
    for it in (_frontier if _frontier is not None else frontier(cycle_result, inv_spec)):
        op, target = it["op"], it["target"]
        info, cost = _OPP_INFO.get(op, 0.3), _OPP_COST.get(op, 0.3)
        impact, enable = _opp_impact(target, edges), _opp_enable(it, suggestions)
        closure_leverage = 1.0 if it["kind"] in _CLOSURE_BLOCKING else 0.0
        # Information value: an evidence-generating op (test/branch) whose study
        # carries competing hypotheses a single run would separate is worth more.
        slug = target[len("claim:"):] if str(target).startswith("claim:") else target
        dinfo = disc.get(slug) if op in ("test", "branch") else None
        discrimination = 1.0 if (dinfo and dinfo["discriminable"]) else 0.0
        competing_predictions = dinfo["competing"] if (dinfo and dinfo["discriminable"]) else None
        score = (w["info"] * info + w["impact"] * impact + w["enable"] * enable
                 + w["closure"] * closure_leverage + w["discriminate"] * discrimination
                 - w["cost"] * cost)
        is_claim = str(target).startswith("claim:")
        unknowns = ["proposed_validator"]
        if competing_predictions is None:
            unknowns.insert(0, "competing_predictions")
        if not is_claim:
            unknowns.append("impact (no argument-graph signal for this target)")
        opps.append({
            "id": f"{it['kind']}:{target}",
            "source": target,
            "action_type": op,
            "kind": it["kind"],
            "priority": it["priority"],
            "question": it.get("rationale") or "",
            "competing_predictions": competing_predictions,
            "proposed_validator": None,
            "value": {"info": round(info, 3), "impact": round(impact, 3),
                      "enable": round(enable, 3), "cost": round(cost, 3),
                      "closure": round(closure_leverage, 3),
                      "discriminate": round(discrimination, 3), "score": round(score, 3)},
            "confidence": 0.7 if is_claim else 0.4,
            "state": "open",
            "unknowns": unknowns,
        })
    opps.sort(key=lambda o: (-o["value"]["score"], -o["priority"], o["id"]))
    return opps


# ---------------------------------------------------------------------------
# execute_plan — the bridge from a recommendation to a concrete, gated action
# ---------------------------------------------------------------------------
# Each value-ranked opportunity resolves to the executor that would carry it out, the
# exact command, and a consequence class. Only a truly side-effect-free action
# (re-snapshot) is auto_safe; running a simulation, seeding a study, or overwriting a
# verdict is consequential and stays gated behind an explicit human/--autonomous step.

def _executor_for(op: str, target: str, kind: str | None = None) -> dict:
    if op in ("build_viz", "refine_viz"):
        t = str(target)
        if t.startswith("fig:") and "/" in t and kind != "viz_broken":
            fstudy, _, fname = t[4:].partition("/")
            return {"executor": "render-viz", "command": render_command(fstudy, fname),
                    "consequence": "render", "auto_safe": False}
        if t.startswith("fig:"):       # broken stub: declare an address/render, never auto
            return {"executor": "discover viz",
                    "command": f"discover viz <inv> {t} --declare address=… --rationale '…'",
                    "consequence": "review", "auto_safe": False}
        return {"executor": "discover viz",
                "command": f"discover viz <inv> {t} --accept|--reject",
                "consequence": "review", "auto_safe": False}
    if op == "relocate_viz":
        return {"executor": "discover viz",
                "command": f"discover viz <inv> {target} --declare scope=… covers=… --rationale '…'",
                "consequence": "review", "auto_safe": False}
    if op == "accept_model_acquisition":
        return {"executor": "discover execute",
                "command": f"discover execute <inv> --ai-decide  # decider accepts/declines {target}",
                "consequence": "review", "auto_safe": False}
    if op == "build_process":
        return {"executor": "discover gap", "command": f"discover gap <inv> --accept|--reject {target}",
                "consequence": "review", "auto_safe": False}
    study = str(target).split(":", 1)[1] if str(target).startswith("claim:") else str(target)
    if op == "revalidate":
        return {"executor": "snapshot-validations", "command": "discover snapshot-validations <inv>",
                "consequence": "safe", "auto_safe": True}
    if op == "relate":
        return {"executor": "discover relate",
                "command": f"discover relate {study} <upstream> --relation builds-on",
                "consequence": "review", "auto_safe": False}   # a human accepts the proposed edge
    if op == "test":
        return {"executor": "run-study",
                "command": run_command(study),
                "consequence": "simulation", "auto_safe": False}
    if op == "branch":
        return {"executor": "seed-from-followup + run-study",
                "command": f"viva-study seed-from-followup <parent> <proposal>; "
                           f"{run_command(study)}",
                "consequence": "simulation+study", "auto_safe": False}
    if op == "seed":
        # Promote a ready, seed-bearing proposal (the generative loop's refuted-finding
        # child) into a real study.yaml. Consequence `authoring`: it WRITES authored
        # substrate (gated by the autonomy policy, like a simulation), after which the new
        # study's own `test` op runs it on the next crank. This is the seam that turns
        # "proposes the next study" into "runs the next study".
        return {"executor": "promote-seed",
                "command": f"discover seed-study <inv> {target} --write",
                "consequence": "authoring", "auto_safe": False}
    if op == "reopen":
        # Re-enter the loop on staged human feedback: apply the CompiledRequest's reopen
        # (status + verdict_status + lifecycle history) via reconcile_and_reopen. Consequence
        # `reopen` — policy-gated like authoring; it mutates the investigation's lifecycle.
        return {"executor": "reconcile-and-reopen",
                "command": f"discover ingest-feedback <request> --write  # {target}",
                "consequence": "reopen", "auto_safe": False}
    if op == "reconcile":
        return {"executor": "set-verdict", "command": f"discover set-verdict {study} <derived> --rationale '…'",
                "consequence": "review", "auto_safe": False}
    if op == "revise":
        return {"executor": "act-on-validator + resolve",
                "command": f"<address the validator's recommendation>; "
                           f"discover resolve <inv> validation_finding {target} --rationale '…'",
                "consequence": "review", "auto_safe": False}
    if op == "revise_model":
        return {"executor": "discover revise", "command": f"discover revise <inv> {target} --apply",
                "consequence": "review", "auto_safe": False}
    if op == "critique":
        # Advisory only: the critique skill authors a CritiqueReport; the engine records it and
        # never changes a verdict. No auto-execution — it is filled across the generation seam.
        return {"executor": "discover critique",
                "command": f"discover critique <inv> {target} --from <report.yaml>",
                "consequence": "review", "auto_safe": False}
    if op == "steer":
        return {"executor": "expert", "command": None, "consequence": "human-only", "auto_safe": False}
    if op == "hypothesize":
        # E1.1: a missing hypothesis / prediction is authored by the hypothesize skill across
        # the seam — a Session·review act, never dispatched by advance (non-blocking).
        return {"executor": "discover hypothesize",
                "command": f"viva-hypothesize <inv> {target} --from <proposal.yaml>",
                "consequence": "review", "auto_safe": False}
    if op == "interpret":
        # E1.1: a code-graded run with no finding is interpreted by the findings skill across
        # the seam — a Session·review act, never dispatched by advance (non-blocking).
        return {"executor": "viva-study findings",
                "command": f"viva-study findings {study} --interpret <test>",
                "consequence": "review", "auto_safe": False}
    if op == "fix_readiness":
        # E1.1: a missing observable/emitter declaration is a DETERMINISTIC pre-fill (E2.2
        # implements the executor); for now it surfaces as a review-tier item, not a run.
        return {"executor": "fix-readiness (E2.2)",
                "command": f"discover fix-readiness <inv> {study}",
                "consequence": "review", "auto_safe": False}
    if op == "author_arms":
        # E1.1/E1.4: the /study skill authors the study's design arms (variants[]) from
        # the model's parameters — a Study·review act, never dispatched by advance.
        return {"executor": "viva-study variants",
                "command": f"viva-study variants {study} --author",
                "consequence": "review", "auto_safe": False}
    if op == "synthesize":
        return {"executor": "author finding + resolve",
                "command": f"viva-study findings {study} …; discover resolve <inv> open_challenge {target} --rationale …",
                "consequence": "human-only", "auto_safe": False}
    return {"executor": op, "command": None, "consequence": "unknown", "auto_safe": False}


def execute_plan(cycle_result: dict, inv_spec: dict) -> list[dict]:
    """The value-ranked frontier, each item resolved to *how to execute it*:
    ``{source, action_type, score, executor, command, consequence, auto_safe, state}``.
    This is the recommendation → execution bridge; it proposes the concrete action and
    its consequence class, it does not run anything (gated)."""
    out: list[dict] = []
    for o in opportunities(cycle_result, inv_spec):
        ex = _executor_for(o["action_type"], o["source"], o.get("kind"))
        out.append({"id": o["id"], "kind": o.get("kind"), "source": o["source"], "action_type": o["action_type"],
                    "score": o["value"]["score"], "state": "proposed", **ex})
    return out


def summarize_execute_plan(plan: list[dict], top: int = 10) -> str:
    lines = ["execution plan (value-ranked; nothing runs without --execute / --autonomous):"]
    for p in plan[:top]:
        tag = "AUTO-SAFE" if p["auto_safe"] else p["consequence"].upper()
        tgt = str(p["source"]).replace("claim:", "")
        lines.append(f"  {p['score']:+.2f}  [{tag:>14}]  {p['action_type']} {tgt}")
        if p["command"]:
            lines.append(f"       → {p['command']}")
    if not plan:
        lines.append("  none — the frontier is empty.")
    return "\n".join(lines)


# Integrity advisories an operator MUST see regardless of value-rank: an unbacked run claim or a
# verdict that outruns its evidence. They score low, so on a busy frontier they fall below the
# printed top-N — exactly the items that must never be hidden. Always listed on their own lines.
_ADVISORY_KINDS = ("reproducibility_gap", "verdict_overreach")


def summarize_opportunities(opps: list[dict], top: int = 10) -> str:
    lines = [f"opportunities: {len(opps)} ranked by value "
             f"(score = {_OPP_WEIGHTS['info']}·info + {_OPP_WEIGHTS['impact']}·impact + "
             f"{_OPP_WEIGHTS['enable']}·enable + {_OPP_WEIGHTS['discriminate']}·discriminate "
             f"− {_OPP_WEIGHTS['cost']}·cost)"]
    shown = opps[:top]
    for o in shown:
        v = o["value"]
        lines.append(f"  {v['score']:+.2f}  [{o['action_type']:>10}] {o['source']}")
        lines.append(f"       info {v['info']}  impact {v['impact']}  enable {v['enable']}  "
                     f"discriminate {v.get('discriminate', 0)}  cost {v['cost']}  conf {o['confidence']}")
        cp = o.get("competing_predictions")
        if cp:
            obs = cp[0].get("observable")
            ids = ", ".join(str(c.get("hypothesis")) for c in cp)
            lines.append(f"       ⇄ separates on {obs}: {ids}")
    # Surface integrity advisories that fell below the printed top-N — always, so a busy frontier
    # can never hide an unbacked run or an overreaching verdict.
    below = [o for o in opps[top:] if o.get("kind") in _ADVISORY_KINDS]
    if below:
        lines.append(f"  ⚠ {len(below)} integrity advisory(ies) below the top {top} (always shown):")
        for o in below:
            lines.append(f"      [{o['action_type']:>10}] {o['source']} — "
                         f"{o.get('question') or o.get('kind')}")
    if not opps:
        lines.append("  none — the frontier is empty.")
    return "\n".join(lines)


def summarize_diagnosis(diag: dict) -> str:
    pr = diag["validator_pass_rate"]
    lines = [
        f"diagnosis: {'CLOSED' if diag['closed'] else 'OPEN'}  frontier {diag['frontier_size']}  "
        f"validator pass-rate {f'{pr:.0%}' if pr is not None else 'n/a'}  "
        f"records {diag['census'] or '{}'}",
    ]
    if not diag["flags"]:
        lines.append("  no bottleneck flags — the cycle is unobstructed.")
    for fl in diag["flags"]:
        lines.append(f"  [{fl['flag']}] {fl['evidence']}")
        lines.append(f"      → {fl['intervention']}")
    return "\n".join(lines)
