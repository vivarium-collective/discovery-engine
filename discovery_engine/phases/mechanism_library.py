"""A deterministic mechanism-library provider over the generation seam (Blueprint Increment 6, Step 2).

The engine's generation seam has one shape — ``fill(request) -> GenerationResult | None`` — that a
human skill, an LLM subprocess, OR this provider can satisfy. This provider proposes a hypothesis for
a measured anomaly from a SMALL catalog of known mechanism rewrites, reading only the trigger's
declared fields (the observable + its measured value) — never a hidden reference implementation. It
is interchangeable with the human / LLM fillers on identical inputs, and abstains (``None``) when it
cannot ground a falsifiable prediction, exactly as an LLM would.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
from pathlib import Path

from discovery_engine.phases.generation import GenerationResult
from discovery_engine.phases.hypothesis_proposal import build_hypothesis_proposal

#: The mechanism claims it reproduces the MEASURED value within this tolerance — a band around the
#: real observation (never an invented number), matching the anomaly question's resolution criterion.
_TOLERANCE = 0.2


def _band(observed: float) -> dict:
    lo, hi = sorted((observed * (1 - _TOLERANCE), observed * (1 + _TOLERANCE)))
    return {"low": lo, "high": hi}


# --- the catalog: small, known mechanism rewrites ----------------------------------------------
# Each entry is (id, applies(trigger)->bool, rewrite(trigger)->dict). A rewrite is a statement + a
# mechanism (the proposed CAUSE, as a Process-Bigraph motif Step 3 can realize) + ONE falsifiable
# prediction grounded in the measured value. No entry reads anything but the trigger's declared fields.

def _overflow_feedback(trigger: dict) -> dict:
    obs, observed = str(trigger["observable"]), trigger["observed"]
    return {
        "statement": f"The anomalous {obs} arises from an overflow-feedback branch, not the primary route.",
        "mechanism": (f"Once an upstream pool saturates, a feedback branch diverts flux into an "
                      f"overflow pathway, so the measured {obs} reflects overflow rather than the "
                      f"primary route."),
        "prediction": {"observable": obs, "expected": _band(observed),
                       "falsifier": f"{obs} stays at the primary-route baseline when the overflow "
                                    f"branch is disabled."},
        "mechanism_motif": "add_process+rewire_port:overflow_feedback",
    }


def _limiting_cofactor(trigger: dict) -> dict:
    obs, observed = str(trigger["observable"]), trigger["observed"]
    return {
        "statement": f"An unmodeled limiting cofactor sets the observed {obs}.",
        "mechanism": (f"A cofactor the model omits caps {obs}; representing it (a store plus its "
                      f"consuming process) reproduces the measured level."),
        "prediction": {"observable": obs, "expected": _band(observed),
                       "falsifier": f"{obs} is unchanged when the cofactor store is added and coupled."},
        "mechanism_motif": "add_store+couple:limiting_cofactor",
    }


_CATALOG = [
    ("overflow_feedback",
     lambda t: any(k in str(t.get("observable", "")).lower()
                   for k in ("flux", "rate", "growth", "secretion")),
     _overflow_feedback),
    ("limiting_cofactor", lambda t: True, _limiting_cofactor),   # generic fallback (always applies)
]


def catalog_ids() -> list:
    """The provider's SEED mechanism-rewrite ids, in selection order."""
    return [cid for cid, _applies, _rewrite in _CATALOG]


# --- the LEARNING knowledge base: mechanisms the engine confirms are posted back ---------------
# The seed catalog above is fixed; this is the part that GROWS. When a hypothesis's mechanism is
# supported by registered evidence, it is recorded here so a future anomaly on the same observable is
# proposed from the engine's OWN confirmed knowledge first. Only an evidence-backed mechanism is ever
# learned — interpretation is never evidence — so the KB cannot drift into speculation.

def default_kb_path(ws_root) -> Path:
    """The workspace's mechanism knowledge base (append-only JSONL)."""
    return Path(ws_root) / "mechanism_library.jsonl"


def _tokens(text: str) -> list:
    return sorted({t for t in "".join(c if c.isalnum() else " " for c in str(text).lower()).split() if t})


def _learned_id(mechanism: str, motif: str) -> str:
    return "mech:" + hashlib.sha1(f"{mechanism}|{motif}".encode()).hexdigest()[:12]


