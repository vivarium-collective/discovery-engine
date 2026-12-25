"""Formulate — the operator that turns a gap into a first-class Question (ADR-0002 A4).

The architecture inventory found the engine's largest structural hole: of the operation-
bearing CLI verbs, **zero realize Question** — the engine detects gaps but cannot *construct*
a question from one. `formulate_question` closes that. It is the deterministic, AI-free
operator at the heart of the regeneration loop: given a typed gap it emits a Question with
the review's §7 structure (target system, estimand, resolution criterion, motivating
evidence), applying one question-generation rule per gap type.

A gap is either a :mod:`discovery_engine.phases.discrepancy` Discrepancy (the measured
surprise — anomaly / model_disagreement / coverage_gap) or an assessment-derived gap that
names its own ``gap_type`` (a supported result inviting generalization, or conflicting
evidence demanding a change of conditions). The five gap types are exactly the review's §7
set.

Honesty rules, non-negotiable and mirrored from the generation seam: it fabricates no
mechanism and no number (it only *refers* to the measured values the gap already carries),
an unrecognised gap type yields ``None`` rather than a guessed question, and a
non-redundancy guard drops a question already open on the agenda. Pure; same gap -> same
content-addressed id.
"""
from __future__ import annotations

import hashlib

#: The five review §7 gap types, each with a question-generation rule below.
GAP_TYPES = (
    "anomaly",
    "indistinguishable_alternatives",
    "missing_mechanism",
    "supported_result",
    "conflicting_evidence",
)

#: Discrepancy kinds (the measured-surprise gaps) map onto three of the gap types.
_FROM_DISCREPANCY_KIND = {
    "anomaly": "anomaly",
    "model_disagreement": "indistinguishable_alternatives",
    "coverage_gap": "missing_mechanism",
}

#: Default agenda priority per gap type (re-rankable downstream; not a scientific claim).
_PRIORITY = {
    "anomaly": 48,
    "indistinguishable_alternatives": 50,
    "missing_mechanism": 43,
    "supported_result": 40,
    "conflicting_evidence": 50,
}


def _norm(text: str) -> str:
    """Normalise question text for the non-redundancy guard."""
    return " ".join(str(text or "").lower().split())


def _gap_type(gap: dict) -> str | None:
    """Resolve a gap's type: an explicit ``gap_type``, else a Discrepancy ``kind``."""
    gt = gap.get("gap_type")
    if gt in GAP_TYPES:
        return gt
    if gt is not None:
        return None  # a named-but-unknown type is never guessed
    return _FROM_DISCREPANCY_KIND.get(gap.get("kind"))


def _compose(gap_type: str, gap: dict) -> dict:
    """The per-gap-type question-generation rule (review §7). Returns the text + the
    estimand / resolution-criterion that scope what would answer it. References the gap's
    own measured values; invents none."""
    obs = str(gap.get("observable") or "").strip()
    observed = gap.get("observed")
    claim = str(gap.get("claim") or "").strip()
    scope = str(gap.get("scope") or "").strip()
    where = obs or str(gap.get("target_system") or "the target")

    if gap_type == "anomaly":
        at = f" = {observed}" if observed is not None else ""
        return {
            "question": f"What mechanism or assumption explains the observed {where}{at} "
                        f"that no live hypothesis predicts?",
            "estimand": "a mechanism/assumption that reproduces the observed value within tolerance",
            "resolution_criterion": "a model arm whose prediction matches the observed value on a registered run",
        }
    if gap_type == "indistinguishable_alternatives":
        return {
            "question": f"Which feasible observation would distinguish the competing model arms on {where}?",
            "estimand": "an observation whose predicted bands are disjoint across the arms",
            "resolution_criterion": "a run on the distinguishing observation that separates the arms",
        }
    if gap_type == "missing_mechanism":
        return {
            "question": f"Which component or activity realizes the required causal role for {where}?",
            "estimand": "a component/activity that certifies (not merely suggests) the required role",
            "resolution_criterion": "a composed model that certifies the role under its coverage gates",
        }
    if gap_type == "supported_result":
        subject = f"the supported claim ({claim})" if claim else f"the supported result on {where}"
        beyond = f" beyond {scope}" if scope else ""
        return {
            "question": f"Does {subject} generalize{beyond} — and under what boundary conditions?",
            "estimand": "the claim's truth on conditions outside its established scope",
            "resolution_criterion": "a held-out test of the claim outside its original scope",
        }
    if gap_type == "conflicting_evidence":
        return {
            "question": f"Must the conditions, measurements, or model families change to "
                        f"resolve the conflicting evidence on {where}?",
            "estimand": "the change in conditions/measurement/model family that removes the contradiction",
            "resolution_criterion": "a reconciled evidence ledger with no remaining contradiction",
        }
    raise AssertionError(f"unreachable gap_type {gap_type!r}")  # pragma: no cover


