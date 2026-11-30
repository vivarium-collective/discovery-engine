"""Tests for discovery_engine.trials.attribution (Round 2 / G2 honest attribution layer)."""
from __future__ import annotations

from discovery_engine.trials.attribution import (
    ATTRIBUTION_SCHEMA,
    attribute_event,
    classify_participation,
    link_development_chains,
    participation_summary,
)


def _ev(**kw):
    base = {"ts": "2026-11-29T16:19:00", "source": "investigator", "kind": "run",
            "op": "run", "summary": "ran r1", "files": []}
    base.update(kw)
    return base


def test_attribute_event_fills_known_and_marks_unknown():
    a = attribute_event(_ev(sha="abc123", files=[{"path": "studies/s1/study.yaml"}]))
    g = a["groups"]
    # known fields populated
    assert g["identity"]["actor"] == "investigator"
    assert g["identity"]["operation"] == "run"
    assert g["state"]["changed_ids"] == ["studies/s1/study.yaml"]
    # unknown fields are None WITH a missing reason — never fabricated
    assert g["resources"]["cost"]["value"] is None
    assert g["resources"]["cost"]["missing_reason"]
    assert g["attribution"]["trigger"]["value"] is None
    # coverage is a real fraction of the full schema
    total = sum(len(v) for v in ATTRIBUTION_SCHEMA.values())
    assert a["coverage"]["total"] == total
    assert 0.0 < a["coverage"]["ratio"] < 1.0   # Round-1 events are partially attributable, honestly


def test_time_precision_and_inferred_flag():
    assert attribute_event(_ev(ts="2026-11-29"))["groups"]["time"]["inferred"] is True   # date-only
    assert attribute_event(_ev(ts="2026-11-29", kind="trace"))["groups"]["time"]["precision"] == "day"
    sec = attribute_event(_ev(ts="2026-11-29T16:19:00", kind="run"))
    assert sec["groups"]["time"]["precision"] == "second"


def test_participation_is_conservative():
    # operator-directed = supported, explicitly NOT autonomous
    p = classify_participation(_ev(source="operator", kind="decision"))
    assert p["level"] == "supported" and "not autonomous" in p["basis"]
    # investigator run/grade executed by the engine = supported
    assert classify_participation(_ev(kind="grade"))["level"] == "supported"
    # a bare decision/write with no typed seam = unknown, never upgraded
    assert classify_participation(_ev(source="investigator", kind="write"))["level"] == "unknown"
    # an explicitly recorded level wins
    assert classify_participation(_ev(participation="driven"))["level"] == "driven"


def test_participation_summary_does_not_infer_autonomy_from_counts():
    events = [_ev(kind="run") for _ in range(20)] + [_ev(source="operator", kind="decision")]
    s = participation_summary(events)
    assert s["autonomous"] == 0
    assert s["counts"]["supported"] == 21
    assert "Activity ≠ autonomy" in s["headline"]           # the honesty guard
    assert "0 driven, 0 regenerative" in s["headline"]


def test_link_development_chains_marks_missing_links():
    incidents = [
        {"id": "INC-001", "title": "version skew", "body": "fixed in PR #243, see TRACE-001"},
        {"id": "INC-009", "title": "orphan", "body": "no fix yet"},
    ]
    traces = [{"id": "TRACE-001", "title": "x", "body": "relates to INC-001"}]
    chains = {c["incident"]: c for c in link_development_chains(incidents, traces)}
    assert chains["INC-001"]["fix_release"] == ["PR#243"]
    assert chains["INC-001"]["reproduction"] == ["TRACE-001"]
    # orphan incident: links present but marked missing, not invented
    assert chains["INC-009"]["fix_release"]["value"] is None
    assert chains["INC-009"]["fix_release"]["missing_reason"]
    # adoption / blocked-time are unknown for everyone in Round 1 (the finding)
    assert chains["INC-001"]["adoption"]["value"] is None
