"""The storage seam the discovery cycle reads its inputs (and, later, writes its
outputs) through.

The engine's cycle inputs — the investigation + member study specs and each study's
registered runs — are loaded straight off the local filesystem today. This module
puts one interface, :class:`Store`, in front of those primitives so an alternative
backend (a remote object store, an in-memory test double, a cached layer) can supply
them without the cycle code knowing. :class:`LocalStore` is the filesystem
implementation and the engine default, so every existing caller is unchanged: a
function that takes ``store: Store | None = None`` falls back to :func:`default_store`.

Paths are logical keys the store interprets — ``LocalStore`` treats them as
filesystem paths; a different backend may map them to object keys. This first slice
covers the READ path (``load_cycle_inputs`` / ``_load_runs_by_study``); the write
path (``apply_result``) routes through the same seam in a follow-up.
"""
from __future__ import annotations

from pathlib import Path
from typing import Protocol, runtime_checkable


@runtime_checkable
class Store(Protocol):
    """The read surface the discovery cycle needs from its backing storage."""

    def exists(self, path: Path | str) -> bool:
        """Whether a logical key is present."""
        ...

    def read_yaml(self, path: Path | str) -> dict:
        """Parse the YAML at ``path`` into a dict (``{}`` when absent/empty)."""
        ...

    def read_yaml_mapping(self, path: Path | str) -> dict:
        """Parse the YAML at ``path``, guaranteeing a mapping result."""
        ...

    def list_runs(self, db_path: Path | str) -> list:
        """The registered runs recorded in a study's ``runs.db``."""
        ...

    def runs_from_runlog(self, runlog_path: Path | str, slugs: set[str]) -> dict:
        """``{slug: [runs]}`` for ``slugs`` from the workspace-wide run log."""
        ...

    def read_text(self, path: Path | str) -> str:
        """The raw text at ``path`` (for the comment-preserving YAML round-trip)."""
        ...

    def atomic_write(self, path: Path | str, text: str) -> None:
        """Write ``text`` to ``path`` atomically (tmp-file + rename)."""
        ...


class LocalStore:
    """:class:`Store` backed by the local filesystem — the engine's default.

    A thin delegation layer over the existing ``study.io`` / ``run_registry``
    primitives, so routing a call through the seam is behaviour-preserving.
    """

    def exists(self, path: Path | str) -> bool:
        return Path(path).exists()

    def read_yaml(self, path: Path | str) -> dict:
        from discovery_engine.study.io import load_yaml
        return load_yaml(path)

    def read_yaml_mapping(self, path: Path | str) -> dict:
        from discovery_engine.study.io import load_yaml_mapping
        return load_yaml_mapping(path)

    def list_runs(self, db_path: Path | str) -> list:
        from discovery_engine.study import run_registry as _rr
        return _rr.list_runs(db_path)

    def runs_from_runlog(self, runlog_path: Path | str, slugs: set[str]) -> dict:
        from discovery_engine.study import run_registry as _rr
        return _rr.runs_by_study_from_runlog(runlog_path, slugs)

    def read_text(self, path: Path | str) -> str:
        return Path(path).read_text(encoding="utf-8")

    def atomic_write(self, path: Path | str, text: str) -> None:
        from discovery_engine.study.io import atomic_write
        atomic_write(path, text)


class CapturingStore:
    """A :class:`Store` overlay that CAPTURES writes in memory instead of mutating the base store.

    An apply can thus be run as a dry-run: the handler's writes land in :attr:`writes` (a logical
    key → text map, in write order), its proposed diff is validated BEFORE any real mutation, and
    then the change is materialized by replaying the captured writes to the base store. Reads see
    captured writes first and fall through to the base, so a handler reads back what it just wrote.
    (Blueprint Increment 5, Step 3 — validate-before-mutate + replayable materialize.)"""

    def __init__(self, base: Store):
        self.base = base
        self.writes: dict[str, str] = {}

    def atomic_write(self, path: Path | str, text: str) -> None:
        self.writes[str(path)] = text                    # captured, NOT written to the base

    def read_text(self, path: Path | str) -> str:
        key = str(path)
        return self.writes[key] if key in self.writes else self.base.read_text(path)

    def exists(self, path: Path | str) -> bool:
        return str(path) in self.writes or self.base.exists(path)

    def read_yaml(self, path: Path | str) -> dict:
        key = str(path)
        if key in self.writes:
            import yaml
            return yaml.safe_load(self.writes[key]) or {}
        return self.base.read_yaml(path)

    def read_yaml_mapping(self, path: Path | str) -> dict:
        key = str(path)
        if key in self.writes:
            return self.read_yaml(path)
        return self.base.read_yaml_mapping(path)

    def list_runs(self, db_path: Path | str) -> list:
        return self.base.list_runs(db_path)

    def runs_from_runlog(self, runlog_path: Path | str, slugs: set[str]) -> dict:
        return self.base.runs_from_runlog(runlog_path, slugs)

    def materialize(self, target: "Store | None" = None) -> list[str]:
        """Replay the captured writes to ``target`` (the base store by default), in write order.
        Returns the logical keys written. Idempotent given the same captured set."""
        dest = target or self.base
        for key, text in self.writes.items():
            dest.atomic_write(key, text)
        return list(self.writes)


_DEFAULT_STORE = LocalStore()


def default_store() -> Store:
    """The process-wide default store (filesystem-backed)."""
    return _DEFAULT_STORE
