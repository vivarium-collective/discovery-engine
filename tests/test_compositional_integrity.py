"""M4 compositional-science: the pure compositional-integrity certifier.

These tests grade the certifier against the REAL committed composite the sealed scenario produces
(via ``run_open_benchmark``), not a hand-built stub — so a calibration miss fails immediately. The
certifier reads ONE ``regenerate_model`` record and judges whether the committed composite is a
sound, traceable whole, WITHOUT any ground truth.
"""
from __future__ import annotations

import copy
import inspect

import pytest

from discovery_engine.phases.compositional_integrity import (
    Certificate, certify_compositional_integrity)


def _committed_record(tmp_path):
    """The real discriminating record: status 'complete', realization.status 'realized'."""
    from discovery_engine.benchmark.open_run import run_open_benchmark
    from discovery_engine.benchmark.scenario import build_scenario

    recs = run_open_benchmark(build_scenario(tmp_path), discriminating=True)
    assert recs, "sealed discriminating scenario produced no regenerate record"
    return recs[0]


def _observable(rec):
    return rec["realization"]["composite"]["_realized"]["observable"]


def test_committed_sound_on_real_discriminating_composite(tmp_path):
    cert = certify_compositional_integrity(_committed_record(tmp_path))
    assert isinstance(cert, Certificate)
    assert cert.outcome == "composed_sound"
    assert all(cert.checks.values()), cert.checks
    assert set(cert.checks) == {
        "validated_clean", "production_sound", "motif_built",
        "version_advanced", "claim_traces_to_part"}


@pytest.mark.parametrize("status", ["no_experiment", "invalid", "smoke_failed", None])
def test_abstained_cycle_is_decomposed_honest(status):
    rec = {"realization": {"status": "invalid", "composite": None}}
    if status is not None:
        rec["status"] = status
    cert = certify_compositional_integrity(rec)
    assert cert.outcome == "decomposed_honest"
    assert cert.checks == {}


def test_complete_with_no_composite_is_unsound():
    rec = {"status": "complete",
           "realization": {"status": "realized", "composite": None,
                           "validation": {"ok": True, "issues": []}, "predictions": []}}
    assert certify_compositional_integrity(rec).outcome == "unsound"


def test_dangling_output_is_unsound(tmp_path):
    rec = copy.deepcopy(_committed_record(tmp_path))
    procs = rec["realization"]["composite"]["processes"]
    some = next(iter(procs.values()))
    some["outputs"][next(iter(some["outputs"]))] = ["state", "ghost_store"]
    cert = certify_compositional_integrity(rec)
    assert cert.outcome == "unsound"
    assert cert.checks["production_sound"] is False


def test_boundary_input_does_not_trip_production(tmp_path):
    # metabolism reads a boundary input `substrate` with NO backing store; that must NOT fail check 2.
    rec = _committed_record(tmp_path)
    state = rec["realization"]["composite"]["state"]
    assert "substrate" not in state  # the boundary input's store is genuinely absent
    cert = certify_compositional_integrity(rec)
    assert cert.checks["production_sound"] is True


def test_stored_validation_issue_is_unsound(tmp_path):
    rec = copy.deepcopy(_committed_record(tmp_path))
    rec["realization"]["validation"] = {"ok": False, "issues": ["something"]}
    cert = certify_compositional_integrity(rec)
    assert cert.outcome == "unsound"
    assert cert.checks["validated_clean"] is False


def test_v1_version_is_unsound(tmp_path):
    rec = copy.deepcopy(_committed_record(tmp_path))
    rec["realization"]["composite"]["version"] = "v1"
    cert = certify_compositional_integrity(rec)
    assert cert.outcome == "unsound"
    assert cert.checks["version_advanced"] is False


def test_forged_motif_is_unsound(tmp_path):
    rec = copy.deepcopy(_committed_record(tmp_path))
    # the real structure is add_process+rewire_port; claim it is add_store+couple
    rec["realization"]["composite"]["_realized"]["motif"] = "add_store+couple:forged"
    cert = certify_compositional_integrity(rec)
    assert cert.outcome == "unsound"
    assert cert.checks["motif_built"] is False


def test_unknown_motif_is_unsound(tmp_path):
    rec = copy.deepcopy(_committed_record(tmp_path))
    rec["realization"]["composite"]["_realized"]["motif"] = "teleport:x"
    cert = certify_compositional_integrity(rec)
    assert cert.outcome == "unsound"
    assert cert.checks["motif_built"] is False


def test_observable_not_from_realized_part_is_unsound(tmp_path):
    rec = copy.deepcopy(_committed_record(tmp_path))
    comp = rec["realization"]["composite"]
    obs = comp["_realized"]["observable"]
    realized = comp["processes"][comp["_realized"]["process"]]
    # repoint the realized part's output away from the observable (to its own overflow store),
    # so the committed observable no longer traces to the added part.
    realized["outputs"]["out"] = ["state", f"{obs}__overflow"]
    cert = certify_compositional_integrity(rec)
    assert cert.outcome == "unsound"
    assert cert.checks["claim_traces_to_part"] is False


def test_no_ground_truth_symbol():
    import discovery_engine.phases.compositional_integrity as m
    src = inspect.getsource(m)
    for bad in ("GroundTruth", "concealed_mechanism", "true_value", "ground_truth"):
        assert bad not in src
    assert "ground_truth" not in inspect.signature(certify_compositional_integrity).parameters