def _question_id(gap_type: str, target: str, estimand: str) -> str:
    h = hashlib.sha1(f"{gap_type}|{target}|{estimand}".encode()).hexdigest()[:12]
    return f"q:{h}"


def validate_question(q: dict) -> dict:
    """Raise ``ValueError`` unless ``q`` satisfies the Question contract; else return it."""
    if not isinstance(q, dict):
        raise ValueError("question must be a mapping")
    for key in ("id", "question", "target_system"):
        if not str(q.get(key) or "").strip():
            raise ValueError(f"question needs a non-empty {key!r}")
    if q.get("gap_type") not in GAP_TYPES:
        raise ValueError(f"question gap_type must be one of {GAP_TYPES}, got {q.get('gap_type')!r}")
    if q.get("status") not in ("open", "answered", "deferred"):
        raise ValueError(f"question status must be open/answered/deferred, got {q.get('status')!r}")
    return q


def formulate_question(gap: dict, *, existing_questions: list | None = None) -> dict | None:
    """Construct a typed Question from one gap, or ``None``.

    Returns ``None`` when the gap type is unrecognised (no fabrication) or when the resulting
    question is already open (the non-redundancy guard). ``existing_questions`` may hold
    Question dicts, ``decisions_needed`` entries (``{"question": ...}``), or plain strings.
    """
    if not isinstance(gap, dict):
        return None
    gap_type = _gap_type(gap)
    if gap_type is None:
        return None

    composed = _compose(gap_type, gap)
    target = str(gap.get("target_system") or gap.get("source_evidence_ref")
                 or (f"{gap.get('study')}#{gap.get('observable')}"
                     if gap.get("study") and gap.get("observable") else "") or "").strip()
    refs: list[str] = []
    for ref in (gap.get("source_evidence_ref"),):
        if ref and str(ref) not in refs:
            refs.append(str(ref))

    q = {
        "id": _question_id(gap_type, target, composed["estimand"]),
        "question": composed["question"],
        "gap_type": gap_type,
        "target_system": target,
        "scope": str(gap.get("scope") or ""),
        "estimand": composed["estimand"],
        "resolution_criterion": composed["resolution_criterion"],
        "uncertainty": str(gap.get("uncertainty") or ""),
        "motivating_evidence_refs": refs,
        "source_gap": str(gap.get("id") or ""),
        "priority": int(gap.get("priority") or _PRIORITY[gap_type]),
        "status": "open",
    }

    if existing_questions:
        seen = {_norm(_text_of(e)) for e in existing_questions}
        seen.discard("")
        if _norm(q["question"]) in seen:
            return None
    return q


def _text_of(entry) -> str:
    if isinstance(entry, str):
        return entry
    if isinstance(entry, dict):
        return entry.get("question") or ""
    return ""


def authored_questions(inv_spec: dict) -> list:
    """The questions a human has already put on the agenda — the investigation's top-level
    ``question`` plus each ``executive.decisions_needed`` entry (dict or string). These are
    what the non-redundancy guard dedupes a regenerated question against."""
    out: list = []
    if not isinstance(inv_spec, dict):
        return out
    if inv_spec.get("question"):
        out.append(str(inv_spec["question"]))
    ex = inv_spec.get("executive") or {}
    for d in ex.get("decisions_needed") or []:
        out.append(d)
    return out


def questions_from_cycle(discrepancies: list | None, inv_spec: dict | None) -> list:
    """The live wiring of the Formulate operator: the successor Questions a cycle's measured
    gaps imply, deduped against what is already authored. Pure; ``run_cycle`` attaches the
    result as ``bundle["questions"]``."""
    return formulate_questions(discrepancies or [],
                               existing_questions=authored_questions(inv_spec or {}))


