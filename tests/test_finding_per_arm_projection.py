"""Increment 2 / Evidence spine, Step 3 (Master Blueprint): a finding is a projection of ITS OWN
arm's observation.

The bug: ``populate_finding_observations`` filled every finding from one ``canonical_run``, so in a
multi-arm study a finding about the high-carbon arm was filled with the baseline arm's measured
value. The fix resolves each finding's ``evidence.from_run`` to its own run; the canonical run
remains the default when a finding names no run.
"""
from __future__ import annotations

from pathlib import Path

from discovery_engine.study.finding_observations import populate_finding_observations
from discovery_engine.study.io import load_yaml_mapping

_MULTIARM = """\
name: multiarm-study

tests:
  - name: frac-test
    measure:
      kind: generation_average
      path: obs.fraction
    pass_if:
      op: in_range
      low: 0.2
      high: 0.5

readouts:
  - name: fraction
    identifier: obs.fraction
    units: fraction

runs:
  - name: run-base
    status: completed
    computed_outcomes:
      frac-test:
        result: PASS
        measured_value: 0.28
        evaluated_by: code
  - name: run-hc
    status: completed
    computed_outcomes:
      frac-test:
        result: PASS
        measured_value: 0.44
        evaluated_by: code

findings:
  - id: F-base
    kind: computational
    status: confirms
    statement: 'baseline arm'
    evidence:
      from_test: frac-test
      from_run: run-base
  - id: F-hc
    kind: computational
    status: confirms
    statement: 'high-carbon arm'
    evidence:
      from_test: frac-test
      from_run: run-hc
"""


def _populate(tmp_path) -> dict:
    d = tmp_path / "multiarm"
    d.mkdir()
    (d / "study.yaml").write_text(_MULTIARM, encoding="utf-8")
    populate_finding_observations(d)
    doc = load_yaml_mapping(d / "study.yaml")
    return {f["id"]: f for f in doc["findings"]}


def test_each_finding_reads_its_own_arm(tmp_path):
    f = _populate(tmp_path)
    assert f["F-base"]["evidence"]["observed"] == 0.28   # NOT the other arm
    assert f["F-hc"]["evidence"]["observed"] == 0.44
    assert f["F-base"]["provenance"]["run_ids"] == ["run-base"]
    assert f["F-hc"]["provenance"]["run_ids"] == ["run-hc"]
