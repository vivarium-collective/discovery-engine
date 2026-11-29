"""Version-provenance regression guards (paired-trial INC-001 / INC-002).

INC-001: discovery_engine.__version__ was a hand-maintained literal (0.7.5) that
         drifted from the dist (0.7.6). It must be derived from dist metadata.
INC-002: the fresh-scaffold path runs viva-template's template-init.sh, which
         hardcodes PLUGIN_VERSION, so a scaffolded workspace.yaml carried a stale
         0.4.16 instead of the engine version. The engine now reconciles it.
"""
import pytest

from discovery_engine.integration import scaffold


def test_version_is_derived_from_dist_metadata_not_hardcoded():
    """INC-001: __version__ must equal the installed dist metadata (no drift)."""
    import discovery_engine
    from importlib.metadata import PackageNotFoundError, version
    try:
        dist = version("viva-discovery-engine")
    except PackageNotFoundError:
        pytest.skip("viva-discovery-engine not installed as a dist")
    assert discovery_engine.__version__ == dist


def test_reconcile_plugin_version_rewrites_to_engine_version(tmp_path):
    """INC-002: a stale hardcoded plugin_version is pinned to the engine version."""
    ws = tmp_path / "workspace.yaml"
    ws.write_text(
        "schema_version: 2\nname: demo\nplugin_version: 0.4.16\npackage_path: pkg\n"
    )
    scaffold._reconcile_plugin_version(tmp_path)
    want = scaffold._plugin_version()
    text = ws.read_text()
    assert f"plugin_version: {want}" in text
    assert "0.4.16" not in text


def test_scaffold_workspace_reconciles_plugin_version(tmp_path, monkeypatch):
    """INC-002: the fresh-scaffold path ends with plugin_version == engine version,
    not whatever constant template-init.sh wrote."""
    target = tmp_path / "ws"
    monkeypatch.setattr(scaffold, "_resolve_source", lambda source: "dummy-src")
    monkeypatch.setattr(
        scaffold, "_acquire", lambda src, tgt: tgt.mkdir(parents=True, exist_ok=True)
    )
    monkeypatch.setattr(
        scaffold, "_render",
        lambda tgt, name: (tgt / "workspace.yaml").write_text(
            f"schema_version: 2\nname: {name}\nplugin_version: 0.4.16\npackage_path: pkg\n"
        ),
    )

    scaffold.scaffold_workspace(target, "demo")

    want = scaffold._plugin_version()
    text = (target / "workspace.yaml").read_text()
    assert f"plugin_version: {want}" in text
    assert "0.4.16" not in text
