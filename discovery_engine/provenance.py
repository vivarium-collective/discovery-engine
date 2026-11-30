"""Executable provenance (A1.5).

The ACTUAL identity of the running ``discovery_engine`` — not a nominal pin — so
a run manifest records what really executed, and a launch-time check can flag (or
refuse) a run made against a **wrong, dirty, or stale** import. The motivating
failure is the editable-install leakage: a ``.venv`` whose editable install
resolves ``discovery_engine`` to a *stale canonical checkout* instead of the
intended tree, so a run is graded by code nobody thinks is running
(TRACE-001/002/007/008/009).

General-purpose and stdlib-only: it records the real version, import path,
interpreter, and — when imported from a source checkout — the git commit + dirty
flag, and compares them against an *optional* expected pin.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path


def _run_git(root: Path, *args: str) -> "str | None":
    try:
        out = subprocess.run(
            ["git", "-C", str(root), *args],
            capture_output=True, text=True, timeout=3,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip() if out.returncode == 0 else None


def _git_identity(pkg_dir: Path) -> dict:
    """``commit`` / ``short_commit`` / ``dirty`` / ``branch`` of the git working
    tree the package was imported from, or ``{}`` when it is not a checkout
    (an installed wheel)."""
    root = _run_git(pkg_dir, "rev-parse", "--show-toplevel")
    if not root:
        return {}
    ident: dict = {"git_root": root}
    commit = _run_git(Path(root), "rev-parse", "HEAD")
    if commit:
        ident["commit"] = commit
        ident["short_commit"] = commit[:12]
    status = _run_git(Path(root), "status", "--porcelain")
    if status is not None:
        ident["dirty"] = bool(status.strip())
    branch = _run_git(Path(root), "rev-parse", "--abbrev-ref", "HEAD")
    if branch:
        ident["branch"] = branch
    return ident


def execution_identity() -> dict:
    """The REAL executing identity of ``discovery_engine`` for the run manifest.

    Records the dist-metadata ``version``, the ``import_path`` it was actually
    loaded from, the ``python`` interpreter, whether it came from a source
    ``checkout`` or an ``installed`` wheel, and — for a checkout — the git
    ``commit`` + ``dirty`` flag. A reader can tell a stale/dirty import from the
    nominal pin because this is what ran, not what was requested.
    """
    import discovery_engine
    from discovery_engine import __version__

    pkg_dir = Path(discovery_engine.__file__).resolve().parent
    ident = {
        "package": "discovery_engine",
        "version": __version__,
        "import_path": str(pkg_dir),
        "python": sys.executable,
        "source": "installed",
    }
    git = _git_identity(pkg_dir)
    if git:
        ident["source"] = "checkout"
        ident.update(git)
    return ident


def verify_execution(
    *,
    expected_version: "str | None" = None,
    expected_commit: "str | None" = None,
    allow_dirty: bool = False,
) -> list[str]:
    """Return a list of provenance ISSUES (empty list = clean launch).

    Flags a **dirty** working tree (unless ``allow_dirty``), a **version**
    mismatch against ``expected_version``, and a **commit** mismatch against
    ``expected_commit`` (prefix match either way, so a short or full SHA both
    work). Checks whose expectation is omitted are skipped — the identity is
    recorded regardless. The identity itself is available via
    :func:`execution_identity`.
    """
    ident = execution_identity()
    issues: list[str] = []
    if not allow_dirty and ident.get("dirty"):
        issues.append(
            f"dirty working tree at {ident.get('git_root', ident['import_path'])} — "
            f"uncommitted changes in the executing discovery_engine"
        )
    if expected_version and ident.get("version") != expected_version:
        issues.append(
            f"version mismatch: running {ident.get('version')!r}, expected {expected_version!r}"
        )
    if expected_commit:
        actual = ident.get("commit") or ""
        if not actual or not (actual.startswith(expected_commit) or expected_commit.startswith(actual)):
            issues.append(
                f"commit mismatch: running {ident.get('short_commit') or '(no git)'}, "
                f"expected {expected_commit[:12]} — possible stale/wrong import "
                f"(import_path={ident['import_path']})"
            )
    return issues
