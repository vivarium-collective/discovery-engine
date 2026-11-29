"""Tests for discovery_engine.trials.export (consolidated results bundle)."""
from __future__ import annotations

import json
import textwrap
from pathlib import Path

from discovery_engine.trials.export import build_results_export, render_results_md


def _trial(tmp_path: Path) -> tuple[Path, Path]:
    root = tmp_path / "trial"
    (root / "exchange" / "traces").mkdir(parents=True)
    (root / "exchange" / "traces" / "TRACE-001-x.md").write_text(
        "# TRACE-001 — a finding\n- class: provenance\n")
    (root / "developer" / "issues").mkdir(parents=True)
    (root / "developer" / "issues" / "INC-001-y.md").write_text(
        "# INC-001 — a defect\n- severity: medium\n")
    res = root / "evaluation" / "results"
    res.mkdir(parents=True)
    (res / "baseline-score.99532ba.json").write_text(json.dumps(
        {"total": 0.97, "contract_hash": "sha256:42acbc", "dimensions": {"integrity": {"value": 1.0}}}))
    (res / "pi1-engine-comparison.json").write_text(json.dumps({"verdict": "FLAT", "total_delta": 0.0}))
    inv = tmp_path / "ws" / "workspace" / "investigations" / "demo"
    (inv / "studies" / "s1").mkdir(parents=True)
    (tmp_path / "ws" / "workspace.yaml").write_text("name: demo\n")
    (inv / "investigation.yaml").write_text("name: demo\nquestion: Q?\n")
    (inv / "studies" / "s1" / "study.yaml").write_text(textwrap.dedent("""
        name: s1
        preregistered: {declared_before_runs: true}
        runs: [{name: r1, spec_id: demo, computed_outcomes: {t1: {result: PASS, evaluated_by: code}}}]
        findings: [{id: f1, evidence: {observed: 1.0}, provenance: {run_ids: [r1]}}]
        report: {verdict: passed}
    """))
    return root, inv


def test_export_consolidates_metrics(tmp_path, monkeypatch):
    import discovery_engine.trials.status as S
    from discovery_engine.trials.manifest import ProvenanceAudit
    monkeypatch.setattr(S, "audit_provenance",
                        lambda m, repo, **k: ProvenanceAudit(True, [], "0.7.6", "0.7.6", "99532ba"))
    root, inv = _trial(tmp_path)
    d = build_results_export(root, inv)
    assert d["measures"]["integrity_pi1"]["baseline"]["total"] == 0.97
    assert d["measures"]["integrity_pi1"]["before_after"]["verdict"] == "FLAT"
    assert d["study_trajectory"]["n_studies"] == 1
    assert [i["id"] for i in d["incidents"]] == ["INC-001-y"]
    assert [t["id"] for t in d["instrumentation_traces"]] == ["TRACE-001-x"]
    assert any("paired trial" in c.lower() for c in d["claim_ladder_framing"])
    # every number serialises + renders
    json.loads(json.dumps(d, default=str))
    md = render_results_md(d)
    assert "Headline numbers" in md and "FLAT" in md and "Δ+0.000" in md
