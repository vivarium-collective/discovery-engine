"""Tests for the adopted-remote-run evidence record (issue #90).

Covers the pure contract (is_adopted_remote_run / sha256 / artifact_has_series /
build_adopted_provenance / validate_adopted_run), the study.yaml writer, and the
linter integrity check.
"""
from __future__ import annotations

import json

import yaml

from discovery_engine.study.adopted_runs import (
    ADOPTED_METHOD,
    artifact_has_series,
    build_adopted_provenance,
    is_adopted_remote_run,
    sha256_of_file,
    validate_adopted_run,
    write_adopted_run,
)


def _series_artifact(path):
    path.write_text(json.dumps({"t": [0, 1, 2, 3], "mass": [1.0, 1.1, 1.3, 1.6]}), encoding="utf-8")
    return path


def _scalar_artifact(path):
    path.write_text(json.dumps({"growth_rate": 0.31}), encoding="utf-8")
    return path


# --- pure predicates -------------------------------------------------------
def test_is_adopted_remote_run():
    assert is_adopted_remote_run({"provenance": {"method": ADOPTED_METHOD}})
    assert not is_adopted_remote_run({"provenance": {"method": "local-run"}})
    assert not is_adopted_remote_run({"name": "x"})
    assert not is_adopted_remote_run({})


def test_artifact_has_series_true_for_a_sequence(tmp_path):
    assert artifact_has_series(_series_artifact(tmp_path / "s.json"))


def test_artifact_has_series_false_for_bare_scalar(tmp_path):
    assert not artifact_has_series(_scalar_artifact(tmp_path / "b.json"))


def test_artifact_has_series_false_for_missing_or_nonjson(tmp_path):
    assert not artifact_has_series(tmp_path / "missing.json")
    (tmp_path / "x.txt").write_text("not json", encoding="utf-8")
    assert not artifact_has_series(tmp_path / "x.txt")


def test_sha256_roundtrips(tmp_path):
    f = _series_artifact(tmp_path / "s.json")
    assert sha256_of_file(f) == sha256_of_file(f)
    assert len(sha256_of_file(f)) == 64


# --- build_adopted_provenance ----------------------------------------------
def test_build_stamp_computes_sha_and_detects_series(tmp_path):
    (tmp_path / "results").mkdir()
    art = _series_artifact(tmp_path / "results" / "r.json")
    prov = build_adopted_provenance(
        source_artifact="results/r.json", study_dir=tmp_path,
        origin_host="dt-0924408", remote_run_id="run-7", measured_at="2026-11-10T12:00:00Z")
    assert prov["method"] == ADOPTED_METHOD
    assert prov["source_sha256"] == sha256_of_file(art)
    assert prov["series_reconstructable"] is True
    assert prov["registered_run_of_record"] is False
    assert prov["measured_at"] != prov["adopted_at"]  # distinct timestamps


def test_build_stamp_flags_scalar_as_not_reconstructable(tmp_path):
    (tmp_path / "results").mkdir()
    _scalar_artifact(tmp_path / "results" / "r.json")
    prov = build_adopted_provenance(
        source_artifact="results/r.json", study_dir=tmp_path,
        origin_host="h", remote_run_id="r", measured_at="2026-11-10T12:00:00Z")
    assert prov["series_reconstructable"] is False


def test_build_stamp_raises_on_missing_artifact(tmp_path):
    import pytest
    with pytest.raises(FileNotFoundError):
        build_adopted_provenance(
            source_artifact="results/nope.json", study_dir=tmp_path,
            origin_host="h", remote_run_id="r", measured_at="2026-11-10T12:00:00Z")


# --- validate_adopted_run --------------------------------------------------
def _good_run(tmp_path):
    (tmp_path / "results").mkdir(exist_ok=True)
    _series_artifact(tmp_path / "results" / "r.json")
    prov = build_adopted_provenance(
        source_artifact="results/r.json", study_dir=tmp_path,
        origin_host="h", remote_run_id="r", measured_at="2026-11-10T12:00:00Z")
    return {"name": "adopted", "provenance": prov}


def test_validate_clean(tmp_path):
    assert validate_adopted_run(_good_run(tmp_path), tmp_path) == []


def test_validate_ignores_non_adopted_run(tmp_path):
    assert validate_adopted_run({"name": "x", "provenance": {"method": "local"}}, tmp_path) == []


