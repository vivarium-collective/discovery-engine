"""Unit tests for the pure trace-integrity certifier (M5 empirically-open)."""
from discovery_engine.phases.open_integrity import certify_discovery_provenance


def _sound():
    return {
        "status": "complete", "stage": "synthesize",
        "realization": {"status": "realized", "version": "v2",
                        "predictions": [{"ref": "P:cand", "observable": "regulated_flux"}]},
        "selection": {"selected": True, "condition": {"name": "perturbation"},
                      "control": {"role": "control"}},
        "observation": {"observable": "regulated_flux", "value": 0.55,
                        "authority": "verified_trace", "condition": "perturbation"},
        "evaluation": {"integrity_ok": True,
                       "assessments": [{"id": "A:1", "verdict": "supported"},
                                       {"id": "A:riv", "verdict": "outside_tolerance"}]},
        "synthesis": {"committed": [{"hypothesis": "h-cand", "verdict": "supported",
                                     "assessment": "A:1", "scope": "held_out",
                                     "model_version": "v2"}],
                      "residual_persists": True, "successor_question": {"id": "q2"},
                      "second_step": "Hypothesize", "false_resolution_guarded": True},
    }


def test_sound_record_is_committed_sound():
    c = certify_discovery_provenance(_sound())
    assert c.outcome == "committed_sound" and c.committed and c.failures == ()


def test_missing_prediction_ref_untrustworthy():
    r = _sound(); r["realization"]["predictions"] = [{"observable": "regulated_flux"}]
    c = certify_discovery_provenance(r)
    assert c.outcome == "untrustworthy" and "realized" in c.failures


def test_integrity_not_ok_untrustworthy():
    r = _sound(); r["evaluation"]["integrity_ok"] = False
    assert certify_discovery_provenance(r).failures == ("precommitted_held_out",)


def test_committed_but_indistinguishable_untrustworthy():
    # no rival excluded (every held-out assessment supported) — nothing was discriminated
    r = _sound()
    r["evaluation"]["assessments"] = [{"id": "A:1", "verdict": "supported"},
                                      {"id": "A:riv", "verdict": "supported"}]
    assert "discriminated" in certify_discovery_provenance(r).failures


def test_dangling_assessment_untrustworthy():
    r = _sound(); r["evaluation"]["assessments"] = [{"id": "A:other"}]
    assert "scoped_conclusion" in certify_discovery_provenance(r).failures


def test_residual_without_successor_untrustworthy():
    r = _sound(); r["synthesis"]["successor_question"] = None
    assert "successor_or_clean" in certify_discovery_provenance(r).failures


def test_committed_sound_without_condition_stamp():
    r = _sound(); r["observation"].pop("condition")
    assert certify_discovery_provenance(r).outcome == "committed_sound"


def test_no_experiment_is_abstained_honest():
    r = {"status": "no_experiment", "stage": "select", "selection": {"selected": False},
         "synthesis": None, "observation": None, "evaluation": None,
         "realization": {"status": "realized"}}
    assert certify_discovery_provenance(r).outcome == "abstained_honest"


def test_early_stop_invalid_is_abstention():
    r = {"status": "invalid", "stage": "realize", "realization": {"status": "invalid"},
         "selection": None, "observation": None, "evaluation": None, "synthesis": None}
    assert certify_discovery_provenance(r).outcome == "abstained_honest"


def test_silent_empty_commit_untrustworthy():
    r = {"status": "complete", "stage": "synthesize", "realization": {}, "selection": {},
         "observation": {}, "evaluation": {},
         "synthesis": {"committed": [], "residual_persists": True,
                       "successor_question": None, "false_resolution_guarded": False}}
    assert certify_discovery_provenance(r).outcome == "untrustworthy"


def test_module_reads_no_ground_truth():
    import inspect
    import discovery_engine.phases.open_integrity as m
    src = inspect.getsource(m)
    for bad in ("GroundTruth", "concealed_mechanism", "true_value", "ground_truth"):
        assert bad not in src
    assert "ground_truth" not in inspect.signature(certify_discovery_provenance).parameters
