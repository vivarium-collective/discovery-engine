"""A package's recorded ``git_sha`` comes from its install record (PEP 610), never from the repository around it.

Each test installs a real distribution the way uv and pip lay one out (``<name>-<version>.dist-info`` with METADATA,
and ``direct_url.json`` when the installer writes one) into a ``.venv`` inside a real git repository, as a workspace
made from viva-template has. importlib.metadata, the import system and git all run for real.
"""
import json
import subprocess
import sys
import types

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


def _install(site, dist, *, module=None, module_dir=None, direct_url=None, init="", also=(), top_level=()):
    """Install ``dist`` into ``site``: its dist-info there, with the RECORD an installer writes; its package
    (``module``, default the dist's name in import form; a name ending in .py is a single-module distribution's file)
    and any other top-level packages it ships (``also``) in ``module_dir`` (default: ``site``, a wheel's layout, each
    listed in RECORD; a checkout's source directory for an editable install, which reaches sys.path as uv's .pth puts
    it). ``top_level``: the import names a top_level.txt lists, as setuptools writes one."""
    base = module_dir or site
    files = []
    for name in (module or dist.replace("-", "_"), *also):
        path = base / name if name.endswith(".py") else base / name / "__init__.py"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(init)
        files.append(path.relative_to(base).as_posix())
    info = site / f"{dist.replace('-', '_')}-1.0.dist-info"
    info.mkdir(parents=True)
    (info / "METADATA").write_text(f"Metadata-Version: 2.1\nName: {dist}\nVersion: 1.0\n")
    record = [f"{info.name}/METADATA,,", f"{info.name}/RECORD,,"]
    if module_dir is None:
        record += [f"{name},," for name in files]
    if top_level:
        (info / "top_level.txt").write_text("\n".join(top_level) + "\n")
        record.append(f"{info.name}/top_level.txt,,")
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
    (checkout / "README.md").write_text("changed")  # a change outside the package leaves its code at HEAD
    assert _pkg_info("envfp-editable") == {"version": "1.0", "git_sha": checkout_head}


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


@pytest.mark.parametrize("installed", ["git", "editable"])
def test_a_dotted_distribution_name_runs_no_package_code(workspace, tmp_path, monkeypatch, installed):
    # A dotted distribution name (as zope.interface or ruamel.yaml have) read as an import name: find_spec of
    # envfp_dot.child imports envfp_dot, running its __init__. The lookup must run none of the package's code.
    _root, _head, site = workspace
    ran = tmp_path / "package-code-ran"
    init = f"open({str(ran)!r}, 'w').close()\n"
    if installed == "git":
        _install(site, "envfp_dot.child", module="envfp_dot", direct_url=GIT, init=init)
        expected = GIT["vcs_info"]["commit_id"]
    else:  # nothing in its installed files names its package, so only the conventional (dotted) name is left
        checkout = tmp_path / "checkout"
        _install(site, "envfp_dot.child", module="envfp_dot", module_dir=checkout / "src", init=init,
                 direct_url={"url": checkout.as_uri(), "dir_info": {"editable": True}})
        monkeypatch.syspath_prepend(str(checkout / "src"))
        expected = None
    assert _pkg_info("envfp_dot.child") == {"version": "1.0", "git_sha": expected}
    assert not ran.exists()


def _shadow(tmp_path, monkeypatch, name):
    """A copy of ``name`` (a package, or a module file when it ends in .py) earlier on sys.path."""
    shadow = tmp_path / "shadow"
    path = shadow / name if name.endswith(".py") else shadow / name / "__init__.py"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("")
    monkeypatch.syspath_prepend(str(shadow))


def test_a_git_install_with_several_import_names_one_shadowed_has_no_git_sha(workspace, tmp_path, monkeypatch):
    # viva-superpowers installs viva_superpowers and pbg_superpowers: a pbg_superpowers folder in the workspace root
    # would run in place of the installed one, whichever name the check looked at first.
    _root, _head, site = workspace
    _install(site, "envfp-multi", direct_url=GIT, also=("envfp_multi_alias",))
    assert _pkg_info("envfp-multi") == {"version": "1.0", "git_sha": GIT["vcs_info"]["commit_id"]}
    _shadow(tmp_path, monkeypatch, "envfp_multi_alias")
    assert _pkg_info("envfp-multi") == {"version": "1.0", "git_sha": None}


