"""Trajectory — reconstruct a discovery trajectory from recorded artifacts.

The engine records *what it did* in three append-only trails but has no single "export the
whole trajectory" command (confirmed gap). This module assembles one, read-only, from:

- ``commit_ledger.jsonl``    — the ordered ActionRecord spine (discover.campaign); the run-effect
                               receipt rows it also holds (no ``kind``) are skipped. Falls back to the
                               pre-co-location ``campaign_ledger.jsonl``.
- ``investigation.yaml``     — decision_log[] (why each action was allowed), agent_captures[],
                               and cycle_state (per-cycle projection + closure)

Ordering is **causal, not wall-clock**: transitions are ordered by (cycle_index, ledger
append order), and lineage is exposed through each ActionRecord's ``depends_on``. Wall-clock
stamps (decision_log ``at``) are carried as provenance only, never as the ordering key.

Missing telemetry is REPORTED (coverage flags + gaps), never silently filled — a trajectory
over an un-run investigation is a valid, empty trajectory with an explicit coverage note.
"""
from __future__ import annotations

import dataclasses
import json
from pathlib import Path

try:
    from discovery_engine.study.io import load_yaml as _load_yaml  # type: ignore
except Exception:  # pragma: no cover
    import yaml as _yaml

    def _load_yaml(path):  # type: ignore
        p = Path(path)
        return _yaml.safe_load(p.read_text(encoding="utf-8")) if p.exists() else None


@dataclasses.dataclass
class Transition:
    """One consequential step in the trajectory (an ActionRecord, enriched)."""
    seq: int                      # 0-based causal position in the reconstructed trajectory
    action_id: str
    kind: str
    target: str | None
    cycle_index: int
    policy_decision: str | None   # autonomous | gated
    execution_status: str | None  # completed | refuted | ... (EXECUTION_STATES)
    input_hash: str | None
    depends_on: list
    artifacts: list
    detail: str | None
    source: str = "campaign_ledger"

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)


@dataclasses.dataclass
class Coverage:
    """What telemetry was present vs missing for this reconstruction."""
    has_ledger: bool
    has_investigation_yaml: bool
    has_decision_log: bool
    has_cycle_state: bool
    n_actions: int
    n_decisions: int
    n_captures: int
    missing: list                 # named artifacts that were absent
    lineage_gaps: list            # depends_on ids with no producing action in the ledger

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)


@dataclasses.dataclass
class Trajectory:
    investigation: str
    transitions: list
    decision_log: list            # raw decision_log[] (provenance: why each action was allowed)
    coverage: Coverage
    cycle_state: dict

    def to_dict(self) -> dict:
        return {
            "investigation": self.investigation,
            "transitions": [t.to_dict() for t in self.transitions],
            "decision_log": self.decision_log,
            "coverage": self.coverage.to_dict(),
            "cycle_summary": self.cycle_summary(),
        }

    def to_json(self, *, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), indent=indent, default=str)

    def causal_dag(self) -> dict:
        """{action_id: [depends_on ids]} — the lineage DAG over consequential actions."""
        return {t.action_id: list(t.depends_on) for t in self.transitions}

    def by_status(self) -> dict:
        out: dict = {}
        for t in self.transitions:
            out[t.execution_status] = out.get(t.execution_status, 0) + 1
        return out

    def by_kind(self) -> dict:
        out: dict = {}
        for t in self.transitions:
            out[t.kind] = out.get(t.kind, 0) + 1
        return out

    def cycle_summary(self) -> dict:
        cycles = sorted({t.cycle_index for t in self.transitions})
        return {
            "n_transitions": len(self.transitions),
            "n_cycles": len(cycles),
            "cycles": cycles,
            "by_status": self.by_status(),
            "by_kind": self.by_kind(),
            "closure_states": (self.cycle_state or {}).get("closure_states"),
            "next_action": (self.cycle_state or {}).get("next_action"),
        }


