"""E1.1: missing-structure rules — opportunities for what is ABSENT.

The frontier reacts to artifacts that EXIST, so absences produced no requests —
the root cause of most manual hand-offs in the 13-Dec colony run. This rule table,
evaluated in the crank (:func:`discovery_engine.projection.engine.frontier`), emits
one opportunity per detected absence, each ranked BELOW the correctness repairs
(non-closure-blocking) and mapped to a generation request in ``generation_emit``.

Pure: every rule reads only the already-derived cycle result and the investigation
spec — no disk I/O, no LLM, no fabrication. The engine NOTICES the gap; the request
it emits is authored across the seam by a filler / skill, never here.

This module is a growing table — E1.1 lands its rules across sub-PRs:

- ``question_only``                 — a stated question but not one hypothesis to test it.
- ``hypotheses_without_predictions``  — a hypothesis with no forward prediction to grade.
- ``discriminable_without_study``     — hypotheses that discriminate on an observable, but
                                        no study yet to run the deciding experiment.
- ``graded_run_without_finding``      — a run graded by code that no finding interprets.

The first two map to a ``hypothesize`` request; ``discriminable_without_study`` to
``propose_study`` (via the ``branch`` op); ``graded_run_without_finding`` to
``interpret_finding`` (via the ``interpret`` op). See ``generation_emit._request_kind``.

``missing_structure_items`` is pure over ``(cycle_result, inv_spec)`` — the rules that need
per-study run/finding detail read it from ``cycle_result["signals"]``, which the aggregator
(:func:`discovery_engine.discover.cycle.run_cycle`) computes with ``studies_by_slug`` in
hand (via :func:`graded_runs_without_finding`), exactly as it does for anomalies.
"""
from __future__ import annotations

_CLIP = 80


def _as_list(v) -> list:
    return v if isinstance(v, list) else ([] if v is None else [v])


def _clip(s: str) -> str:
    s = " ".join(str(s).split())
    return s if len(s) <= _CLIP else s[: _CLIP - 1] + "…"


def _question_text(question) -> str:
    """The investigation's question as text — a bare string, or the ``question`` /
    ``statement`` / ``text`` field of a question mapping. Empty when none is stated."""
    if isinstance(question, str):
        return question.strip()
    if isinstance(question, dict):
        for k in ("question", "statement", "text", "title"):
            v = question.get(k)
            if isinstance(v, str) and v.strip():
                return v.strip()
    return ""


def _inv_target(inv_spec: dict) -> str:
    for k in ("slug", "id", "name"):
        v = inv_spec.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
    return "investigation"


def _has_studies(inv_spec: dict) -> bool:
    """True iff the investigation already has member studies — i.e. it has progressed
    past the bare-question stage (so ``question_only`` should not fire)."""
    return bool(inv_spec.get("studies") or inv_spec.get("members"))


def _has_predictions(h) -> bool:
    return isinstance(h, dict) and bool(_as_list(h.get("predictions")))


def _member_slugs(inv_spec: dict) -> set:
    """The investigation's member-study slugs (from ``studies`` / ``members``, each a
    bare slug or a ``{study: …}`` mapping)."""
    out: set = set()
    for m in _as_list(inv_spec.get("studies")) + _as_list(inv_spec.get("members")):
        if isinstance(m, str) and m.strip():
            out.add(m.strip())
        elif isinstance(m, dict) and isinstance(m.get("study"), str):
            out.add(m["study"].strip())
    return out


