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
    git = ["git", "-C", str(path), "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false",
           "-c", "core.hooksPath=/dev/null"]
    subprocess.run([*git, "init", "-q"], check=True)
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-q", "-m", "init"], check=True)
    return subprocess.run([*git, "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()


def _install(site, dist, *, module=None, module_dir=None, direct_url=None, init=""):
    """Install ``dist`` into ``site``: its dist-info there, with the RECORD an installer writes; its module (``module``,
    default the dist's name in import form) in ``module_dir`` (default: ``site``, a wheel's layout, the module listed
    in RECORD; a checkout's source directory for an editable install, which reaches sys.path as uv's .pth puts it)."""
    module = module or dist.replace("-", "_")
    pkg = (module_dir or site) / module
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text(init)
    info = site / f"{dist.replace('-', '_')}-1.0.dist-info"
    info.mkdir(parents=True)
    (info / "METADATA").write_text(f"Metadata-Version: 2.1\nName: {dist}\nVersion: 1.0\n")
    record = [f"{info.name}/METADATA,,", f"{info.name}/RECORD,,"]
    if module_dir is None:
        record.append(f"{module}/__init__.py,,")
    if direct_url is not None:
        (info / "direct_url.json").write_text(json.dumps(direct_url))
        record.append(f"{info.name}/direct_url.json,,")
    (info / "RECORD").write_text("\n".join(record) + "\n")


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    """A workspace repository and its ``.venv``'s site-packages on sys.path; returns (root, HEAD, site)."""
    for name in ("GIT_DIR", "GIT_WORK_TREE"):  # before any git call: an exported GIT_DIR would redirect them
        monkeypatch.delenv(name, raising=False)
    root = tmp_path / "ws"
    head = _repo(root)
    site = root / ".venv" / "lib" / "site-packages"
    site.mkdir(parents=True)
    monkeypatch.syspath_prepend(str(site))
    yield root, head, site
    for name in [m for m in sys.modules if m.startswith(("envfp_", "envfp."))]:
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
    _install(site, "envfp-editable", module_dir=checkout / "src",
             direct_url={"url": checkout.as_uri(), "dir_info": {"editable": True}})
    checkout_head = _repo(checkout)  # after the module is written: git tracks it, as in a real checkout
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


GIT = {"url": "https://github.com/vivarium-collective/example.git",
       "vcs_info": {"vcs": "git", "commit_id": "4e72e3b7f6c88d9683ae113a58e59bcafc5efb65", "requested_revision": "0.1.5"}}


def test_a_git_install_whose_import_name_differs_records_its_commit(workspace):
    # viva-genesis-sim, installed from git, is imported as viva_genesis: its install record still names its commit.
    _root, _head, site = workspace
    _install(site, "envfp-dist-name", module="envfp_import_name", direct_url=GIT)
    assert _pkg_info("envfp-dist-name") == {"version": "1.0", "git_sha": GIT["vcs_info"]["commit_id"]}


def test_a_git_install_another_copy_shadows_has_no_git_sha(workspace, tmp_path, monkeypatch):
    # A folder of the package's name earlier on sys.path (the workbench puts the workspace root first) is what an
    # import runs, not the installed files the record describes.
    _root, _head, site = workspace
    _install(site, "envfp-shadowed", direct_url=GIT)
    shadow = tmp_path / "shadow"
    (shadow / "envfp_shadowed").mkdir(parents=True)
    (shadow / "envfp_shadowed" / "__init__.py").write_text("")
    monkeypatch.syspath_prepend(str(shadow))
    assert _pkg_info("envfp-shadowed") == {"version": "1.0", "git_sha": None}


def test_an_editable_folder_git_does_not_track_has_no_git_sha(workspace, monkeypatch):
    # A vendored checkout inside the workspace's repository, not tracked there and no repository of its own: asking
    # git about it would answer with the workspace's commit.
    root, _head, site = workspace
    vendored = root / "vendor" / "envfp-vendored"
    _install(site, "envfp-vendored", module_dir=vendored / "src",
             direct_url={"url": vendored.as_uri(), "dir_info": {"editable": True}})
    monkeypatch.syspath_prepend(str(vendored / "src"))
    assert _pkg_info("envfp-vendored") == {"version": "1.0", "git_sha": None}


def test_an_editable_member_of_a_repository_records_that_repositorys_head(workspace, tmp_path, monkeypatch):
    # A package in a subfolder of a repository (a uv workspace member, a monorepo): its code is that repository's.
    _root, head, site = workspace
    monorepo = tmp_path / "monorepo"
    member = monorepo / "packages" / "member"
    _install(site, "envfp-member", module_dir=member / "src",
             direct_url={"url": member.as_uri(), "dir_info": {"editable": True}})
    monorepo_head = _repo(monorepo)
    monkeypatch.syspath_prepend(str(member / "src"))
    assert _pkg_info("envfp-member") == {"version": "1.0", "git_sha": monorepo_head}
    assert monorepo_head != head


def test_a_git_install_whose_conventional_name_another_package_owns_records_its_commit(workspace):
    # pbg-superpowers, installed from git, is the package pbg_superpowers_shim; pbg_superpowers belongs to
    # viva-superpowers. Only the package's own import names can show it shadowed.
    _root, _head, site = workspace
    _install(site, "envfp-owner", module="envfp_claimed")
    _install(site, "envfp-claimed", module="envfp_claimed_shim", direct_url=GIT)
    assert _pkg_info("envfp-claimed") == {"version": "1.0", "git_sha": GIT["vcs_info"]["commit_id"]}


def test_a_dotted_distribution_name_runs_no_package_code(workspace, tmp_path):
    # A dotted distribution name (as zope.interface or ruamel.yaml have) read as an import name: find_spec of
    # envfp_dot.child imports envfp_dot, running its __init__. The lookup must run none of the package's code.
    _root, _head, site = workspace
    ran = tmp_path / "package-code-ran"
    _install(site, "envfp_dot.child", module="envfp_dot", direct_url=GIT, init=f"open({str(ran)!r}, 'w').close()\n")
    assert _pkg_info("envfp_dot.child") == {"version": "1.0", "git_sha": GIT["vcs_info"]["commit_id"]}
    assert not ran.exists()
