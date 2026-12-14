"""E2.1 (b): apply the acquisition plan through injected seams.

The engine installs the auto-gated (curated), not-yet-installed modules the plan names,
queues the rest for review, skips the already-installed, and refreshes the catalog once
if anything installed — all over an injected installer + refresh, so the engine imports
no installer and tests need no workbench.
"""
from __future__ import annotations

from discovery_engine.phases import model_architect as M


def _entry(dist, *, gate="auto", tier="curated", installed=False, version=None, mechs=("m",)):
    return {"dist": dist, "version": version, "tier": tier, "gate": gate,
            "installed": installed, "mechanisms": list(mechs)}


def test_installs_auto_queues_review_skips_installed_and_refreshes_once():
    plan = [_entry("spatio-flux", gate="auto", version="0.3.1", mechs=("a", "b")),
            _entry("eco-disp", gate="review", tier="ecosystem"),
            _entry("viva-cpm", gate="auto", installed=True)]
    calls, refreshed = [], []
    rep = M.apply_acquisition_plan(
        plan, install=lambda d, v: (calls.append((d, v)), {"ok": True})[1],
        refresh=lambda: refreshed.append(1))
    assert rep["installed"] == [{"dist": "spatio-flux", "version": "0.3.1"}]
    assert rep["queued_for_review"] == [{"dist": "eco-disp", "tier": "ecosystem", "mechanisms": ["m"]}]
    assert rep["already"] == ["viva-cpm"]
    assert rep["failed"] == []
    assert rep["refreshed"] is True and refreshed == [1]
    assert calls == [("spatio-flux", "0.3.1")]          # review + already were not installed


def test_curated_predicate_overrides_the_entry_gate():
    plan = [_entry("eco-disp", gate="review", tier="ecosystem")]
    rep = M.apply_acquisition_plan(plan, install=lambda d, v: {"ok": True},
                                   curated=lambda d: d == "eco-disp")
    assert rep["installed"] == [{"dist": "eco-disp", "version": None}]


def test_curated_set_as_a_container():
    plan = [_entry("a", gate="review"), _entry("b", gate="review")]
    rep = M.apply_acquisition_plan(plan, install=lambda d, v: {"ok": True}, curated={"a"})
    assert [e["dist"] for e in rep["installed"]] == ["a"]
    assert [q["dist"] for q in rep["queued_for_review"]] == ["b"]


def test_a_failed_install_is_recorded_and_blocks_the_refresh():
    calls = []
    rep = M.apply_acquisition_plan(
        [_entry("x", gate="auto")], install=lambda d, v: {"ok": False, "error": "no wheel"},
        refresh=lambda: calls.append(1))
    assert rep["failed"] == [{"dist": "x", "error": "no wheel"}]
    assert rep["refreshed"] is False and calls == []      # nothing installed → no refresh


def test_an_installer_that_raises_becomes_a_failure_not_a_crash():
    def boom(d, v):
        raise RuntimeError("boom")
    rep = M.apply_acquisition_plan([_entry("x", gate="auto")], install=boom)
    assert rep["failed"][0]["dist"] == "x" and "boom" in rep["failed"][0]["error"]


def test_refresh_fault_does_not_undo_the_install():
    def bad_refresh():
        raise OSError("index unreadable")
    rep = M.apply_acquisition_plan([_entry("x", gate="auto")],
                                   install=lambda d, v: {"ok": True}, refresh=bad_refresh)
    assert rep["installed"][0]["dist"] == "x"
    assert rep["refreshed"] is False                      # the install still stands


def test_empty_plan_installs_and_refreshes_nothing():
    calls = []
    rep = M.apply_acquisition_plan([], install=lambda d, v: calls.append(1), refresh=lambda: calls.append(2))
    assert rep == {"installed": [], "queued_for_review": [], "already": [], "failed": [], "refreshed": False}
    assert calls == []


def test_install_gate_resolution():
    assert M._install_gate({"dist": "a", "gate": "auto"}, None) == "auto"
    assert M._install_gate({"dist": "a", "gate": "review"}, None) == "review"
    assert M._install_gate({"dist": "a"}, {"a"}) == "auto"           # curated set wins
    assert M._install_gate({"dist": "a"}, {"b"}) == "review"
    assert M._install_gate({"dist": "a"}, lambda d: True) == "auto"  # curated predicate wins
