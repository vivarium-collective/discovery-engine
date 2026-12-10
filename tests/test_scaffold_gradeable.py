"""The gradeable-study scaffold core: observables_from_spec + gradeable_behavior_tests.

These make a scaffolded study grade (PASS/FAIL) instead of leaving the
un-gradeable ``field: TBD / value: None`` placeholder. Pure logic — no build/run.
"""

from __future__ import annotations

from discovery_engine.integration import scaffold

# A minimal composite spec shaped like the lotka-volterra starter (an emitter
# node whose config.emit names the observables).
_LV_SPEC = {
    "name": "lotka-volterra",
    "state": {
        "dynamics": {"_type": "process", "address": "local:LotkaVolterraProcess"},
        "stores": {"prey": 10.0, "predator": 5.0},
        "emitter": {
            "_type": "step",
            "address": "local:RAMEmitter",
            "config": {"emit": {"prey": "float", "predator": "float"}},
        },
    },
}


# --------------------------------------------------------------------------- #
# observables_from_spec
# --------------------------------------------------------------------------- #
def test_observables_from_spec_reads_emit_keys():
    assert scaffold.observables_from_spec(_LV_SPEC) == ["prey", "predator"]


def test_observables_from_spec_supports_list_emit():
    spec = {"state": {"e": {"config": {"emit": ["biomass", "glucose"]}}}}
    assert scaffold.observables_from_spec(spec) == ["biomass", "glucose"]


def test_observables_from_spec_dedups_across_emitters():
    spec = {"state": {
        "e1": {"config": {"emit": {"x": "float"}}},
        "e2": {"config": {"emit": {"x": "float", "y": "float"}}},
    }}
    assert scaffold.observables_from_spec(spec) == ["x", "y"]


def test_observables_from_spec_empty_when_no_emitter():
    assert scaffold.observables_from_spec({"state": {"s": {"prey": 1}}}) == []
    assert scaffold.observables_from_spec({}) == []


# --------------------------------------------------------------------------- #
# gradeable_behavior_tests
# --------------------------------------------------------------------------- #
def test_gradeable_tests_shape():
    tests = scaffold.gradeable_behavior_tests(["prey", "predator"])
    assert len(tests) == 2
    t = tests[0]
    assert t["measure"] == {"kind": "derived_scalar", "field": "prey"}
    assert t["pass_if"] == {"op": "min_gt", "value": 0}
    assert t["requires_simulation"] == "baseline"
    assert t["name"] == "prey-stays-positive"
    # Gradeable: a real field + a numeric threshold (never TBD / None).
    assert t["measure"]["field"] != "TBD"
    assert isinstance(t["pass_if"]["value"], (int, float))


def test_gradeable_tests_cap_and_empty():
    assert scaffold.gradeable_behavior_tests([]) == []
    assert len(scaffold.gradeable_behavior_tests(["a", "b", "c", "d", "e"], limit=3)) == 3


# --------------------------------------------------------------------------- #
# the study stub uses them
# --------------------------------------------------------------------------- #
def test_stub_is_gradeable_with_observables():
    stub = scaffold._investigation_from_wrapper_study_stub(
        "lv", "pkg.composites.lotka-volterra", None, observables=["prey", "predator"]
    )
    bts = stub["behavior_tests"]
    assert len(bts) == 2
    assert all(t["measure"]["field"] in ("prey", "predator") for t in bts)
    assert all(t["pass_if"]["value"] == 0 for t in bts)
    assert all(t["measure"]["field"] != "TBD" for t in bts)


def test_stub_falls_back_to_placeholder_without_observables():
    stub = scaffold._investigation_from_wrapper_study_stub(
        "x", "pkg.composites.x", None, observables=None
    )
    bts = stub["behavior_tests"]
    assert len(bts) == 1
    assert bts[0]["measure"]["field"] == "TBD"
    assert bts[0]["pass_if"]["value"] is None
