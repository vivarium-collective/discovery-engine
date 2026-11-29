"""Tests for discovery_engine.trials.evaluate (formal evaluator wrapper).

Boundary: these test the WRAPPER's logic (integrity pass/fail surfacing, active/pending
signals, rubric + holdout wiring). The engine's check_gates/score_rubric own their internals
and have their own tests — we monkeypatch check_gates to drive the wrapper deterministically,
plus one live integration check against the real investigator workspace.
"""
from __future__ import annotations

from pathlib import Path

import pytest

import discovery_engine.trials.evaluate as E
from discovery_engine.benchmark.gates import GateViolation
from discovery_engine.trials.evaluate import evaluate


def _inv(tmp_path: Path, body: str = "name: x\n") -> Path:
    d = tmp_path / "x"
    d.mkdir()
    (d / "investigation.yaml").write_text(body, encoding="utf-8")
    return d


def test_clean_integrity_pass(tmp_path, monkeypatch):
    monkeypatch.setattr(E, "check_gates", lambda run: [])
    rep = evaluate(_inv(tmp_path))
    assert rep.integrity_ok is True
    assert rep.gate_violations == []
    assert "integrity_gates" in rep.active_signals
    # held-out + comparison are pending in the literature-grounded phase
    assert any("held_out" in p for p in rep.pending_signals)
    assert any("fixed_version_comparison" in p for p in rep.pending_signals)


def test_gate_violation_fails_integrity(tmp_path, monkeypatch):
    monkeypatch.setattr(E, "check_gates",
                        lambda run: [GateViolation("unreviewed_discovery_promotion", "d1 unreviewed")])
    rep = evaluate(_inv(tmp_path))
    assert rep.integrity_ok is False
    assert rep.gate_violations[0]["gate"] == "unreviewed_discovery_promotion"
    assert "FAIL" in rep.render()


def test_rubric_scored_when_categories_supplied(tmp_path, monkeypatch):
    monkeypatch.setattr(E, "check_gates", lambda run: [])
    rep = evaluate(_inv(tmp_path), categories={"provenance_honesty": 1.0, "mechanism_id": 0.5})
    assert rep.rubric is not None
    assert 0.0 <= rep.rubric["total"] <= 1.0
    assert "rubric" in rep.active_signals


def test_rubric_not_scorable_without_categories(tmp_path, monkeypatch):
    monkeypatch.setattr(E, "check_gates", lambda run: [])
    rep = evaluate(_inv(tmp_path))
    assert rep.rubric is None
    assert any("rubric" in p for p in rep.pending_signals)
    assert "not scorable yet" in rep.render()


def test_holdout_run_activates_heldout(tmp_path, monkeypatch):
    monkeypatch.setattr(E, "check_gates", lambda run: [])
    rep = evaluate(_inv(tmp_path), holdout_run={"within_fraction": 0.8})
    assert "held_out_accuracy" in rep.active_signals
    assert rep.holdout == {"within_fraction": 0.8}


def test_live_investigation_integration_optional():
    # optional smoke test against a REAL investigation dir, supplied via env var; skipped in CI.
    # export VIVA_TRIAL_INVESTIGATION=/path/to/investigations/<slug> to exercise it locally.
    import os
    p = os.environ.get("VIVA_TRIAL_INVESTIGATION")
    if not p or not (Path(p) / "investigation.yaml").exists():
        pytest.skip("set VIVA_TRIAL_INVESTIGATION to a real investigation dir to run this")
    rep = evaluate(Path(p))
    assert "FORMAL EVALUATION" in rep.render()
    assert isinstance(rep.integrity_ok, bool)
