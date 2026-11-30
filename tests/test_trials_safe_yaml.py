"""Tests for discovery_engine.trials._safe_yaml — a malformed study file flags, never crashes."""
from __future__ import annotations

from discovery_engine.trials._safe_yaml import load_yaml


def test_malformed_yaml_returns_marker_not_raise(tmp_path):
    d = tmp_path / "s10-bad"
    d.mkdir()
    # an unquoted colon in a prose value — the exact failure that crashed the tracker
    (d / "study.yaml").write_text("name: s10\nnote: the prediction is the exception: it holds in 66%\n")
    doc = load_yaml(d / "study.yaml")
    assert isinstance(doc, dict)
    assert doc.get("_parse_error")           # flagged
    assert doc.get("name") == "s10-bad"       # names the study so a view can show which one


def test_good_yaml_parses(tmp_path):
    d = tmp_path / "s1"
    d.mkdir()
    (d / "study.yaml").write_text("name: s1\nstatus: complete\n")
    doc = load_yaml(d / "study.yaml")
    assert doc["name"] == "s1" and "_parse_error" not in doc


def test_missing_file_does_not_raise(tmp_path):
    # must not raise regardless of which underlying loader is used
    out = load_yaml(tmp_path / "nope" / "study.yaml")
    assert out is None or isinstance(out, dict)
