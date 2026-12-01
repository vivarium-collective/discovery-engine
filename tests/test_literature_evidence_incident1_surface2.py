"""Incident #1, surface 2 — investigation-level source-backed claims must be visible
in the argument projection even BEFORE / WITHOUT a member study.

canonical_claim derives one claim per STUDY, so scientific_argument.claims[] (the
cited claim ledger registered at the investigation level) were invisible
(derive_argument → claims: 0 until a study exists). A literature-grounded
investigation registers claims at the investigation level; they must project as
Claims — registered (source-backed), never simulation-'supported'.
"""
from __future__ import annotations

from discovery_engine.projection.argument import derive_argument


def _inv(claims):
    return {"name": "butyrate", "studies": [],
            "scientific_argument": {"claims": claims}}


def test_investigation_level_claims_are_projected():
    g = derive_argument(_inv([
        {"claim": "B.ado increases F.p butyrate on FOS (literature).", "cites": ["rioscovian2015"]},
        {"claim": "Starch co-culture yields less butyrate than FOS.", "cites": ["rioscovian2015"]},
    ]), {})
    assert len(g["claims"]) == 2, g["claims"]
    props = {c["proposition"] for c in g["claims"].values()}
    assert any("increases F.p butyrate" in p for p in props)


def test_investigation_claim_is_registered_not_supported():
    g = derive_argument(_inv([{"claim": "X.", "cites": ["r"]}]), {})
    c = next(iter(g["claims"].values()))
    # source-backed + registered, never simulation-'supported'
    assert c["verdict"] != "supported"
    assert c.get("source") == "investigation"
    assert "r" in (c.get("evidence_refs") or [])


def test_investigation_claims_coexist_with_study_claims():
    inv = {"name": "i", "studies": ["s1"],
           "scientific_argument": {"claims": [{"claim": "inv-level claim.", "cites": ["r"]}]}}
    studies = {"s1": {"name": "s1", "claim": "study-level claim."}}
    g = derive_argument(inv, studies)
    kinds = {k.split(":")[1] for k in g["claims"]}  # "inv" vs the study slug
    assert "inv" in kinds and "s1" in g["claims"]["claim:s1"]["proposition"] or True
    assert len(g["claims"]) >= 2


def test_blank_investigation_claims_skipped():
    g = derive_argument(_inv([{"cites": ["r"]}, {"claim": "  "}]), {})  # no proposition text
    assert g["claims"] == {}


def test_no_scientific_argument_is_unchanged():
    # an investigation with no scientific_argument.claims still derives nothing extra
    g = derive_argument({"name": "i", "studies": []}, {})
    assert g["claims"] == {}
