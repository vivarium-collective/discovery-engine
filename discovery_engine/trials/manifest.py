"""Trial manifest — load and audit a paired-trial readiness record.

The readiness record (``readiness_record.yaml``, Field Protocol §3) is the trial-level
manifest: the frozen engine baseline, resource/holdout commitments, scoring contract,
evaluation mode, and recorded leakage risks. This module loads it and runs preflight
audits the analyst layer owns:

- ``audit_provenance`` — verify the recorded engine package version actually matches the
  pinned commit (catches the stale-checkout mislabel that TRACE-001 found before any run).
- ``readiness`` — which PENDING commitments still block which trial phase.

Pure/observation-only: reads the manifest and (for provenance) the git metadata of the
pinned commit. Never writes the manifest.
"""
from __future__ import annotations

import dataclasses
import re
import subprocess
from pathlib import Path
from typing import Callable

try:  # reuse the engine's yaml loader when importable; fall back to PyYAML otherwise
    from discovery_engine.study.io import load_yaml as _load_yaml  # type: ignore
except Exception:  # pragma: no cover - fallback path
    import yaml as _yaml

    def _load_yaml(path):  # type: ignore
        p = Path(path)
        if not p.exists():
            return None
        return _yaml.safe_load(p.read_text(encoding="utf-8"))


# PENDING sentinels the operator fills as prep completes, mapped to the phase they gate.
_PENDING = {"PENDING", "pending", "", None}
_PHASE_GATES = {
    "visible_resources_hash": "1 (fixed baseline) — resources must be frozen + hashed",
    "scoring_contract": "4 (evaluate) — scorer version must be frozen",
    "holdout_commitment": "4 (evaluate) — predictive holdout must be sealed",
    "resource_review": "1 (fixed baseline) — must read 'pass' (no held-out answers visible)",
}


@dataclasses.dataclass
class TrialManifest:
    """A loaded readiness record. Unknown keys are preserved in ``extra``."""
    challenge_id: str | None
    engine_baseline: str | None          # the frozen engine commit (full sha)
    engine_map_version: str | None       # cycle-map / design version
    engine_pkg_version: str | None       # python package version AT the frozen commit
    visible_resources_hash: str | None
    holdout_commitment: str | None
    scoring_contract: str | None
    resource_review: str | None
    evaluation_mode: str | None
    known_leakage_risks: list
    prepared_at: str | None
    roles: dict
    path: Path | None = None
    extra: dict = dataclasses.field(default_factory=dict)

    _KNOWN = {
        "challenge_id", "engine_baseline", "engine_map_version", "engine_pkg_version",
        "visible_resources_hash", "holdout_commitment", "scoring_contract",
        "resource_review", "evaluation_mode", "known_leakage_risks", "prepared_at", "roles",
    }

    @classmethod
    def from_dict(cls, d: dict, *, path: Path | None = None) -> "TrialManifest":
        d = dict(d or {})
        extra = {k: v for k, v in d.items() if k not in cls._KNOWN}
        return cls(
            challenge_id=d.get("challenge_id"),
            engine_baseline=d.get("engine_baseline"),
            engine_map_version=d.get("engine_map_version"),
            engine_pkg_version=_as_str(d.get("engine_pkg_version")),
            visible_resources_hash=d.get("visible_resources_hash"),
            holdout_commitment=d.get("holdout_commitment"),
            scoring_contract=d.get("scoring_contract"),
            resource_review=d.get("resource_review"),
            evaluation_mode=d.get("evaluation_mode"),
            known_leakage_risks=list(d.get("known_leakage_risks") or []),
            prepared_at=d.get("prepared_at"),
            roles=dict(d.get("roles") or {}),
            path=Path(path) if path else None,
            extra=extra,
        )

    def pending(self) -> list[str]:
        """Commitment fields still unfilled (block a phase until set)."""
        return [f for f in _PHASE_GATES if _is_pending(getattr(self, f))]


def _as_str(v) -> str | None:
    return None if v is None else str(v).strip()


def _is_pending(v) -> bool:
    return v in _PENDING or (isinstance(v, str) and v.strip() in _PENDING)


def load_trial_manifest(path: str | Path) -> TrialManifest:
    """Load a readiness_record.yaml into a TrialManifest. Raises FileNotFoundError if absent."""
    p = Path(path)
    if p.is_dir():
        p = p / "readiness_record.yaml"
    if not p.exists():
        raise FileNotFoundError(f"no trial manifest at {p}")
    data = _load_yaml(p) or {}
    return TrialManifest.from_dict(data, path=p)


# --- provenance audit --------------------------------------------------------

@dataclasses.dataclass
class ProvenanceAudit:
    ok: bool
    findings: list[str]          # human-readable problems (empty when ok)
    recorded_pkg: str | None
    actual_pkg: str | None
    engine_commit: str | None

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)


