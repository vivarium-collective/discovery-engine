"""E2.4: the engine renders template figures (band_overlay, per-arm comparison) natively.

A band_overlay / arm_comparison is fully specified by a behavior test's acceptance band
plus the runs' measured values — no prose — so the engine renders it deterministically,
writes a PNG + a numbers-only spec under the study, and attaches a visualizations[] entry.
A figure with an opaque band, no measured runs, or a non-template form is left for /viva:viz.
"""
from __future__ import annotations

import json

import pytest
import yaml

from discovery_engine.viz.render import (
    band_from_pass_if, is_template_form, measured_series, render_study_figures,
    render_template_figure, resolve_test)


def _study():
    return {"name": "colony", "observables": ["biological/edge_core_ratio"],
            "behavior_tests": [{"name": "edge_core",
                                "measure": {"kind": "observable", "path": "biological/edge_core_ratio"},
                                "pass_if": {"op": "range", "low": 0.2, "high": 0.5}}],
            "runs": [
                {"name": "baseline", "variant": "ctrl",
                 "computed_outcomes": {"edge_core": {"measured_value": 0.34, "result": "PASS"}}},
                {"name": "high-adh", "variant": "adh",
                 "computed_outcomes": {"edge_core": {"measured_value": 0.62, "result": "FAIL"}}},
                {"name": "low-adh", "variant": "low",
                 "computed_outcomes": {"edge_core": {"measured_value": 0.25, "result": "PASS"}}}]}


def _prop(form, test="edge_core", obs="biological/edge_core_ratio", run_ids=None, pid="vp:1"):
    return {"id": pid, "study": "colony", "source": {"behavior_test": test, "observable": obs},
            "suggested": {"form": form, "title": f"{obs} {form}",
                          "data_source": {"observable": obs, "run_ids": run_ids or []}}}


# --- pure extraction ---

def test_band_from_the_four_op_families():
    assert band_from_pass_if({"op": "range", "low": 0.2, "high": 0.5}) == {"kind": "range", "low": 0.2, "high": 0.5}
    assert band_from_pass_if({"op": "<=", "value": 5}) == {"kind": "upper", "value": 5.0}
    assert band_from_pass_if({"op": "min_ge", "threshold": 1.2}) == {"kind": "lower", "value": 1.2}
    assert band_from_pass_if({"op": "==", "target": 3}) == {"kind": "target", "value": 3.0}


def test_an_opaque_or_nonnumeric_band_is_not_plottable():
    assert band_from_pass_if({"op": "in_set", "values": [1, 2]}) is None          # opaque reduction
    assert band_from_pass_if({"op": "memory_on_ge_30pct"}) is None                 # custom op string
    assert band_from_pass_if({"op": "range", "low": None, "high": 3}) is None       # unfinished scaffold
    assert band_from_pass_if(None) is None


def test_resolve_test_by_name_then_by_observable():
    s = _study()
    assert resolve_test(s, "edge_core", None)["name"] == "edge_core"
    assert resolve_test(s, None, "biological/edge_core_ratio")["name"] == "edge_core"
    assert resolve_test(s, "nope", "nope") is None


def test_measured_series_is_numbers_only_and_run_scoped():
    s = _study()
    pts = measured_series(s, "edge_core", None)
    assert [p["value"] for p in pts] == [0.34, 0.62, 0.25]
    assert [p["arm"] for p in pts] == ["ctrl", "adh", "low"]
    assert [p["result"] for p in pts] == ["PASS", "FAIL", "PASS"]
    # restricting to run_ids filters by name/run_id
    assert [p["label"] for p in measured_series(s, "edge_core", ["baseline"])] == ["baseline"]
    # a per-generation (non-scalar) measured_value is not a band_overlay point
    s["runs"][0]["computed_outcomes"]["edge_core"]["measured_value"] = {"g0": 0.3}
    assert len(measured_series(s, "edge_core", None)) == 2


