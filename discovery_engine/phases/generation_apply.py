"""Apply a filled GenerationResult through the engine's canonical write op.

The engine EMITS GenerationRequests (``generation_emit``); once a filler (a
``/viva-*`` skill, or an AI filler behind ``$VIVA_FILLER_CMD``) has produced the
artifact, it is APPLIED here by routing to the EXISTING invariant-preserving
write op for the request's kind — ``record_resolution`` for a decision, the
finding writers for an interpretation, and so on. The generation (the artifact)
happens in the filler across the seam; this module only routes and writes, so the
engine stays pure and LLM-free. Phase 3 of the AI-drivable discovery cycle spec
(human fillers + apply routing).

Wired kinds: ``resolve_decision``, ``interpret_finding``, ``author_tests``,
``explain``. Others return ``queued_for_review`` (no apply op yet) rather than
raising, so a runner can drain the wired work and leave the rest for review.
"""
from __future__ import annotations

import dataclasses
from io import StringIO
from pathlib import Path
from typing import TYPE_CHECKING

from discovery_engine.phases.generation import GenerationRequest, GenerationResult

if TYPE_CHECKING:
    from discovery_engine.store import Store


def _inv_path(ws_root, inv_slug: str) -> Path:
    from discovery_engine.investigation.import_ import investigations_dir
    return investigations_dir(Path(ws_root)) / inv_slug / "investigation.yaml"


def _study_dir(ws_root, inv_slug: str, study: str) -> Path | None:
    from discovery_engine.investigation.import_ import investigations_dir, studies_dir
    flat = studies_dir(Path(ws_root)) / study
    if (flat / "study.yaml").exists():
        return flat
    nested = investigations_dir(Path(ws_root)) / inv_slug / "studies" / study
    return nested if (nested / "study.yaml").exists() else None


def _apply_finding_interpretation(sdir: Path, finding_id: str, art: dict, *, store) -> list[str]:
    """Write the authored interpretation (statement / explanation / status) onto
    the named finding, comment-preserving + atomic. Only those prose slots — never
    the numeric evidence, which is ``finding_observations``' job."""
    from discovery_engine.study import io as study_io
    sp = sdir / "study.yaml"
    y = study_io._roundtrip_yaml()       # matched indent + bool-string quote guard → minimal diff
    doc = y.load(store.read_text(sp))
    target = next((f for f in (doc.get("findings") or [])
                   if isinstance(f, dict) and (f.get("id") or f.get("name")) == finding_id), None)
    if target is None:
        raise ValueError(f"no finding {finding_id!r} in {sp}")
    applied: list[str] = []
    for key in ("statement", "explanation", "status"):
        val = art.get(key)
        if isinstance(val, str) and val.strip():
            target[key] = val
            applied.append(f"findings[{finding_id}].{key}")
    if not applied:
        raise ValueError("interpret_finding artifact set no statement/explanation/status")
    buf = StringIO()
    y.dump(doc, buf)
    store.atomic_write(sp, buf.getvalue())
    return applied


def _apply_author_tests(sdir: Path, art: dict, *, store) -> list[str]:
    """Append the authored behavior test(s) onto the study's ``behavior_tests``
    list, comment-preserving + atomic. Fill-absent BY TEST NAME: an authored test
    whose name already exists is skipped (never duplicated, never clobbered), so a
    second apply of the same artifact adds nothing (idempotent). Returns the list of
    newly-appended test names; an artifact that names no tests raises ``ValueError``."""
    from discovery_engine.study import io as study_io
    tests = art.get("tests") or art.get("behavior_tests") or []
    if isinstance(tests, dict):          # a single authored test, un-listed
        tests = [tests]
    authored = [t for t in tests
                if isinstance(t, dict) and isinstance(t.get("name"), str) and t["name"].strip()]
    if not authored:
        raise ValueError("author_tests artifact set no named behavior_tests")
    sp = sdir / "study.yaml"
    y = study_io._roundtrip_yaml()       # matched indent + bool-string quote guard → minimal diff
    doc = y.load(store.read_text(sp))
    if not isinstance(doc.get("behavior_tests"), list):
        doc["behavior_tests"] = []
    existing = doc["behavior_tests"]
    have = {t.get("name") for t in existing if isinstance(t, dict)}
    applied: list[str] = []
    for t in authored:
        name = t["name"]
        if name in have:
            continue                     # fill-absent: never duplicate / clobber
        existing.append(t)
        have.add(name)
        applied.append(f"behavior_tests[{name}]")
    if not applied:
        return []                        # idempotent: everything already present, no write
    buf = StringIO()
    y.dump(doc, buf)
    store.atomic_write(sp, buf.getvalue())
    return applied


def _apply_explanation(sdir: Path, finding_id: str, art: dict, *, store) -> list[str]:
    """Write the authored explanation prose onto the named finding's
    ``explanation``, comment-preserving + atomic. Derive-first: an empty/missing
    explanation is filled; a non-empty existing one is NOT clobbered (returns an
    empty list, no write). An artifact carrying no prose raises ``ValueError``."""
    from discovery_engine.study import io as study_io
    prose = art.get("explanation") or art.get("prose")
    if not isinstance(prose, str) or not prose.strip():
        raise ValueError("explain artifact set no explanation prose")
    sp = sdir / "study.yaml"
    y = study_io._roundtrip_yaml()       # matched indent + bool-string quote guard → minimal diff
    doc = y.load(store.read_text(sp))
    target = next((f for f in (doc.get("findings") or [])
                   if isinstance(f, dict) and (f.get("id") or f.get("name")) == finding_id), None)
    if target is None:
        raise ValueError(f"no finding {finding_id!r} in {sp}")
    existing = target.get("explanation")
    if isinstance(existing, str) and existing.strip():
        return []                        # derive-first: never clobber an authored explanation
    target["explanation"] = prose
    buf = StringIO()
    y.dump(doc, buf)
    store.atomic_write(sp, buf.getvalue())
    return [f"findings[{finding_id}].explanation"]


