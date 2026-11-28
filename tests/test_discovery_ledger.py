"""Slice ②-3 — the unified `discovery_ledger` behaves identically to the three legacy arrays.

The gate for the collapse: an OLD-shape instance (finding_candidates + discoveries +
review_decisions) and the equivalent NEW-shape instance (discovery_ledger) must be
INDISTINGUISHABLE to every reader — the ledger view, the closure states, and the hard
release gates.
"""
from __future__ import annotations

from discovery_engine.benchmark.gates import UNREVIEWED_PROMOTION, check_gates
from discovery_engine.discover.discovery_ledger import (
    candidates, discoveries, discovery_ledger_view, ledger_row, promoted_ids, reviewed_ids,
    sync_discovery_ledger,
)
from discovery_engine.projection.closure_states import closure_states_from_cycle


def _old(finding_candidates, discoveries_arr, review_decisions):
    return {"finding_candidates": finding_candidates, "discoveries": discoveries_arr,
            "review_decisions": review_decisions}


def _new_from(old):
    """Build the equivalent migrated (discovery_ledger) spec from an old-shape spec, using the
    same canonical row builder the writers use — so equality proves the join, not a tautology."""
    cands = old["finding_candidates"]
    disc_by = {d.get("finding_candidate_id"): d for d in old["discoveries"]}
    dec_by = {}
    for dec in old["review_decisions"]:
        dec_by.setdefault(dec.get("finding_candidate_id") or dec.get("target"), dec)
    rows = [ledger_row(c, disc_by.get(c["id"]), dec_by.get(c["id"])) for c in cands]
    return {"discovery_ledger": rows}


# A realistic lifecycle: one promoted (with discovery + decision), one pending candidate,
# one held. Decisions use the REAL decision_record link field (`target`), not finding_candidate_id.
_PROMOTED_DISC = {"id": "disc:1", "finding_candidate_id": "fc:1", "study": "s1",
                  "to_verdict": "supported", "scope": "claim one", "assessment": {"novelty": "x"}}
_FC = [
    {"id": "fc:1", "status": "promoted", "study": "s1", "to_verdict": "supported",
     "discovery_id": "disc:1", "assessment": {"novelty": "established"}},
    {"id": "fc:2", "status": "candidate", "study": "s2", "to_verdict": "contested"},
    {"id": "fc:3", "status": "held", "study": "s3", "to_verdict": "supported"},
]
_DECISIONS = [{"policy_version": "p1", "actor": "human", "consequence": "discovery",
               "target": "fc:1", "result": "disc:1"}]

OLD = _old(_FC, [_PROMOTED_DISC], _DECISIONS)
NEW = _new_from(OLD)


def test_view_rows_identical_old_vs_new():
    assert discovery_ledger_view(OLD) == discovery_ledger_view(NEW)


def test_accessors_match_the_raw_arrays():
    v = discovery_ledger_view(OLD)
    assert len(candidates(v)) == len(OLD["finding_candidates"])           # active_discoveries signal
    assert discoveries(v) == OLD["discoveries"]
    assert promoted_ids(v) == {"fc:1"}
    # real decision_record carries `target`, not `finding_candidate_id` -> {None}, as gates read it
    assert reviewed_ids(v) == {None}


def test_closure_states_identical_old_vs_new():
    cr = {"closed": False, "unaddressed_criteria": [], "open_gaps": 0, "open_challenges": 0}
    ev = {"by_study": {}}
    a = closure_states_from_cycle(cr, OLD, studies={}, evidence_state=ev)
    b = closure_states_from_cycle(cr, NEW, studies={}, evidence_state=ev)
    assert a == b
    assert a["states"]["discovery_active"] is True                        # 3 candidate rows present


def test_closure_discovery_active_false_when_empty():
    cr = {"closed": True, "unaddressed_criteria": [], "open_gaps": 0, "open_challenges": 0}
    empty_old = _old([], [], [])
    empty_new = {"discovery_ledger": []}
    a = closure_states_from_cycle(cr, empty_old, studies={}, evidence_state={"by_study": {}})
    b = closure_states_from_cycle(cr, empty_new, studies={}, evidence_state={"by_study": {}})
    assert a == b
    assert a["states"]["discovery_active"] is False


def test_gates_identical_old_vs_new_clean():
    old_run = {"inv": OLD, "holdout": {"n": 3}}
    new_run = {"inv": NEW, "holdout": {"n": 3}}
    assert check_gates(old_run) == check_gates(new_run) == []


def test_gates_identical_old_vs_new_unreviewed():
    # a discovery whose candidate was never promoted must be flagged in BOTH shapes
    bad_old = _old([{"id": "fc:9", "status": "candidate", "study": "s9"}],
                   [{"id": "disc:9", "finding_candidate_id": "fc:9"}], [])
    bad_new = _new_from(bad_old)
    g_old = {v.gate for v in check_gates({"inv": bad_old, "holdout": {"n": 1}})}
    g_new = {v.gate for v in check_gates({"inv": bad_new, "holdout": {"n": 1}})}
    assert g_old == g_new
    assert UNREVIEWED_PROMOTION in g_old


def test_sync_mirror_matches_the_view():
    spec = dict(OLD)
    sync_discovery_ledger(spec)
    # after syncing, the stored ledger is read in preference to the legacy arrays, identically
    assert spec["discovery_ledger"] == discovery_ledger_view(OLD)
    assert discovery_ledger_view(spec) == discovery_ledger_view(OLD)
    # a spec with no discovery data gets no empty block
    clean = {"name": "x"}
    assert sync_discovery_ledger(clean) is None and "discovery_ledger" not in clean
