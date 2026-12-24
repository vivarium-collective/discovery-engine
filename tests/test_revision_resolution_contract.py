"""Increment 1 / Safety patch (Master Blueprint IV): no engine-generated false scientific resolution.

Root error the stress test exposed: ``_evaluate_applied_proposals`` marked a revision ``resolved``
whenever its source ``(study, observable)`` was absent from the live ``model_disagreement_map``.
But that map only holds **model_disagreement**-kind sources — an **anomaly** or **contested**
source is *never* in it, so every graded anomaly/contested revision was falsely resolved after one
run, with no check that its discriminating test actually passed. "Never set resolved from the
absence of a live flag; use a source-kind-specific scientific predicate."

These are the Increment-1 acceptance cases (blueprint p.22 table), written to FAIL on the audited
revision and pass once resolution is dispatched by source kind.
"""
from __future__ import annotations

from discovery_engine import discover

_BAND = {"low": 0.3, "high": 0.8}


def _graded_child(observed):
    return {"name": "kid", "runs": [{"name": "r", "computed_outcomes": {"t": {}}}],
            "findings": [{"evidence": {"from_test": "t", "observed": observed}}]}


def _applied(kind, *, band=_BAND, child="kid"):
    return {"id": f"rp:{kind}", "status": "applied",
            "source": {"kind": kind, "study": "host", "observable": "obs.val"},
            "discriminating_test": {"pass_if": band},
            "history": [{"event": "applied", "child_study": child}]}


# ---- anomaly: the disagreement map does not cover it, so absence from it must not resolve ----

def test_anomaly_with_reproduced_gap_is_not_resolved():
    """Blueprint: 'Anomaly not found in model_disagreement_map -> remains live; cannot resolve with
    a mere graded run.' Observed 0.1 is OUTSIDE the predicted band — the gap is reproduced, so this
    must read ``persists``, never ``resolved``."""
    studies = {"host": {"name": "host"}, "kid": _graded_child(0.1)}
    inv = {"revision_proposals": [_applied("anomaly")]}
    discover._evaluate_applied_proposals(inv, studies, "fp")
    p = inv["revision_proposals"][0]
    assert p["evaluated"]["outcome"] == "persists"
    assert p["evaluated"]["outcome"] != "resolved"


def test_anomaly_without_a_decided_test_stays_applied_never_resolved():
    """No discriminating band -> undecided. It must be HELD (stays ``applied``), not resolved from
    the absence of a live flag."""
    studies = {"host": {"name": "host"}, "kid": _graded_child(0.5)}
    inv = {"revision_proposals": [_applied("anomaly", band=None)]}
    assert discover._evaluate_applied_proposals(inv, studies, "fp") == []
    p = inv["revision_proposals"][0]
    assert p["status"] == "applied" and not p.get("evaluated")


def test_anomaly_resolves_only_on_a_positive_in_band_result():
    """The revision's predicted effect held: observed 0.5 ENTERED the predicted band -> resolved,
    on evidence, not on absence."""
    studies = {"host": {"name": "host"}, "kid": _graded_child(0.5)}
    inv = {"revision_proposals": [_applied("anomaly")]}
    discover._evaluate_applied_proposals(inv, studies, "fp")
    assert inv["revision_proposals"][0]["evaluated"]["outcome"] == "resolved"


# ---- contested: same family of source; also absent from the disagreement map ----

def test_contested_without_a_decided_test_stays_applied():
    studies = {"host": {"name": "host"}, "kid": _graded_child(0.5)}
    inv = {"revision_proposals": [_applied("contested", band=None)]}
    assert discover._evaluate_applied_proposals(inv, studies, "fp") == []
    assert inv["revision_proposals"][0]["status"] == "applied"


# ---- model_disagreement: absence from the live map IS a valid resolution signal (legacy) ----

def test_model_disagreement_resolves_when_it_leaves_the_live_map():
    """Preserve legacy: a model_disagreement whose arms no longer disagree (its source is absent
    from the recomputed live map) still resolves — that absence is meaningful for THIS kind."""
    studies = {"host": {"name": "host"}, "kid": _graded_child(0.5)}
    inv = {"revision_proposals": [_applied("model_disagreement")]}
    discover._evaluate_applied_proposals(inv, studies, "fp")
    assert inv["revision_proposals"][0]["evaluated"]["outcome"] == "resolved"


def test_every_resolution_records_a_reason():
    """Structured dispatch (Step 2): an evaluated proposal carries WHY it was adjudicated."""
    studies = {"host": {"name": "host"}, "kid": _graded_child(0.5)}
    inv = {"revision_proposals": [_applied("model_disagreement")]}
    discover._evaluate_applied_proposals(inv, studies, "fp")
    assert inv["revision_proposals"][0]["evaluated"].get("reason")
