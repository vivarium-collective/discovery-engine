"""Regression tests for INC-R3-02: ``discover report`` renders an EMPTY report
for a register-only (literature-evidence) investigation.

Two simulation-centric assumptions in ``reporting/report.py`` made the whole
report collapse to an empty shell for a register-only investigation:

  1. ``_harvest_findings`` kept a finding only when its ``kind`` was a
     run-derived category (biological / computational / methodological) AND its
     ``status`` was a realized run-status (confirms / partial / contradicts /
     novel / planned). Source-backed findings carry a ``tier``
     (observation / mechanism / interpretation / control / mechanism_test) and
     NO run-status, so every one of them was silently dropped.
  2. The workspace dashboard rendered Models / cross-study Findings / Decisions
     — what a *simulation* workspace accumulates — and rendered NONE of the
     investigation-level content (``executive``, ``scientific_argument.claims``,
     ``open_questions``). A register-only investigation populates none of the
     three simulation panels, so the page was a shell.

The fix admits register-only findings into the harvest WITHOUT collapsing them
into run-derived categories (they keep a distinct ``registered`` status and
their tier as kind), and renders investigation-level content on the dashboard.

Over-correction guard (several tests below): a SIMULATION investigation's
run-derived findings / models / decisions must STILL render unchanged, and a
literature finding must NEVER be shown with a run-derived status.
"""
from __future__ import annotations

from pathlib import Path

import yaml

from discovery_engine.reporting.report import (
    _harvest_findings,
    render_workspace_findings_index,
    render_workspace_report,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


def _ws(tmp_path: Path) -> Path:
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "workspace.yaml").write_text(yaml.safe_dump(
        {
            "schema_version": 2,
            "name": "register-only-ws",
            "created": "2026-12-01",
            "plugin_version": "0.9.2",
            "package_path": "pkg",
        },
        sort_keys=False,
    ))
    return ws


def _write_study(ws: Path, inv: str, slug: str, *, findings: list[dict],
                 study_type: str = "literature_evidence") -> None:
    sd = ws / "investigations" / inv / "studies" / slug
    sd.mkdir(parents=True)
    (sd / "study.yaml").write_text(yaml.safe_dump({
        "name": slug,
        "investigation": inv,
        "study_type": study_type,
        "findings": findings,
    }, sort_keys=False))


def _write_investigation(ws: Path, slug: str, spec: dict) -> None:
    sd = ws / "investigations" / slug
    sd.mkdir(parents=True, exist_ok=True)
    spec = {"name": slug, **spec}
    (sd / "investigation.yaml").write_text(yaml.safe_dump(spec, sort_keys=False))


# A register-only, literature-evidence finding: a `tier`, source cites, NO
# run-derived `kind` and NO run `status`.
def _lit_finding(fid: str, tier: str = "observation", **extra) -> dict:
    f = {
        "id": fid,
        "tier": tier,
        "statement": f"Registered observation {fid} from the literature.",
        "expected": {"cites": ["arpaia2013"]},
    }
    f.update(extra)
    return f


# A register-only investigation whose entire substance lives in
# investigation.yaml (0 study findings), mirroring the concluded butyrate
# investigation: executive verdict + scientific_argument.claims + open_questions.
def _register_only_investigation_spec() -> dict:
    return {
        "title": "Butyrate and CD4 T-cell differentiation",
        "status": "concluded",
        "wave": 4,
        "question": "Does butyrate promote Treg induction in naive CD4 T cells?",
        "executive": {
            "what_is_this": "A literature-grounded register-only investigation.",
            "verdict": "Supported, directionally, in mouse in-vitro systems.",
            "verdict_status": "supported",
            "verdict_detail": "12 source-backed claims across 4 waves.",
            "decisions_needed": [],
        },
        "scientific_argument": {
            "main_claim": "Butyrate increases Foxp3+ Treg induction in vitro.",
            "claims": [
                {
                    "id": f"C{i}",
                    "statement": f"Claim {i}: a source-backed directional statement.",
                    "strength": "single-group, directional",
                    "cites": ["arpaia2013"],
                }
                for i in range(1, 13)
            ],
        },
        "open_questions": [f"OQ{i}: an open question." for i in range(1, 17)],
    }


# ---------------------------------------------------------------------------
# Part A — harvest admits register-only findings, kept DISTINCT from run-derived
# ---------------------------------------------------------------------------


