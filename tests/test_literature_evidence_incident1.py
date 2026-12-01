"""Incident #1 (Round-3 W1) — faithfully-registered, directional literature evidence
must NOT be mislabeled 'unsupported — prose-only finding is not evidence' and told to
re-run as a simulation.

The brief: register directional, source-backed literature observations
(increase/decrease/no_effect/ruled_out, NO figure-level magnitudes) as first-class
evidence of their stated strength, provenance + uncertainty intact; never represent an
observation as a simulation run. runs.db stays authoritative for *simulation* provenance.
"""
from __future__ import annotations

from discovery_engine.phases.evidence_integrity import (
    classify_finding_evidence, PROVISIONAL, UNSUPPORTED, VERIFIED,
)


def _lit(observed="increase", **ev):
    return {"id": "lit1", "statement": "B.ado increases F.p butyrate (Rios-Covian 2015)",
            "evidence": {"source_type": "literature", "observed": observed,
                         "uncertainty": "directional", "cites": ["rioscovian2015"], **ev}}


# --- surface 1: classify honors source_type BEFORE the numeric-value gate ---

def test_directional_literature_is_not_unsupported():
    r = classify_finding_evidence(_lit("increase"), {"name": "lit-study"}, set(), {})
    assert r["status"] == PROVISIONAL, r
    assert "prose-only" not in r["reason"]
    assert r["source_type"] == "literature"


def test_directional_values_all_registered():
    for d in ("increase", "decrease", "no_effect", "ruled_out"):
        r = classify_finding_evidence(_lit(d), {"name": "s"}, set(), {})
        assert r["status"] == PROVISIONAL, (d, r)


def test_literature_reason_names_the_source_and_direction():
    r = classify_finding_evidence(_lit("decrease"), {"name": "s"}, set(), {})
    assert "literature" in r["reason"] and "decrease" in r["reason"]


def test_literature_provenance_and_uncertainty_intact():
    r = classify_finding_evidence(_lit("increase"), {"name": "s"}, set(), {})
    assert r.get("uncertainty") == "directional"
    assert r["observed"] == "increase"


def test_numeric_non_simulation_still_provisional():
    # a numeric lab/literature value keeps its prior PROVISIONAL classification
    r = classify_finding_evidence(_lit(0.42), {"name": "s"}, set(), {})
    assert r["status"] == PROVISIONAL


def test_literature_with_no_observation_is_unsupported():
    f = {"id": "x", "evidence": {"source_type": "literature", "cites": ["r"]}}  # no observed
    r = classify_finding_evidence(f, {"name": "s"}, set(), {})
    assert r["status"] == UNSUPPORTED


def test_simulation_prose_only_still_unsupported():
    # the simulation path is unchanged: no numeric value => UNSUPPORTED
    f = {"id": "s1", "evidence": {"observed": "increase"}}  # source_type defaults to simulation
    r = classify_finding_evidence(f, {"name": "s"}, set(), {})
    assert r["status"] == UNSUPPORTED and "prose-only" in r["reason"]


def test_270_source_kind_literature_bridges_to_source_type():
    # reconcile with #270: a finding declaring the typed evidence.source.kind=literature
    # (no legacy source_type) is treated as literature, not simulation.
    f = {"id": "b", "evidence": {"source": {"kind": "literature"}, "observed": "increase",
                                 "cites": ["r"]}}
    r = classify_finding_evidence(f, {"name": "s"}, set(), {})
    assert r["status"] == PROVISIONAL and r["source_type"] == "literature"