def _read_ledger_ordered(path: Path) -> list[dict]:
    """Read the action ledger preserving append order (the engine's dict reader loses it).

    Same torn-last-line tolerance as discover.campaign._load_ledger: a crash mid-append leaves
    at worst a partial final line, which is skipped. De-duplicates by id, keeping first order.
    The one ledger (commit_ledger.jsonl) also holds advance_cycle's run-effect receipts (keyed
    tx:…, no ``kind``); they are not actions, so rows without a ``kind`` are skipped here.
    """
    recs: list[dict] = []
    seen: set = set()
    if not path.exists():
        return recs
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            r = json.loads(line)
            rid = r["id"]
        except (ValueError, KeyError):
            continue
        if "kind" not in r:
            continue  # a run-effect receipt, not a campaign action — skip
        if rid in seen:
            continue
        seen.add(rid)
        recs.append(r)
    return recs


def reconstruct_trajectory(investigation_dir: str | Path) -> Trajectory:
    """Assemble a Trajectory for one investigation from its recorded artifacts.

    ``investigation_dir`` holds ``investigation.yaml`` and (if it has run) the action ledger —
    ``commit_ledger.jsonl`` (the one ledger), or ``campaign_ledger.jsonl`` for a pre-co-location
    investigation. Never raises on missing telemetry — absence is reported in ``coverage``.
    """
    d = Path(investigation_dir)
    inv_yaml = d / "investigation.yaml"
    ledger_path = d / "commit_ledger.jsonl"
    if not ledger_path.exists():
        ledger_path = d / "campaign_ledger.jsonl"   # pre-co-location fallback

    missing: list[str] = []
    inv = _load_yaml(inv_yaml) if inv_yaml.exists() else None
    if inv is None:
        missing.append("investigation.yaml")
        inv = {}
    decision_log = list(inv.get("decision_log") or [])
    captures = list(inv.get("agent_captures") or [])
    cycle_state = dict(inv.get("cycle_state") or {})

    raw = _read_ledger_ordered(ledger_path)
    if not ledger_path.exists():
        missing.append("action ledger (commit_ledger.jsonl)")

    # Causal order: (cycle_index, original append index). append index breaks ties stably.
    indexed = list(enumerate(raw))
    indexed.sort(key=lambda it: (_safe_int(it[1].get("cycle_index")), it[0]))

    transitions: list[Transition] = []
    produced_ids: set = set()
    for seq, (_, r) in enumerate(indexed):
        transitions.append(Transition(
            seq=seq,
            action_id=r.get("id", f"act:{seq}"),
            kind=r.get("kind", "unknown"),
            target=r.get("target"),
            cycle_index=_safe_int(r.get("cycle_index")),
            policy_decision=r.get("policy_decision"),
            execution_status=r.get("execution_status"),
            input_hash=r.get("input_hash"),
            depends_on=list(r.get("depends_on") or []),
            artifacts=list(r.get("artifacts") or []),
            detail=r.get("detail"),
        ))
        produced_ids.add(r.get("id"))
        produced_ids.update(r.get("artifacts") or [])

    # Lineage gaps: a depends_on id that nothing in this ledger produced (broken/foreign lineage).
    lineage_gaps = sorted({
        dep for t in transitions for dep in t.depends_on if dep not in produced_ids
    })

    coverage = Coverage(
        has_ledger=ledger_path.exists(),
        has_investigation_yaml=inv_yaml.exists(),
        has_decision_log=bool(decision_log),
        has_cycle_state=bool(cycle_state),
        n_actions=len(transitions),
        n_decisions=len(decision_log),
        n_captures=len(captures),
        missing=missing,
        lineage_gaps=lineage_gaps,
    )

    slug = inv.get("slug") or inv.get("id") or d.name
    return Trajectory(
        investigation=str(slug),
        transitions=transitions,
        decision_log=decision_log,
        coverage=coverage,
        cycle_state=cycle_state,
    )


def _safe_int(v) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return -1
