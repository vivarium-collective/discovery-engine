"""Tests for discovery_engine.trials.status (trial-wide rollup)."""
from __future__ import annotations

import textwrap
from pathlib import Path

from discovery_engine.trials.status import trial_status

MANIFEST = textwrap.dedent("""
    challenge_id: microbial-crossfeeding
    engine_baseline: 99532ba
    engine_map_version: "0.9.0"
    engine_pkg_version: "0.7.6"
    visible_resources_hash: PENDING
    scoring_contract: PENDING
    holdout_commitment: PENDING
    resource_review: pending
    evaluation_mode: literature_grounded_first
    known_leakage_risks:
      - "CURATOR EXPOSURE: dev read all data"
    roles: {operator: Eran}
""")


def _trial(tmp_path: Path) -> Path:
    (tmp_path / "readiness_record.yaml").write_text(MANIFEST, encoding="utf-8")
    (tmp_path / "exchange" / "traces").mkdir(parents=True)
    (tmp_path / "exchange" / "traces" / "TRACE-001-version-provenance.md").write_text("x")
    (tmp_path / "developer" / "issues").mkdir(parents=True)
    (tmp_path / "investigator").mkdir()
    return tmp_path


def test_preinstantiation_status(tmp_path, monkeypatch):
    root = _trial(tmp_path)
    # patch provenance resolver so the test is independent of git state
    import discovery_engine.trials.status as S
    monkeypatch.setattr(S, "audit_provenance",
                        lambda m, repo, **k: _ok_audit())
    st = trial_status(root)
    assert st.manifest.challenge_id == "microbial-crossfeeding"
    assert st.investigator_started is False
    assert st.investigations == []
    assert "TRACE-001-version-provenance.md" in st.traces
    assert st.incidents == []
    assert set(["visible_resources_hash", "scoring_contract",
                "holdout_commitment", "resource_review"]) <= set(st.pending_commitments)
    # leakage risk surfaced as an advisory
    assert any("CURATOR EXPOSURE" in a for a in st.advisories)
    assert "TRIAL STATUS" in st.render()


def test_investigator_started_detected(tmp_path, monkeypatch):
    root = _trial(tmp_path)
    inv = root / "investigator" / "investigations" / "crossfeeding"
    inv.mkdir(parents=True)
    (inv / "investigation.yaml").write_text("slug: crossfeeding\n", encoding="utf-8")
    import discovery_engine.trials.status as S
    monkeypatch.setattr(S, "audit_provenance", lambda m, repo, **k: _ok_audit())
    st = trial_status(root)
    assert st.investigator_started is True
    assert [i.slug for i in st.investigations] == ["crossfeeding"]


def _ok_audit():
    from discovery_engine.trials.manifest import ProvenanceAudit
    return ProvenanceAudit(ok=True, findings=[], recorded_pkg="0.7.6",
                           actual_pkg="0.7.6", engine_commit="99532ba")
