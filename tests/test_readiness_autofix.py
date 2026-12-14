"""E2.2: run-readiness fixes what it can.

Readiness listed the exact missing observables but only blocked. When the ONLY gap is
missing observable DECLARATIONS (derivable from the study's own behavior tests), write
them to study.yaml and re-check so `advance` proceeds without a hand edit — while still
blocking when a composite / derived-scalar computer / measure-path gap remains.
"""
from __future__ import annotations

import yaml

from discovery_engine.discover import cycle as C
from discovery_engine.discover.cycle import (
    readiness_autofix_plan, apply_readiness_autofix, run_readiness)


def _study(observables=None, composite="colony_composite"):
    return {"name": "colony", "observables": observables if observables is not None else [],
            "behavior_tests": [{"name": "edge_core",
                                "measure": {"kind": "observable", "path": "biological/edge_core_ratio"}}],
            "baseline": [{"composite": composite}]}


def test_plan_names_the_missing_observable_declarations():
    plan = readiness_autofix_plan(_study())
    assert plan["can_fix"] is True
    assert plan["observables"] == ["biological/edge_core_ratio"]
    assert plan["blocked_on"] == []


def test_a_ready_study_has_nothing_to_fix():
    plan = readiness_autofix_plan(_study(observables=["biological/edge_core_ratio"]))
    assert plan["can_fix"] is False and plan["observables"] == []


def test_a_missing_composite_keeps_blocking():
    # importable top package, composite that does not resolve → not a declaration to pre-fill
    plan = readiness_autofix_plan(_study(composite="discovery_engine.nope_xyz.Comp"), ".")
    assert plan["can_fix"] is False
    assert any("composite" in b for b in plan["blocked_on"])


def test_an_unresolved_derived_scalar_computer_keeps_blocking(monkeypatch):
    # the E2.2 red line: a not-ready study with missing obs AND an absent computer must NOT be
    # auto-made-ready (it would grade SKIP) — that is E2.5/E1.1 territory, so keep blocking.
    monkeypatch.setattr(C, "run_readiness", lambda spec, ws=None: {
        "ready": False, "already_run": False, "composite_resolves": True,
        "unresolved_measures": ["t"], "unevaluable_tests": [],
        "observables": {"missing": ["bio/x"]}})
    plan = readiness_autofix_plan({"name": "u"})
    assert plan["can_fix"] is False
    assert any("computer" in b for b in plan["blocked_on"])


def test_apply_writes_the_declarations_and_becomes_ready(tmp_path):
    sp = tmp_path / "study.yaml"
    sp.write_text(yaml.safe_dump(_study()), encoding="utf-8")
    assert run_readiness(yaml.safe_load(sp.read_text()))["ready"] is False
    rep = apply_readiness_autofix(sp)
    assert rep["fixed"] == ["biological/edge_core_ratio"] and rep["ready"] is True
    doc = yaml.safe_load(sp.read_text())
    assert "biological/edge_core_ratio" in doc["observables"]


def test_apply_is_idempotent(tmp_path):
    sp = tmp_path / "study.yaml"
    sp.write_text(yaml.safe_dump(_study()), encoding="utf-8")
    apply_readiness_autofix(sp)
    rep2 = apply_readiness_autofix(sp)                 # already declared → nothing written
    assert rep2["fixed"] == [] and rep2["ready"] is True
    assert len(yaml.safe_load(sp.read_text())["observables"]) == 1


def test_apply_does_not_write_when_blocked(tmp_path):
    sp = tmp_path / "study.yaml"
    sp.write_text(yaml.safe_dump(_study(composite="discovery_engine.nope_xyz.Comp")), encoding="utf-8")
    rep = apply_readiness_autofix(sp, ".")
    assert rep["fixed"] == []
    assert yaml.safe_load(sp.read_text())["observables"] == []   # study.yaml untouched


# --- advance_cycle integration (the Done-when: advance proceeds without a hand edit) ---

def test_advance_prefills_missing_observable_declarations(tmp_path):
    from discovery_engine.discover.cycle import advance_cycle
    ws = tmp_path / "ws"
    (ws / "investigations" / "colony-inv").mkdir(parents=True)
    (ws / "studies" / "colony").mkdir(parents=True)
    (ws / "workspace.yaml").write_text("name: ws\n", encoding="utf-8")
    # a study whose gate needs 'biological/edge_core_ratio' but does NOT declare it
    study = {"schema_version": 4, "name": "colony", "investigation": "colony-inv",
             "observables": [],
             "behavior_tests": [{"name": "edge_core",
                                 "measure": {"kind": "observable", "path": "biological/edge_core_ratio"}}],
             "baseline": [{"name": "baseline", "composite": "colony_composite"}]}
    (ws / "studies" / "colony" / "study.yaml").write_text(yaml.safe_dump(study), encoding="utf-8")
    (ws / "investigations" / "colony-inv" / "investigation.yaml").write_text(
        yaml.safe_dump({"name": "colony-inv", "studies": ["colony"]}), encoding="utf-8")

    res = advance_cycle(ws, "colony-inv")                      # dry (non-autonomous) is enough
    assert any(f["study"] == "colony" and "biological/edge_core_ratio" in f["observables"]
               for f in res["readiness_fixed"]), res["readiness_fixed"]
    # the declaration landed on disk — a later advance needs no hand edit
    doc = yaml.safe_load((ws / "studies" / "colony" / "study.yaml").read_text())
    assert "biological/edge_core_ratio" in doc["observables"]
