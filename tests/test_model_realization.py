"""Increment 6 / Regenerative model search, Step 3 (Master Blueprint): realization.

Bind an accepted mechanism to an ACTUAL Process-Bigraph composite edit (add-process/store + rewire
port), validate the graph + interface, smoke-run the candidate, and register the predictions the
candidate itself produces — never scoring a known-good oracle. Proofs:
  - the rewrite is a real graph edit (new addressed process, rewired producer, new store);
  - validation catches a broken interface / dangling wire / unadvanced version;
  - predictions come from EXECUTING the candidate (the smoke-run output), not an oracle.
"""
import pytest

from discovery_engine.phases.model_realize import (
    realize_candidate,
    realize_mechanism,
    validate_realization,
)

_BASELINE = {
    "state": {"acetate_flux": {"_value": 1.0}},
    "processes": {"metabolism": {"_type": "process", "address": "local:Metabolism",
                                 "inputs": {"glucose": ["state", "glucose"]},
                                 "outputs": {"acetate": ["state", "acetate_flux"]}}},
    "version": "v1",
}

_PROPOSAL = {
    "id": "H_overflow",
    "mechanism": "An overflow branch diverts carbon to acetate once the TCA cycle saturates.",
    "predictions": [{"observable": "acetate_flux", "expected": {"low": 0.8, "high": 1.2}}],
    "provenance": {"mechanism_motif": "add_process+rewire_port:overflow_feedback",
                   "source": "overflow_feedback"},
}


# --- the graph rewrite is real -----------------------------------------------------

def test_overflow_rewrite_adds_process_store_and_rewires_producer():
    cand = realize_mechanism(_BASELINE, motif="add_process+rewire_port:overflow_feedback",
                             observable="acetate_flux", mechanism_id="overflow_feedback")
    # a new addressed process that produces the observable
    np = cand["processes"]["overflow_feedback"]
    assert np["_type"] == "process" and np["address"].startswith("local:")
    assert np["outputs"]["out"] == ["state", "acetate_flux"]
    # a new overflow store, and the prior producer REWIRED off the observable onto __primary
    assert "acetate_flux__overflow" in cand["state"]
    assert cand["processes"]["metabolism"]["outputs"]["acetate"] == ["state", "acetate_flux__primary"]
    assert cand["version"] == "v2"                       # version advanced
    assert cand["_realized"]["process"] == "overflow_feedback"
    # the baseline is untouched (pure)
    assert _BASELINE["processes"]["metabolism"]["outputs"]["acetate"] == ["state", "acetate_flux"]


def test_unknown_motif_or_absent_observable_raises():
    with pytest.raises(ValueError):
        realize_mechanism(_BASELINE, motif="teleport:magic", observable="acetate_flux")
    with pytest.raises(ValueError):
        realize_mechanism(_BASELINE, motif="add_process+rewire_port:x", observable="not_in_model")


# --- validation guards the interface -----------------------------------------------

def test_valid_candidate_passes_validation():
    cand = realize_mechanism(_BASELINE, motif="add_process+rewire_port:overflow_feedback",
                             observable="acetate_flux")
    assert validate_realization(cand, _BASELINE, observable="acetate_flux")["ok"]


def test_validation_flags_a_dangling_wire():
    cand = realize_mechanism(_BASELINE, motif="add_process+rewire_port:overflow_feedback",
                             observable="acetate_flux")
    del cand["state"]["acetate_flux__overflow"]          # break the wire the new process reads
    out = validate_realization(cand, _BASELINE, observable="acetate_flux")
    assert not out["ok"] and any("dangling" in i for i in out["issues"])


# --- realize_candidate: execute the candidate, register its own predictions ---------

def test_realize_candidate_runs_and_registers_candidate_predictions():
    def smoke_run(candidate):                            # the injected executor runs the CANDIDATE
        assert candidate["_realized"]["process"]         # it is the realized graph, not an oracle
        return {"acetate_flux": 2.0}
    out = realize_candidate(_PROPOSAL, _BASELINE, smoke_run=smoke_run)
    assert out["status"] == "realized" and out["validation"]["ok"]
    assert out["version"] == "v2"
    pred = out["predictions"][0]
    # the registered prediction's band comes from the SMOKE-RUN value (2.0 +/- 20%), not the proposal
    assert pred["expected"]["low"] <= 2.0 <= pred["expected"]["high"]
    assert pred["ref"].startswith("P:") and pred["precommitted"] is True


def test_realize_candidate_reports_a_failed_smoke_run_without_predictions():
    def broken(_candidate):
        raise RuntimeError("solver did not converge")
    out = realize_candidate(_PROPOSAL, _BASELINE, smoke_run=broken)
    assert out["status"] == "smoke_failed" and out["predictions"] == []
    assert out["composite"] is not None                  # the graph was built + validated first


def test_realize_candidate_reports_invalid_graph_without_running():
    ran = []
    out = realize_candidate({**_PROPOSAL, "predictions": [{"observable": "not_in_model"}]},
                            _BASELINE, smoke_run=lambda c: ran.append(1) or {})
    assert out["status"] == "invalid" and ran == []      # never executed an un-realizable mechanism
