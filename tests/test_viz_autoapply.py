"""E2.4 (2/2): a drive auto-applies TEMPLATE figures natively (no /viva:viz subagent).

A `visualize` request defaults to the `auto` gate, so run_requests reaches its CLI-verb
branch. For a band_overlay / per-arm comparison the engine now renders the figure itself
(deterministic) and reports `applied`; a custom / opaque / not-yet-run figure falls through
to the apply_cli_verb (/viva:viz) seam exactly as before.
"""
from __future__ import annotations

import builtins

import pytest
import yaml

from discovery_engine.phases.generation import GenerationRequest
from discovery_engine.phases.generation_apply import run_requests


def _ws(tmp_path, form="band_overlay", runs=True, band=None):
    ws = tmp_path / "ws"
    sd = ws / "investigations" / "inv" / "studies" / "colony"
    sd.mkdir(parents=True)
    (ws / "workspace.yaml").write_text("name: ws\n", encoding="utf-8")
    study = {"name": "colony", "observables": ["bio/x"],
             "behavior_tests": [{"name": "t", "measure": {"kind": "observable", "path": "bio/x"},
                                 "pass_if": band or {"op": "range", "low": 0.2, "high": 0.5}}],
             "runs": ([{"name": "r1", "variant": "c",
                        "computed_outcomes": {"t": {"measured_value": 0.33, "result": "PASS"}}}]
                      if runs else [])}
    (sd / "study.yaml").write_text(yaml.safe_dump(study), encoding="utf-8")
    inv = {"name": "inv", "studies": ["colony"], "cycle_proposals": [
        {"kind": "viz", "id": "vp:1", "study": "colony", "source": {"behavior_test": "t"},
         "status": "accepted",
         "suggested": {"form": form, "title": "x vs band", "data_source": {"observable": "bio/x"}}}]}
    (ws / "investigations" / "inv" / "investigation.yaml").write_text(yaml.safe_dump(inv), encoding="utf-8")
    return ws, sd


def _req(target="vp:1", rid="r-1"):
    return GenerationRequest(kind="visualize", target=target, produces="viz_spec/v1",
                             rationale="", context={}, value={}, provenance={}, gate="auto",
                             skill="viva:viz", id=rid)


def _run(ws, reqs):
    routed = []

    def cli(req):
        routed.append(req.target)
        return {"status": "applied", "applied_to": [f"/viva:viz {req.target}"]}

    outs = run_requests(reqs, fill=lambda r: None, ws_root=ws, inv_slug="inv", apply_cli_verb=cli)
    return outs, routed


def test_a_template_figure_renders_natively_not_via_viva_viz(tmp_path):
    pytest.importorskip("matplotlib")
    ws, sd = _ws(tmp_path, form="band_overlay")
    outs, routed = _run(ws, [_req()])
    assert outs[0]["outcome"] == "applied"
    assert outs[0]["applied_to"] == ["charts/t-band-overlay.png"]
    assert routed == []                                              # the subagent was NOT used
    assert (sd / "charts" / "t-band-overlay.png").exists()
    viz = yaml.safe_load((sd / "study.yaml").read_text())["visualizations"][0]
    assert viz["origin"]["ref"] == "vp:1"                           # ties back for proposal close


def test_a_custom_figure_falls_through_to_viva_viz(tmp_path):
    ws, sd = _ws(tmp_path, form="prediction_bands")
    outs, routed = _run(ws, [_req()])
    assert routed == ["vp:1"]                                        # routed to the subagent
    assert outs[0]["applied_to"] == ["/viva:viz vp:1"]
    assert not (sd / "charts").exists()


def test_an_unrun_template_falls_through_to_viva_viz(tmp_path):
    ws, sd = _ws(tmp_path, form="band_overlay", runs=False)         # proposed but no measured run
    _, routed = _run(ws, [_req()])
    assert routed == ["vp:1"]


def test_missing_matplotlib_falls_through_without_crashing(tmp_path, monkeypatch):
    ws, sd = _ws(tmp_path, form="band_overlay")
    real_import = builtins.__import__

    def no_mpl(name, *a, **k):
        if name == "matplotlib" or name.startswith("matplotlib."):
            raise ModuleNotFoundError("No module named 'matplotlib'")
        return real_import(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", no_mpl)
    outs, routed = _run(ws, [_req()])
    assert routed == ["vp:1"]                                        # degraded to /viva:viz, no crash
    assert outs[0]["outcome"] == "applied"                           # (the cli seam applied it)


def test_no_applier_queues_without_native_render(tmp_path):
    # a drive with neither a native render (custom form) nor an applier queues the figure
    ws, sd = _ws(tmp_path, form="prediction_bands")
    outs = run_requests([_req()], fill=lambda r: None, ws_root=ws, inv_slug="inv")
    assert outs[0]["outcome"] == "queued_for_review"
