"""The four frontier queues (ADR-0002 A7, review §9).

The single action frontier conflates four different kinds of open item. `frontier_queues`
splits it — purely regrouping, dropping and adding nothing — into the scientific agenda
(questions to pursue), obligations (what must be discharged to resolve the science),
diagnostics (advisory health), and the action frontier (concrete moves). The completeness
test is the drift gate: every frontier kind must be classified, so a new kind cannot slip in
unassigned (the same guard A2 puts on the operation crosswalk).
"""
from __future__ import annotations

from discovery_engine.phases.discrepancy import build_discrepancy
from discovery_engine.phases.question import questions_from_cycle
from discovery_engine.projection import engine as de


# --- the drift gate: every kind classified, no stale entries ----------------------

def test_every_frontier_kind_is_assigned_to_a_queue() -> None:
    unclassified = set(de._PRIORITY) - set(de._QUEUE)
    assert not unclassified, f"frontier kinds with no queue: {sorted(unclassified)}"


def test_no_stale_queue_entries() -> None:
    stale = set(de._QUEUE) - set(de._PRIORITY)
    assert not stale, f"_QUEUE names kinds that are not frontier kinds: {sorted(stale)}"


def test_every_queue_value_is_a_real_queue() -> None:
    assert set(de._QUEUE.values()) <= set(de.FRONTIER_QUEUES)
    assert len(de.FRONTIER_QUEUES) == 4


# --- the partition: regrouping adds nothing and drops nothing ----------------------

def _result_with_a_question():
    qs = questions_from_cycle(
        [build_discrepancy("s1", "growth.rate", kind="anomaly", observed=0.95)], {})
    return {"questions": qs, "knowledge": {}, "argument": {}}


def test_queues_partition_the_frontier() -> None:
    result = _result_with_a_question()
    f = de.frontier(result, {})
    queues = de.frontier_queues(result, {})
    assert set(queues) == set(de.FRONTIER_QUEUES)
    regrouped = [it for q in de.FRONTIER_QUEUES for it in queues[q]]

    def _key(it):
        return (it["kind"], it["target"], it["priority"])
    # same items, none duplicated, none dropped
    assert sorted(map(_key, regrouped)) == sorted(map(_key, f))
    assert len(regrouped) == len(f)


def test_a_regenerated_question_lands_in_the_scientific_agenda() -> None:
    result = _result_with_a_question()
    queues = de.frontier_queues(result, {})
    assert [it["kind"] for it in queues["scientific_agenda"]] == ["regenerated_question"]
    assert queues["obligations"] == queues["diagnostics"] == queues["action_frontier"] == []


def test_representative_kinds_route_to_the_right_queue() -> None:
    assert de._QUEUE["unaddressed_criterion"] == "obligations"
    assert de._QUEUE["reproducibility_gap"] == "diagnostics"
    assert de._QUEUE["proposed_study"] == "action_frontier"
    assert de._QUEUE["coverage_gap"] == "scientific_agenda"


def test_queue_counts_pass_the_cycle_state_schema_gate() -> None:
    from discovery_engine.discover.actions import _validate_extensions
    cycle_state = {"generated_at": "2026-12-23T00:00:00+00:00",
                   "frontier_queues": {"scientific_agenda": 1, "obligations": 0,
                                       "diagnostics": 2, "action_frontier": 3}}
    _validate_extensions({"cycle_state": cycle_state})  # must not raise


def test_build_cycle_state_attaches_the_queues() -> None:
    import inspect

    from discovery_engine.discover import cycle as cyc
    src = inspect.getsource(cyc.build_cycle_state)
    assert "frontier_queues" in src and "de.frontier_queues" in src


def test_each_queue_is_priority_sorted() -> None:
    # a frontier (already priority-sorted, as frontier() returns it) across queues
    f = sorted(
        [{"kind": "proposed_study", "target": "a", "priority": 39, "op": "seed"},
         {"kind": "capability_gap", "target": "b", "priority": 43, "op": "build_process"},
         {"kind": "viz_broken", "target": "c", "priority": 47, "op": "refine_viz"},
         {"kind": "reproducibility_gap", "target": "d", "priority": 44, "op": "revalidate"}],
        key=lambda x: (-x["priority"], x["kind"], x["target"]))
    queues = de.frontier_queues({}, {}, _frontier=f)
    for items in queues.values():
        prios = [it["priority"] for it in items]
        assert prios == sorted(prios, reverse=True)
    assert [it["kind"] for it in queues["action_frontier"]] == ["capability_gap", "proposed_study"]