def _design_arms(art: dict) -> list[dict]:
    """The authored arms of an ``author_design_arms`` artifact, as a flat list.
    Reads ``arms[]`` (each ``{name, hypothesis?, params, control?}``) and folds an
    optional top-level ``control`` (a single arm) in with ``control: true``. Every
    arm must name non-empty ``params`` — the authored parameter settings are the
    whole point of the act; an arm with none is dropped."""
    out: list[dict] = []
    raw = art.get("arms")
    if isinstance(raw, dict):
        raw = [raw]
    for a in raw or []:
        if isinstance(a, dict) and isinstance(a.get("params"), dict) and a["params"]:
            out.append(a)
    ctrl = art.get("control")
    if isinstance(ctrl, dict) and isinstance(ctrl.get("params"), dict) and ctrl["params"]:
        out.append({**ctrl, "control": True})
    return out


def _apply_design_arms(sdir: Path, art: dict, *, store) -> list[str]:
    """Write the authored design arms onto the study's ``variants[]``, comment-preserving
    + atomic. For each arm: set ``params`` and ``when`` to the authored parameter settings
    (the intervention condition) and CLEAR ``needs_author`` — the fix for the materialized
    ``when: {}`` / ``needs_author: true`` arms that could not discriminate. An arm matching
    an existing variant by ``name`` updates it in place (preserving ``base``/``hypothesis``/
    ``control``); an unmatched arm is appended. Returns the variant names written; an
    artifact naming no arms with params raises ``ValueError``."""
    from discovery_engine.study import io as study_io
    arms = _design_arms(art)
    if not arms:
        raise ValueError("author_design_arms artifact set no arms with params")
    sp = sdir / "study.yaml"
    y = study_io._roundtrip_yaml()
    doc = y.load(store.read_text(sp))
    if not isinstance(doc.get("variants"), list):
        doc["variants"] = []
    variants = doc["variants"]
    by_name = {v.get("name"): v for v in variants if isinstance(v, dict)}
    applied: list[str] = []
    for a in arms:
        params = dict(a["params"])
        name = a.get("name") or ("control" if a.get("control")
                                 else f"arm-{a.get('hypothesis') or len(variants) + 1}")
        v = by_name.get(name)
        if v is None:
            v = {"name": name, "base": "baseline"}
            variants.append(v)
            by_name[name] = v
        v["params"] = params
        v["when"] = dict(params)          # the arm's intervention condition
        v.pop("needs_author", None)       # authored now — no longer needs a human
        if a.get("hypothesis") and not v.get("hypothesis"):
            v["hypothesis"] = a["hypothesis"]
        if a.get("control"):
            v["control"] = True
        applied.append(f"variants[{name}]")
    buf = StringIO()
    y.dump(doc, buf)
    store.atomic_write(sp, buf.getvalue())
    return applied


def _apply_arm_interventions(ws_root, inv_slug: str, art: dict, *, store) -> list[str]:
    """Bridge to E0.3: set each matching prediction's ``intervention`` to the arm's
    params on the investigation's hypotheses, so a finding measured under an arm can be
    scored against the prediction for THAT condition (not pooled across arms). Keyed by
    the arm's ``hypothesis`` id. Fill-absent (never clobbers an existing intervention);
    comment-preserving + atomic. Returns the prediction paths written."""
    from discovery_engine.study import io as study_io
    by_hyp = {a["hypothesis"]: dict(a["params"]) for a in _design_arms(art)
              if a.get("hypothesis") and not a.get("control")}
    if not by_hyp:
        return []
    ip = _inv_path(ws_root, inv_slug)
    if not store.exists(ip):
        return []
    y = study_io._roundtrip_yaml()
    doc = y.load(store.read_text(ip))
    applied: list[str] = []
    for h in doc.get("hypotheses") or []:
        if not isinstance(h, dict):
            continue
        params = by_hyp.get(h.get("id"))
        if params is None:
            continue
        for i, p in enumerate(h.get("predictions") or []):
            if isinstance(p, dict) and not p.get("intervention"):
                p["intervention"] = dict(params)
                applied.append(f"hypotheses[{h['id']}].predictions[{i}].intervention")
    if applied:
        buf = StringIO()
        y.dump(doc, buf)
        store.atomic_write(ip, buf.getvalue())
    return applied


# investigation.yaml block each registry skill's recorder writes to.
_SKILL_BLOCKS = {"hypothesize": "hypothesis_proposals", "critique": "critique_reports",
                 "acquire_model": "model_acquisition_proposals"}


def _filler_id(result: GenerationResult) -> str:
    f = result.filler or {}
    return f.get("id") or f.get("kind") or "filler"


