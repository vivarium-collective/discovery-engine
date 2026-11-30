"""Scientific state — snapshot the authored epistemic structure of an investigation.

The action trajectory (`trials.trajectory`) captures what the ENGINE did (the campaign
spine). But early in an investigation — and at every checkpoint — the scientifically
interesting state is the *authored* structure: the question, the competing frameworks, the
registered evidence for/against, the open decisions, the caveats, and how far the study
lifecycle has progressed. The Agent-3 brief calls these the "Scientific" and "Epistemic"
synchronized views; this module reconstructs them, read-only, from `investigation.yaml`.

Diffing two scientific-state snapshots over time gives the *epistemic* trajectory
(claims added, frameworks refuted, decisions discharged) that complements the action
trajectory — together they are the discovery trajectory.
"""
from __future__ import annotations

import dataclasses
from pathlib import Path

try:
    from discovery_engine.trials._safe_yaml import load_yaml as _load_yaml  # type: ignore
except Exception:  # pragma: no cover
    import yaml as _yaml

    def _load_yaml(path):  # type: ignore
        p = Path(path)
        return _yaml.safe_load(p.read_text(encoding="utf-8")) if p.exists() else None


# study lifecycle (viva: Design → Build → Simulate → Evaluate → Decide)
_LIFECYCLE = ("question", "hypothesize", "design", "build", "simulate", "evaluate", "decide")


@dataclasses.dataclass
class ScientificState:
    investigation: str
    title: str | None
    status: str | None             # authored lifecycle status (e.g. planning)
    verdict_status: str | None     # executive.verdict_status
    question: str | None
    has_hypothesis: bool
    main_claim: str | None
    competing_frameworks: list     # [{name, relation}]
    refuted_frameworks: list       # frameworks whose relation marks them refuted-by-data
    counts: dict
    decisions_needed: list         # [{question, context?}] — open epistemic gaps
    lifecycle_stage: str
    readiness: dict                # what's present vs still missing
    present: bool                  # False when investigation.yaml was absent

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)

    def render(self) -> str:
        if not self.present:
            return f"SCIENTIFIC STATE — {self.investigation}: (no investigation.yaml)"
        c = self.counts
        L = [f"SCIENTIFIC STATE — {self.investigation}  [{self.lifecycle_stage}]",
             f"  status={self.status} verdict={self.verdict_status}",
             f"  question: {(self.question or '')[:100]}",
             f"  frameworks: {c['competing_frameworks']} "
             f"(refuted-by-data: {len(self.refuted_frameworks)})",
             f"  evidence: for={c['evidence_for']} against={c['evidence_against']} "
             f"caveats={c['caveats']} | decisions_open={c['decisions_needed']}",
             f"  structure: studies={c['studies']} acceptance_criteria={c['acceptance_criteria']} "
             f"claims={c['claims']} refs={c['references']} datasets={c['datasets']}"]
        if self.refuted_frameworks:
            L.append(f"  refuted frameworks: {self.refuted_frameworks}")
        missing = [k for k, v in self.readiness.items() if not v]
        if missing:
            L.append(f"  not yet present: {missing}")
        return "\n".join(L)


def _as_list(v) -> list:
    return list(v) if isinstance(v, (list, tuple)) else ([] if v is None else [v])


def _lifecycle_stage(status: str | None, readiness: dict) -> str:
    """Infer the lifecycle stage from what's authored (best-effort, authored status wins)."""
    if status and status in _LIFECYCLE:
        return status
    if readiness["has_acceptance_criteria"] and readiness["has_studies"]:
        return "simulate"
    if readiness["has_studies"]:
        return "build"
    if readiness["has_competing_frameworks"] or readiness["has_hypothesis"]:
        return "hypothesize"
    if readiness["has_question"]:
        return "question"
    return status or "unknown"


def scientific_state(investigation_dir: str | Path) -> ScientificState:
    """Snapshot the authored scientific/epistemic structure of one investigation (read-only)."""
    d = Path(investigation_dir)
    inv_yaml = d / "investigation.yaml"
    inv = _load_yaml(inv_yaml) if inv_yaml.exists() else None
    name = (inv or {}).get("name") or d.name
    if inv is None:
        return ScientificState(
            investigation=str(name), title=None, status=None, verdict_status=None,
            question=None, has_hypothesis=False, main_claim=None, competing_frameworks=[],
            refuted_frameworks=[], counts={}, decisions_needed=[], lifecycle_stage="unknown",
            readiness={}, present=False)

    executive = inv.get("executive") or {}
    arg = inv.get("scientific_argument") or {}
    inputs = inv.get("inputs") or {}
    guidelines = inv.get("guidelines") or {}

    frameworks = [
        {"name": (f or {}).get("name"), "relation": (f or {}).get("relation")}
        for f in _as_list(arg.get("competing_frameworks"))
    ]
    refuted = [f["name"] for f in frameworks
               if isinstance(f.get("relation"), str) and "refut" in f["relation"].lower()]

    evidence_for = _as_list(arg.get("evidence_for"))
    evidence_against = _as_list(arg.get("evidence_against"))
    caveats = _as_list(arg.get("caveats"))
    decisions = _as_list(executive.get("decisions_needed"))
    studies = _as_list(inv.get("studies"))
    acceptance = _as_list(inv.get("acceptance_criteria"))
    claims = _as_list(arg.get("claims"))
    references = _as_list(inputs.get("references"))
    datasets = _as_list(inputs.get("datasets"))
    anchors = _as_list(guidelines.get("literature_anchors"))

    counts = {
        "competing_frameworks": len(frameworks), "evidence_for": len(evidence_for),
        "evidence_against": len(evidence_against), "caveats": len(caveats),
        "decisions_needed": len(decisions), "studies": len(studies),
        "acceptance_criteria": len(acceptance), "claims": len(claims),
        "references": len(references), "datasets": len(datasets),
        "literature_anchors": len(anchors),
    }

    readiness = {
        "has_question": bool(inv.get("question")),
        "has_hypothesis": bool(inv.get("hypothesis")),
        "has_competing_frameworks": len(frameworks) > 0,
        "has_registered_evidence": (len(evidence_for) + len(evidence_against)) > 0,
        "has_studies": len(studies) > 0,
        "has_acceptance_criteria": len(acceptance) > 0,
    }

    return ScientificState(
        investigation=str(name), title=inv.get("title"), status=inv.get("status"),
        verdict_status=executive.get("verdict_status"), question=inv.get("question"),
        has_hypothesis=bool(inv.get("hypothesis")), main_claim=arg.get("main_claim"),
        competing_frameworks=frameworks, refuted_frameworks=refuted, counts=counts,
        decisions_needed=decisions, lifecycle_stage=_lifecycle_stage(inv.get("status"), readiness),
        readiness=readiness, present=True)