def successor_questions_from_discoveries(inv_spec: dict | None) -> list:
    """Successor Questions an ACCEPTED discovery implies (ADR-0002 A8 handoff, review Fig. 1:
    Synthesize feeds Question). A promoted ``hypothesis_discriminated`` discovery asks whether
    its favored hypothesis fully accounts for the observations or a residual remains — so a
    discovery drives the next investigation, not just the record. Pure read over the discovery
    ledger; deduped against what is already authored."""
    if not isinstance(inv_spec, dict):
        return []
    from discovery_engine.discover.discovery_ledger import discovery_ledger_view, discoveries
    from discovery_engine.phases.discovery_candidate import successor_question_from_discovery
    authored = {_norm(_text_of(e)) for e in authored_questions(inv_spec)}
    authored.discard("")
    out: list = []
    seen: set = set()
    for d in discoveries(discovery_ledger_view(inv_spec)):
        q = successor_question_from_discovery(d)
        if q is None or q["id"] in seen or _norm(q["question"]) in authored:
            continue
        seen.add(q["id"])
        out.append(q)
    return out


def all_regenerated_questions(discrepancies: list | None, inv_spec: dict | None) -> list:
    """Every regenerated Question a cycle yields: those the measured GAPS imply (Formulate,
    :func:`questions_from_cycle`) PLUS those an ACCEPTED discovery implies (the A8 handoff,
    :func:`successor_questions_from_discoveries`). Deduped by content-addressed id and by
    normalised text, so a gap and a discovery that point at the same question collapse to one."""
    qs = questions_from_cycle(discrepancies, inv_spec)
    seen_ids = {q["id"] for q in qs}
    seen_text = {_norm(q["question"]) for q in qs}
    for sq in successor_questions_from_discoveries(inv_spec):
        if sq["id"] in seen_ids or _norm(sq["question"]) in seen_text:
            continue
        seen_ids.add(sq["id"])
        seen_text.add(_norm(sq["question"]))
        qs.append(sq)
    return qs


#: The slim fields carried onto the persisted scientific agenda (a derive-first cache).
_AGENDA_FIELDS = ("id", "question", "gap_type", "target_system",
                  "motivating_evidence_refs", "priority", "status")


def scientific_agenda_from_result(result: dict) -> list:
    """Slim the cycle's regenerated ``questions`` into the persisted scientific agenda.

    A derive-first cache: recomputed each cycle from the current gaps, so a resolved gap's
    question simply drops off. Keeps identity, the question text, its provenance and status;
    drops the estimand/resolution detail the full projection recomputes on demand."""
    out: list = []
    for q in (result or {}).get("questions") or []:
        if isinstance(q, dict):
            out.append({k: q.get(k) for k in _AGENDA_FIELDS})
    return out


def formulate_questions(gaps: list, *, existing_questions: list | None = None) -> list:
    """Formulate a de-duplicated batch of Questions from several gaps.

    Drops unrecognised gaps, questions already in ``existing_questions``, and duplicates
    within the batch (by content-addressed id and by normalised text)."""
    out: list[dict] = []
    seen_ids: set[str] = set()
    seen_text = {_norm(_text_of(e)) for e in (existing_questions or [])}
    seen_text.discard("")
    for gap in gaps or []:
        q = formulate_question(gap, existing_questions=existing_questions)
        if q is None:
            continue
        if q["id"] in seen_ids or _norm(q["question"]) in seen_text:
            continue
        out.append(q)
        seen_ids.add(q["id"])
        seen_text.add(_norm(q["question"]))
    return out


# --- Increment 6, Step 1: joint problem formation + next-operation classification ---------------

#: The six-operation cycle's four generative operations a formed question can route to next.
HYPOTHESIZE, MODEL, EXPERIMENT, EVALUATE = "Hypothesize", "Model", "Experiment", "Evaluate"


def _hypothesis_observables(h) -> set:
    """The observables a hypothesis bears on — its own ``observable`` plus each prediction's."""
    out: set = set()
    if not isinstance(h, dict):
        return out
    if h.get("observable"):
        out.add(str(h["observable"]))
    for p in h.get("predictions") or []:
        if isinstance(p, dict) and p.get("observable"):
            out.add(str(p["observable"]))
    return out


