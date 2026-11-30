"""Attribution layer (Round 2 / G2) — make trajectory events *attributable*, honestly.

This enriches the events already reconstructed by ``trials.trajectory`` / ``trials.tracker`` — it does
**not** create a second source of truth. For each event it records the six instrumentation field groups
(identity / time / attribution / state / resources / version), classifies the **engine's participation**
(Supported / Guided / Driven / Regenerative / Unknown), and never fabricates: a field the source does not
record is ``None`` with a stated missing-reason, and **autonomy is never inferred from activity counts**.

The honest payoff for Round 1: most fields are UNKNOWN and participation is SUPPORTED — that gap report is
itself the instrumentation finding that drives the engine A1.* handoffs, not a defect to paper over.
"""
from __future__ import annotations

import re
from typing import Any

# --- the six field groups (06 / instrumentation) -------------------------------------------------
ATTRIBUTION_SCHEMA: dict[str, list[str]] = {
    "identity":    ["event_id", "parent_ids", "checkpoint", "actor", "operation", "attempt_id",
                    "branch", "source_artifact"],
    "time":        ["started_at", "ended_at", "recorded_at", "source", "precision", "inferred"],
    "attribution": ["trigger", "proposer", "selector", "authorizer", "reasoning_route", "executor",
                    "validator", "intervention_ref"],
    "state":       ["input_hash", "output_hash", "changed_ids", "before_ref", "after_ref", "outcome",
                    "stop_reason"],
    "resources":   ["wall_time_s", "cpu_time_s", "peak_mem_mb", "input_tokens", "output_tokens",
                    "calls", "cost", "cache_status"],
    "version":     ["engine_commit", "import_path", "dependencies", "model_hash", "solver",
                    "data_version", "skill_version", "catalog_version", "policy_version"],
}

PARTICIPATION_LEVELS = ("supported", "guided", "driven", "regenerative", "unknown")

# Human definition of each level (06 "Define engine participation"). Kept with the code so a report
# can show the contract next to the counts.
PARTICIPATION_DEFS = {
    "supported": "engine executed or validated human/investigator-authored work",
    "guided": "engine identified a gap or recommended an action (human still chose/executed)",
    "driven": "engine selected and coordinated an operation via its typed interfaces",
    "regenerative": "engine initiated a NEW inquiry from accumulated knowledge or an explanatory gap",
    "unknown": "the record does not carry the trigger/selector/reasoning fields needed to classify",
}


def _missing(reason: str) -> dict:
    return {"value": None, "missing_reason": reason}


def attribute_event(event: dict) -> dict:
    """Project a tracker/trajectory event onto the six field groups, honestly.

    Known fields are filled from what the event actually carries; every other field is ``None`` with a
    missing-reason. Returns ``{groups, participation, coverage}`` where ``coverage`` = fraction of schema
    fields that are actually populated (the per-event instrumentation-completeness signal).
    """
    e = event or {}
    src = e.get("source")
    kind = e.get("kind")

    groups: dict[str, dict] = {g: {} for g in ATTRIBUTION_SCHEMA}

    # identity -------------------------------------------------------------------------------------
    groups["identity"]["event_id"] = e.get("event_id") or e.get("sha") or None
    groups["identity"]["actor"] = e.get("actor") or src
    groups["identity"]["operation"] = e.get("op")
    groups["identity"]["source_artifact"] = (e.get("files") or [None])[0] if e.get("files") else None
    groups["identity"]["branch"] = e.get("branch")
    for f in ("parent_ids", "checkpoint", "attempt_id"):
        groups["identity"][f] = _missing("not recorded on this event source")

    # time -----------------------------------------------------------------------------------------
    ts = e.get("ts")
    groups["time"]["recorded_at"] = ts
    groups["time"]["source"] = src
    # a date-only or git-author timestamp is not a measured duration boundary
    inferred = bool(ts) and (len(str(ts)) <= 10 or kind in ("trace", "decision", "incident"))
    groups["time"]["precision"] = "day" if (ts and len(str(ts)) <= 10) else ("second" if ts else None)
    groups["time"]["inferred"] = inferred
    groups["time"]["started_at"] = _missing("engine does not emit monotonic start/stop per event")
    groups["time"]["ended_at"] = _missing("engine does not emit monotonic start/stop per event")

    # attribution --------------------------------------------------------------------------------
    groups["attribution"]["executor"] = src if kind in ("run", "grade", "engine") else None
    groups["attribution"]["authorizer"] = "operator" if src == "operator" else None
    groups["attribution"]["validator"] = "code" if kind == "grade" else None
    groups["attribution"]["intervention_ref"] = e.get("op") if src == "operator" else None
    for f in ("trigger", "proposer", "selector", "reasoning_route"):
        groups["attribution"][f] = _missing("engine does not yet emit a typed generation/decision seam")

    # state ----------------------------------------------------------------------------------------
    groups["state"]["changed_ids"] = [f["path"] for f in (e.get("files") or []) if isinstance(f, dict)] or None
    groups["state"]["outcome"] = e.get("summary")
    for f in ("input_hash", "output_hash", "before_ref", "after_ref", "stop_reason"):
        groups["state"][f] = _missing("not captured in the current run/decision record")

    # resources ------------------------------------------------------------------------------------
    for f in ATTRIBUTION_SCHEMA["resources"]:
        groups["resources"][f] = _missing("no resource accounting emitted (tokens/cost/wall/cpu)")

    # version --------------------------------------------------------------------------------------
    groups["version"]["engine_commit"] = e.get("sha") if src == "engine" else None
    for f in ("import_path", "dependencies", "model_hash", "solver", "data_version",
              "skill_version", "catalog_version", "policy_version"):
        groups["version"][f] = _missing("executing identity not recorded per event (see A1.5)")

    participation = classify_participation(e)

    total = sum(len(v) for v in ATTRIBUTION_SCHEMA.values())
    filled = sum(1 for g in groups.values() for v in g.values()
                 if v is not None and not (isinstance(v, dict) and "missing_reason" in v))
    return {"groups": groups, "participation": participation,
            "coverage": {"filled": filled, "total": total, "ratio": round(filled / total, 3)}}


