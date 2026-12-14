"""E2.1 (d): hands-off compose — gate a filled acquire_model composite on a smoke run.

The acquire_model arc's last piece: when a filled proposal carries a composed model_spec, the
drive runs it through the E2.1(c) accept gate (static coupling + units/conservation smoke run)
BEFORE recording it. A composed model that fails is queued with the reason, never recorded as a
clean proposal. No smoke-run seam, or a mechanism-level proposal with no composed spec → the
proposal is recorded as before (reviewed by a human). The smoke run is an injected subprocess
seam, so the gate is pure and testable with stubs.
"""
from __future__ import annotations

import yaml

import discovery_engine.phases.model_inspect as MI
from discovery_engine.phases.generation import GenerationRequest, GenerationResult
from discovery_engine.phases.generation_apply import (
    _accept_model_gate, _extract_model_spec, run_requests, subprocess_smoke_runner)

SPEC = {"components": {"dfba": "spatio_flux.dfba.DynamicFBA", "diff": "spatio_flux.diffusion.Diffusion"},
        "wiring": [{"source": ["dfba", "fields"], "target": ["diff", "fields"]}]}


def _proposal(**extra):
    return {"mechanism": "dFBA + diffusion coupling",
            "expected_behavioral_test": {"behavior_test": "colony spreads", "pass_if": "range: [1, 5]"},
            "provenance": {"trigger": "capability_gap"}, **extra}


# --- model_spec extraction ---

def test_extract_model_spec_from_each_placement():
    assert _extract_model_spec({"model_spec": SPEC}) is SPEC
    assert _extract_model_spec({"change": {"model_spec": SPEC}}) is SPEC
    assert _extract_model_spec({"change": SPEC}) is SPEC          # change IS the spec
    assert _extract_model_spec(_proposal()) is None              # mechanism-only → nothing to run
    assert _extract_model_spec({"change": {"components": {}}}) is None   # empty components


# --- the gate ---

def test_gate_returns_none_without_a_composed_spec():
    res = GenerationResult(request_id="r", artifact=_proposal())
    assert _accept_model_gate(res, ws_root="/tmp", smoke_run=lambda s: {"ran": True}) is None


def test_gate_accepts_and_rejects_on_the_smoke_verdict(monkeypatch):
    monkeypatch.setattr(MI, "compose_and_validate_model",
                        lambda c, w, ws=None: {"runnable": True, "issues": [], "model": {}})
    res = GenerationResult(request_id="r", artifact=_proposal(model_spec=SPEC))
    ok = _accept_model_gate(res, ws_root="/tmp",
                            smoke_run=lambda s: {"ran": True, "units_ok": True, "conservation_ok": True})
    assert ok["accepted"] is True
    bad = _accept_model_gate(res, ws_root="/tmp",
                             smoke_run=lambda s: {"ran": True, "units_ok": True, "conservation_ok": False})
    assert bad["accepted"] is False and "conservation" in bad["reason"]


# --- the subprocess seam ---

def test_smoke_runner_unset_set_and_nonzero(monkeypatch):
    monkeypatch.delenv("VIVA_SMOKE_CMD", raising=False)
    assert subprocess_smoke_runner() is None
    monkeypatch.setenv("VIVA_SMOKE_CMD", "printf '{\"ran\": true, \"conservation_ok\": true}'")
    assert subprocess_smoke_runner()(SPEC) == {"ran": True, "conservation_ok": True}
    monkeypatch.setenv("VIVA_SMOKE_CMD", "false")
    assert subprocess_smoke_runner()(SPEC)["ran"] is False


# --- run_requests integration ---

def _ws(tmp_path):
    (tmp_path / "investigations" / "demo").mkdir(parents=True)
    (tmp_path / "investigations" / "demo" / "investigation.yaml").write_text(
        yaml.safe_dump({"name": "demo", "studies": []}), encoding="utf-8")
    return tmp_path


def _acquire_req():
    return GenerationRequest(kind="acquire_model", target="colony", produces="model_spec/v1", gate="auto")


def test_passing_smoke_records_the_proposal_and_stamps_acceptance(tmp_path, monkeypatch):
    monkeypatch.setattr(MI, "compose_and_validate_model",
                        lambda c, w, ws=None: {"runnable": True, "issues": [], "model": {}})
    ws = _ws(tmp_path)
    req = _acquire_req()
    fill = lambda r: GenerationResult(request_id=r.id, artifact=_proposal(model_spec=SPEC))
    outs = run_requests([req], fill=fill, ws_root=ws, inv_slug="demo",
                        smoke_run=lambda s: {"ran": True, "units_ok": True, "conservation_ok": True})
    assert outs[0]["outcome"] == "applied"
    assert outs[0]["acceptance"]["accepted"] is True
    inv = yaml.safe_load((ws / "investigations" / "demo" / "investigation.yaml").read_text())
    assert any(p.get("mechanism") == "dFBA + diffusion coupling"
               for p in (inv.get("cycle_proposals") or []))          # the proposal was recorded


def test_failing_smoke_queues_with_reason_and_does_not_record(tmp_path, monkeypatch):
    monkeypatch.setattr(MI, "compose_and_validate_model",
                        lambda c, w, ws=None: {"runnable": True, "issues": [], "model": {}})
    ws = _ws(tmp_path)
    fill = lambda r: GenerationResult(request_id=r.id, artifact=_proposal(model_spec=SPEC))
    outs = run_requests([_acquire_req()], fill=fill, ws_root=ws, inv_slug="demo",
                        smoke_run=lambda s: {"ran": False, "error": "crashed at step 2"})
    assert outs[0]["outcome"] == "queued_for_review"
    assert "model not accepted" in outs[0]["reason"] and outs[0]["acceptance"]["accepted"] is False
    inv = yaml.safe_load((ws / "investigations" / "demo" / "investigation.yaml").read_text())
    assert not (inv.get("cycle_proposals") or [])          # a failed composite is NOT recorded


def test_no_seam_records_the_proposal_as_before(tmp_path):
    ws = _ws(tmp_path)
    fill = lambda r: GenerationResult(request_id=r.id, artifact=_proposal(model_spec=SPEC))
    outs = run_requests([_acquire_req()], fill=fill, ws_root=ws, inv_slug="demo")   # no smoke_run
    assert outs[0]["outcome"] == "applied" and "acceptance" not in outs[0]
    inv = yaml.safe_load((ws / "investigations" / "demo" / "investigation.yaml").read_text())
    assert any(p.get("mechanism") == "dFBA + diffusion coupling"
               for p in (inv.get("cycle_proposals") or []))


def test_seam_but_mechanism_only_proposal_records_as_before(tmp_path):
    ws = _ws(tmp_path)
    fill = lambda r: GenerationResult(request_id=r.id, artifact=_proposal())   # no model_spec
    outs = run_requests([_acquire_req()], fill=fill, ws_root=ws, inv_slug="demo",
                        smoke_run=lambda s: {"ran": True, "conservation_ok": True})
    assert outs[0]["outcome"] == "applied" and "acceptance" not in outs[0]
