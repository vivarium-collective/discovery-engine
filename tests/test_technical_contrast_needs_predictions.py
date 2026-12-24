"""Increment 1 / Safety patch, Step 3 (Master Blueprint): stop synthetic rival minting.

A broad technical/sanity ``pass_if`` band (e.g. a non-negativity ceiling ``[0, 30]``) is not a
meaningful causal contrast. The engine must NOT mint ``formalism-artifact`` / ``real-divergence``
rival hypotheses from it, nor resolve a revision mechanistically on an in-band pass of it. Instead
it records a ``needs_predictions`` design obligation and leaves the revision scientifically
unevaluated. "Safety range [0, 30] passes -> technical pass only; no mechanistic promotion."
"""
from __future__ import annotations

from discovery_engine import discover
from discovery_engine.phases.model_revision import scientific_contrast
from discovery_engine.study.io import load_yaml, save_yaml_atomic

C2D = "json.tool.main"  # resolves (stdlib)
C3D = "discovery_engine.phases.model_architect.build_catalog"  # resolves


# ---- the classifier ------------------------------------------------------------------------

def test_scientific_contrast_classifier():
    assert scientific_contrast({"low": 0.3, "high": 0.8})     # two-sided, positive floor
    assert not scientific_contrast({"low": 0, "high": 30})    # sanity ceiling anchored at 0
    assert not scientific_contrast({"high": 0.8})             # one-sided
    assert not scientific_contrast({"low": 0.3})              # one-sided
    assert not scientific_contrast(None)


# ---- resolution: a technical in-band pass is not a mechanistic resolution -------------------

def _graded_child(observed):
    return {"name": "kid", "runs": [{"name": "r", "computed_outcomes": {"t": {}}}],
            "findings": [{"evidence": {"from_test": "t", "observed": observed}}]}


def test_anomaly_in_band_on_a_technical_range_is_not_resolved():
    studies = {"host": {"name": "host"}, "kid": _graded_child(15)}  # 15 in [0,30]
    inv = {"revision_proposals": [{
        "id": "rp:anom", "status": "applied",
        "source": {"kind": "anomaly", "study": "host", "observable": "obs.val"},
        "discriminating_test": {"pass_if": {"low": 0, "high": 30}},   # technical band
        "history": [{"event": "applied", "child_study": "kid"}]}]}
    assert discover._evaluate_applied_proposals(inv, studies, "fp") == []
    assert inv["revision_proposals"][0]["status"] == "applied"        # held, not resolved


def test_anomaly_in_band_on_a_scientific_contrast_still_resolves():
    studies = {"host": {"name": "host"}, "kid": _graded_child(0.5)}   # 0.5 in [0.3,0.8]
    inv = {"revision_proposals": [{
        "id": "rp:anom", "status": "applied",
        "source": {"kind": "anomaly", "study": "host", "observable": "obs.val"},
        "discriminating_test": {"pass_if": {"low": 0.3, "high": 0.8}},
        "history": [{"event": "applied", "child_study": "kid"}]}]}
    discover._evaluate_applied_proposals(inv, studies, "fp")
    assert inv["revision_proposals"][0]["evaluated"]["outcome"] == "resolved"


# ---- apply_revision: a technical band yields needs_predictions, not fabricated rivals -------

def _ws(tmp_path, band):
    pid = "rp:s3:mv:old:tech0001"
    (tmp_path / "workspace.yaml").write_text("name: t\n", encoding="utf-8")
    inv = tmp_path / "investigations" / "og"
    inv.mkdir(parents=True)
    save_yaml_atomic(inv / "investigation.yaml", {
        "name": "og", "studies": ["s3"],
        "hypotheses": [{"id": "h-s3", "study": "s3", "status": "open"}],
        "revision_proposals": [{
            "id": pid, "status": "approved", "approval": "review",
            "source": {"kind": "model_disagreement", "study": "s3", "finding": "f-s3",
                       "observable": "enclosure_probability"},
            "affected_model_version": "mv:old",
            "candidate_changes": [{"kind": "composite", "replace_with": C3D}],
            "predicted_effects": [{"observable": "enclosure_probability", "direction": "converge"}],
            "discriminating_test": {"behavior_test": "enc_in_band", "pass_if": band},
            "history": [{"at": "t", "event": "proposed", "by": "engine"},
                        {"at": "t", "event": "approved", "by": "human", "rationale": "ok"}]}]})
    sd = tmp_path / "studies" / "s3"
    sd.mkdir(parents=True)
    save_yaml_atomic(sd / "study.yaml", {
        "name": "s3", "investigation": "og", "schema_version": 4,
        "baseline": [{"name": "baseline", "composite": C2D, "params": {"membrane_bending": 1.0}}],
        "observables": ["enclosure_probability"],
        "behavior_tests": [{"name": "enc_in_band", "measure": {"kind": "final", "path": "enclosure_probability"},
                            "pass_if": band}],
        "findings": [{"id": "f-s3", "statement": "2D vs 3D disagree",
                      "evidence": {"measure": "enclosure_probability", "from_test": "enc_in_band",
                                   "by_topology": {"2d": 0.12, "3d": 0.71}}}]})
    return inv / "investigation.yaml", pid


def test_technical_band_emits_needs_predictions_not_rivals(tmp_path):
    ip, pid = _ws(tmp_path, {"low": 0, "high": 30})   # technical safety range
    res = discover.apply_revision(tmp_path, "og", pid)
    assert res["status"] == "applied"
    assert res["hypotheses"] == []                     # no fabricated rivals
    assert res["needs_predictions"] and res["needs_predictions"]["observable"] == "enclosure_probability"
    inv = load_yaml(ip)
    assert not [h for h in inv["hypotheses"] if h.get("study") == res["study"]]
    child = load_yaml(res["study_path"])
    assert child.get("needs_predictions")             # the design obligation is recorded on the child


def test_scientific_band_still_mints_discriminating_rivals(tmp_path):
    ip, pid = _ws(tmp_path, {"low": 0.3, "high": 0.8})  # a real contrast — legacy behavior preserved
    res = discover.apply_revision(tmp_path, "og", pid)
    assert res["needs_predictions"] is None
    inv = load_yaml(ip)
    assert len([h for h in inv["hypotheses"] if h.get("study") == res["study"]]) == 2
