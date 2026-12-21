"""Flat -> nested study migration (discovery_engine.migrations.nested).

The code under test lives here; viva-superpowers only imports it. Covers the
plan, the git-mv move + idempotency, and the issue #310 regression: the layout
rewrite must keep ``layout.studies`` while any study is still flat (an orphan
left in place still resolves through that key), and drop it only once none
remain — using a comment-/format-preserving write that touches only that key.
"""
import subprocess

import yaml

from discovery_engine.migrations.nested import plan_migration, migrate


def _git_init(tmp):
    subprocess.run(["git", "init", "-q"], cwd=tmp, check=True)
    subprocess.run(["git", "config", "user.email", "t@t"], cwd=tmp, check=True)
    subprocess.run(["git", "config", "user.name", "t"], cwd=tmp, check=True)


def _commit(tmp, msg="init"):
    subprocess.run(["git", "add", "-A"], cwd=tmp, check=True)
    subprocess.run(["git", "commit", "-qm", msg], cwd=tmp, check=True)


# A workspace.yaml that explicitly sets layout.studies and carries a comment +
# an em-dash scalar, so we can assert the rewrite preserves formatting.
_WS_YAML = (
    "name: demo\n"
    "# human-authored comment — keep me\n"
    "imports:\n"
    '  foo:\n'
    '    description: "a value — with an em dash"\n'
    "layout:\n"
    "  studies: studies\n"
)


def _ws_with_orphan(tmp):
    """inv-a owns s1/s2 (present); 'orphan' is owned by nobody -> left flat."""
    _git_init(tmp)
    (tmp / "workspace.yaml").write_text(_WS_YAML, encoding="utf-8")
    inv = tmp / "investigations" / "inv-a"
    inv.mkdir(parents=True)
    (inv / "investigation.yaml").write_text(
        "name: inv-a\nstudies:\n  - s1\n  - s2\n", encoding="utf-8")
    for s in ("s1", "s2"):
        d = tmp / "studies" / s
        d.mkdir(parents=True)
        (d / "study.yaml").write_text(
            f"name: {s}\ninvestigation: inv-a\n", encoding="utf-8")
    d = tmp / "studies" / "orphan"
    d.mkdir(parents=True)
    (d / "study.yaml").write_text("name: orphan\n", encoding="utf-8")
    _commit(tmp)
    return tmp


def _ws_all_owned(tmp):
    """Every flat study is owned by a present investigation -> none left flat."""
    _git_init(tmp)
    (tmp / "workspace.yaml").write_text(_WS_YAML, encoding="utf-8")
    inv = tmp / "investigations" / "inv-a"
    inv.mkdir(parents=True)
    (inv / "investigation.yaml").write_text(
        "name: inv-a\nstudies:\n  - s1\n  - s2\n", encoding="utf-8")
    for s in ("s1", "s2"):
        d = tmp / "studies" / s
        d.mkdir(parents=True)
        (d / "study.yaml").write_text(
            f"name: {s}\ninvestigation: inv-a\n", encoding="utf-8")
    _commit(tmp)
    return tmp


def _layout(ws):
    return (yaml.safe_load((ws / "workspace.yaml").read_text()) or {}).get("layout", {})


def test_plan_maps_studies_to_owning_investigation(tmp_path):
    ws = _ws_with_orphan(tmp_path)
    plan = plan_migration(ws)
    moves = {m["slug"]: m["dest"] for m in plan["moves"]}
    assert moves["s1"].endswith("investigations/inv-a/studies/s1")
    assert moves["s2"].endswith("investigations/inv-a/studies/s2")
    assert "orphan" in [o["slug"] for o in plan["orphans"]]


def test_migrate_moves_and_is_idempotent(tmp_path):
    ws = _ws_with_orphan(tmp_path)
    migrate(ws)
    assert (ws / "investigations" / "inv-a" / "studies" / "s1" / "study.yaml").is_file()
    assert not (ws / "studies" / "s1").exists()
    assert (ws / "studies" / "orphan").exists()  # orphan left in place
    res2 = migrate(ws)  # idempotent
    assert res2["moves"] == []


def test_layout_studies_kept_while_orphan_remains_flat(tmp_path):
    """Issue #310: an orphan is still flat after the move, so layout.studies
    must survive — dropping it would fall back to the default and un-resolve it."""
    ws = _ws_with_orphan(tmp_path)
    migrate(ws)
    layout = _layout(ws)
    assert layout.get("studies") == "studies"      # preserved for the orphan
    assert layout.get("investigations") == "investigations"


def test_layout_studies_dropped_when_no_flat_study_remains(tmp_path):
    """Once every study is nested, the flat key is redundant and is dropped."""
    ws = _ws_all_owned(tmp_path)
    migrate(ws)
    assert not (ws / "studies" / "s1").exists()
    assert not (ws / "studies" / "s2").exists()
    layout = _layout(ws)
    assert "studies" not in layout                 # nothing left under it
    assert layout.get("investigations") == "investigations"


def test_rewrite_preserves_comments_and_scalars(tmp_path):
    """The layout rewrite must touch only the changed key — not reflow the file
    or re-encode unrelated scalars (the em-dash round-trip reported in #310)."""
    ws = _ws_all_owned(tmp_path)
    migrate(ws)
    text = (ws / "workspace.yaml").read_text(encoding="utf-8")
    assert "# human-authored comment — keep me" in text        # comment survives
    assert '"a value — with an em dash"' in text               # scalar untouched


def test_migrate_preserves_git_history(tmp_path):
    ws = _ws_with_orphan(tmp_path)
    migrate(ws)
    subprocess.run(["git", "add", "-A"], cwd=ws, check=True)
    subprocess.run(["git", "commit", "-qm", "migrate"], cwd=ws, check=True)
    log = subprocess.run(
        ["git", "log", "--follow", "--oneline",
         "investigations/inv-a/studies/s1/study.yaml"],
        cwd=ws, capture_output=True, text=True).stdout
    assert "init" in log  # history followed across the move
