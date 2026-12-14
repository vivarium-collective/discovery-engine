"""E1.5: turn graded runs into finding skeletons.

Grades never reach the competing hypotheses until a finding cites them;
populate-observations only fills findings that already exist. This derives a finding
SKELETON (the measured numbers only — never authored) for each graded arm with no
finding, so the per-arm tallies update before any prose is written.
"""
from __future__ import annotations

import yaml

from discovery_engine.phases.finding_skeletons import (
    finding_skeletons, materialize_finding_skeletons, skeleton_id)
from discovery_engine.phases.hypotheses import per_arm_support


def _arm(name, gd, val, result="PASS", evaluated_by="code", measured=True):
    out = {"evaluated_by": evaluated_by, "result": result,
           "measured_value": val if measured else None}
    return {"name": name, "params": {"glucose_diffusion": gd},
            "computed_outcomes": {"edge_core": out}}


def _colony(findings=None):
    return {"name": "colony",
            "behavior_tests": [{"name": "edge_core", "measure": {"field": "ratio"}}],
            "runs": [_arm("r1", 0.3, 1.40), _arm("r2", 0.5, 1.93),
                     _arm("r3", 0.7, 2.4), _arm("r4", 0.9, 3.1)],
            "findings": findings or []}


def test_four_graded_arms_yield_four_skeletons_with_numbers():
    sk = finding_skeletons(_colony())
    assert len(sk) == 4
    s = sk[0]
    assert s["evidence"]["from_test"] == "edge_core"
    assert s["evidence"]["measure"] == "ratio"          # resolved from the test's measure.field
    assert s["evidence"]["observed"] == 1.40
    assert s["evidence"]["params"] == {"glucose_diffusion": 0.3}
    assert s["provenance"]["run_ids"] == ["r1"]
    assert "statement" not in s and "status" not in s   # numbers only; prose authored later


def test_skeletons_carry_no_prose_so_tallies_update_before_interpretation():
    study = _colony()
    study["findings"] = finding_skeletons(study)
    h = {"id": "h-diff", "study": "colony",
         "predictions": [{"observable": "ratio", "expected": {"low": 1.5, "high": 2.5},
                          "intervention": {"glucose_diffusion": 0.5}}]}
    rows = per_arm_support(h, [study])
    assert len(rows) == 4                               # every arm now feeds the per-arm table


def test_only_a_settled_code_verdict_becomes_a_skeleton():
    runs = [_arm("r1", 0.3, 1.4, evaluated_by="agent"),      # agent-graded → not yet a verdict
            _arm("r2", 0.5, 1.9, result=None),               # ungraded
            _arm("r3", 0.7, 2.4, measured=False),            # no measured_value
            _arm("r4", 0.9, 3.1)]                            # the one real code PASS
    study = {"name": "colony", "behavior_tests": [{"name": "edge_core"}], "runs": runs, "findings": []}
    sk = finding_skeletons(study)
    assert len(sk) == 1 and sk[0]["provenance"]["run_ids"] == ["r4"]


def test_a_test_already_interpreted_yields_no_skeleton():
    study = _colony(findings=[{"id": "F-01", "evidence": {"from_test": "edge_core",
                                                          "observed": 1.4, "params": {"glucose_diffusion": 0.3}}}])
    # every run grades the SAME test 'edge_core', which F-01 interprets → nothing new
    assert finding_skeletons(study) == []


def test_skeleton_id_is_stable_and_content_addressed():
    assert skeleton_id("colony", "edge_core", "r1") == skeleton_id("colony", "edge_core", "r1")
    assert skeleton_id("colony", "edge_core", "r1") != skeleton_id("colony", "edge_core", "r2")


def test_materialize_writes_skeletons_and_is_idempotent(tmp_path):
    sp = tmp_path / "study.yaml"
    sp.write_text(yaml.safe_dump(_colony()), encoding="utf-8")
    written = materialize_finding_skeletons(sp)
    assert len(written) == 4
    doc = yaml.safe_load(sp.read_text())
    assert len(doc["findings"]) == 4
    assert {f["evidence"]["observed"] for f in doc["findings"]} == {1.40, 1.93, 2.4, 3.1}
    # second call writes nothing — the skeletons are already present (idempotent)
    assert materialize_finding_skeletons(sp) == []
    assert len(yaml.safe_load(sp.read_text())["findings"]) == 4


def test_cli_materialize_findings(tmp_path, capsys):
    from discovery_engine.discover.cli import main
    (tmp_path / "investigations" / "demo").mkdir(parents=True)
    (tmp_path / "investigations" / "demo" / "investigation.yaml").write_text(
        yaml.safe_dump({"name": "demo", "studies": ["colony"]}))
    (tmp_path / "studies" / "colony").mkdir(parents=True)
    (tmp_path / "studies" / "colony" / "study.yaml").write_text(yaml.safe_dump(_colony()))
    rc = main(["--workspace", str(tmp_path), "materialize-findings", "demo", "--json"])
    assert rc == 0
    import json
    out = json.loads(capsys.readouterr().out)
    assert out["total"] == 4 and len(out["materialized"]["colony"]) == 4
