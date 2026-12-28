"""adopted_runs.py — the committed ``adopted-remote-run`` evidence record (issue #90).

A run measured on another host (e.g. the Mac mini) and committed to the workspace
as ``results/*.json`` has no local ``runs.db`` (run stores are gitignored —
regenerable, non-portable). Writing that gitignored store's path into the
*committed* ``study.yaml`` produces a dangling path that exists in no other
checkout — *less* honest, not more.

This module blesses a portable committed shape: an 8-field provenance stamp on
``runs[].provenance`` that points at the **committed artifact** (openable by
anyone) instead of a local store path::

    runs:
      - name: colonies-glucose
        provenance:
          method: adopted-remote-run
          origin_host: dt-0924408
          remote_run_id: <id>
          source_artifact: results/colonies-glucose.json   # committed, relative to study dir
          source_sha256: <hex>
          measured_at: 2026-11-10T12:00:00Z    # when the remote host measured
          adopted_at:  2026-11-18T09:00:00Z    # when it entered the record (≠ measured_at)
          series_reconstructable: true          # honesty flag — a series can be rebuilt
          registered_run_of_record: false       # honesty flag — never a run-of-record

**Honesty guards (``validate_adopted_run``):** all fields present, the committed
artifact exists and its sha256 matches the stamp, ``registered_run_of_record`` is
``false``, and — the hard guard — a stamp claiming ``series_reconstructable: true``
must point at an artifact that actually carries a reconstructable series. A bare
end-scalar can never be adopted; it stays prose-only.

Pure + read-only except :func:`sha256_of_file` / :func:`artifact_has_series`,
which read the committed artifact. Writing the stamp into ``study.yaml`` is the
CLI verb's job (``discover adopt-remote-run``), not this module's.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ADOPTED_METHOD = "adopted-remote-run"

#: The 8 provenance fields a committed adopted-remote-run stamp must carry.
REQUIRED_PROVENANCE_FIELDS: tuple[str, ...] = (
    "method",
    "origin_host",
    "remote_run_id",
    "source_artifact",
    "source_sha256",
    "measured_at",
    "adopted_at",
    "series_reconstructable",
    "registered_run_of_record",
)


def _provenance(run: dict) -> dict:
    prov = run.get("provenance") if isinstance(run, dict) else None
    return prov if isinstance(prov, dict) else {}


def is_adopted_remote_run(run: dict) -> bool:
    """True when ``run.provenance.method == 'adopted-remote-run'``."""
    return _provenance(run).get("method") == ADOPTED_METHOD


def sha256_of_file(path: str | Path) -> str:
    """Hex sha256 of the file at *path*. Raises if it does not exist."""
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _has_numeric_series(obj: Any, *, min_len: int = 2) -> bool:
    """True when *obj* contains, anywhere, a list of ≥ ``min_len`` numbers.

    The bare-scalar guard: a committed artifact is series-reconstructable only
    when it holds an actual sequence of measurements, not a single end-scalar.
    """
    if isinstance(obj, list):
        nums = [x for x in obj if isinstance(x, (int, float)) and not isinstance(x, bool)]
        if len(nums) >= min_len:
            return True
        return any(_has_numeric_series(x, min_len=min_len) for x in obj)
    if isinstance(obj, dict):
        return any(_has_numeric_series(v, min_len=min_len) for v in obj.values())
    return False


def artifact_has_series(path: str | Path) -> bool:
    """True when the committed JSON artifact carries a reconstructable series.

    A non-JSON or unreadable artifact, or one that is only scalars, returns
    ``False`` — it cannot back ``series_reconstructable: true``.
    """
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return _has_numeric_series(data)


def _resolve_artifact(source_artifact: str, study_dir: str | Path) -> Path:
    """Resolve the committed artifact path (relative to the study dir, then cwd)."""
    p = Path(source_artifact)
    if p.is_absolute():
        return p
    candidate = Path(study_dir) / p
    return candidate if candidate.exists() else p


def build_adopted_provenance(
    *,
    source_artifact: str,
    study_dir: str | Path,
    origin_host: str,
    remote_run_id: str,
    measured_at: str,
    series_reconstructable: bool | None = None,
    adopted_at: str | None = None,
) -> dict:
    """Assemble an adopted-remote-run provenance stamp for a committed artifact.

    Computes ``source_sha256`` from the committed file and stamps ``adopted_at``
    (now, UTC) when not given. ``series_reconstructable`` is auto-detected from
    the artifact when not passed. ``registered_run_of_record`` is always ``false``.
    Raises ``FileNotFoundError`` if the committed artifact is missing.
    """
    art = _resolve_artifact(source_artifact, study_dir)
    if not art.exists():
        raise FileNotFoundError(f"committed artifact not found: {source_artifact}")
    if series_reconstructable is None:
        series_reconstructable = artifact_has_series(art)
    if adopted_at is None:
        adopted_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    return {
        "method": ADOPTED_METHOD,
        "origin_host": origin_host,
        "remote_run_id": remote_run_id,
        "source_artifact": source_artifact,
        "source_sha256": sha256_of_file(art),
        "measured_at": measured_at,
        "adopted_at": adopted_at,
        "series_reconstructable": bool(series_reconstructable),
        "registered_run_of_record": False,
    }


def validate_adopted_run(run: dict, study_dir: str | Path) -> list[str]:
    """Return a list of honesty issues with an adopted-remote-run ``run`` (empty = clean).

    Checks: all 8 fields present; ``registered_run_of_record`` is ``false``; the
    committed artifact exists and its sha256 matches the stamp; and the hard
    bare-scalar guard — ``series_reconstructable: true`` requires an artifact that
    actually carries a reconstructable series.
    """
    issues: list[str] = []
    if not is_adopted_remote_run(run):
        return issues  # not our shape; nothing to validate
    prov = _provenance(run)

    missing = [k for k in REQUIRED_PROVENANCE_FIELDS if k not in prov]
    if missing:
        issues.append(f"missing provenance fields: {', '.join(missing)}")

    if prov.get("registered_run_of_record") is not False:
        issues.append("registered_run_of_record must be false for an adopted run")

    source_artifact = prov.get("source_artifact")
    if not isinstance(source_artifact, str) or not source_artifact:
        issues.append("source_artifact is required and must be a committed path")
        return issues  # can't check the file without a path

    art = _resolve_artifact(source_artifact, study_dir)
    if not art.exists():
        issues.append(f"source_artifact does not exist in this checkout: {source_artifact}")
        return issues  # dangling path — the very thing this record exists to avoid

    stamped = prov.get("source_sha256")
    if isinstance(stamped, str) and stamped:
        actual = sha256_of_file(art)
        if actual != stamped:
            issues.append(
                f"source_sha256 mismatch: stamp {stamped[:12]}… ≠ file {actual[:12]}…"
            )

    if prov.get("series_reconstructable") is True and not artifact_has_series(art):
        issues.append(
            "series_reconstructable: true but the artifact carries no reconstructable "
            "series (bare scalar) — a bare end-scalar cannot be adopted"
        )
    return issues


def write_adopted_run(
    study_yaml: str | Path, run_name: str, provenance: dict, *, create_missing: bool = True
) -> bool:
    """Write *provenance* onto ``runs[run_name].provenance`` in *study_yaml*.

    Uses a ruamel round-trip so comments and formatting on the rest of the file
    are preserved. Creates the run entry if absent (when *create_missing*).
    Returns ``True`` when written, ``False`` when the run was absent and
    *create_missing* is false.
    """
    from io import StringIO

    from discovery_engine.study import io as study_io

    study_yaml = Path(study_yaml)
    ryaml = study_io._roundtrip_yaml()
    rt = ryaml.load(study_yaml.read_text(encoding="utf-8"))
    if rt is None:
        rt = {}
    runs = rt.get("runs")
    if not isinstance(runs, list):
        runs = []
        rt["runs"] = runs
    target = next(
        (r for r in runs if isinstance(r, dict) and r.get("name") == run_name), None
    )
    if target is None:
        if not create_missing:
            return False
        target = {"name": run_name}
        runs.append(target)
    target["provenance"] = provenance
    buf = StringIO()
    ryaml.dump(rt, buf)
    study_io.atomic_write(study_yaml, buf.getvalue())
    return True
