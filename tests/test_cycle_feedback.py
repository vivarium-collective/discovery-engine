"""Slice ②-1 — the unified `cycle_feedback` behaves identically to the two legacy arrays.

The gate for the collapse: an OLD-shape instance (pending_feedback + applied_feedback) and
the equivalent NEW-shape instance (cycle_feedback) must be INDISTINGUISHABLE to every
reader — the view, the frontier's `reopen` item, and the apply path's idempotency marker.
"""
from __future__ import annotations

from discovery_engine.discover.cycle_feedback import (
    applied_ids, cycle_feedback_view, feedback_row, mark_applied, pending, sync_cycle_feedback,
)
from discovery_engine.projection import engine as de


def _staged(fid: str) -> dict:
    """A staged CompiledRequest with a reopen action — the real pending_feedback shape."""
    return {"id": fid, "summary": {"n": 1},
            "feedback": {"human_feedback_to_engine": "reconsider the verdict"},
            "actions": [{"type": "reopen", "status": "open", "verdict_status": "reopened",
                         "reason": "a new counter-result refutes the closed verdict"}]}


# A realistic queue: one applied (fb1), two still pending (fb2 reopen, fb3 reopen).
_PENDING = [_staged("fb1"), _staged("fb2"), _staged("fb3")]
_APPLIED = [{"feedback": "fb1", "at": "2026-01-01T00:00:00+00:00"}]


def _old() -> dict:
    return {"name": "inv", "status": "closed",
            "pending_feedback": [dict(f) for f in _PENDING],
            "applied_feedback": [dict(a) for a in _APPLIED]}


def _new_from(old: dict) -> dict:
    """Build the equivalent migrated (cycle_feedback) spec from an old-shape spec, using the
    same canonical row builder the writer uses — so equality proves the join, not a tautology."""
    applied_by = {a["feedback"]: a for a in old["applied_feedback"]}
    rows = [feedback_row(f, applied_by.get(f["id"])) for f in old["pending_feedback"]]
    return {"name": "inv", "status": "closed", "cycle_feedback": rows}


OLD = _old()
NEW = _new_from(OLD)


# ---- the view is identical across shapes ----------------------------------

def test_view_rows_identical_old_vs_new():
    assert cycle_feedback_view(OLD) == cycle_feedback_view(NEW)


def test_accessors_match_the_raw_arrays():
    v = cycle_feedback_view(OLD)
    assert {r["id"] for r in pending(v)} == {"fb2", "fb3"}   # fb1 applied -> dropped
    assert applied_ids(v) == {"fb1"}
    assert all(r.get("applied") is None for r in pending(v))


# ---- the frontier emits the IDENTICAL reopen item(s) on both shapes -------

def _reopen_items(inv: dict) -> list[dict]:
    return [{k: i[k] for k in ("priority", "op", "kind", "target")}
            for i in de.frontier({}, inv) if i["kind"] == "pending_feedback"]


def test_frontier_reopen_items_identical_old_vs_new():
    old_items = _reopen_items(OLD)
    new_items = _reopen_items(NEW)
    assert old_items == new_items
    # exactly the two still-pending reopen entries, as reopen ops at the pending_feedback priority
    assert {i["target"] for i in old_items} == {"fb2", "fb3"}
    assert all(i["op"] == "reopen" and i["kind"] == "pending_feedback" for i in old_items)


def test_applied_entry_never_raised_in_either_shape():
    assert all(i["target"] != "fb1" for i in _reopen_items(OLD))
    assert all(i["target"] != "fb1" for i in _reopen_items(NEW))


# ---- the apply path marks applied identically in both shapes --------------

def test_mark_applied_old_shape_stamps_container():
    spec = _old()
    mark_applied(spec, "fb2", "2026-02-02T00:00:00+00:00")
    # container materialised from the old-shape join + fb2 stamped applied
    row = next(r for r in spec["cycle_feedback"] if r["id"] == "fb2")
    assert row["applied"] == {"at": "2026-02-02T00:00:00+00:00"}
    # the applied set now carries both fb1 (pre-existing) and fb2 — read via the container
    assert applied_ids(cycle_feedback_view(spec)) == {"fb1", "fb2"}
    # fb2 now drops out of the frontier (idempotent)
    assert all(i["target"] != "fb2" for i in _reopen_items(spec))


def test_mark_applied_new_shape_stamps_container():
    spec = _new_from(_old())
    mark_applied(spec, "fb2", "2026-02-02T00:00:00+00:00")
    row = next(r for r in spec["cycle_feedback"] if r["id"] == "fb2")
    assert row["applied"] == {"at": "2026-02-02T00:00:00+00:00"}
    # fb1's applied state lives in cycle_feedback[].applied; mark_applied adds fb2. No legacy
    # applied_feedback array is written (the shadow is gone).
    assert applied_ids(cycle_feedback_view(spec)) == {"fb1", "fb2"}
    assert "applied_feedback" not in spec
    assert all(i["target"] != "fb2" for i in _reopen_items(spec))


def test_mark_applied_is_idempotent():
    spec = _old()
    mark_applied(spec, "fb2", "2026-02-02T00:00:00+00:00")
    mark_applied(spec, "fb2", "2026-03-03T00:00:00+00:00")
    rows = [r for r in spec["cycle_feedback"] if r["id"] == "fb2"]
    assert len(rows) == 1 and rows[0]["applied"] is not None   # no duplicate row


# ---- the writer-side mirror matches the view ------------------------------

def test_sync_mirror_matches_the_view():
    spec = _old()
    sync_cycle_feedback(spec)
    assert spec["cycle_feedback"] == cycle_feedback_view(OLD)
    assert cycle_feedback_view(spec) == cycle_feedback_view(OLD)
    # a spec with no feedback data gets no empty block
    clean = {"name": "x"}
    assert sync_cycle_feedback(clean) is None and "cycle_feedback" not in clean
