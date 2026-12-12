"""#282: lint_workspace_report(investigation=<slug>) scopes the lint to one
investigation's member studies (nested investigations/<inv>/studies/* plus flat
studies whose `investigation:` back-reference names it) and runs the
investigation-level checks on that one investigation.yaml — not the whole
workspace.
"""
from __future__ import annotations

from pathlib import Path

from discovery_engine.reporting.linter import lint_workspace_report
from discovery_engine.reporting.linter.context import (
    _investigation_member_study_dirs,
    _iter_investigation_member_study_specs,
)


def _write(p: Path, text: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def _ws(tmp_path: Path) -> Path:
    ws = tmp_path / "ws"
    _write(ws / "workspace.yaml",
           "schema_version: 2\nname: ws\ncreated: \"2026-12-12\"\n"
           "plugin_version: 0.6.1\npackage_path: pkg\n")
    # investigation inv-a: two NESTED member studies
    _write(ws / "investigations/inv-a/investigation.yaml", "name: inv-a\n")
    _write(ws / "investigations/inv-a/studies/a1/study.yaml", "name: a1\n")
    _write(ws / "investigations/inv-a/studies/a2/study.yaml", "name: a2\n")
    # a FLAT study that back-refs inv-a — also a member
    _write(ws / "studies/a3-flat/study.yaml", "name: a3-flat\ninvestigation: inv-a\n")
    # investigation inv-b: its own nested study (must NOT appear when scoped to inv-a)
    _write(ws / "investigations/inv-b/investigation.yaml", "name: inv-b\n")
    _write(ws / "investigations/inv-b/studies/b1/study.yaml", "name: b1\n")
    # an unrelated flat study with no back-ref (must NOT be pulled in)
    _write(ws / "studies/orphan/study.yaml", "name: orphan\n")
    return ws


def test_member_dirs_resolves_nested_and_flat_backref(tmp_path):
    ws = _ws(tmp_path)
    names = sorted(d.name for d in _investigation_member_study_dirs(ws, "inv-a"))
    assert names == ["a1", "a2", "a3-flat"]
    slugs = sorted(slug for slug, _ in
                   _iter_investigation_member_study_specs(ws, "inv-a"))
    assert slugs == ["a1", "a2", "a3-flat"]


def test_member_dirs_excludes_sibling_investigation_and_orphan(tmp_path):
    ws = _ws(tmp_path)
    names = {d.name for d in _investigation_member_study_dirs(ws, "inv-a")}
    assert "b1" not in names        # sibling investigation's nested study
    assert "orphan" not in names    # flat study with no back-ref


def test_scoped_lint_excludes_other_investigations(tmp_path):
    ws = _ws(tmp_path)
    # The near-empty specs are incomplete, so every study draws findings — which
    # makes the per-study scoping observable via the finding study_slugs.
    full = {f.study_slug for f in lint_workspace_report(ws)}
    scoped = {f.study_slug for f in lint_workspace_report(ws, investigation="inv-a")}
    # workspace-wide lint sees the sibling investigation's study and the orphan
    assert "b1" in full and "orphan" in full
    # scoped lint drops both
    assert "b1" not in scoped and "orphan" not in scoped
    # scoped lint still covers inv-a's members (and only inv-a at the inv level)
    assert scoped <= {"a1", "a2", "a3-flat", "inv-a"}
    assert {"a1", "a2", "a3-flat"} & scoped
