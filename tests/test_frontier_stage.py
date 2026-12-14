"""Every frontier item carries its 6-stage `stage` (the cycle-spec.json spine).

So each consumer (the workbench cycle-panel ring, the cycle map) groups by the SAME 6
stages, with no re-derived kind->stage map to drift — the fix for the ring lighting bug.
"""
from discovery_engine.projection.engine import _OP, _STAGE_BY_OP, _stage_for_op, frontier

STAGES = {"Question", "Hypothesize", "Model", "Experiment", "Evaluate", "Synthesize"}


def test_every_op_maps_to_a_real_stage():
    # every op a frontier kind resolves to is explicitly staged (no silent default)
    for kind, op in _OP.items():
        assert op in _STAGE_BY_OP, f"{op!r} (from kind {kind!r}) has no stage"
        assert _STAGE_BY_OP[op] in STAGES


def test_stage_for_op_never_empty():
    assert _stage_for_op("totally-unknown-op") == "Experiment"
    for op, st in _STAGE_BY_OP.items():
        assert _stage_for_op(op) == st and st in STAGES


def test_known_frontier_kinds_map_as_expected():
    expect = {"verdict_overreach": "Evaluate", "validation_finding": "Evaluate",
              "viz_proposed": "Synthesize", "viz_missing": "Synthesize",
              "hypotheses_without_predictions": "Hypothesize", "question_only": "Hypothesize",
              "capability_gap": "Model", "revision_proposed": "Model",
              "unaddressed_criterion": "Experiment", "open_decision": "Synthesize",
              "open_challenge": "Evaluate", "divergence": "Evaluate"}
    for kind, stage in expect.items():
        assert _stage_for_op(_OP.get(kind, "test")) == stage, kind


def test_frontier_items_carry_stage():
    # a synthetic cycle_result with one unaddressed criterion -> a frontier item with a stage
    cycle = {"knowledge": {"verdicts": {}, "behaviors": {}}, "argument": {"edges": []},
             "plan": {"acceptance_criteria": [{"id": "c1", "addressed_by": []}]}}
    items = frontier(cycle, {})
    for it in items:
        assert "stage" in it and it["stage"] in STAGES, it
