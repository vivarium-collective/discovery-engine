"""A package's recorded ``git_sha`` comes from its install record (PEP 610), never from the repository around it.

Each test installs a real distribution the way uv and pip lay one out (``<name>-<version>.dist-info`` with METADATA,
and ``direct_url.json`` when the installer writes one) into a ``.venv`` inside a real git repository, as a workspace
made from viva-template has. importlib.metadata, the import system and git all run for real.
"""
import json
import subprocess
import sys

import pytest

from discovery_engine.study.run_registry import _pkg_info, capture_environment


def _repo(path):
    """A git repository at ``path`` with one commit, its ``.venv`` ignored as a workspace's is; returns its HEAD."""
    path.mkdir(parents=True, exist_ok=True)
    (path / ".gitignore").write_text(".venv/\n")
    (path / "README.md").write_text(path.name)  # each repository its own commit, whatever the clock says
    git = ["git", "-C", str(path), "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false"]
    subprocess.run([*git, "init", "-q"], check=True)
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-q", "-m", "init"], check=True)
    return subprocess.run([*git, "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()


def _install(site, dist, *, module_dir=None, direct_url=None):
    """Install ``dist`` into ``site``: its dist-info there, its module in ``module_dir`` (default: ``site``, a wheel's
    layout; a checkout's source directory for an editable install, which reaches sys.path as uv's .pth puts it)."""
    module_dir = module_dir or site
    pkg = module_dir / dist.replace("-", "_")
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("")
    info = site / f"{dist.replace('-', '_')}-1.0.dist-info"
    info.mkdir(parents=True)
    (info / "METADATA").write_text(f"Metadata-Version: 2.1\nName: {dist}\nVersion: 1.0\n")
    if direct_url is not None:
        (info / "direct_url.json").write_text(json.dumps(direct_url))


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    """A workspace repository and its ``.venv``'s site-packages on sys.path; returns (root, HEAD, site)."""
    root = tmp_path / "ws"
    head = _repo(root)
    site = root / ".venv" / "lib" / "site-packages"
    site.mkdir(parents=True)
    monkeypatch.syspath_prepend(str(site))
    yield root, head, site
    for name in [m for m in sys.modules if m.startswith("envfp_")]:
        del sys.modules[name]


def test_a_wheel_in_the_workspaces_venv_has_no_git_sha_not_the_workspaces_commit(workspace):
    # Seen live on 2026-12-02 (vivarium-workbench's copy of this code): a run's record gave process-bigraph,
    # bigraph-schema, viva-emitters and others the workspace's own commit, because git, asked about site-packages,
    # answered for the repository around the .venv.
    root, head, site = workspace
    _install(site, "envfp-wheel")
    env = capture_environment(root, extra_packages=["envfp-wheel"])
    assert env["workspace_commit"] == head
    assert env["sim_packages"]["envfp-wheel"] == {"version": "1.0", "git_sha": None}


def test_a_git_install_records_the_commit_its_installer_resolved(workspace):
    _root, head, site = workspace
    commit = "4e72e3b7f6c88d9683ae113a58e59bcafc5efb65"
    _install(site, "envfp-vcs", direct_url={
        "url": "https://github.com/vivarium-collective/example.git",
        "vcs_info": {"vcs": "git", "commit_id": commit, "requested_revision": "main"}})
    assert _pkg_info("envfp-vcs") == {"version": "1.0", "git_sha": commit}
    assert commit != head


def test_an_editable_install_records_its_own_checkouts_head(workspace, tmp_path, monkeypatch):
    _root, head, site = workspace
    checkout = tmp_path / "checkout"
    checkout_head = _repo(checkout)
    _install(site, "envfp-editable", module_dir=checkout / "src",
             direct_url={"url": checkout.as_uri(), "dir_info": {"editable": True}})
    monkeypatch.syspath_prepend(str(checkout / "src"))
    assert _pkg_info("envfp-editable") == {"version": "1.0", "git_sha": checkout_head}
    assert checkout_head != head


def test_an_editable_record_whose_module_is_imported_from_elsewhere_has_no_git_sha(workspace, tmp_path):
    # The record names a checkout, but the module that imports sits in the .venv: that checkout's HEAD would not be
    # what ran, and the repository around the module is the workspace's.
    _root, _head, site = workspace
    checkout = tmp_path / "checkout"
    _repo(checkout)
    _install(site, "envfp-moved", direct_url={"url": checkout.as_uri(), "dir_info": {"editable": True}})
    assert _pkg_info("envfp-moved") == {"version": "1.0", "git_sha": None}


@pytest.mark.parametrize("direct_url", [
    {"url": "file:///somewhere/local-build", "dir_info": {}},
    {"url": "https://files.example.org/envfp_other-1.0.tar.gz", "archive_info": {"hashes": {"sha256": "0" * 64}}},
    {"url": "https://hg.example.org/repo", "vcs_info": {"vcs": "hg", "commit_id": "abc123"}},
], ids=["local-dir-not-editable", "archive", "not-git"])
def test_an_install_record_that_names_no_git_commit_has_no_git_sha(workspace, direct_url):
    _root, _head, site = workspace
    _install(site, "envfp-other", direct_url=direct_url)
    assert _pkg_info("envfp-other") == {"version": "1.0", "git_sha": None}