def test_harvest_admits_register_only_tier_findings(tmp_path):
    """A literature finding (tier, source cites, no run kind/status) is harvested,
    not silently dropped."""
    ws = _ws(tmp_path)
    _write_study(ws, "butyrate", "s-w1", findings=[
        _lit_finding("W1-A01", tier="observation"),
        _lit_finding("W1-M01", tier="mechanism"),
        _lit_finding("W1-I01", tier="interpretation"),
    ])
    rows = _harvest_findings(ws)
    assert {r["id"] for r in rows} == {"W1-A01", "W1-M01", "W1-I01"}
    # Source cites survive the harvest.
    assert any(r["cites"] == ["arpaia2013"] for r in rows)


def test_harvest_does_not_recategorize_literature_as_run_derived(tmp_path):
    """A register-only finding must NEVER be assigned a run-derived status
    (confirms / partial / contradicts / novel) — that would misrepresent
    source-backed evidence as run-derived."""
    ws = _ws(tmp_path)
    _write_study(ws, "butyrate", "s-w1", findings=[_lit_finding("W1-A01")])
    [row] = _harvest_findings(ws)
    run_derived = {"confirms", "partial", "contradicts", "novel"}
    assert row["status"] not in run_derived
    assert row["status"] == "registered"
    # Its evidence class is explicit and distinct from run-derived.
    assert row["evidence_class"] == "registered"
    # The tier is preserved as the display kind (not forced into biological/…).
    assert row["kind"] == "observation"


def test_harvest_still_drops_truly_malformed(tmp_path):
    """A finding with no run kind/status AND no recognized tier is still
    malformed and dropped — the register-only admission must not turn the
    harvest into a sink that keeps everything."""
    ws = _ws(tmp_path)
    _write_study(ws, "inv", "s", findings=[
        {"id": "BAD-1", "statement": "no kind, no status, no tier"},
        {"id": "BAD-2", "kind": "bogus-kind", "status": "confirms",
         "statement": "bogus kind, not a tier"},
        {"id": "BAD-3", "tier": "not-a-real-tier", "statement": "bogus tier"},
        _lit_finding("GOOD-1"),
    ])
    rows = _harvest_findings(ws)
    assert [r["id"] for r in rows] == ["GOOD-1"]


def test_over_correction_guard_run_derived_findings_unchanged(tmp_path):
    """Run-derived findings (kind=biological, status=confirms) are harvested
    exactly as before — same status, same kind, same evidence class."""
    ws = _ws(tmp_path)
    _write_study(ws, "sim-inv", "s", study_type="confirmatory", findings=[
        {"id": "F-01", "kind": "biological", "status": "confirms",
         "statement": "A run-derived result.",
         "evidence": {"from_test": "t"}},
        {"id": "F-02", "kind": "computational", "status": "planned",
         "statement": "A design-phase target."},
    ])
    rows = {r["id"]: r for r in _harvest_findings(ws)}
    assert rows["F-01"]["status"] == "confirms"
    assert rows["F-01"]["kind"] == "biological"
    assert rows["F-01"]["evidence_class"] == "run_derived"
    assert rows["F-02"]["status"] == "planned"
    assert rows["F-02"]["evidence_class"] == "planned"


# ---------------------------------------------------------------------------
# Part A (render) — registered findings render, and NOT as run-derived
# ---------------------------------------------------------------------------


def test_findings_index_renders_registered_section(tmp_path):
    """The findings index renders register-only findings in a distinct,
    clearly-labelled registered-evidence section — not the empty state."""
    ws = _ws(tmp_path)
    _write_study(ws, "butyrate", "s-w1", findings=[
        _lit_finding("W1-A01", tier="observation"),
        _lit_finding("W1-M01", tier="mechanism"),
    ])
    out = render_workspace_findings_index(ws, today="2026-12-01")
    html = out.read_text()
    assert "No findings recorded" not in html
    assert ">W1-A01<" in html
    assert ">W1-M01<" in html
    # Labelled as registered / source-backed.
    assert "Registered evidence" in html
    # The rows carry the distinct registered status, NEVER a run-derived one
    # (checked on the row data-attr, which only appears on actual finding rows —
    # the CSS class names always live in the <style> block).
    assert 'data-status="registered"' in html
    for run_status in ("confirms", "novel", "contradicts", "partial"):
        assert f'data-status="{run_status}"' not in html


