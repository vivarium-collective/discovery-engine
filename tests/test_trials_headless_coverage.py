"""Tests for discovery_engine.trials.headless_coverage."""
from __future__ import annotations

from pathlib import Path

from discovery_engine.trials.headless_coverage import (
    KNOWN_READ_OPS,
    ReadOp,
    discover_verbs,
    headless_coverage,
)


def _fake_cli(tmp_path: Path, verbs: list[str]) -> Path:
    body = "\n".join(f'    sub.add_parser("{v}", help="x")' for v in verbs)
    p = tmp_path / "cli.py"
    p.write_text("def build():\n" + body + "\n", encoding="utf-8")
    return p


def test_discover_verbs_parsed(tmp_path):
    cli = _fake_cli(tmp_path, ["status", "diagnose", "catalog"])
    assert discover_verbs(cli) == {"status", "diagnose", "catalog"}


def test_server_only_is_a_gap(tmp_path):
    # all headless verbs present, but the module-catalog op is server_only → still a gap
    verbs = [r.path for r in KNOWN_READ_OPS if r.kind == "headless"]
    cov = headless_coverage(_fake_cli(tmp_path, verbs))
    gap_ops = [g.op for g in cov.gaps]
    assert "module catalog listing" in gap_ops
    assert all(g.kind == "server_only" for g in cov.gaps)
    assert cov.coverage_fraction < 1.0


def test_missing_verb_demotes_to_gap(tmp_path):
    ops = [ReadOp("status", "headless", "status", "x"),
           ReadOp("diagnose", "headless", "diagnose", "x")]
    cov = headless_coverage(_fake_cli(tmp_path, ["status"]), ops=ops)  # diagnose verb absent
    assert [g.op for g in cov.gaps] == ["diagnose"]
    assert [c.op for c in cov.covered] == ["status"]
    assert cov.coverage_fraction == 0.5


def test_regression_guard_closes_when_verb_added(tmp_path):
    # simulate Phase-2 adding a headless 'catalog' verb for the server_only op
    ops = [ReadOp("module catalog listing", "headless", "catalog", "now has a verb")]
    cov = headless_coverage(_fake_cli(tmp_path, ["catalog"]), ops=ops)
    assert cov.gaps == []
    assert cov.coverage_fraction == 1.0


def test_live_engine_cli_has_the_catalog_gap():
    # against the real engine CLI: the module-catalog op must still be a gap at baseline
    cli = Path("discovery_engine/discover/cli.py")
    if not cli.exists():
        return
    cov = headless_coverage(cli)
    assert "status" in cov.headless_verbs_present
    assert any(g.op == "module catalog listing" for g in cov.gaps)
    assert "HEADLESS READ-PATH COVERAGE" in cov.render()
