"""Investigation recorders edit investigation.yaml in place (round-trip), not by a
whole-file safe_dump reflow — so appending a critique/decision/proposal preserves an
authored file's comments, block scalars, and key order, keeping the diff minimal.

Regression for the discovery-drive churn: a drive that recorded one critique_report
rewrote ~1600 lines of investigation.yaml (every long scalar re-wrapped, comments
dropped), making the diff unreviewable and colliding with concurrent edits.
"""
from discovery_engine.discover.actions import (
    record_critique_report, record_decision, record_hypothesis_proposal)
from discovery_engine.study.io import dump_yaml, update_yaml_atomic


# Build the fixture with the canonical writer (dump_yaml == PyYAML safe_dump), so the
# on-disk indentation is exactly what every spec in the repo is written with — the style
# the round-trip config must preserve. A leading comment makes the "comments survive" check real.
AUTHORED = "# multicellularity investigation — hand-authored, keep these comments\n" + dump_yaml({
    "name": "multicellularity",
    "title": "From Collectives to Organisms",
    "executive": {
        "verdict": ("A long value that a whole-file reflow would re-wrap onto different "
                    "lines and whose quoting a reflow would not preserve verbatim."),
        "verdict_status": "cycle-2-complete",
    },
    "studies": ["s07-life-cycle", "s08-architecture"],
    "hypotheses": [{"id": "h1", "statement": "clonality transmits group traits"}],
})


def _write(tmp_path):
    p = tmp_path / "investigation.yaml"
    p.write_text(AUTHORED, encoding="utf-8")
    return p


def test_record_critique_report_preserves_authored_lines(tmp_path):
    p = _write(tmp_path)
    before = p.read_text(encoding="utf-8")
    record_critique_report(p, {"id": "cr:1", "target": "s06", "provenance": {"trigger": "test"},
                               "unsupported_claims": [{"claim": "x", "why": "y"}]})
    after = p.read_text(encoding="utf-8")

    # every authored line survives verbatim — the comment, the block scalar, the keys
    for line in before.splitlines():
        assert line in after, f"recorder reflowed/dropped an authored line: {line!r}"
    assert "# multicellularity investigation" in after          # comment kept
    assert "critique_reports:" in after                         # new block appended
    assert "cr:1" in after
    # the edit is an APPEND, not a rewrite: the authored prefix is an unchanged prefix
    assert after.startswith(before.rstrip("\n"))


def test_record_critique_report_is_idempotent_no_write(tmp_path):
    p = _write(tmp_path)
    record_critique_report(p, {"id": "cr:1", "target": "s06", "provenance": {"trigger": "test"},
                               "unsupported_claims": [{"claim": "x", "why": "y"}]})
    once = p.read_text(encoding="utf-8")
    record_critique_report(p, {"id": "cr:1", "target": "s06", "provenance": {"trigger": "test"},
                               "unsupported_claims": [{"claim": "x", "why": "y"}]})
    assert p.read_text(encoding="utf-8") == once                # second apply is a no-op


def test_record_decision_appends_minimally(tmp_path):
    p = _write(tmp_path)
    before = p.read_text(encoding="utf-8")
    record_decision(p, {"actor": "orchestrator", "consequence": "generation:critique",
                        "rationale": "critique -> applied", "result": "applied"})
    after = p.read_text(encoding="utf-8")
    for line in before.splitlines():
        assert line in after
    assert "decision_log:" in after


def test_update_yaml_atomic_false_skips_write(tmp_path):
    p = _write(tmp_path)
    before = p.read_text(encoding="utf-8")
    update_yaml_atomic(p, lambda spec: False)                   # mutate opts out
    assert p.read_text(encoding="utf-8") == before              # nothing written