def filler_provenance(request: GenerationRequest, result: GenerationResult, *,
                      approver: str = "", at: str | None = None) -> dict:
    """I3.5: the full trace of WHO produced an applied artifact and WHO approved it — the
    generated-content analogue of a grade's grader-version + inputs-hash.

    Reads the request's I3.1 routing envelope (``request_id``, ``kind``, ``route``, ``skill``,
    ``acceptance_check``) and the filler's self-report (``kind``/``id``/``model``, a
    ``session_id`` or ``subagent_id`` per the route, and a ``transcript`` reference) plus the
    ``approver`` (``engine`` for an auto gate, the operator/decider for a review gate). Pure;
    unknown filler fields are simply absent (never fabricated)."""
    import datetime as _dt
    f = result.filler or {}
    filler = {"kind": f.get("kind"), "id": f.get("id") or f.get("kind")}
    for k in ("model", "session_id", "subagent_id"):
        if f.get(k):
            filler[k] = f[k]
    rec = {
        "request_id": request.id,
        "kind": request.kind,
        "route": request.route or "",
        "skill": request.skill or "",
        "acceptance_check": request.acceptance_check or "",
        "filler": filler,
        "approver": approver or "",
        "at": at or _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    transcript = f.get("transcript") or f.get("transcript_ref")
    if transcript:
        rec["transcript"] = transcript
    return rec


def _require_study_dir(art: dict, kind: str, *, ws_root, inv_slug: str) -> Path:
    """Resolve the artifact's ``study`` to its dir, or raise — the shared preamble
    of every study-writing handler."""
    study = art.get("study")
    if not study:
        raise ValueError(f"{kind} artifact needs {{study}}")
    sdir = _study_dir(ws_root, inv_slug, str(study))
    if sdir is None:
        raise ValueError(f"no study.yaml for {study!r}")
    return sdir


# --- per-kind handlers -------------------------------------------------------
# Every handler has the SAME signature — ``(art, *, ws_root, inv_slug, request,
# result, store) -> {status, applied_to, ...}`` — and raises ``ValueError`` on a
# malformed artifact. ``store`` is the write seam (filesystem by default); a
# handler whose writer is not the study_io path (resolve_decision, the registry
# skills) accepts and ignores it. ``apply_result`` is a thin dispatcher over the
# table below; wiring a new kind is one entry, not another ``if`` branch.

def _apply_resolve_decision(art, *, ws_root, inv_slug, request, result, store):
    from discovery_engine.discover import record_resolution
    rationale = (art.get("rationale") or result.rationale or "").strip()
    if not rationale:
        raise ValueError("resolve_decision artifact needs a rationale")
    rec = record_resolution(_inv_path(ws_root, inv_slug), "open_decision",
                            request.target, rationale, by=_filler_id(result))
    return {"status": "applied", "applied_to": [f"{inv_slug}/resolutions"], "detail": rec}


def _apply_interpret_finding(art, *, ws_root, inv_slug, request, result, store):
    finding_id = art.get("finding") or art.get("finding_id")
    if not finding_id:
        raise ValueError("interpret_finding artifact needs {study, finding}")
    sdir = _require_study_dir(art, "interpret_finding", ws_root=ws_root, inv_slug=inv_slug)
    return {"status": "applied",
            "applied_to": _apply_finding_interpretation(sdir, str(finding_id), art, store=store)}


def _apply_author_tests_kind(art, *, ws_root, inv_slug, request, result, store):
    # The author_tests request's TARGET is the study the gate/question is on, so default the
    # artifact's `study` from it when the filler omitted it — the engine knows it authoritatively
    # (like request_id in subprocess_filler), rather than rejecting an otherwise-valid artifact for
    # a field it can supply. Scoped to author_tests only: other kinds' target is not the study.
    if isinstance(art, dict) and not art.get("study") and getattr(request, "target", None):
        art = {**art, "study": request.target}
    sdir = _require_study_dir(art, "author_tests", ws_root=ws_root, inv_slug=inv_slug)
    return {"status": "applied", "applied_to": _apply_author_tests(sdir, art, store=store)}


def _apply_explain_kind(art, *, ws_root, inv_slug, request, result, store):
    finding_id = art.get("finding") or art.get("finding_id")
    if not finding_id:
        raise ValueError("explain artifact needs {study, finding}")
    sdir = _require_study_dir(art, "explain", ws_root=ws_root, inv_slug=inv_slug)
    return {"status": "applied",
            "applied_to": _apply_explanation(sdir, str(finding_id), art, store=store)}


def _apply_author_design_arms(art, *, ws_root, inv_slug, request, result, store):
    # The request's TARGET is the study; default the artifact's study from it when the
    # filler omitted it (the engine knows it authoritatively), as author_tests does.
    if isinstance(art, dict) and not art.get("study") and getattr(request, "target", None):
        art = {**art, "study": request.target}
    sdir = _require_study_dir(art, "author_design_arms", ws_root=ws_root, inv_slug=inv_slug)
    applied = _apply_design_arms(sdir, art, store=store)            # study.yaml variants[]
    applied += _apply_arm_interventions(ws_root, inv_slug, art, store=store)  # investigation.yaml predictions (E0.3)
    return {"status": "applied", "applied_to": applied}


def _apply_registry_skill(art, *, ws_root, inv_slug, request, result, store):
    """Handler for the SkillRegistry-backed kinds (hypothesize / critique /
    acquire_model): coerce the artifact through the kind's honesty gate, then
    record it into its investigation.yaml proposal block."""
    from discovery_engine.agents.skill_registry import default_registry  # lazy: avoid cycles
    sk = default_registry().get(request.kind)
    block = _SKILL_BLOCKS.get(sk.kind, f"{sk.kind}_proposals")
    coerced = sk.coerce(art)              # ValueError propagates on a malformed artifact
    rec = sk.record(_inv_path(ws_root, inv_slug), coerced)
    return {"status": "applied", "applied_to": [f"{inv_slug}/{block}"], "detail": rec}


# The native (study- and decision-writing) handlers, keyed by request kind. The
# registry-backed kinds are resolved lazily in ``_handler_for`` so this module
# never imports the skill writers at import time (cycle-safe).
_NATIVE_HANDLERS = {
    "resolve_decision": _apply_resolve_decision,
    "interpret_finding": _apply_interpret_finding,
    "author_tests": _apply_author_tests_kind,
    "explain": _apply_explain_kind,
    "author_design_arms": _apply_author_design_arms,
}


def _handler_for(kind: str):
    """The single apply handler for ``kind`` — a native one, else the registry
    adapter when the SkillRegistry knows the kind, else ``None`` (not wired)."""
    native = _NATIVE_HANDLERS.get(kind)
    if native is not None:
        return native
    from discovery_engine.agents.skill_registry import default_registry  # lazy: avoid cycles
    if default_registry().get(kind) is not None:
        return _apply_registry_skill
    return None


def _no_handler_outcome(kind: str) -> dict:
    """The ``queued_for_review`` outcome for a kind with no apply handler.

    A KNOWN generation kind with no handler is a DELIBERATE *CLI-verb* kind
    (``visualize`` / ``propose_study``): it is authored through its ``/viva-*``
    skill — which renders a figure / seeds a study, things the pure engine does
    not do — not auto-applied here. Say so and name the skill (``next_action``),
    so a drive's "queued" outcome reads as "ready to apply with /viva:viz", not a
    missing-feature TODO (the "...not wired yet" wording that misled a reviewer
    into thinking apply was an unimplemented stub). An UNKNOWN kind is a real gap.
    """
    from discovery_engine.phases.generation import KINDS, skill_for
    if kind in KINDS:
        skill = skill_for(kind)
        return {
            "status": "queued_for_review", "applied_to": [],
            "reason": (f"kind {kind!r} is authored via its /{skill} skill, not "
                       f"auto-applied by the engine — apply it with /{skill}"),
            "next_action": {"type": "skill", "skill": skill, "kind": kind},
        }
    return {"status": "queued_for_review", "applied_to": [],
            "reason": f"no apply handler for unknown kind {kind!r}"}


def _native_figure_apply(req: GenerationRequest, ws_root, inv_slug: str, *, store) -> dict | None:
    """E2.4 (2/2): render a ``visualize`` request's figure natively when it names a
    TEMPLATE form (band_overlay / per-arm comparison), so a drive lands it WITHOUT the
    ``/viva:viz`` subagent. Returns ``{status: applied, applied_to:[chart]}`` on a native
    render, or ``None`` — not a visualize request, no matching viz proposal, or a
    non-template / unrenderable figure — in which case the caller falls through to the
    ``apply_cli_verb`` (``/viva:viz``) seam, exactly as before. Pure routing + the
    deterministic renderer; no LLM, no budget charge."""
    if req.kind != "visualize":
        return None
    from discovery_engine.discover.cycle_proposals import by_kind, cycle_proposals_view
    from discovery_engine.investigation.import_ import investigations_dir
    from discovery_engine.viz.render import render_template_figure
    inv_path = investigations_dir(Path(ws_root)) / inv_slug / "investigation.yaml"
    if not store.exists(inv_path):
        return None
    inv_spec = store.read_yaml_mapping(inv_path)
    proposal = next((p for p in by_kind(cycle_proposals_view(inv_spec), "viz")
                     if isinstance(p, dict) and p.get("id") == req.target), None)
    if proposal is None or not proposal.get("study"):
        return None
    sdir = _study_dir(ws_root, inv_slug, str(proposal["study"]))
    if sdir is None:
        return None
    study_spec = store.read_yaml(sdir / "study.yaml") or {}
    try:
        res = render_template_figure(study_spec, proposal, sdir, store=store)
    except Exception:  # noqa: BLE001 — no [viz] extra / a render fault must never crash the
        return None    # drain; fall through to /viva:viz exactly as if native wasn't wired
    if res is None:
        return None            # not a template / opaque band / no run → /viva:viz
    return {"status": "applied", "applied_to": [res["chart"]], "render": res}


def _extract_model_spec(art: dict):
    """E2.1 (d): the composed ``model_spec/v1`` (``{components, wiring}``) a filled
    ``acquire_model`` proposal carries, wherever the filler placed it — top-level
    ``model_spec``, ``change.model_spec``, or a ``change`` that is itself a spec. ``None``
    when the proposal names no composed model (a mechanism-level proposal, nothing to
    smoke-run → record-only, reviewed by a human)."""
    if not isinstance(art, dict):
        return None
    change = art.get("change") if isinstance(art.get("change"), dict) else {}
    for cand in (art.get("model_spec"), change.get("model_spec"), change):
        if isinstance(cand, dict) and isinstance(cand.get("components"), dict) and cand["components"]:
            return cand
    return None


def _accept_model_gate(result: GenerationResult, *, ws_root, smoke_run) -> dict | None:
    """E2.1 (d): accept a filled ``acquire_model`` composite via the E2.1(c) gate
    (:func:`model_inspect.accept_model_spec`) — static coupling + a passing smoke run — before
    its proposal is recorded. Returns the ``{accepted, static, smoke, reason}`` report, or
    ``None`` when the proposal carries no composed ``model_spec`` (nothing to run → record-only).
    The ``smoke_run`` seam is injected (a subprocess at the call site); the engine stays pure."""
    from discovery_engine.phases.model_inspect import accept_model_spec
    spec = _extract_model_spec(result.artifact or {})
    if spec is None:
        return None
    return accept_model_spec(spec, smoke_run=smoke_run, ws_root=ws_root)


# Kinds whose apply op writes a study.yaml — guarded for evidence-authority leaks.
_STUDY_WRITING_KINDS = ("interpret_finding", "explain", "author_tests", "author_design_arms")


def _target_study(ws_root, inv_slug: str, art: dict, *, store):
    """The ``(sdir, study_dict)`` a study-writing kind targets, or ``None`` — used to
    snapshot the target study's measured fields before/after an apply (authority guard)."""
    study = art.get("study")
    if not study:
        return None
    sdir = _study_dir(ws_root, inv_slug, str(study))
    if sdir is None:
        return None
    return sdir, (store.read_yaml(sdir / "study.yaml") or {})


@dataclasses.dataclass(frozen=True)
class ApplicationPlan:
    """The PROPOSAL + GUARD stage of applying a GenerationResult, held apart from the EFFECT
    (Blueprint Increment 5, Step 2). A plan names the canonical write op for ``kind`` and the
    authority pre-image the guard will re-check — OR, when the kind has no auto-apply handler, it is
    **inadmissible** and carries the operational outcome to return WITHOUT writing. Building a plan
    (:func:`plan_application`) is pure (reads only); only :func:`apply_plan` writes, and an
    inadmissible plan can never reach a write — "on guard failure, do not execute" is structural."""
    request: "GenerationRequest"
    result: "GenerationResult"
    kind: str
    ws_root: object
    inv_slug: str
    admissible: bool                       # False -> the effect stage must NOT execute
    art: dict | None = None
    guard: tuple | None = None             # (study_dir, pre-image) for a study-writing kind
    blocked_outcome: dict | None = None    # the operational outcome to return when inadmissible


def plan_application(request: GenerationRequest, result: GenerationResult, *,
                     ws_root, inv_slug: str, store: "Store | None" = None) -> ApplicationPlan:
    """PROPOSAL + GUARD: resolve the write op for ``request.kind`` and snapshot the authority
    pre-image, WITHOUT writing. A kind with no auto-apply handler yields an INADMISSIBLE plan whose
    ``blocked_outcome`` the effect stage returns unexecuted, so an admissibility/guard failure can
    never fall through to a write. Pure (reads only). (Pre-mutation diff validation of the proposed
    authority change is Step 3; here the guard pre-image is captured for the post-write re-check.)"""
    from discovery_engine.store import default_store
    store = store or default_store()
    if _handler_for(request.kind) is None:
        return ApplicationPlan(request=request, result=result, kind=request.kind, ws_root=ws_root,
                               inv_slug=inv_slug, admissible=False,
                               blocked_outcome=_no_handler_outcome(request.kind))
    art = result.artifact or {}
    guard = (_target_study(ws_root, inv_slug, art, store=store)
             if request.kind in _STUDY_WRITING_KINDS else None)
    return ApplicationPlan(request=request, result=result, kind=request.kind, ws_root=ws_root,
                           inv_slug=inv_slug, admissible=True, art=art, guard=guard)


def apply_plan(plan: ApplicationPlan, *, store: "Store | None" = None) -> dict:
    """EFFECT + PATCH: execute an admissible plan's write op, then re-check the authority guard. An
    INADMISSIBLE plan (an admissibility/guard failure) is NOT executed — its operational outcome is
    returned as-is. This separates the operational status (admissible? applied / queued) from the
    scientific write the handler performs. Writes route through ``store``."""
    if not plan.admissible:
        return plan.blocked_outcome
    from discovery_engine.store import default_store
    store = store or default_store()
    handler = _handler_for(plan.kind)
    out = handler(plan.art, ws_root=plan.ws_root, inv_slug=plan.inv_slug,
                  request=plan.request, result=plan.result, store=store)
    if plan.guard is not None:
        from discovery_engine.phases.evidence_authority import assert_no_authority_leak
        sdir, before = plan.guard
        after = store.read_yaml(sdir / "study.yaml") or {}
        assert_no_authority_leak(before, after)
    return out


def apply_result(request: GenerationRequest, result: GenerationResult, *,
                 ws_root, inv_slug: str, store: "Store | None" = None) -> dict:
    """Route ``(request, result)`` to the canonical write op for ``request.kind``.

    The two-stage composition of :func:`plan_application` (propose + guard, pure) and
    :func:`apply_plan` (effect, writes). One dispatch over :data:`_NATIVE_HANDLERS` + the
    SkillRegistry (via :func:`_handler_for`): every applicable kind resolves to one uniform handler.
    Returns ``{status, applied_to, ...}`` — ``status`` is ``applied`` when a wired op ran, else
    ``queued_for_review``. Raises ``ValueError`` on a malformed artifact for a wired kind. Pure
    routing over existing writers; no generation.

    A study-writing kind is wrapped by the evidence-authority guard: the target study's
    measured/derived fields are snapshotted before the write and re-checked after, so an
    applied artifact can never overwrite a finding's ``observed`` or a run's
    ``computed_outcomes`` (a leak raises ``ValueError`` → recorded as an apply error).

    Reads and writes route through ``store`` (the filesystem
    :class:`~discovery_engine.store.LocalStore` by default)."""
    from discovery_engine.store import default_store
    store = store or default_store()
    plan = plan_application(request, result, ws_root=ws_root, inv_slug=inv_slug, store=store)
    return apply_plan(plan, store=store)


def commit_application(plan: "ApplicationPlan", *, ledger, store: "Store | None" = None,
                       current_state_version: str = "", effect_key: str = "") -> dict:
    """Apply a plan through the transition contract — write AND recover (Blueprint Increment 5,
    Step 3). The effect runs first against a :class:`~discovery_engine.store.CapturingStore`, so the
    authority guard re-check in :func:`apply_plan` **validates the proposed diff BEFORE any real
    mutation** (a leak raises before a byte is written, where the old post-write guard detected it
    only after corrupting). The validated writes are then materialized by replay and the transaction
    is journaled through :func:`~discovery_engine.discover.transition.commit_transition`, which:
    records the intent (``intent_id``) and reserves the budget estimate, reconciles a prior effect
    by stable ``effect_key``, replays an already-committed action instead of re-materializing, and
    refuses a request planned against a stale state version. Returns
    ``{outcome, commit}`` — the apply outcome and the durable :class:`CommitRecord`. An inadmissible
    plan is returned as ``{outcome, commit: None}`` with nothing journaled.

    Materialization is replayable, not cross-file atomic: the commit is journaled only AFTER the
    replay, so a crash mid-materialize leaves no commit and a resume re-runs — safe because the write
    handlers are idempotent and the capturing replay is deterministic."""
    from discovery_engine.store import CapturingStore, default_store
    from discovery_engine.discover.transition import (
        TransitionRequest, TransitionResult, commit_transition)

    store = store or default_store()
    if not plan.admissible:
        return {"outcome": plan.blocked_outcome, "commit": None}

    sandbox = CapturingStore(store)
    outcome = apply_plan(plan, store=sandbox)            # validate-before-mutate: guard runs in the sandbox

    req = TransitionRequest(
        operation=plan.kind,
        input_refs=[getattr(plan.request, "target", None) or plan.kind],
        expected_state_version=current_state_version,
        intent_id=getattr(plan.request, "id", "") or "",
        effect_key=effect_key,
        policy_context={"actor": "engine", "autonomous": True},
        budget_estimate={"generation_calls": 1})

    def _materialize(_req: TransitionRequest) -> TransitionResult:
        applied = sandbox.materialize(store)             # replay the validated writes atomically per file
        return TransitionResult(action_id=_req.action_id, status="executed",
                                artifact_refs=list(applied),
                                effect_receipts=([{"kind": "knowledge_edit", "ref": effect_key}]
                                                 if effect_key else []),
                                validation_findings=[], proposed_patch={"writes": applied})

    commit = commit_transition(ledger, req, _materialize, current_state_version=current_state_version)
    return {"outcome": outcome, "commit": commit}


def run_requests(requests, *, fill, ws_root, inv_slug: str, budget=None,
                 apply_cli_verb=None, smoke_run=None, store: "Store | None" = None) -> list[dict]:
    """Dispatch typed GenerationRequests to a filler and apply the auto-gated ones.

    ``fill`` is the injected filler seam — ``fill(request) -> GenerationResult | None``
    (a ``/viva-*`` skill wrapper, the ``$VIVA_FILLER_CMD`` subprocess, or a test
    stub). It is the ONLY place generation (an LLM) runs; the engine stays pure.

    ``apply_cli_verb`` is an OPTIONAL second seam for the CLI-verb kinds
    (``visualize`` / ``propose_study``) that have no native apply handler because
    applying them renders a figure / seeds a study — things the pure engine does
    not do. ``apply_cli_verb(request) -> {status, applied_to} | None`` shells out
    to the kind's ``/viva-*`` skill (e.g. ``$VIVA_CLI_APPLIER_CMD`` →
    ``claude -p /viva:viz``), which does that impure work and reports what it
    landed; returning ``None`` declines (the request falls back to queued). When
    it is omitted (the default), a CLI-verb kind is queued, NOT filled — so a
    ``--free-run`` drive without an applier never starves its budget on kinds it
    cannot auto-apply. With it, a drive lands rendered viz + seeded studies
    end-to-end. The engine stays pure either way: the impure work lives in the
    injected command, exactly like ``fill``.

    Gate discipline (spec §3 / review-focus): a ``review``-gated request is QUEUED,
    never auto-filled; an ``auto`` request is filled and applied via
    :func:`apply_result`. A filler that raises, returns nothing, or yields an
    artifact the apply op rejects becomes an ``error``/``queued_for_review``
    outcome — never a silent apply — and never blocks the rest (the runner drains
    the auto work and leaves the rest). An optional :class:`~discovery_engine.discover.budget.Budget`
    charges one ``generation_calls`` per auto request; when it is exhausted the drain records a
    typed ``stop`` (``budget_exhausted``) and halts, so a bounded run never fills past its budget.
    Returns one outcome dict per request:
    ``{request_id, kind, gate, outcome: applied|queued_for_review|error|stop, ...}``."""
    from discovery_engine.store import default_store
    store = store or default_store()
    outcomes: list[dict] = []
    for req in requests:
        base = {"request_id": req.id, "kind": req.kind, "gate": req.gate}
        if req.gate != "auto":
            outcomes.append({**base, "outcome": "queued_for_review"})
            continue
        if _handler_for(req.kind) is None:
            # A kind with no apply handler is a CLI-verb kind authored via its
            # /viva-* skill (visualize -> /viva:viz, propose_study -> /viva:study),
            # or an unknown kind.
            # E2.4 (2/2): a visualize request for a TEMPLATE form renders natively
            # here (deterministic, no LLM, no budget charge) — only a custom / opaque
            # / not-yet-run figure falls through to the /viva:viz subagent below.
            native = _native_figure_apply(req, ws_root, inv_slug, store=store)
            if native is not None:
                outcomes.append({**base, "outcome": native["status"],
                                 "applied_to": native["applied_to"]})
                continue
            if apply_cli_verb is not None:
                # ORCHESTRATE: invoke the skill seam, which renders / seeds and
                # reports what it applied. Charges one generation_call (the skill
                # generates + applies, like a fill).
                if budget is not None and not budget.charge("generation_calls"):
                    from discovery_engine.discover._policy import BUDGET_EXHAUSTED, stop as _stop
                    outcomes.append({**base, **_stop(BUDGET_EXHAUSTED,
                                                     detail="generation_calls budget exhausted")})
                    break
                try:
                    res = apply_cli_verb(req)
                except Exception as e:  # noqa: BLE001 — never crash the drain
                    outcomes.append({**base, "outcome": "error",
                                     "reason": f"cli-verb applier raised: {e}"})
                    continue
                if res:
                    outcomes.append({**base, "outcome": res.get("status", "applied"),
                                     "applied_to": res.get("applied_to", [])})
                    continue
                # the applier declined (None) -> fall through to the queued outcome
            # No applier (or it declined): queue WITHOUT filling — reserves the
            # budget for kinds that actually apply, so a viz-heavy steering goal no
            # longer starves the wired kinds (the bug a driver hit — a budget of 13
            # consumed by 7 visualize + 6 propose_study before one interpret_finding
            # got a turn -> applied: 0). The named skill applies it.
            nho = _no_handler_outcome(req.kind)
            out = {**base, "outcome": "queued_for_review", "reason": nho["reason"]}
            if "next_action" in nho:
                out["next_action"] = nho["next_action"]
            outcomes.append(out)
            continue
        if budget is not None and not budget.charge("generation_calls"):
            # Bounded run: out of generation budget -> a typed stop, and halt the drain.
            from discovery_engine.discover._policy import BUDGET_EXHAUSTED, stop as _stop
            outcomes.append({**base, **_stop(BUDGET_EXHAUSTED,
                                             detail="generation_calls budget exhausted")})
            break
        try:
            result = fill(req)
        except Exception as e:  # noqa: BLE001 — a filler must never crash the drain
            outcomes.append({**base, "outcome": "error", "reason": f"filler raised: {e}"})
            continue
        if result is None:
            outcomes.append({**base, "outcome": "queued_for_review",
                             "reason": "filler produced nothing"})
            continue
        # E2.1 (d): gate a filled acquire_model composite on a smoke run BEFORE recording it.
        # A composed model_spec that fails static coupling or the smoke run (units/conservation)
        # is queued for review WITH the reason — never recorded as a clean proposal. No seam, or
        # a mechanism-level proposal with no composed spec → record-only, exactly as before.
        acceptance = None
        if req.kind == "acquire_model" and smoke_run is not None:
            try:
                acceptance = _accept_model_gate(result, ws_root=ws_root, smoke_run=smoke_run)
            except Exception as e:  # noqa: BLE001 — a gate fault must never crash the drain
                outcomes.append({**base, "outcome": "error", "reason": f"accept gate raised: {e}"})
                continue
            if acceptance is not None and not acceptance["accepted"]:
                outcomes.append({**base, "outcome": "queued_for_review",
                                 "reason": f"model not accepted: {acceptance['reason']}",
                                 "acceptance": acceptance})
                continue
        try:
            applied = apply_result(req, result, ws_root=ws_root, inv_slug=inv_slug, store=store)
        except ValueError as e:
            outcomes.append({**base, "outcome": "error", "reason": str(e)})
            continue
        status = applied.get("status", "applied")
        outcome = {**base, "outcome": status, "applied_to": applied.get("applied_to", [])}
        if acceptance is not None:
            outcome["acceptance"] = acceptance            # stamp the passing smoke-run report
        if status == "applied":
            # I3.5: an auto gate is approved by the engine; a review gate that reached apply was
            # approved by a human/decider upstream. Record who filled + who approved.
            outcome["filler_provenance"] = filler_provenance(
                req, result, approver="engine" if req.gate == "auto" else "human")
        outcomes.append(outcome)
    return outcomes


def _filler_json(out: str, *, context: str) -> dict:
    """Parse a filler/applier subprocess's stdout into a JSON object, tolerant of the common
    LLM output quirks that violate the raw-JSON output contract: a surrounding markdown code
    fence (```` ```json … ``` ````) or prose around the object. ``out`` is already non-empty and
    stripped. Raises ``ValueError`` with a snippet of the RAW output when no JSON object can be
    parsed, so a misbehaving filler is diagnosable from the error (not an opaque
    ``Expecting value: line 1 column 1 (char 0)``)."""
    import json
    s = out
    if s.startswith("```"):                        # strip a leading code fence (``` or ```json)
        s = s[3:]
        if s[:4].lower() == "json":
            s = s[4:]
        fence = s.rfind("```")
        if fence != -1:
            s = s[:fence]
        s = s.strip()
    if not s.startswith("{"):                       # prose around the object -> take the outer {...}
        i, j = s.find("{"), s.rfind("}")
        if i != -1 and j > i:
            s = s[i:j + 1]
    try:
        doc = json.loads(s)
    except Exception as e:  # noqa: BLE001 — re-raise with the raw snippet so the cause is visible
        raise ValueError(f"{context} did not return a JSON object ({e}); first 200 chars of "
                         f"stdout: {out[:200]!r}") from e
    if not isinstance(doc, dict):
        raise ValueError(f"{context} returned JSON that is not an object "
                         f"({type(doc).__name__}); first 200 chars: {out[:200]!r}")
    return doc


def subprocess_filler(cmd: str | None = None, *, timeout: float = 1800):
    """A filler that shells out to ``$VIVA_FILLER_CMD`` (or an explicit ``cmd``).

    Generalizes the decider seam (``$VIVA_DECIDER_CMD``): the command receives a
    :class:`GenerationRequest` as JSON on stdin and must print a
    :class:`GenerationResult` JSON on stdout. The engine stays LLM-free — the AI
    (or a deterministic filler) lives in that command (e.g. ``claude -p`` with a
    fill skill, or viva-superpowers' filler). Returns a
    ``fill(request) -> GenerationResult | None`` for :func:`run_requests`. With no
    command configured, ``fill`` returns ``None`` (nothing auto-fills). A malformed
    result is rejected (``validate_result``) so a bad artifact never applies."""
    import json
    import os
    import subprocess

    from discovery_engine.phases.generation import (
        GENERATION_RESULT_CONTRACT_VERSION,
        VIVA_GENERATION_RESULT_CONTRACT_ENV,
        GenerationResult,
        validate_result,
    )
    command = cmd or os.environ.get("VIVA_FILLER_CMD")

    def fill(request):
        if not command:
            return None
        # Advertise the generation-result contract version to the filler (the
        # handshake): an emit-only filler reads this and emits the matching schema.
        filler_env = {**os.environ,
                      VIVA_GENERATION_RESULT_CONTRACT_ENV: GENERATION_RESULT_CONTRACT_VERSION}
        proc = subprocess.run(command, shell=True, check=False,
                              input=json.dumps(request.to_dict(), default=str),
                              capture_output=True, text=True, timeout=timeout,
                              env=filler_env)
        out = (proc.stdout or "").strip()
        if not out:
            return None
        doc = _filler_json(out, context="$VIVA_FILLER_CMD")
        if not doc.get("request_id"):
            # The engine KNOWS the request_id — it sent the request — so echo it rather than
            # rejecting an otherwise-valid result because the LLM failed to round-trip a field
            # the engine can supply authoritatively. Content the engine cannot supply (the
            # artifact, status) still validates normally below.
            doc["request_id"] = request.id
        validate_result(doc)                       # reject a malformed artifact loudly
        return GenerationResult(
            request_id=doc.get("request_id") or request.id,
            artifact=doc.get("artifact") or {},
            filler=doc.get("filler") or {"kind": "ai", "id": "VIVA_FILLER_CMD"},
            rationale=doc.get("rationale") or "",
            confidence=doc.get("confidence"),
            status=doc.get("status") or "applied",
            applied_to=doc.get("applied_to") or [],
        )

    return fill


def subprocess_smoke_runner(cmd: str | None = None, *, timeout: float = 1800):
    """E2.1 (d): a ``smoke_run`` seam that shells out to ``$VIVA_SMOKE_CMD`` to build + run a
    composed ``model_spec`` and report whether it runs with units + conservation intact.

    The command receives the ``model_spec`` as JSON on stdin, builds + smoke-runs the composite
    (the workbench's job — the engine never imports it), and prints a verdict JSON
    ``{"ran": bool, "units_ok": bool, "conservation_ok": bool, "detail"?: str}`` on stdout.
    Returns a ``smoke_run(spec) -> dict`` for :func:`run_requests` / :func:`accept_model_spec`.
    With no command configured it returns ``None`` (no seam → acquire_model stays record-only,
    reviewed by a human). A spawn failure or non-zero exit becomes a non-``ran`` verdict (a
    rejection, never a crash)."""
    import json
    import os
    import subprocess

    command = cmd or os.environ.get("VIVA_SMOKE_CMD")
    if not command:
        return None

    def smoke_run(spec):
        try:
            proc = subprocess.run(command, shell=True, check=False,
                                  input=json.dumps(spec, default=str),
                                  capture_output=True, text=True, timeout=timeout)
        except Exception as e:  # noqa: BLE001 — a spawn failure is a rejection, not a crash
            return {"ran": False, "error": f"smoke subprocess failed: {e}"}
        if proc.returncode != 0:
            return {"ran": False,
                    "error": (proc.stderr or proc.stdout or "").strip()[-400:] or "nonzero exit"}
        for line in reversed((proc.stdout or "").strip().splitlines()):
            try:
                out = json.loads(line)
                if isinstance(out, dict):
                    return out
            except ValueError:
                continue
        return {"ran": False, "error": "smoke run produced no JSON verdict"}

    return smoke_run


def subprocess_cli_applier(cmd: str | None = None, *, timeout: float = 1800):
    """An ``apply_cli_verb`` seam that shells out to ``$VIVA_CLI_APPLIER_CMD``.

    The counterpart to :func:`subprocess_filler` for the CLI-verb kinds
    (``visualize`` / ``propose_study``): the command receives a
    :class:`GenerationRequest` as JSON on stdin, runs the kind's ``/viva-*`` skill
    — which RENDERS a figure / SEEDS a study and writes it into the workspace
    (things the pure engine does not do) — and prints an outcome JSON
    ``{"status": "applied", "applied_to": [...]}`` on stdout. Returns an
    ``apply_cli_verb(request) -> dict | None`` for :func:`run_requests`. With no
    command configured it returns ``None`` (declines → the request is queued), so
    a drive without an applier keeps today's queue-only behaviour; a command that
    produces no/empty output also declines. The engine stays LLM-free — the skill
    (and its render/seed) lives entirely in that command."""
    import json
    import os
    import subprocess

    command = cmd or os.environ.get("VIVA_CLI_APPLIER_CMD")

    def apply_cli_verb(request):
        if not command:
            return None
        proc = subprocess.run(command, shell=True, check=False,
                              input=json.dumps(request.to_dict(), default=str),
                              capture_output=True, text=True, timeout=timeout)
        out = (proc.stdout or "").strip()
        if not out:
            return None
        doc = _filler_json(out, context="$VIVA_CLI_APPLIER_CMD")
        applied_to = doc.get("applied_to") or []
        return {
            "status": doc.get("status") or "applied",
            "applied_to": applied_to if isinstance(applied_to, list) else [applied_to],
        }

    return apply_cli_verb


def _bind_regenerate_job(job: dict) -> dict:
    """Turn ONE declarative regenerate job (JSON, from the plan subprocess) into the keyword dict
    :func:`~discovery_engine.phases.regenerate.regenerate_model` consumes — reconstructing the three
    seams as pure lookups over the data the command already measured.

    A subprocess can carry data but not Python callables, so the command emits ``predictions`` and
    ``observations`` as static maps keyed by condition (and, per condition, hypothesis). The engine
    binds ``predict`` / ``observe`` closures over them here; the real composite run that produced the
    numbers happened in the command, so this stays a pure reconstruction. The candidate's own smoke
    output is optional: with ``smoke`` present it is bound; without it the key is omitted so the
    campaign's injected ``smoke_run`` ($VIVA_SMOKE_CMD) is used — exactly as the benchmark plan does.
    """
    predictions = job.get("predictions") or {}       # {cond_name: {hyp_id: {observable, low, high}}}
    observations = job.get("observations") or {}      # {cond_name: {id, observable, value, status, authority}}

    def predict(h: dict, condition: dict) -> dict:
        cname, hid = condition.get("name"), (h or {}).get("id")
        band = (predictions.get(cname) or {}).get(hid)
        if band is None:
            raise ValueError(f"$VIVA_REGENERATE_PLAN_CMD: no prediction for hypothesis {hid!r} "
                             f"under condition {cname!r}")
        return {"observable": band.get("observable"), "low": band.get("low"),
                "high": band.get("high"), "hypothesis": hid}

    def observe(condition: dict) -> dict:
        cname = condition.get("name")
        obs = observations.get(cname)
        if obs is None:
            raise ValueError(f"$VIVA_REGENERATE_PLAN_CMD: no observation for condition {cname!r}")
        return dict(obs)

    kw = {"candidate_proposal": job.get("candidate_proposal"), "baseline": job.get("baseline"),
          "competing": job.get("competing") or [], "conditions": job.get("conditions") or [],
          "predict": predict, "observe": observe}
    if "smoke" in job and job["smoke"] is not None:
        smoke = dict(job["smoke"])
        kw["smoke_run"] = lambda _candidate: smoke
    for passthrough in ("candidate_version", "min_score", "min_separation"):
        if passthrough in job:
            kw[passthrough] = job[passthrough]
    return kw


def subprocess_regenerate_plan(cmd: str | None = None, *, timeout: float = 1800):
    """A ``regenerate_plan`` seam that shells out to ``$VIVA_REGENERATE_PLAN_CMD`` (or an explicit
    ``cmd``), so a workbench can drive the Increment-6 regenerate loop on real workspace composites.

    The counterpart to :func:`subprocess_smoke_runner` for the regenerative half of the loop. The
    command receives ``{"ws_root", "inv_slug"}`` as JSON on stdin, inspects the workspace, runs the
    real composite under each condition (the workbench's job — the engine never imports it), and
    prints ``{"jobs": [<declarative job>, ...]}`` on stdout, where each job carries
    ``candidate_proposal`` / ``baseline`` / ``competing`` / ``conditions`` plus the measured
    ``predictions`` and ``observations`` maps (see :func:`_bind_regenerate_job`). Returns a
    ``regenerate_plan(ws_root, inv_slug, inv_spec, cyc) -> list[dict]`` for
    :func:`~discovery_engine.discover.campaign.run_discovery_campaign`.

    With no command configured it returns ``None`` (no seam → the campaign's regenerate loop stays a
    byte-identical no-op, the production default). A spawn failure, non-zero exit, empty output, or
    unparseable output yields NO jobs (the honest "nothing to regenerate this cycle"), never a crash;
    a per-job composition error is then a typed record inside the campaign, as today."""
    import json
    import os
    import subprocess

    command = cmd or os.environ.get("VIVA_REGENERATE_PLAN_CMD")
    if not command:
        return None

    def regenerate_plan(ws_root, inv_slug, _inv_spec, _cyc) -> list:
        payload = json.dumps({"ws_root": str(ws_root), "inv_slug": inv_slug})
        try:
            proc = subprocess.run(command, shell=True, check=False, input=payload,
                                  capture_output=True, text=True, timeout=timeout)
        except Exception:  # noqa: BLE001 — a spawn failure is "no jobs", never a crash
            return []
        out = (proc.stdout or "").strip()
        if proc.returncode != 0 or not out:
            return []
        try:
            doc = _filler_json(out, context="$VIVA_REGENERATE_PLAN_CMD")
        except ValueError:
            return []
        jobs = doc.get("jobs")
        if not isinstance(jobs, list):
            return []
        return [_bind_regenerate_job(j) for j in jobs if isinstance(j, dict)]

    return regenerate_plan