def test_is_template_form():
    assert is_template_form("band_overlay")
    assert is_template_form("arm_comparison") and is_template_form("per_arm_comparison")
    assert not is_template_form("prediction_bands")
    assert not is_template_form(None)


# --- render + attach ---

def test_band_overlay_renders_a_png_a_spec_and_attaches(tmp_path):
    pytest.importorskip("matplotlib")
    (tmp_path / "study.yaml").write_text(yaml.safe_dump(_study()), encoding="utf-8")
    res = render_template_figure(_study(), _prop("band_overlay"), tmp_path)
    assert res["form"] == "band_overlay" and res["points"] == 3 and res["attached"] is True
    png = tmp_path / res["chart"]
    assert png.exists() and png.stat().st_size > 1000                 # a real PNG, not an empty stub
    spec = json.loads((tmp_path / res["spec"]).read_text())
    assert spec["band"] == {"kind": "range", "low": 0.2, "high": 0.5}
    assert [p["value"] for p in spec["points"]] == [0.34, 0.62, 0.25]
    assert spec["generated_by"] == "engine"
    doc = yaml.safe_load((tmp_path / "study.yaml").read_text())
    assert doc["visualizations"][0]["chart"] == res["chart"]
    assert doc["visualizations"][0]["form"] == "band_overlay"


def test_per_arm_comparison_renders(tmp_path):
    pytest.importorskip("matplotlib")
    (tmp_path / "study.yaml").write_text(yaml.safe_dump(_study()), encoding="utf-8")
    res = render_template_figure(_study(), _prop("per_arm_comparison"), tmp_path)
    assert res is not None and (tmp_path / res["chart"]).exists()


def test_a_custom_form_is_not_rendered(tmp_path):
    (tmp_path / "study.yaml").write_text(yaml.safe_dump(_study()), encoding="utf-8")
    assert render_template_figure(_study(), _prop("prediction_bands"), tmp_path) is None
    assert not (tmp_path / "charts").exists()                          # nothing written


def test_an_opaque_band_declines_rather_than_rendering_empty(tmp_path):
    s = _study()
    s["behavior_tests"][0]["pass_if"] = {"op": "in_set", "values": ["A"]}
    (tmp_path / "study.yaml").write_text(yaml.safe_dump(s), encoding="utf-8")
    assert render_template_figure(s, _prop("band_overlay"), tmp_path) is None


def test_no_measured_runs_declines(tmp_path):
    s = _study()
    s["runs"] = []                                                     # proposed but not yet run
    (tmp_path / "study.yaml").write_text(yaml.safe_dump(s), encoding="utf-8")
    assert render_template_figure(s, _prop("band_overlay"), tmp_path) is None


def test_render_study_figures_splits_rendered_from_routed(tmp_path):
    pytest.importorskip("matplotlib")
    (tmp_path / "study.yaml").write_text(yaml.safe_dump(_study()), encoding="utf-8")
    props = [_prop("band_overlay", pid="vp:1"), _prop("per_arm_comparison", pid="vp:2"),
             _prop("prediction_bands", pid="vp:3")]
    summ = render_study_figures(_study(), tmp_path, props)
    assert {r["id"] for r in summ["rendered"]} == {"vp:1", "vp:2"}
    assert summ["routed"] == ["vp:3"]


def test_rendering_is_idempotent(tmp_path):
    pytest.importorskip("matplotlib")
    (tmp_path / "study.yaml").write_text(yaml.safe_dump(_study()), encoding="utf-8")
    render_template_figure(_study(), _prop("band_overlay"), tmp_path)
    doc = yaml.safe_load((tmp_path / "study.yaml").read_text())
    res2 = render_template_figure(doc, _prop("band_overlay"), tmp_path)       # re-render
    assert res2["attached"] is False                                          # not re-attached
    assert len(yaml.safe_load((tmp_path / "study.yaml").read_text())["visualizations"]) == 1