def test_findings_index_mixed_registered_and_run_derived(tmp_path):
    """A workspace with BOTH run-derived and register-only findings renders
    both: the run-derived in the realized status grouping (unchanged), the
    register-only in the registered section."""
    ws = _ws(tmp_path)
    _write_study(ws, "sim-inv", "s", study_type="confirmatory", findings=[
        {"id": "RUN-1", "kind": "biological", "status": "confirms",
         "statement": "Run-derived confirms."},
    ])
    _write_study(ws, "lit-inv", "s-lit", findings=[_lit_finding("LIT-1")])
    out = render_workspace_findings_index(ws, today="2026-12-01")
    html = out.read_text()
    # Over-correction guard: run-derived still in the realized status grouping.
    assert 'data-group-status="confirms"' in html
    assert ">RUN-1<" in html
    # Register-only also present.
    assert ">LIT-1<" in html


# ---------------------------------------------------------------------------
# Part B — investigation-level content on the dashboard
# ---------------------------------------------------------------------------


def test_dashboard_renders_investigation_level_content(tmp_path):
    """A register-only investigation with ZERO study findings still renders a
    substantive dashboard: its title, executive verdict, claims, and open
    questions — not an empty shell."""
    ws = _ws(tmp_path)
    _write_investigation(ws, "butyrate-cd4-tcell", _register_only_investigation_spec())
    out = render_workspace_report(ws, today="2026-12-01", lint=False)
    html = out.read_text()
    # Investigation identity + verdict.
    assert "Butyrate and CD4 T-cell differentiation" in html
    assert "Butyrate increases Foxp3+ Treg induction" in html  # main_claim
    assert "supported" in html  # verdict_status
    # Claims render (at least the first and last of C1..C12).
    assert "C1" in html and "C12" in html
    # Open questions are surfaced (count or content).
    assert "OQ1" in html or "open question" in html.lower()


def test_register_only_investigation_is_not_empty_shell(tmp_path):
    """End-to-end INC-R3-02 reproduction: a register-only investigation
    (findings live in investigation.yaml, 0 study findings) must NOT produce the
    783-byte empty shell with 'None recorded yet'."""
    ws = _ws(tmp_path)
    _write_investigation(ws, "butyrate-cd4-tcell", _register_only_investigation_spec())
    out = render_workspace_report(ws, today="2026-12-01", lint=False)
    html = out.read_text()
    # The old symptom was a ~783-byte shell whose only content was the three
    # simulation panels' empty-states. The fix renders an Investigations panel
    # with the real substance. (The sim panels may still show their own
    # empty-states — that is correct for a register-only workspace — so the
    # signal is the presence of investigation content, not their absence.)
    assert "Investigations" in html
    assert "Butyrate and CD4 T-cell differentiation" in html  # title
    assert "C1" in html and "C12" in html                      # claims
    assert "supported" in html                                 # verdict_status
    # Clearly no longer the content-free shell.
    assert len(html) > 1500


def test_over_correction_guard_simulation_dashboard_still_renders(tmp_path):
    """A SIMULATION workspace's models, decisions, and run-derived findings
    STILL render after the fix (the fix ADDS investigation rendering, it does
    not replace the simulation panels)."""
    ws = _ws(tmp_path)
    # Models + decisions in workspace.yaml / docs.
    wsd = yaml.safe_load((ws / "workspace.yaml").read_text())
    wsd["models"] = {"ecoli_core": {"stages": [1, 2, 3]}}
    (ws / "workspace.yaml").write_text(yaml.safe_dump(wsd, sort_keys=False))
    (ws / "docs").mkdir()
    (ws / "docs" / "decisions.yaml").write_text(yaml.safe_dump({
        "decisions": [{"skill": "study", "timestamp": "2026-12-01", "summary": "ran baseline"}],
    }, sort_keys=False))
    _write_study(ws, "sim-inv", "s", study_type="confirmatory", findings=[
        {"id": "F-01", "kind": "biological", "status": "confirms",
         "statement": "A run-derived result."},
    ])
    out = render_workspace_report(ws, today="2026-12-01", lint=False)
    html = out.read_text()
    assert "ecoli_core" in html            # model still renders
    assert "ran baseline" in html          # decision still renders
    assert "No models yet" not in html
    assert "No decisions logged yet" not in html
    # Run-derived finding still counted + rendered in findings.html.
    fhtml = (ws / "reports" / "findings.html").read_text()
    assert ">F-01<" in fhtml
    assert 'data-group-status="confirms"' in fhtml