def mechanism_record(*, observable: str, statement: str, mechanism: str, motif: str,
                     source: str, evidence_ref: str) -> dict:
    """Build a learned-mechanism record from a CONFIRMED mechanism. ``evidence_ref`` (the assessment
    / finding that supported it) is REQUIRED — a mechanism enters the KB only backed by evidence, so
    the knowledge base can only ever hold things the engine actually confirmed. Pure."""
    mech = str(mechanism or "").strip()
    obs = str(observable or "").strip()
    if not mech:
        raise ValueError("a learned mechanism needs a non-empty 'mechanism'")
    if not str(evidence_ref or "").strip():
        raise ValueError("a mechanism enters the KB only with a supporting 'evidence_ref'")
    return {
        "id": _learned_id(mech, str(motif or "")),
        "observable": obs,
        "capability": _tokens(f"{obs} {statement} {mechanism}"),
        "statement": str(statement or "").strip() or f"A confirmed mechanism explains {obs}.",
        "mechanism": mech,
        "motif": str(motif or ""),
        "source": str(source or ""),
        "evidence_ref": str(evidence_ref),
        "at": _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"),
    }


def mechanism_from_supported_hypothesis(hypothesis: dict, *, evidence_ref: str) -> dict:
    """Derive a learned-mechanism record from a hypothesis whose mechanism the evidence SUPPORTED.
    The caller supplies ``evidence_ref`` (the supporting assessment) — this function does not decide
    support, it records a mechanism already judged supported. Raises if the hypothesis has no
    mechanism. Pure."""
    h = hypothesis or {}
    preds = [p for p in (h.get("predictions") or []) if isinstance(p, dict) and p.get("observable")]
    observable = str(preds[0]["observable"]) if preds else str(h.get("observable") or "")
    motif = str((h.get("provenance") or {}).get("mechanism_motif") or "")
    return mechanism_record(observable=observable, statement=str(h.get("statement") or ""),
                            mechanism=str(h.get("mechanism") or ""), motif=motif,
                            source=str(h.get("id") or h.get("name") or ""), evidence_ref=evidence_ref)


def learned_mechanisms(kb_path) -> list:
    """Load the learned-mechanism records from the KB (``[]`` when absent). A torn final line from a
    crash mid-append is skipped; the file is only ever appended to. De-duplicated by id, last wins."""
    path = Path(kb_path)
    if not path.exists():
        return []
    out: dict = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except ValueError:
            continue                          # torn last line — ignore
        if isinstance(rec, dict) and rec.get("id"):
            out[rec["id"]] = rec
    return list(out.values())


def record_mechanism(kb_path, record: dict) -> dict:
    """Append one learned-mechanism ``record`` to the KB (append-only, idempotent by id). Validates
    the record shape via :func:`mechanism_record`'s keys. Returns the record."""
    if not isinstance(record, dict) or not record.get("id") or not record.get("mechanism"):
        raise ValueError("record_mechanism needs a built mechanism record (use mechanism_record)")
    if not str(record.get("evidence_ref") or "").strip():
        raise ValueError("refusing to record a mechanism with no supporting evidence_ref")
    path = Path(kb_path)
    if record["id"] in {r["id"] for r in learned_mechanisms(path)}:
        return record                         # idempotent: already learned
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, default=str) + "\n")
    return record


def learn_from_supported_hypothesis(kb_path, hypothesis: dict, *, evidence_ref: str) -> dict:
    """Post a supported hypothesis's mechanism into the KB — the regenerative step that makes the
    engine's hypotheses improve as it discovers. Convenience over
    :func:`mechanism_from_supported_hypothesis` + :func:`record_mechanism`."""
    return record_mechanism(kb_path, mechanism_from_supported_hypothesis(
        hypothesis, evidence_ref=evidence_ref))


def learn_supported_mechanisms(assessment_view: dict, hypotheses: list, *, kb_path) -> list:
    """Harvest every mechanism the inference kernel just CONFIRMED into the KB — the live accumulation
    step (Blueprint Increment 6). For each assessment in ``assessment_view`` whose legacy verdict is
    ``supported``, the backing hypothesis's mechanism is learned with that assessment's id as the
    supporting ``evidence_ref``. Idempotent (the record dedups) and evidence-gated (only a supported
    assessment learns), so driving the engine repeatedly accumulates confirmed mechanisms without
    duplication or speculation. Returns the records newly offered to the KB."""
    by_id = {str(h.get("id") or h.get("name") or ""): h
             for h in (hypotheses or []) if isinstance(h, dict)}
    out, seen = [], set()
    for a in (assessment_view or {}).get("assessments") or []:
        if not isinstance(a, dict) or a.get("legacy_verdict") != "supported":
            continue
        hyp_id = str(a.get("hypothesis") or "")
        ev = str(a.get("id") or "")
        h = by_id.get(hyp_id)
        if not h or not ev or (hyp_id, ev) in seen or not str(h.get("mechanism") or "").strip():
            continue
        seen.add((hyp_id, ev))
        try:
            out.append(learn_from_supported_hypothesis(kb_path, h, evidence_ref=ev))
        except ValueError:
            continue                          # no mechanism / no evidence -> simply not learned
    return out


