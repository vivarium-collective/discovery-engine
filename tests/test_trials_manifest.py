"""Tests for discovery_engine.trials.manifest (trial manifest + provenance audit)."""
from __future__ import annotations

import textwrap
from pathlib import Path

import pytest

from discovery_engine.trials.manifest import (
    TrialManifest,
    audit_engine_runtime,
    audit_provenance,
    audit_workspace_provenance,
    load_trial_manifest,
)

READINESS = textwrap.dedent("""
    challenge_id: microbial-crossfeeding
    engine_baseline: 99532ba33e1e0bb1e3f4179f3ed923b914f3e3e0
    engine_map_version: "0.9.0"
    engine_pkg_version: "0.7.6"
    visible_resources_hash: PENDING
    holdout_commitment: PENDING
    scoring_contract: PENDING
    resource_review: pending
    evaluation_mode: literature_grounded_first
    known_leakage_risks:
      - "investigator session is fresh/clean — OK"
    prepared_at: "2026-11-29T15:24:27Z"
    roles:
      operator: Eran
""")


def _write(tmp_path: Path, text: str = READINESS) -> Path:
    p = tmp_path / "readiness_record.yaml"
    p.write_text(text, encoding="utf-8")
    return p


def test_load_from_file_and_dir(tmp_path):
    _write(tmp_path)
    m = load_trial_manifest(tmp_path / "readiness_record.yaml")
    assert m.challenge_id == "microbial-crossfeeding"
    assert m.engine_pkg_version == "0.7.6"
    assert m.evaluation_mode == "literature_grounded_first"
    assert m.roles["operator"] == "Eran"
    # loading by directory resolves readiness_record.yaml
    assert load_trial_manifest(tmp_path).challenge_id == "microbial-crossfeeding"


def test_missing_manifest_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_trial_manifest(tmp_path / "nope.yaml")


def test_pending_fields_detected(tmp_path):
    m = load_trial_manifest(_write(tmp_path))
    pend = m.pending()
    assert "visible_resources_hash" in pend
    assert "scoring_contract" in pend
    assert "holdout_commitment" in pend
    assert "resource_review" in pend  # 'pending' counts as pending


def test_unknown_keys_preserved(tmp_path):
    _write(tmp_path, READINESS + "\nextra_field: keepme\n")
    m = load_trial_manifest(tmp_path)
    assert m.extra.get("extra_field") == "keepme"


# --- provenance audit (TRACE-001) -------------------------------------------

def _manifest(**over) -> TrialManifest:
    base = dict(
        challenge_id="c", engine_baseline="99532ba", engine_map_version="0.9.0",
        engine_pkg_version="0.7.6", visible_resources_hash=None, holdout_commitment=None,
        scoring_contract=None, resource_review="pass", evaluation_mode="lit",
        known_leakage_risks=[], prepared_at=None, roles={},
    )
    base.update(over)
    return TrialManifest.from_dict(base)


def test_provenance_match_ok():
    a = audit_provenance(_manifest(), ".", version_at_commit=lambda r, c: "0.7.6")
    assert a.ok
    assert a.findings == []
    assert a.actual_pkg == "0.7.6"


def test_provenance_mismatch_is_trace_001():
    # the exact bug: manifest says 0.6.0 (stale checkout) but the pinned commit is 0.7.6
    a = audit_provenance(
        _manifest(engine_pkg_version="0.6.0"), ".", version_at_commit=lambda r, c: "0.7.6")
    assert not a.ok
    assert any("mismatch" in f and "stale" in f for f in a.findings)
    assert a.recorded_pkg == "0.6.0" and a.actual_pkg == "0.7.6"


def test_provenance_no_baseline_commit():
    a = audit_provenance(_manifest(engine_baseline=None), ".",
                         version_at_commit=lambda r, c: "0.7.6")
    assert not a.ok
    assert any("no engine_baseline" in f for f in a.findings)


def test_provenance_unresolvable_commit_fails_closed():
    a = audit_provenance(_manifest(), ".", version_at_commit=lambda r, c: None)
    assert not a.ok
    assert any("could not resolve" in f for f in a.findings)


def test_provenance_numeric_version_coerced(tmp_path):
    # YAML may parse an unquoted version as a float; comparison must still hold
    m = _manifest(engine_pkg_version=0.76)
    a = audit_provenance(m, ".", version_at_commit=lambda r, c: "0.76")
    assert a.ok


# --- runtime packaging integrity (INC-001) -----------------------------------

def test_engine_runtime_skew_detected():
    # runtime __version__ 0.7.5 but dist 0.7.6 (the version-skew packaging bug class)
    findings = audit_engine_runtime("0.7.5", "0.7.6")
    assert findings and "runtime skew" in findings[0]
    assert "0.7.5" in findings[0] and "0.7.6" in findings[0]


def test_engine_runtime_match_clean():
    assert audit_engine_runtime("0.7.6", "0.7.6") == []
    assert audit_engine_runtime(None, "0.7.6") == []   # missing → not asserted


def test_provenance_includes_runtime_skew():
    a = audit_provenance(
        _manifest(), ".", version_at_commit=lambda r, c: "0.7.6",
        dunder_version="0.7.5", dist_version="0.7.6")
    assert not a.ok
    assert any("runtime skew" in f for f in a.findings)


# --- workspace template provenance (INC-002) ---------------------------------

def test_workspace_plugin_version_skew_detected(tmp_path):
    # the exact INC-002 bug: scaffolded plugin_version 0.4.16 vs engine 0.7.5
    (tmp_path / "workspace.yaml").write_text(
        "schema_version: 2\nname: crossfeeding\nplugin_version: 0.4.16\n", encoding="utf-8")
    findings = audit_workspace_provenance(tmp_path, "0.7.5")
    assert findings and "plugin_version skew" in findings[0]
    assert "0.4.16" in findings[0] and "0.7.5" in findings[0]


def test_workspace_plugin_version_match_clean(tmp_path):
    (tmp_path / "workspace.yaml").write_text(
        "plugin_version: 0.7.6\n", encoding="utf-8")
    assert audit_workspace_provenance(tmp_path, "0.7.6") == []


def test_workspace_provenance_absent_is_noop(tmp_path):
    # pre-instantiation: no workspace.yaml -> nothing to check, not a failure
    assert audit_workspace_provenance(tmp_path, "0.7.6") == []


def test_provenance_includes_workspace_skew(tmp_path):
    (tmp_path / "workspace.yaml").write_text("plugin_version: 0.4.16\n", encoding="utf-8")
    a = audit_provenance(
        _manifest(), ".", version_at_commit=lambda r, c: "0.7.6",
        dunder_version="0.7.5", dist_version="0.7.6",
        workspace_yaml=tmp_path / "workspace.yaml")
    assert not a.ok
    assert any("plugin_version skew" in f for f in a.findings)
