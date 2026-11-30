"""Tests for discovery_engine.trials.tracker (local analysis platform)."""
from __future__ import annotations

import textwrap
from pathlib import Path

from discovery_engine.trials.tracker import (
    _field_tree,
    _norm_ts,
    build_tracker_data,
    render_tracker_html,
)


def test_norm_ts_converts_epoch_to_iso():
    iso = _norm_ts(1795969199.0)        # runs.db stores epoch floats
    assert iso.startswith("2026-")      # sorts correctly against ISO git/trace timestamps
    assert _norm_ts("2026-11-29T10:55:33") == "2026-11-29T10:55:33"
    assert _norm_ts(None) == ""
    assert _norm_ts("1795969199") .startswith("2026-")   # numeric string too


def test_field_tree_renders_all_fields_recursively():
    html = _field_tree({"a": 1, "nested": {"b": [1, 2]}, "empty": []})
    assert "a" in html and "nested" in html and "b" in html
    assert "<details" in html            # nested structures are collapsible
    assert "empty" in html


def _trial(tmp_path: Path):
    root = tmp_path / "trial"
    (root / "exchange" / "traces").mkdir(parents=True)
    (root / "exchange" / "traces" / "TRACE-001-x.md").write_text(
        "# TRACE-001 — x\n- observed_at: 2026-11-29\n")
    (root / "developer" / "issues").mkdir(parents=True)
    inv = tmp_path / "ws" / "workspace" / "investigations" / "demo"
    (inv / "studies" / "s1").mkdir(parents=True)
    (tmp_path / "ws" / "workspace.yaml").write_text("name: demo\n")
    (inv / "investigation.yaml").write_text(
        "name: demo\nquestion: Q?\ninputs: {references: [ref1]}\n")
    (inv / "studies" / "s1" / "study.yaml").write_text(textwrap.dedent("""
        name: s1
        status: complete
        report: {verdict: passed}
        runs:
          - name: r1
            run_id: r1
            status: complete
            outcomes: {butyrate: 8.4}
            computed_outcomes:
              _grader: {graded_at: "2026-11-29T16:24:37"}
              t1: {result: PASS, measured_value: 5.9, evaluated_by: code}
    """))
    return root, inv


def test_build_and_render(tmp_path):
    root, inv = _trial(tmp_path)
    data = build_tracker_data(root, inv)
    kinds = {e["kind"] for e in data["events"]}
    assert "run" in kinds and "grade" in kinds and "trace" in kinds
    assert data["counts"]["studies"] == 1
    assert data["counts"]["runs"] == 1
    assert data["counts"]["grades"] == 1
    # accumulation is monotonic in total
    totals = [a["total"] for a in data["accumulation"]]
    assert totals == sorted(totals)
    # declared inputs surface as "reads"
    assert data["reads"]["references"] == ["ref1"]

    html = render_tracker_html(data, refresh_seconds=15)
    assert "<!doctype html>" in html
    assert 'http-equiv="refresh" content="15"' in html
    assert "all fields" in html and "s1" in html and "butyrate" in html  # full study fields embedded
    assert "data-source=" in html                # events are source-tagged for filtering
    # interactive dashboard: tabs, theme toggle, white light theme, migrated panels
    assert 'class="tab' in html and "Overview" in html and "Timeline" in html
    assert 'id="theme"' in html and "data-theme=dark" in html     # light/dark toggle
    assert 'id="dlreport"' in html and "Download report" in html   # report download button
    assert "URL.createObjectURL" in html and "discovery-report-" in html  # one-click HTML report download
    assert "Process integrity" in html and "Trial phases" in html


def test_render_handles_empty_investigation(tmp_path):
    root = tmp_path / "t"
    (root / "exchange" / "traces").mkdir(parents=True)
    inv = tmp_path / "ws" / "workspace" / "investigations" / "empty"
    inv.mkdir(parents=True)
    (tmp_path / "ws" / "workspace.yaml").write_text("name: e\n")
    (inv / "investigation.yaml").write_text("name: empty\n")
    data = build_tracker_data(root, inv)
    render_tracker_html(data)            # must not raise with no events/studies
    assert data["counts"]["studies"] == 0
