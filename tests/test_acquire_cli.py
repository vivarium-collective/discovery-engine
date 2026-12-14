"""E2.1 (b): the `discover acquire` installer seam shells out, never imports the workbench.

The engine must not import vivarium_workbench (one-way dependency), so the install seam is
a subprocess to the workbench CLI, overridable with $VIVA_INSTALL_CMD. Here we exercise the
override path (deterministic, no workbench needed).
"""
from __future__ import annotations

from discovery_engine.discover.cli import _acquire_installer


def test_installer_override_success(monkeypatch):
    monkeypatch.setenv("VIVA_INSTALL_CMD", "/usr/bin/true")
    install, curated = _acquire_installer("/tmp/ws")
    assert curated is None                       # gate stays tier-driven; workbench is the hard gate
    assert install("spatio-flux", None) == {"ok": True}   # rc 0, no JSON → default ok


def test_installer_override_failure(monkeypatch):
    monkeypatch.setenv("VIVA_INSTALL_CMD", "/usr/bin/false")
    install, _ = _acquire_installer("/tmp/ws")
    res = install("eco-disp", None)
    assert res["ok"] is False and "error" in res


def test_no_cli_and_no_override_degrades_to_plan_only(monkeypatch):
    monkeypatch.delenv("VIVA_INSTALL_CMD", raising=False)
    monkeypatch.setattr("shutil.which", lambda name: None)   # neither vwb nor vivarium-workbench
    assert _acquire_installer("/tmp/ws") == (None, None)