def test_a_single_module_git_install_records_its_commit_unless_shadowed(workspace, tmp_path, monkeypatch):
    _root, _head, site = workspace
    _install(site, "envfp-single", module="envfp_single.py", direct_url=GIT)
    assert _pkg_info("envfp-single") == {"version": "1.0", "git_sha": GIT["vcs_info"]["commit_id"]}
    _shadow(tmp_path, monkeypatch, "envfp_single.py")
    assert _pkg_info("envfp-single") == {"version": "1.0", "git_sha": None}


def test_a_git_install_whose_module_has_no_spec_has_no_git_sha(workspace, monkeypatch):
    # find_spec raises for a module in sys.modules without a spec: what an import would run is unknown.
    _root, _head, site = workspace
    _install(site, "envfp-nospec", direct_url=GIT)
    module = types.ModuleType("envfp_nospec")
    module.__spec__ = None
    monkeypatch.setitem(sys.modules, "envfp_nospec", module)
    assert _pkg_info("envfp-nospec") == {"version": "1.0", "git_sha": None}


@pytest.mark.parametrize("change", ["modified", "untracked", "untracked-status-hides"])
def test_an_editable_checkout_with_a_change_to_the_package_has_no_git_sha(workspace, tmp_path, monkeypatch, change):
    # HEAD is not the code that runs.
    _root, _head, site = workspace
    checkout = tmp_path / "checkout"
    _install(site, "envfp-dirty", module_dir=checkout / "src",
             direct_url={"url": checkout.as_uri(), "dir_info": {"editable": True}})
    _repo(checkout)
    monkeypatch.syspath_prepend(str(checkout / "src"))
    package = checkout / "src" / "envfp_dirty"
    if change == "untracked-status-hides":  # the checkout's own settings hide untracked files from git status
        subprocess.run(["git", "-C", str(checkout), "config", "status.showUntrackedFiles", "no"], check=True)
    (package / ("__init__.py" if change == "modified" else "new_module.py")).write_text("VALUE = 1\n")
    assert _pkg_info("envfp-dirty") == {"version": "1.0", "git_sha": None}


def test_a_non_editable_record_of_the_folder_the_module_imports_from_has_no_git_sha(workspace, tmp_path, monkeypatch):
    # A non-editable build of a local folder installed a copy and names no commit: the folder's HEAD says nothing
    # about that copy, even when the folder itself is what imports (it is first on sys.path).
    _root, _head, site = workspace
    folder = tmp_path / "folder"
    _install(site, "envfp-built", module_dir=folder / "src", direct_url={"url": folder.as_uri(), "dir_info": {}})
    _repo(folder)
    monkeypatch.syspath_prepend(str(folder / "src"))
    assert _pkg_info("envfp-built") == {"version": "1.0", "git_sha": None}


def test_an_editable_record_whose_module_imports_from_elsewhere_in_its_repository_has_no_git_sha(
        workspace, tmp_path, monkeypatch):
    # The record names one folder of a repository; the module imports from another folder of it.
    _root, _head, site = workspace
    monorepo = tmp_path / "monorepo"
    member = monorepo / "packages" / "member"
    member.mkdir(parents=True)
    (member / "pyproject.toml").write_text("")
    _install(site, "envfp-elsewhere", module_dir=monorepo / "other" / "src",
             direct_url={"url": member.as_uri(), "dir_info": {"editable": True}})
    _repo(monorepo)
    monkeypatch.syspath_prepend(str(monorepo / "other" / "src"))
    assert _pkg_info("envfp-elsewhere") == {"version": "1.0", "git_sha": None}


def test_an_editable_install_is_checked_under_every_import_name_its_files_list(workspace, tmp_path, monkeypatch):
    # setuptools writes top_level.txt for an editable install. Those names are its import names, whatever its
    # distribution is called (here another distribution owns the conventional name), and each must import from the
    # checkout: a copy of one of them earlier on sys.path runs instead.
    _root, _head, site = workspace
    _install(site, "envfp-owner2", module="envfp_edother")
    checkout = tmp_path / "checkout"
    _install(site, "envfp-edother", module="envfp_ed", also=("envfp_ed_alias",), module_dir=checkout / "src",
             top_level=("envfp_ed", "envfp_ed_alias"),
             direct_url={"url": checkout.as_uri(), "dir_info": {"editable": True}})
    checkout_head = _repo(checkout)
    monkeypatch.syspath_prepend(str(checkout / "src"))
    assert _pkg_info("envfp-edother") == {"version": "1.0", "git_sha": checkout_head}
    _shadow(tmp_path, monkeypatch, "envfp_ed_alias")
    assert _pkg_info("envfp-edother") == {"version": "1.0", "git_sha": None}
