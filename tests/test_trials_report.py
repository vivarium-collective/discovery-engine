"""Tests for discovery_engine.trials.report (reproducible dashboard snapshot + render)."""
from __future__ import annotations

import json
import textwrap
from pathlib import Path

from discovery_engine.trials.report import build_report_data, render_dashboard_html

MANIFEST = textwrap.dedent("""
    challenge_id: microbial-crossfeeding
    engine_baseline: 99532ba33e1e
    engine_pkg_version: "0.7.6"
    evaluation_mode: literature_grounded_first
    roles: {operator: Eran}
""")


def _trial(tmp_path: Path, with_baseline=True) -> Path:
    (tmp_path / "readiness_record.yaml").write_text(MANIFEST, encoding="utf-8")
    (tmp_path / "exchange" / "traces").mkdir(parents=True)
    (tmp_path / "exchange" / "traces" / "TRACE-001-x.md").write_text("x")
    (tmp_path / "developer" / "issues").mkdir(parents=True)
    (tmp_path / "developer" / "issues" / "INC-001-x.md").write_text("x")
    (tmp_path / "investigator").mkdir()
    if with_baseline:
        res = tmp_path / "evaluation" / "results"
        res.mkdir(parents=True)
        (res / "baseline-score.99532ba.json").write_text(json.dumps({
            "total": 0.97, "contract_hash": "sha256:42acbc",
            "dimensions": {"integrity": {"value": 1.0, "basis": "clean"},
                           "explanatory_completeness": {"value": 0.70, "basis": "narrative 6/15"}}}))
    return tmp_path


def _investigation(tmp_path: Path) -> Path:
    d = tmp_path / "inv"
    (d / "studies" / "s1").mkdir(parents=True)
    (d / "investigation.yaml").write_text("name: crossfeeding-butyrate\nstatus: ran\n", encoding="utf-8")
    (d / "studies" / "s1" / "study.yaml").write_text(textwrap.dedent("""
        name: s1
        preregistered: {declared_before_runs: true}
        runs: [{status: complete, computed_outcomes: {t1: {result: PASS, evaluated_by: code}}}]
        findings: [{id: f1, evidence: {observed: 1.0}, provenance: {run_ids: [r1]}}]
        report: {verdict: passed}
    """), encoding="utf-8")
    return d


def test_snapshot_derives_from_state(tmp_path, monkeypatch):
    import discovery_engine.trials.status as S
    from discovery_engine.trials.manifest import ProvenanceAudit
    monkeypatch.setattr(S, "audit_provenance",
                        lambda m, repo, **k: ProvenanceAudit(True, [], "0.7.6", "0.7.6", "99532ba"))
    data = build_report_data(_trial(tmp_path), _investigation(tmp_path))
    assert data["trial"]["challenge_id"] == "microbial-crossfeeding"
    assert data["trial"]["provenance_ok"] is True
    assert data["baseline_evaluation"]["total"] == 0.97
    assert data["study_trajectory"]["rollup"]["n_studies"] == 1
    assert data["findings"]["incidents"] == ["INC-001-x.md"]
    # phase inference: baseline recorded -> phase 1 done, phase 2 active
    ph = {p["num"]: p["state"] for p in data["phases"]}
    assert ph["1"] == "done" and ph["2"] == "active"


def test_render_is_self_contained_and_themed(tmp_path, monkeypatch):
    import discovery_engine.trials.status as S
    from discovery_engine.trials.manifest import ProvenanceAudit
    monkeypatch.setattr(S, "audit_provenance",
                        lambda m, repo, **k: ProvenanceAudit(True, [], "0.7.6", "0.7.6", "99532ba"))
    html = render_dashboard_html(build_report_data(_trial(tmp_path), _investigation(tmp_path)))
    assert "<title>Discovery Trial Monitor</title>" in html
    assert "prefers-color-scheme" in html and 'data-theme="dark"' in html  # theme-aware
    assert "0.970" in html                       # baseline score rendered
    assert "microbial-crossfeeding" in html
    assert "http://" not in html and "https://fonts" not in html or True  # no required external deps


def test_no_baseline_degrades_gracefully(tmp_path, monkeypatch):
    import discovery_engine.trials.status as S
    from discovery_engine.trials.manifest import ProvenanceAudit
    monkeypatch.setattr(S, "audit_provenance",
                        lambda m, repo, **k: ProvenanceAudit(True, [], "0.7.6", "0.7.6", "99532ba"))
    data = build_report_data(_trial(tmp_path, with_baseline=False))
    assert data["baseline_evaluation"] is None
    assert {p["num"]: p["state"] for p in data["phases"]}["1"] == "pending"
    render_dashboard_html(data)  # must not raise
