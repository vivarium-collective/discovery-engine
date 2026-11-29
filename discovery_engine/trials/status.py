"""Trial status — a trial-wide operator rollup.

`discover status` reports ONE investigation. The analyst needs the whole trial: the frozen
baseline + provenance audit, which readiness commitments still gate which phase, the
investigator workspace's investigations (trajectory coverage each), and the open
instrumentation trail (traces) + engine incidents (developer/issues).

Observation-only: reads the trial tree and the engine repo's git metadata; writes nothing.
This is the "First report to the human operator" the Agent-3 brief requires, with observed
facts kept separate from gaps and recommendations.
"""
from __future__ import annotations

import dataclasses
from pathlib import Path

from discovery_engine.trials.manifest import (
    ProvenanceAudit,
    TrialManifest,
    audit_provenance,
    load_trial_manifest,
)
from discovery_engine.trials.trajectory import Trajectory, reconstruct_trajectory


@dataclasses.dataclass
class InvestigationStatus:
    slug: str
    path: str
    n_transitions: int
    n_cycles: int
    closure_states: list | None
    coverage_missing: list
    lineage_gaps: list

    @classmethod
    def from_trajectory(cls, t: Trajectory, path: Path) -> "InvestigationStatus":
        cs = t.cycle_summary()
        return cls(
            slug=t.investigation, path=str(path),
            n_transitions=cs["n_transitions"], n_cycles=cs["n_cycles"],
            closure_states=cs["closure_states"],
            coverage_missing=t.coverage.missing, lineage_gaps=t.coverage.lineage_gaps,
        )


@dataclasses.dataclass
class TrialStatus:
    trial_root: str
    manifest: TrialManifest
    provenance: ProvenanceAudit
    pending_commitments: list          # readiness fields still blocking a phase
    investigator_started: bool
    investigations: list               # list[InvestigationStatus]
    traces: list                       # exchange/traces/*.md
    incidents: list                    # developer/issues/*
    advisories: list                   # analyst-level warnings (facts → attention)

    def to_dict(self) -> dict:
        return {
            "trial_root": self.trial_root,
            "challenge_id": self.manifest.challenge_id,
            "engine_baseline": self.manifest.engine_baseline,
            "engine_pkg_version": self.manifest.engine_pkg_version,
            "evaluation_mode": self.manifest.evaluation_mode,
            "provenance_ok": self.provenance.ok,
            "provenance_findings": self.provenance.findings,
            "pending_commitments": self.pending_commitments,
            "investigator_started": self.investigator_started,
            "investigations": [dataclasses.asdict(i) for i in self.investigations],
            "traces": self.traces,
            "incidents": self.incidents,
            "advisories": self.advisories,
        }

    def render(self) -> str:
        m = self.manifest
        L = [
            f"TRIAL STATUS — {m.challenge_id or '(no id)'}",
            f"  trial_root        : {self.trial_root}",
            f"  engine baseline   : {(m.engine_baseline or '?')[:12]}  pkg={m.engine_pkg_version}  map={m.engine_map_version}",
            f"  evaluation_mode   : {m.evaluation_mode}",
            f"  provenance audit  : {'OK' if self.provenance.ok else 'FAIL'}",
        ]
        for f in self.provenance.findings:
            L.append(f"      ! {f}")
        L.append(f"  pending (gates)   : {', '.join(self.pending_commitments) or 'none'}")
        L.append(f"  investigator      : {'started' if self.investigator_started else 'NOT started (pre-instantiation)'}")
        L.append(f"  investigations    : {len(self.investigations)}")
        for i in self.investigations:
            miss = f" missing={i.coverage_missing}" if i.coverage_missing else ""
            gaps = f" lineage_gaps={i.lineage_gaps}" if i.lineage_gaps else ""
            L.append(f"      - {i.slug}: {i.n_transitions} transitions / {i.n_cycles} cycles"
                     f" closure={i.closure_states}{miss}{gaps}")
        L.append(f"  traces logged     : {len(self.traces)}  {self.traces}")
        L.append(f"  engine incidents  : {len(self.incidents)}  {self.incidents}")
        if self.advisories:
            L.append("  ADVISORIES (facts needing attention):")
            for a in self.advisories:
                L.append(f"      * {a}")
        return "\n".join(L)


def _list_names(d: Path, pattern: str = "*") -> list:
    return sorted(p.name for p in d.glob(pattern)) if d.is_dir() else []


def trial_status(trial_root: str | Path, *, engine_repo: str | Path | None = None) -> TrialStatus:
    """Assemble the trial-wide status rollup.

    ``engine_repo`` is the discovery-engine checkout whose git history is used to verify the
    pinned-commit provenance (defaults to this package's own repo).
    """
    root = Path(trial_root)
    manifest = load_trial_manifest(root)  # raises if no readiness_record.yaml

    repo = Path(engine_repo) if engine_repo else Path(__file__).resolve().parents[2]
    provenance = audit_provenance(manifest, repo)

    # investigator workspace: investigations/<slug>/ once it exists
    inv_root = root / "investigator"
    inv_dirs: list[Path] = []
    if inv_root.is_dir():
        for sub in ("investigations", "."):
            base = inv_root / sub if sub != "." else inv_root
            if base.is_dir():
                inv_dirs += [p for p in base.iterdir()
                             if p.is_dir() and (p / "investigation.yaml").exists()]
    inv_dirs = sorted(set(inv_dirs))
    investigator_started = bool(inv_dirs)

    investigations = [
        InvestigationStatus.from_trajectory(reconstruct_trajectory(p), p) for p in inv_dirs
    ]

    traces = _list_names(root / "exchange" / "traces", "*.md")
    incidents = _list_names(root / "developer" / "issues", "*")

    advisories: list[str] = []
    if not provenance.ok:
        advisories += provenance.findings
    if manifest.pending():
        advisories.append(
            f"readiness commitments still PENDING: {manifest.pending()} — "
            "a fixed-baseline / evaluation phase cannot start until these are frozen")
    # surface recorded leakage risks as standing advisories (not failures)
    for risk in manifest.known_leakage_risks:
        advisories.append(f"leakage-risk on record: {str(risk)[:120]}")
    for inv in investigations:
        if inv.lineage_gaps:
            advisories.append(f"{inv.slug}: broken lineage (depends_on not produced): {inv.lineage_gaps}")

    return TrialStatus(
        trial_root=str(root), manifest=manifest, provenance=provenance,
        pending_commitments=manifest.pending(), investigator_started=investigator_started,
        investigations=investigations, traces=traces, incidents=incidents,
        advisories=advisories,
    )
