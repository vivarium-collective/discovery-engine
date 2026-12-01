"""TRACE-010 — the readiness linter must not report a file 'clean' that a strict
yaml.safe_load cannot parse (it was silently skipped before)."""
from __future__ import annotations

from discovery_engine.reporting.linter.context import scan_strict_yaml


def _ws(tmp_path):
    (tmp_path / "workspace.yaml").write_text("name: test-ws\n", encoding="utf-8")
    return tmp_path


def test_scan_flags_unparseable_study(tmp_path):
    _ws(tmp_path)
    sdir = tmp_path / "studies"
    (sdir / "ok").mkdir(parents=True)
    (sdir / "ok" / "study.yaml").write_text("name: ok\ntitle: a fine study\n", encoding="utf-8")
    (sdir / "bad").mkdir(parents=True)
    # an unquoted prose scalar with a colon-space — safe_load raises (mapping
    # values not allowed here); the lenient path used to skip it silently.
    (sdir / "bad" / "study.yaml").write_text(
        "name: bad\nrole: the model: overclaims on glucose\n", encoding="utf-8")

    findings = scan_strict_yaml(tmp_path)
    hits = {(f.study_slug, f.check, f.level) for f in findings}
    assert ("bad", "yaml_strict_parse", "error") in hits
    assert not any(f.study_slug == "ok" for f in findings)
    bad = next(f for f in findings if f.study_slug == "bad")
    assert "does not parse under strict yaml.safe_load" in bad.message


def test_scan_flags_unparseable_investigation(tmp_path):
    _ws(tmp_path)
    idir = tmp_path / "investigations" / "inv1"
    idir.mkdir(parents=True)
    idir.joinpath("investigation.yaml").write_text(
        "name: inv1\nrole: a: b: c broken\n", encoding="utf-8")
    findings = scan_strict_yaml(tmp_path)
    assert any(f.study_slug == "inv1" and f.check == "yaml_strict_parse" for f in findings)


def test_scan_clean_workspace_has_no_findings(tmp_path):
    _ws(tmp_path)
    sdir = tmp_path / "studies" / "ok"
    sdir.mkdir(parents=True)
    sdir.joinpath("study.yaml").write_text(
        "name: ok\nrole: 'a quoted: colon is fine'\n", encoding="utf-8")
    assert scan_strict_yaml(tmp_path) == []


def test_strict_parse_check_registered():
    from discovery_engine.reporting.linter.engine import CHECKS
    assert "yaml_strict_parse" in CHECKS


def test_lint_workspace_report_includes_strict_scan(tmp_path):
    from discovery_engine.reporting.linter.engine import lint_workspace_report
    _ws(tmp_path)
    sdir = tmp_path / "studies" / "bad"
    sdir.mkdir(parents=True)
    sdir.joinpath("study.yaml").write_text("name: bad\nx: y: z broken\n", encoding="utf-8")
    findings = lint_workspace_report(tmp_path)
    assert any(f.check == "yaml_strict_parse" and f.study_slug == "bad" for f in findings)