def bearing_hypotheses(hypotheses: list | None, observables) -> list:
    """The ids of existing hypotheses that bear on any of ``observables`` — the question's existing
    hypotheses (Blueprint Increment 6, Step 1). Pure; references, never fabricates."""
    want = {str(o) for o in (observables or [])}
    refs: list[str] = []
    for h in hypotheses or []:
        if _hypothesis_observables(h) & want:
            hid = str((h.get("id") or h.get("name") or "")) if isinstance(h, dict) else ""
            if hid and hid not in refs:
                refs.append(hid)
    return refs


def classify_next_operation(question: dict, *, hypotheses: list | None = None,
                            predictions: list | None = None,
                            observations: list | None = None) -> dict:
    """Classify the next of the six operations a formed question needs, from the state of the
    scientific artifacts that bear on it (Blueprint Increment 6, Step 1). Pure — derives the class,
    invents nothing:

    * no hypothesis bears on it -> **Hypothesize**;
    * a hypothesis bears, but none is realized into an executable model with predictions -> **Model**;
    * predictions exist, but no observation distinguishes them yet -> **Experiment**;
    * predictions AND an applicable observation exist, not yet assessed -> **Evaluate**.

    Returns ``{"next_operation", "reason"}``."""
    hyps = [h for h in (hypotheses or []) if h]
    preds = [p for p in (predictions or []) if p]
    obs = [o for o in (observations or []) if o]
    if not hyps:
        return {"next_operation": HYPOTHESIZE,
                "reason": "no live hypothesis bears on the question"}
    if not preds:
        return {"next_operation": MODEL,
                "reason": "a hypothesis bears but none is realized into an executable model with predictions"}
    if not obs:
        return {"next_operation": EXPERIMENT,
                "reason": "predictions exist but no observation distinguishes them yet"}
    return {"next_operation": EVALUATE,
            "reason": "predictions and an applicable observation exist, not yet assessed"}


def formulate_joint_question(anomalies: list, *, existing_questions: list | None = None,
                             hypotheses: list | None = None, predictions: list | None = None,
                             observations: list | None = None) -> dict | None:
    """Joint problem formation (Blueprint Increment 6, Step 1): form ONE multi-observable scoped
    question from a CLUSTER of measured anomalies, carrying a resolution criterion, the existing
    hypotheses that bear on it, and the classified next operation.

    DERIVED, not prewritten: the base scoping reuses :func:`formulate_question`'s per-gap rule on the
    primary (highest-priority) anomaly; the cluster's other observables and each anomaly's measured
    evidence are folded in by reference. ``None`` when the cluster is empty or its primary gap is
    unrecognised / already open."""
    gaps = [a for a in (anomalies or []) if isinstance(a, dict)]
    if not gaps:
        return None
    primary = max(gaps, key=lambda g: int(g.get("priority") or _PRIORITY.get(_gap_type(g) or "", 0)))
    base = formulate_question(primary, existing_questions=existing_questions)
    if base is None:
        return None

    observables: list[str] = []
    refs: list[str] = list(base.get("motivating_evidence_refs") or [])
    for g in gaps:
        o = str(g.get("observable") or "").strip()
        if o and o not in observables:
            observables.append(o)
        r = g.get("source_evidence_ref")
        if r and str(r) not in refs:
            refs.append(str(r))

    hyp_refs = bearing_hypotheses(hypotheses, observables)
    bearing = [h for h in (hypotheses or [])
               if isinstance(h, dict) and _hypothesis_observables(h) & set(observables)]
    nxt = classify_next_operation(base, hypotheses=bearing, predictions=predictions,
                                  observations=observations)
    return {
        **base,
        "id": _question_id(base["gap_type"], base["target_system"],
                           base["estimand"] + "|" + "|".join(observables)),
        "observables": observables,                      # multi-observable scope
        "motivating_evidence_refs": refs,                # refs to each anomaly's measured evidence
        "hypothesis_refs": hyp_refs,                     # existing hypotheses that bear on it
        "next_operation": nxt["next_operation"],
        "next_operation_reason": nxt["reason"],
    }