def _match_learned(learned: list | None, trigger: dict) -> list:
    """Learned records that bear on the trigger — exact observable first, then capability-token
    overlap — most-recently learned first. Pure."""
    obs = str(trigger.get("observable") or "").strip()
    want = set(_tokens(obs))
    scored = []
    for rec in learned or []:
        if not isinstance(rec, dict):
            continue
        exact = rec.get("observable") and str(rec["observable"]) == obs
        overlap = len(want & set(rec.get("capability") or []))
        if exact or overlap:
            scored.append(((1 if exact else 0, overlap, str(rec.get("at") or "")), rec))
    return [rec for _key, rec in sorted(scored, key=lambda s: s[0], reverse=True)]


def _proposal_from_learned(rec: dict, trigger: dict) -> dict:
    obs, observed = str(trigger["observable"]), trigger["observed"]
    return build_hypothesis_proposal(
        rec.get("statement") or f"A confirmed mechanism explains the observed {obs}.",
        mechanism=rec["mechanism"],
        predictions=[{"observable": obs, "expected": _band(observed),
                      "falsifier": f"{obs} does not move as the confirmed mechanism predicts "
                                   f"when its condition is applied."}],
        provenance={"trigger": f"anomaly:{trigger.get('study')}#{obs}", "by": "mechanism_library",
                    "source": rec["id"], "learned_from": rec.get("source") or "",
                    "supporting_evidence_ref": rec.get("evidence_ref") or "",
                    "mechanism_motif": rec.get("motif") or ""})


def propose_from_library(trigger: dict, *, learned: list | None = None) -> "dict | None":
    """Propose a hypothesis for a measured anomaly, or ``None`` when the trigger carries no measured
    value to ground a falsifiable prediction (honest abstention). A LEARNED, evidence-backed mechanism
    that bears on the observable is preferred — so the engine proposes from its OWN confirmed
    knowledge as the KB grows — otherwise the fixed SEED catalog's first matching entry. Deterministic.
    Pure; reads only the trigger's declared fields (``observable``, ``observed``) plus the supplied
    ``learned`` records, never a reference implementation."""
    if not isinstance(trigger, dict):
        return None
    obs = str(trigger.get("observable") or "").strip()
    observed = trigger.get("observed")
    if not obs or isinstance(observed, bool) or not isinstance(observed, (int, float)):
        return None
    for rec in _match_learned(learned, trigger):            # confirmed knowledge first
        return _proposal_from_learned(rec, trigger)
    for cid, applies, rewrite in _CATALOG:
        if applies(trigger):
            r = rewrite(trigger)
            return build_hypothesis_proposal(
                r["statement"], mechanism=r["mechanism"], predictions=[r["prediction"]],
                provenance={"trigger": f"anomaly:{trigger.get('study')}#{obs}",
                            "by": "mechanism_library", "source": cid,
                            "mechanism_motif": r["mechanism_motif"]})
    return None


def mechanism_library_fill(request, *, kb_path=None) -> "GenerationResult | None":
    """A FILLER over the existing generation seam — a drop-in for the human / LLM fillers. Proposes a
    hypothesis for a ``hypothesize`` request from the mechanism library, reading the SAME input the
    other providers see (the request's ``context['discrepancy']``). When ``kb_path`` is given, the
    engine's LEARNED mechanisms there are preferred over the seed catalog, so the provider improves as
    the knowledge base grows. Declines (``None``) for any other kind, or a trigger the library cannot
    ground, so a drive falls back to another provider exactly as on an LLM abstention."""
    if getattr(request, "kind", None) != "hypothesize":
        return None
    trigger = (getattr(request, "context", None) or {}).get("discrepancy")
    learned = learned_mechanisms(kb_path) if kb_path else None
    proposal = propose_from_library(trigger, learned=learned)
    if proposal is None:
        return None
    return GenerationResult(request_id=request.id, artifact=proposal,
                            filler={"kind": "mechanism_library", "id": proposal["provenance"]["source"]})
