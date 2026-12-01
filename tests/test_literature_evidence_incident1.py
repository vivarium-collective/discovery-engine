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


# --- surface 3: literature_evidence study_type exempts simulation scaffolding ---

def test_literature_evidence_is_a_valid_study_type():
    from discovery_engine.reporting.rigor.common import STUDY_TYPES, is_register_only_study
    assert "literature_evidence" in STUDY_TYPES
    assert is_register_only_study({"study_type": "literature_evidence"}) is True
    assert is_register_only_study({"study_type": "confirmatory"}) is False


def test_register_only_is_descriptive():
    from discovery_engine.reporting.rigor import is_descriptive_study
    assert is_descriptive_study({"study_type": "literature_evidence"}) is True


def test_register_only_study_skips_simulation_scaffolding_lint(tmp_path):
    import yaml
    from pathlib import Path
    from discovery_engine.reporting.linter.engine import lint_workspace_report, _SIM_SCAFFOLDING_CHECKS
    (tmp_path / "workspace.yaml").write_text("name: ws\n")
    sd = tmp_path / "investigations" / "inv" / "studies" / "lit"
    sd.mkdir(parents=True)
    (sd / "study.yaml").write_text(yaml.safe_dump({
        "name": "lit", "study_type": "literature_evidence",
        "claim": "B.ado increases F.p butyrate (directional, literature-registered).",
        "findings": [{"id": "f1", "tier": "observation",
                      "statement": "B.ado increases F.p butyrate on FOS (Rios-Covian 2015).",
                      "evidence": {"source_type": "literature", "observed": "increase",
                                   "uncertainty": "directional", "cites": ["rioscovian2015"]}}],
    }))
    findings = lint_workspace_report(Path(tmp_path))
    fired = {f.check for f in findings}
    # none of the simulation-scaffolding checks fire for a register-only study
    scaffolding_check_names = {"missing_baseline", "missing_variants", "missing_planned_runs",
                               "missing_readouts", "missing_conditions_block", "missing_simulation_set",
                               "missing_visualizations", "study_missing_tests"}
    assert not (fired & scaffolding_check_names), sorted(fired & scaffolding_check_names)
    # and study_type_unknown does not fire (it is a recognised type)
    assert "study_type_unknown" not in fired