def classify_participation(event: dict) -> dict:
    """How did the *engine* participate in this event? Conservative + honest.

    Returns ``{level, basis}``. An explicit recorded ``participation`` wins. Operator-directed and
    investigator-authored work is **supported** (the engine executed/validated it) — never upgraded to
    driven/regenerative without a recorded typed seam. Absent the trigger/selector fields → **unknown**.
    Autonomy is never inferred from how many events exist.
    """
    e = event or {}
    explicit = e.get("participation")
    if explicit in PARTICIPATION_LEVELS:
        return {"level": explicit, "basis": "recorded on the event"}

    src, kind = e.get("source"), e.get("kind")
    if src == "operator":
        return {"level": "supported",
                "basis": "operator-DIRECTED intervention — engine executed human-authored direction, not autonomous"}
    if kind in ("run", "grade"):
        return {"level": "supported",
                "basis": "engine executed/validated investigator-authored study work"}
    if src == "engine" and kind == "engine":
        return {"level": "supported",
                "basis": "engine-core change (development), not an autonomous scientific operation"}
    if kind in ("decision", "write"):
        return {"level": "unknown",
                "basis": "no typed trigger/selector/reasoning-route recorded — cannot tell supported vs driven"}
    return {"level": "unknown", "basis": PARTICIPATION_DEFS["unknown"]}


def participation_summary(events: list[dict]) -> dict:
    """Counts per participation level, with unknown reported SEPARATELY and an honest headline.

    Does NOT infer autonomy from counts: a large ``supported`` count is activity, not autonomy, and the
    headline says so when driven+regenerative are zero.
    """
    counts = {lv: 0 for lv in PARTICIPATION_LEVELS}
    for e in events or []:
        counts[classify_participation(e)["level"]] += 1
    autonomous = counts["driven"] + counts["regenerative"]
    classified = sum(counts.values()) - counts["unknown"]
    if autonomous == 0:
        headline = (f"{counts['supported']} supported, 0 driven, 0 regenerative "
                    f"({counts['unknown']} unknown): the engine executed authored + operator-directed work; "
                    f"no autonomous selection or initiation is recorded. Activity ≠ autonomy.")
    else:
        headline = (f"{autonomous} autonomous (driven+regenerative) of {classified} classified events; "
                    f"{counts['unknown']} unknown.")
    return {"counts": counts, "autonomous": autonomous, "unknown_reported_separately": counts["unknown"],
            "headline": headline, "definitions": PARTICIPATION_DEFS}


# --- incident -> reproduction -> fix -> release -> adoption linkage (06 "link the two trajectories")
_PR_RE = re.compile(r"\bPR\s*#?(\d+)\b|#(\d{2,6})\b")
_INC_RE = re.compile(r"\bINC-\d+\b")
_TRACE_RE = re.compile(r"\bTRACE-\d+\b")


def link_development_chains(incidents: list[dict], traces: list[dict],
                            engine_commits: list[dict] | None = None) -> list[dict]:
    """Build incident -> (reproduction trace) -> (fix PR / release) chains from the recorded text.

    Each chain links what the record actually references; a link that is not recorded is marked
    ``unknown`` with a reason (blocked-time, retries, and post-release adoption are usually unknown for
    Round 1 — that absence is the finding). ``incidents``/``traces`` are ``{id, title, body}`` dicts.
    """
    traces = traces or []
    chains = []
    for inc in incidents or []:
        text = f"{inc.get('title','')}\n{inc.get('body','')}"
        prs = sorted({m for pair in _PR_RE.findall(text) for m in pair if m})
        repro = [t["id"] for t in traces
                 if inc.get("id", "") in f"{t.get('title','')}\n{t.get('body','')}"]
        chains.append({
            "incident": inc.get("id"),
            "reproduction": repro or {"value": None, "missing_reason": "no trace references this incident"},
            "fix_release": [f"PR#{p}" for p in prs] or {"value": None, "missing_reason": "no PR/release id in the incident record"},
            "regression_guard": {"value": None, "missing_reason": "standing audit-check linkage not recorded in-band"},
            "adoption": {"value": None, "missing_reason": "post-release adoption / original-op-succeeds-after-fix not tracked yet"},
            "blocked_time": {"value": None, "missing_reason": "no monotonic blocked-time accounting emitted"},
            "retries": {"value": None, "missing_reason": "retry count not recorded per incident"},
        })
    return chains
