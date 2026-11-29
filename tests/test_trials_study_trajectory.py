"""Tests for discovery_engine.trials.study_trajectory (study-driven execution capture)."""
from __future__ import annotations

import textwrap
from pathlib import Path

from discovery_engine.trials.study_trajectory import reconstruct_study_trajectory

STUDY = textwrap.dedent("""
    name: s1-demo
    phase: Decide
    status: complete
    kind: confirmatory
    preregistered:
      declared_before_runs: true
    runs:
      - name: r1
        status: complete
        computed_outcomes:
          _grader: {version: x}
          test_a: {result: PASS, measured_value: 5.0, evaluated_by: code}
          test_b: {result: PASS, measured_value: 2.0, evaluated_by: code}
    behavior_tests:
      - {name: test_a}
      - {name: test_b}
    findings:
      - id: f1
        tier: observation
        evidence: {from_test: test_a, observed: 5.0}
        provenance: {run_ids: [r1]}
      - id: f2
        tier: mechanism
        evidence: {from_test: test_b}   # no observed → not run-linked
        provenance: {run_ids: [r1]}
    report: {verdict: passed}
    conclusion_verdicts:
      regression_compatibility: {result: passed}
      biological_validation: {result: needs_calibration}
""")


def _investigation(tmp_path: Path, studies: dict) -> Path:
    d = tmp_path / "inv"
    (d / "studies").mkdir(parents=True)
    (d / "investigation.yaml").write_text("name: demo\n", encoding="utf-8")
    for slug, body in studies.items():
        sd = d / "studies" / slug
        sd.mkdir()
        (sd / "study.yaml").write_text(body, encoding="utf-8")
    return d


def test_single_study_rollup(tmp_path):
    traj = reconstruct_study_trajectory(_investigation(tmp_path, {"s1-demo": STUDY}))
    assert traj.rollup["n_studies"] == 1
    assert traj.rollup["n_runs"] == 1
    assert traj.rollup["n_tests"] == 2
    assert traj.rollup["tests_passed"] == 2
    assert traj.rollup["graded_by_code"] == 2 and traj.rollup["graded_by_agent"] == 0
    assert traj.rollup["preregistered_studies"] == 1
    assert traj.rollup["n_findings"] == 2
    assert traj.rollup["findings_run_linked"] == 1   # f2 has no observed value
    s = traj.studies[0]
    assert s.report_verdict == "passed"
    assert s.conclusion_verdicts["biological_validation"] == "needs_calibration"


def test_multi_study_aggregation(tmp_path):
    s2 = STUDY.replace("s1-demo", "s2-demo")
    traj = reconstruct_study_trajectory(_investigation(tmp_path, {"s1-demo": STUDY, "s2-demo": s2}))
    assert traj.rollup["n_studies"] == 2
    assert traj.rollup["n_runs"] == 2
    assert traj.rollup["tests_passed"] == 4


def test_no_studies_is_empty_not_error(tmp_path):
    d = tmp_path / "inv"
    d.mkdir()
    (d / "investigation.yaml").write_text("name: demo\n", encoding="utf-8")
    traj = reconstruct_study_trajectory(d)
    assert traj.rollup["n_studies"] == 0
    assert traj.studies == []
    assert "STUDY-EXECUTION TRAJECTORY" in traj.render()
