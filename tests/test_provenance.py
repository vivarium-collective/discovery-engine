"""A1.5 — executable provenance.

The REAL executing identity of discovery_engine is recorded for the run manifest,
and a wrong / dirty / stale import is flagged (or, under strict mode, refused) at
launch. verify_execution reads execution_identity() as a module global, so tests
monkeypatch it to control the identity independently of the checkout's state.
"""
from __future__ import annotations

from discovery_engine import provenance as prov
from discovery_engine.discover import cli


# ── execution_identity (real) ────────────────────────────────────────────────

def test_execution_identity_has_core_keys():
    ident = prov.execution_identity()
    assert ident["package"] == "discovery_engine"
    assert ident["version"] and ident["import_path"] and ident["python"]
    assert ident["source"] in ("checkout", "installed")
    # imported from THIS source tree → a git checkout with a commit
    if ident["source"] == "checkout":
        assert ident.get("commit") and ident["short_commit"] == ident["commit"][:12]
        assert isinstance(ident.get("dirty"), bool)


# ── verify_execution (monkeypatched identity) ────────────────────────────────

_CLEAN = {"package": "discovery_engine", "version": "0.7.6",
          "import_path": "/x/discovery_engine", "python": "/py", "source": "checkout",
          "git_root": "/x", "commit": "abcdef0123456789", "short_commit": "abcdef012345",
          "dirty": False, "branch": "main"}


def _ident(**over):
    d = dict(_CLEAN)
    d.update(over)
    return d


def test_verify_clean(monkeypatch):
    monkeypatch.setattr(prov, "execution_identity", lambda: _ident())
    assert prov.verify_execution() == []
    assert prov.verify_execution(expected_version="0.7.6",
                                 expected_commit="abcdef012345") == []


def test_verify_dirty_flagged_unless_allowed(monkeypatch):
    monkeypatch.setattr(prov, "execution_identity", lambda: _ident(dirty=True))
    issues = prov.verify_execution()
    assert any("dirty working tree" in i for i in issues)
    assert prov.verify_execution(allow_dirty=True) == []


def test_verify_version_mismatch(monkeypatch):
    monkeypatch.setattr(prov, "execution_identity", lambda: _ident())
    issues = prov.verify_execution(expected_version="9.9.9")
    assert any("version mismatch" in i for i in issues)


def test_verify_commit_mismatch_and_prefix_match(monkeypatch):
    monkeypatch.setattr(prov, "execution_identity", lambda: _ident())
    # wrong commit → flagged (the stale/wrong-import case)
    assert any("commit mismatch" in i
               for i in prov.verify_execution(expected_commit="deadbeef0000"))
    # a short prefix of the real commit → clean (SHA prefix match both ways)
    assert prov.verify_execution(expected_commit="abcdef") == []


def test_verify_stale_import_no_git(monkeypatch):
    # an installed/unknown source with no commit, but an expected commit pin →
    # flagged as a possible stale/wrong import (names the import_path).
    monkeypatch.setattr(prov, "execution_identity",
                        lambda: _ident(source="installed", commit=None, short_commit=None))
    issues = prov.verify_execution(expected_commit="abcdef012345")
    assert any("commit mismatch" in i and "stale/wrong import" in i for i in issues)


# ── CLI verb + strict exit code ──────────────────────────────────────────────

def test_cli_provenance_json_ok(monkeypatch, capsys):
    monkeypatch.setattr(prov, "execution_identity", lambda: _ident())
    rc = cli.main(["provenance", "--json", "--allow-dirty"])
    assert rc == 0
    assert "import_path" in capsys.readouterr().out


def test_cli_provenance_strict_mismatch_exits_2(monkeypatch):
    monkeypatch.setattr(prov, "execution_identity", lambda: _ident())
    rc = cli.main(["provenance", "--expect-version", "9.9.9", "--strict", "--allow-dirty"])
    assert rc == 2
