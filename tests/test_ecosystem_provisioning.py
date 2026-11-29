"""Provisioning: cache the ecosystem-index so the reuse gate fires in any workspace.

`discover ecosystem-refresh` copies the index into ~/.viva (machine-wide, venv-independent);
`_resolve_ecosystem_index` then finds it even when a given workspace venv has neither
viva_catalog nor viva_marketplace installed.
"""
import json

import discovery_engine.phases.model_architect as ma

_INDEX = {"repos": [{
    "name": "viva-tellurium", "description": "Tellurium SBML simulation",
    "processes": [{"name": "TelluriumProcess", "description": "SBML sim"}],
    "steps": [], "composites": []}]}


def _src(tmp):
    p = tmp / "src.json"
    p.write_text(json.dumps(_INDEX))
    return p


def test_refresh_copies_source_to_dest(tmp_path):
    dest = tmp_path / "cache" / "ecosystem-index.json"
    out = ma.refresh_ecosystem_index(source=str(_src(tmp_path)), dest=str(dest))
    assert out == str(dest)
    assert json.loads(dest.read_text()) == _INDEX


def test_refresh_rejects_non_json_source(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text("not json {{{")
    assert ma.refresh_ecosystem_index(source=str(bad)) is None


def test_resolver_prefers_user_cache(tmp_path, monkeypatch):
    cache = tmp_path / ".viva" / "ecosystem-index.json"
    cache.parent.mkdir(parents=True)
    cache.write_text(json.dumps(_INDEX))
    monkeypatch.setattr(ma, "_ecosystem_cache_path", lambda: cache)
    monkeypatch.delenv("VIVA_ECOSYSTEM_INDEX", raising=False)
    assert ma._resolve_ecosystem_index() == cache
    assert any(c["id"] == "TelluriumProcess" for c in ma.ecosystem_catalog())


def test_cli_ecosystem_refresh(tmp_path, monkeypatch):
    from discovery_engine.discover.cli import main
    dest = tmp_path / "cache.json"
    monkeypatch.setattr(ma, "_ecosystem_cache_path", lambda: dest)
    rc = main(["ecosystem-refresh", "--source", str(_src(tmp_path))])
    assert rc == 0
    assert dest.is_file() and json.loads(dest.read_text()) == _INDEX
