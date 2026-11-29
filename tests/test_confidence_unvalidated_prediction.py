"""derive_confidence must not overclaim on an unvalidated prediction (INC-004).

A passing behaviour test shows model self-consistency, not biological validation.
When a study declares a validation track still at needs_calibration (e.g. a
prediction with no empirical anchor), the derived confidence must cap at
Investigating — not read Accepted and flag the author's honest conservatism as spin.
Surfaced by the paired-trial investigator's s4-glucose-competition study.
"""
from discovery_engine.study import verdict as V


def _force_passed(monkeypatch):
    """Make the behaviour-test roll-up report PASSED without constructing a full run."""
    monkeypatch.setattr(V, "roll_up_verdict", lambda spec: {"result": V._RESULT_PASSED})


def test_unvalidated_prediction_caps_at_investigating(monkeypatch):
    _force_passed(monkeypatch)
    spec = {"conclusion_verdicts": {
        "model_self_consistency": {"result": "passed"},
        "biological_validation": {"result": "needs_calibration"},  # the s4 case
    }}
    assert V.derive_confidence(spec) == "Investigating"


def test_validated_study_stays_accepted(monkeypatch):
    _force_passed(monkeypatch)
    spec = {"conclusion_verdicts": {"biological_validation": {"result": "passed"}}}
    assert V.derive_confidence(spec) == "Accepted"


def test_pure_behaviour_study_without_validation_track_stays_accepted(monkeypatch):
    _force_passed(monkeypatch)
    spec = {"conclusion_verdicts": {"model_self_consistency": {"result": "passed"}}}
    assert V.derive_confidence(spec) == "Accepted"


def test_helper_reads_both_dict_and_list_shapes():
    # dict form {track: {result}}
    assert V._validation_track_unresolved(
        {"conclusion_verdicts": {"biological_validation": {"result": "needs_calibration"}}}) is True
    assert V._validation_track_unresolved(
        {"conclusion_verdicts": {"biological_validation": {"result": "supported"}}}) is False
    # list form [{track, verdict}]
    assert V._validation_track_unresolved(
        {"conclusion_verdicts": [{"track": "empirical_validation", "verdict": "needs_calibration"}]}) is True
    assert V._validation_track_unresolved(
        {"conclusion_verdicts": [{"track": "empirical_validation", "verdict": "passed"}]}) is False


def test_helper_ignores_non_validation_tracks_and_empty():
    assert V._validation_track_unresolved({}) is False
    assert V._validation_track_unresolved(
        {"conclusion_verdicts": {"model_self_consistency": {"result": "needs_calibration"}}}) is False