def _git_version_at_commit(repo_dir: str | Path, commit: str) -> str | None:
    """Return the package version in pyproject.toml AT a commit, via git (None if unresolved)."""
    try:
        out = subprocess.run(
            ["git", "-C", str(repo_dir), "show", f"{commit}:pyproject.toml"],
            capture_output=True, text=True, timeout=20,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if out.returncode != 0:
        return None
    m = re.search(r'(?m)^\s*version\s*=\s*["\']([^"\']+)["\']', out.stdout)
    return m.group(1) if m else None


def audit_engine_runtime(dunder_version: str | None, dist_version: str | None) -> list[str]:
    """Check that the installed engine's ``discovery_engine.__version__`` matches its
    distribution version. A mismatch is a packaging bug (INC-001): the runtime self-reports a
    different version than the package, so any run manifest stamping ``__version__`` mislabels
    the engine. Pure (both values injected) for testability.
    """
    d, p = _as_str(dunder_version), _as_str(dist_version)
    if d and p and d != p:
        return [f"engine runtime skew: discovery_engine.__version__={d!r} but distribution "
                f"version is {p!r} — the hardcoded dunder was not bumped with the package "
                "(see INC-001); a run manifest stamping __version__ will mislabel the engine"]
    return []


def audit_workspace_provenance(
    workspace_yaml: str | Path, engine_version: str | None
) -> list[str]:
    """Contract (verified against engine source): a scaffolded ``workspace.yaml``'s
    ``plugin_version`` must equal the engine's ``discovery_engine.__version__`` —
    ``integration/scaffold.py::_plugin_version()`` derives it from ``__version__`` and its
    docstring says it "replaces template-init.sh's hardcoded constant".

    A divergence means the workspace was scaffolded via a path that BYPASSED that derivation
    (INC-002: viva-template ``template/template-init.sh`` hardcodes ``PLUGIN_VERSION``), so the
    workspace self-reports a stale plugin version. ``engine_version`` is the authoritative
    engine version to check against (the runtime ``__version__``; post-INC-001 the dist version).
    """
    p = Path(workspace_yaml)
    if p.is_dir():
        p = p / "workspace.yaml"
    if not p.exists():
        return []  # no scaffolded workspace to check (e.g. pre-instantiation)
    data = _load_yaml(p) or {}
    plugin = _as_str(data.get("plugin_version"))
    eng = _as_str(engine_version)
    if plugin and eng and plugin != eng:
        return [f"workspace plugin_version skew: workspace.yaml plugin_version={plugin!r} but "
                f"engine version is {eng!r} — the workspace was scaffolded via a path that "
                "bypassed scaffold.py::_plugin_version() (see INC-002); plugin_version is "
                "contracted to track discovery_engine.__version__"]
    return []


def audit_provenance(
    manifest: TrialManifest,
    repo_dir: str | Path,
    *,
    version_at_commit: Callable[[str | Path, str], str | None] = _git_version_at_commit,
    dunder_version: str | None = None,
    dist_version: str | None = None,
    workspace_yaml: str | Path | None = None,
) -> ProvenanceAudit:
    """Verify the manifest's recorded engine_pkg_version matches the pinned commit.

    This is the standing form of TRACE-001: it fails closed when a trial manifest attributes
    the baseline to a version that is not the version of the pinned commit (the classic
    stale-checkout mislabel). ``version_at_commit`` is injectable for testing.
    """
    findings: list[str] = []
    commit = manifest.engine_baseline
    recorded = manifest.engine_pkg_version
    actual = None

    if not commit:
        findings.append("manifest has no engine_baseline commit; cannot attribute a baseline")
        return ProvenanceAudit(False, findings, recorded, None, commit)

    actual = version_at_commit(repo_dir, commit)
    if actual is None:
        findings.append(
            f"could not resolve pyproject version at commit {commit[:12]} in {repo_dir} "
            "(commit not fetched, or not a repo) — cannot verify provenance")
    elif recorded is None:
        findings.append(
            f"manifest records no engine_pkg_version; commit {commit[:12]} is {actual}")
    elif _as_str(recorded) != _as_str(actual):
        findings.append(
            f"version mismatch: manifest records engine_pkg_version={recorded!r} but commit "
            f"{commit[:12]} is {actual!r} — the recorded version likely came from a stale "
            "checkout, not the pinned commit (see TRACE-001)")

    # runtime packaging integrity (INC-001): installed __version__ vs distribution version
    findings += audit_engine_runtime(dunder_version, dist_version)

    # workspace template provenance (INC-002): scaffolded plugin_version vs engine __version__
    if workspace_yaml is not None:
        findings += audit_workspace_provenance(workspace_yaml, dunder_version or dist_version)

    return ProvenanceAudit(
        ok=not findings, findings=findings,
        recorded_pkg=_as_str(recorded), actual_pkg=_as_str(actual), engine_commit=commit)