def test_validate_flags_missing_fields(tmp_path):
    run = {"name": "a", "provenance": {"method": ADOPTED_METHOD, "source_artifact": "results/r.json"}}
    (tmp_path / "results").mkdir()
    _series_artifact(tmp_path / "results" / "r.json")
    issues = validate_adopted_run(run, tmp_path)
    assert any("missing provenance fields" in i for i in issues)


def test_validate_flags_sha_mismatch(tmp_path):
    run = _good_run(tmp_path)
    run["provenance"]["source_sha256"] = "deadbeef" * 8
    issues = validate_adopted_run(run, tmp_path)
    assert any("source_sha256 mismatch" in i for i in issues)


def test_validate_flags_dangling_artifact(tmp_path):
    run = _good_run(tmp_path)
    (tmp_path / "results" / "r.json").unlink()
    issues = validate_adopted_run(run, tmp_path)
    assert any("does not exist in this checkout" in i for i in issues)


def test_validate_bare_scalar_guard(tmp_path):
    # series_reconstructable claimed true, but the artifact is a bare scalar
    (tmp_path / "results").mkdir()
    _scalar_artifact(tmp_path / "results" / "r.json")
    prov = build_adopted_provenance(
        source_artifact="results/r.json", study_dir=tmp_path,
        origin_host="h", remote_run_id="r", measured_at="2026-11-10T12:00:00Z",
        series_reconstructable=True)  # force the dishonest claim
    issues = validate_adopted_run({"name": "a", "provenance": prov}, tmp_path)
    assert any("bare" in i for i in issues)


def test_validate_flags_run_of_record_true(tmp_path):
    run = _good_run(tmp_path)
    run["provenance"]["registered_run_of_record"] = True
    issues = validate_adopted_run(run, tmp_path)
    assert any("registered_run_of_record must be false" in i for i in issues)


# --- writer ----------------------------------------------------------------
def test_write_creates_run_entry_and_preserves_others(tmp_path):
    sy = tmp_path / "study.yaml"
    sy.write_text(
        "name: s1\nruns:\n  - name: existing\n    status: completed\n", encoding="utf-8")
    (tmp_path / "results").mkdir()
    _series_artifact(tmp_path / "results" / "r.json")
    prov = build_adopted_provenance(
        source_artifact="results/r.json", study_dir=tmp_path,
        origin_host="h", remote_run_id="r", measured_at="2026-11-10T12:00:00Z")
    assert write_adopted_run(sy, "adopted", prov) is True
    spec = yaml.safe_load(sy.read_text(encoding="utf-8"))
    names = {r["name"] for r in spec["runs"]}
    assert names == {"existing", "adopted"}
    adopted = next(r for r in spec["runs"] if r["name"] == "adopted")
    assert adopted["provenance"]["method"] == ADOPTED_METHOD


# --- linter integration ----------------------------------------------------
def test_linter_integrity_check_fires_on_sha_mismatch(tmp_path):
    from discovery_engine.reporting.linter.checks_report import _check_adopted_run_integrity
    from discovery_engine.reporting.linter.context import _LintContext

    study_dir = tmp_path / "studies" / "s1"
    (study_dir / "results").mkdir(parents=True)
    _series_artifact(study_dir / "results" / "r.json")
    run = _good_run(study_dir)
    run["provenance"]["source_sha256"] = "0" * 64  # corrupt the stamp
    ctx = _LintContext(ws_root=tmp_path, slug="s1", spec={"runs": [run]})
    _check_adopted_run_integrity(ctx)
    assert any(f.check == "adopted_run_integrity" for f in ctx.findings)


def test_linter_integrity_check_clean_passes(tmp_path):
    from discovery_engine.reporting.linter.checks_report import _check_adopted_run_integrity
    from discovery_engine.reporting.linter.context import _LintContext

    study_dir = tmp_path / "studies" / "s1"
    (study_dir / "results").mkdir(parents=True)
    _series_artifact(study_dir / "results" / "r.json")
    ctx = _LintContext(ws_root=tmp_path, slug="s1", spec={"runs": [_good_run(study_dir)]})
    _check_adopted_run_integrity(ctx)
    assert [f for f in ctx.findings if f.check == "adopted_run_integrity"] == []
