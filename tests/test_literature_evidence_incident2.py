"""Incident #2 (Round-3 W2) — a register-only literature_evidence study must be able
to publish a clean report without a composite baseline. Follow-up to incident #1
surface 3: the `render_blocked` / empty-baseline check is a SEPARATE blocking check
that was not in the surface-3 exempt set, so a literature-only investigation still
could not render/publish without --force. The baseline requirement must stay intact
for real simulation studies.
"""
from __future__ import annotations

import tempfile
from pathlib import Path

import yaml

from discovery_engine.reporting.linter.engine import lint_workspace_report


def _ws(study: dict) -> Path:
    d = Path(tempfile.mkdtemp())
    (d / "workspace.yaml").write_text("name: ws\n")
    sd = d / "investigations" / "inv" / "studies" / study["name"]
    sd.mkdir(parents=True)
    (sd / "study.yaml").write_text(yaml.safe_dump(study))
    return d


_LIT = {
    "name": "lit", "schema_version": 4, "study_type": "literature_evidence",
    "claim": "B.ado increases F.p butyrate (literature-registered).",
    "findings": [{"id": "f1", "tier": "observation",
                  "statement": "B.ado increases F.p butyrate on FOS (Rios-Covian 2015).",
                  "evidence": {"source_type": "literature", "observed": "increase",
                               "uncertainty": "directional", "cites": ["rioscovian2015"]}}],
}


def test_register_only_study_has_no_render_blocked():
    findings = lint_workspace_report(_ws(dict(_LIT)))
    assert not [f for f in findings if f.check == "render_blocked"], \
        [f.message for f in findings if f.check == "render_blocked"]


def test_simulation_study_empty_baseline_still_render_blocked():
    # a real (non-register-only) simulation study with an empty/absent baseline
    # must STILL be blocked — the requirement is not loosened globally.
    sim = {"name": "sim", "schema_version": 4, "study_type": "confirmatory",
           "claim": "X.", "findings": [{"id": "f", "statement": "x", "tier": "observation"}]}
    findings = lint_workspace_report(_ws(sim))
    assert [f for f in findings if f.check == "render_blocked"], \
        "a simulation study with no baseline must still be render_blocked"