def missing_structure_items(cycle_result: dict, inv_spec: dict) -> list[tuple]:
    """The missing-structure opportunities for one cycle, as ``(kind, target, rationale)``
    triples the frontier raises via its ``add``. Deterministic order; pure."""
    inv_spec = inv_spec or {}
    out: list[tuple] = []
    hyps = _as_list(inv_spec.get("hypotheses"))
    q_text = _question_text(inv_spec.get("question"))

    # question_only — a stated question but no hypotheses, and no study has been built
    # yet (the bare-question stage). A mature investigation that simply does not use the
    # hypotheses block is NOT flagged (the member-study guard).
    if q_text and not hyps and not _has_studies(inv_spec):
        out.append((
            "question_only", _inv_target(inv_spec),
            f'the investigation asks "{_clip(q_text)}" but has no hypotheses — '
            f"author at least two discriminable hypotheses"))

    # hypotheses_without_predictions — a hypothesis with no forward prediction cannot be
    # discriminated or graded; refine it with an observable and an expected band.
    for h in hyps:
        if isinstance(h, dict) and not _has_predictions(h):
            hid = h.get("id") or h.get("name") or h.get("statement") or "hypothesis"
            out.append((
                "hypotheses_without_predictions", str(hid),
                f"hypothesis '{_clip(str(hid))}' has no predictions — add an observable "
                f"and an expected band so it can be discriminated and graded"))

    # discriminable_without_study — the hypotheses already discriminate on an observable,
    # but no study exists to run the deciding experiment. The existing test/branch
    # opportunity only fires once a study NAMES the hypotheses; this raises the gap BEFORE
    # that, so the engine proposes the first study instead of waiting for a hand-authored
    # one. Two cases: a discriminable fork that names a study not yet a member (target: that
    # slug), else — when no study exists at all — the investigation-level discrimination
    # (target: the investigation).
    from discovery_engine.phases.hypotheses import (
        discriminating_hypotheses, investigation_discriminable)
    members = _member_slugs(inv_spec)
    disc = discriminating_hypotheses(inv_spec)
    fired = False
    for slug in sorted(disc):
        info = disc[slug]
        if info.get("discriminable") and slug not in members:
            out.append((
                "discriminable_without_study", str(slug),
                f"hypotheses discriminate on '{info.get('observable')}' but study "
                f"'{_clip(str(slug))}' does not exist yet — propose and seed it"))
            fired = True
    if not fired and not members:
        obs = investigation_discriminable(inv_spec)
        if obs:
            out.append((
                "discriminable_without_study", _inv_target(inv_spec),
                f"the hypotheses discriminate on '{_clip(str(obs))}' but no study exists "
                f"to run the experiment — propose and seed the first study"))

    # graded_run_without_finding — a run the engine graded by code produced a verdict no
    # finding interprets. The gap is detected in the aggregator (which has the study specs)
    # and threaded through `signals`; here the frontier just raises it as an `interpret`
    # opportunity so the graded number becomes a written finding, not a silent outcome.
    for g in (cycle_result or {}).get("signals", {}).get("graded_run_without_finding") or []:
        if not isinstance(g, dict) or not g.get("study"):
            continue
        test = g.get("test")
        out.append((
            "graded_run_without_finding", str(g["study"]),
            f"'{_clip(str(test))}' graded by code on {g['study']} but no finding interprets "
            f"it — write the finding" if test else
            f"a code-graded run on {g['study']} has no finding — write it"))

    # readiness_missing_declarations — a to-be-run study missing the observable declarations
    # its gates need. Surfaced for a DETERMINISTIC fix (E2.2 pre-fills them); it is NOT a
    # filler act, so it maps to no generation request (see generation_emit). Signal is
    # aggregator-computed (needs the study specs), like graded_run_without_finding.
    for r in (cycle_result or {}).get("signals", {}).get("readiness_missing_declarations") or []:
        if not isinstance(r, dict) or not r.get("study"):
            continue
        gaps = r.get("gaps") or []
        out.append((
            "readiness_missing_declarations", str(r["study"]),
            f"{r['study']} declares tests but is missing the declarations a run needs "
            f"({'; '.join(str(g) for g in gaps)}) — pre-fill them (E2.2)"))

    # arms_need_author — a discriminating member study with only a baseline arm.
    # Aggregator-computed (needs the study specs' variants + the live hypotheses).
    for a in (cycle_result or {}).get("signals", {}).get("arms_need_author") or []:
        if not isinstance(a, dict) or not a.get("study"):
            continue
        obs = a.get("observable")
        out.append((
            "arms_need_author", str(a["study"]),
            f"{a['study']} discriminates competing hypotheses on '{_clip(str(obs))}' but has "
            f"only a baseline arm — author the design arms" if obs else
            f"{a['study']} needs design arms authored to discriminate its hypotheses"))
    return out


def graded_runs_without_finding(studies_by_slug: dict) -> list:
    """Per study, the code-graded behavior tests whose verdict NO finding interprets —
    computed in the aggregator (it has the study specs the pure frontier lacks) and folded
    into ``cycle_result['signals']`` for :func:`missing_structure_items`. One entry per
    study (the first uninterpreted test), as ``{study, test, run_id}``.

    A test is *interpreted* when some finding cites it (``evidence.from_test``) or cites the
    run that computed it (``provenance.run_ids``) AND carries an authored ``statement`` — a
    numbers-only finding SKELETON (E1.5, no statement) does NOT count, so the gap stays open
    until the interpreting prose is written over it. Only a PASS/FAIL code grade counts — an
    ``unsettled`` / ``agent`` / ``needs_rerun`` outcome is not yet a verdict to interpret.
    Pure; reads declared fields only."""
    out: list = []
    for slug, spec in (studies_by_slug or {}).items():
        if not isinstance(spec, dict):
            continue
        interpreted_tests: set = set()
        interpreted_runs: set = set()
        for f in spec.get("findings") or []:
            if not isinstance(f, dict):
                continue
            if not (isinstance(f.get("statement"), str) and f["statement"].strip()):
                continue                 # a numbers-only skeleton interprets nothing yet
            ev = f.get("evidence") if isinstance(f.get("evidence"), dict) else {}
            if ev.get("from_test"):
                interpreted_tests.add(ev["from_test"])
            prov = f.get("provenance") if isinstance(f.get("provenance"), dict) else {}
            for rid in _as_list(prov.get("run_ids")):
                interpreted_runs.add(str(rid))
        for r in spec.get("runs") or []:
            if not isinstance(r, dict):
                continue
            rid = str(r.get("name") or r.get("run_id") or "")
            hit = None
            for tn, ent in (r.get("computed_outcomes") or {}).items():
                if not isinstance(ent, dict):
                    continue
                if ent.get("evaluated_by") == "code" and ent.get("result") in ("PASS", "FAIL") \
                        and tn not in interpreted_tests and rid not in interpreted_runs:
                    hit = tn
                    break
            if hit is not None:
                out.append({"study": slug, "test": hit, "run_id": rid or None})
                break   # one entry per study is enough to raise the gap
    return out
