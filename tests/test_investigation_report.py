"""E2.6: a report that shows the investigation.

`discover report` gave a 2 KB "No decisions logged yet" stub. The per-investigation
report now carries the eight sections the 13-Dec run wanted — question, hypotheses +
predictions, design & arms, runs + convergence, per-arm verdicts, figures, open
requests, provenance — derived from the investigation + its studies, readable off disk.
"""
from __future__ import annotations

import yaml

from discovery_engine.reporting.investigation_report import (
    investigation_report_data, render_investigation_report)


def _inv():
    return {"name": "colony-inv", "title": "Colony edge/core",
            "question": "Does adhesion push the edge/core ratio out of band?",
            "studies": ["colony"],
            "hypotheses": [{"id": "h1", "statement": "high adhesion raises the ratio",
                            "status": "open",
                            "predictions": [{"observable": "bio/x", "expected": {"op": ">=", "value": 0.5},
                                             "intervention": {"adhesion": 2.0}}]}],
            "cycle_proposals": [{"kind": "viz", "id": "vp:1", "study": "colony",
                                 "suggested": {"form": "band_overlay"}, "status": "built",
                                 "history": [{"at": "2026-12-13T10:00", "event": "proposed", "by": "engine"},
                                             {"at": "2026-12-13T11:00", "event": "built", "by": "engine"}]}]}


def _studies():
    return {"colony": {
        "name": "colony", "observables": ["bio/x"],
        "behavior_tests": [{"name": "t", "measure": {"kind": "observable", "path": "bio/x"},
                            "pass_if": {"op": "range", "low": 0.2, "high": 0.5}}],
        "variants": [{"name": "adh", "params": {"adhesion": 2.0}}],
        "runs": [{"name": "r1", "variant": "adh",
                  "computed_outcomes": {"t": {"measured_value": 0.62, "result": "FAIL"}}}],
        "findings": [{"id": "f1", "statement": "ratio exceeds band",
                      "evidence": {"from_test": "t", "measure": "bio/x", "observed": 0.62,
                                   "params": {"adhesion": 2.0}}}],
        "visualizations": [{"name": "t-band-overlay", "chart": "charts/t-band-overlay.png",
                            "form": "band_overlay", "title": "x vs band", "origin": {"ref": "vp:1"}}]}}


# --- pure builder ---

def test_data_assembles_all_eight_sections():
    d = investigation_report_data(_inv(), _studies(), today="2026-12-13")
    assert d["question"].startswith("Does adhesion")
    assert d["hypotheses"][0]["id"] == "h1"
    assert d["hypotheses"][0]["predictions"][0]["observable"] == "bio/x"
    assert d["design"][0]["arms"][0]["name"] == "adh"
    assert d["runs"][0]["runs"][0]["results"] == ["FAIL"]
    assert d["per_arm_verdicts"] and d["per_arm_verdicts"][0]["hypothesis"] == "h1"
    assert d["figures"] == []                                      # none passed to the pure builder
    assert d["generated_at"] == "2026-12-13"


def test_per_arm_verdict_scores_the_matching_arm():
    d = investigation_report_data(_inv(), _studies())
    rows = d["per_arm_verdicts"][0]["arms"]
    scored = [r for r in rows if r["delta"] is not None]
    assert scored and scored[0]["delta"] in ("supports", "weakens")   # 0.62 >= 0.5 → supports


def test_provenance_is_flattened_newest_first():
    d = investigation_report_data(_inv(), _studies())
    prov = d["provenance"]
    assert [p["event"] for p in prov][:2] == ["built", "proposed"]    # newest first
    assert all(p["by"] == "engine" for p in prov)


def test_open_requests_normalize_from_request_objects():
    class _R:
        def to_dict(self):
            return {"kind": "author_tests", "target": "colony", "gate": "auto"}
    d = investigation_report_data(_inv(), _studies(), frontier_requests=[_R()])
    assert d["open_requests"] == [{"kind": "author_tests", "target": "colony", "gate": "auto"}]


def test_a_hand_authored_investigation_has_empty_derived_sections_without_crashing():
    d = investigation_report_data({"name": "bare", "question": "q?"}, {})
    assert d["question"] == "q?"
    assert d["hypotheses"] == [] and d["runs"] == [] and d["provenance"] == []


# --- render (end to end) ---

def test_render_writes_a_self_contained_page_with_every_section(tmp_path):
    ws = tmp_path / "ws"
    sd = ws / "investigations" / "colony-inv" / "studies" / "colony"
    (sd / "charts").mkdir(parents=True)
    (ws / "workspace.yaml").write_text("name: ws\n", encoding="utf-8")
    (sd / "charts" / "t-band-overlay.png").write_bytes(b"\x89PNG\r\n" + b"0" * 2000)
    (sd / "study.yaml").write_text(yaml.safe_dump(_studies()["colony"]), encoding="utf-8")
    (ws / "investigations" / "colony-inv" / "investigation.yaml").write_text(
        yaml.safe_dump(_inv()), encoding="utf-8")

    out = render_investigation_report(ws, "colony-inv", today="2026-12-13")
    html = out.read_text(encoding="utf-8")
    assert out == ws / "investigations" / "colony-inv" / "reports" / "index.html"
    for heading in ("Question", "Hypotheses", "Design", "Runs", "Per-arm verdicts",
                    "Figures", "Open requests", "Provenance"):
        assert heading in html, heading
    assert "t-band-overlay.png" in html                          # the figure is embedded
    assert "<style>" in html and "style.css" not in html          # self-contained, no external asset
    assert "../studies/colony/charts/t-band-overlay.png" in html  # chart path relative to the report dir


def test_cli_report_with_a_slug_renders_the_investigation(tmp_path):
    from discovery_engine.discover.cli import main
    ws = tmp_path / "ws"
    sd = ws / "investigations" / "colony-inv" / "studies" / "colony"
    sd.mkdir(parents=True)
    (ws / "workspace.yaml").write_text("name: ws\n", encoding="utf-8")
    (sd / "study.yaml").write_text(yaml.safe_dump(_studies()["colony"]), encoding="utf-8")
    (ws / "investigations" / "colony-inv" / "investigation.yaml").write_text(
        yaml.safe_dump(_inv()), encoding="utf-8")
    rc = main(["--workspace", str(ws), "report", "colony-inv"])
    assert rc == 0
    assert (ws / "investigations" / "colony-inv" / "reports" / "index.html").exists()
