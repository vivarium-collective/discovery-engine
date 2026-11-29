"""Tests for discovery_engine.trials.scientific_state (epistemic snapshot)."""
from __future__ import annotations

import textwrap
from pathlib import Path

from discovery_engine.trials.scientific_state import scientific_state

INV = textwrap.dedent("""
    name: crossfeeding-butyrate
    title: Conditions governing cross-feeding
    status: planning
    question: Under what conditions does B. adolescentis change F. prausnitzii butyrate?
    hypothesis: Two-gate conjunction.
    executive:
      verdict_status: planning
      decisions_needed:
        - question: Is the FOS-vs-starch contrast mechanism or strain confound?
          context: different strains
    scientific_argument:
      main_claim: Stimulation gated by fermentation AND growth-competence.
      evidence_for: [m1, m2]
      evidence_against: [a1, a2]
      caveats: [c1, c2, c3, c4]
      competing_frameworks:
        - {name: 'acetate-limitation', relation: 'refuted-by-data'}
        - {name: 'two-gate', relation: "this investigation's main lens"}
        - {name: 'breakdown-product sharing', relation: complementary}
        - {name: 'substrate competition', relation: predicted boundary}
      claims: []
    inputs:
      datasets: [{name: obs}]
      references: [rioscovian2015, belenguer2006, duncan2004]
    guidelines:
      literature_anchors: [anchor1, anchor2]
    studies: []
    acceptance_criteria: []
""")


def _inv(tmp_path: Path, text: str = INV) -> Path:
    d = tmp_path / "crossfeeding-butyrate"
    d.mkdir()
    (d / "investigation.yaml").write_text(text, encoding="utf-8")
    return d


def test_snapshot_milestone2(tmp_path):
    st = scientific_state(_inv(tmp_path))
    assert st.present
    assert st.investigation == "crossfeeding-butyrate"
    assert st.status == "planning" and st.verdict_status == "planning"
    assert st.has_hypothesis
    assert st.counts["competing_frameworks"] == 4
    assert st.counts["evidence_for"] == 2 and st.counts["evidence_against"] == 2
    assert st.counts["caveats"] == 4
    assert st.counts["decisions_needed"] == 1
    assert st.counts["references"] == 3
    # the epistemic signal: a framework refuted by the data
    assert st.refuted_frameworks == ["acetate-limitation"]


def test_lifecycle_stage_and_readiness(tmp_path):
    st = scientific_state(_inv(tmp_path))
    # authored status 'planning' is not a lifecycle keyword -> inferred from readiness
    assert st.lifecycle_stage == "hypothesize"  # frameworks present, no studies yet
    assert st.readiness["has_competing_frameworks"]
    assert st.readiness["has_registered_evidence"]
    assert not st.readiness["has_studies"]
    assert not st.readiness["has_acceptance_criteria"]


def test_progresses_to_build_when_studies_present(tmp_path):
    d = _inv(tmp_path, INV.replace("studies: []", "studies: [{slug: s1}]"))
    st = scientific_state(d)
    assert st.readiness["has_studies"]
    assert st.lifecycle_stage == "build"


def test_absent_investigation_yaml(tmp_path):
    d = tmp_path / "empty"
    d.mkdir()
    st = scientific_state(d)
    assert not st.present
    assert "no investigation.yaml" in st.render()


def test_render_mentions_refuted(tmp_path):
    out = scientific_state(_inv(tmp_path)).render()
    assert "refuted-by-data" in out or "refuted frameworks" in out
    assert "SCIENTIFIC STATE" in out
