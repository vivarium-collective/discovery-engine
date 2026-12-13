"""E0.1 regression: grading must be scoped to each run's own simulation.

Before this fix, every run of a study was graded on *all* runs' rows in a shared
SQLite store (``runs.db``), because the evaluator opened ``RunReader`` without a
``simulation_id`` filter. Five colony runs recorded one set of numbers.

The invariant (``vivarium_workbench.lib.study_run_post``): a run written into a
study's shared ``runs.db`` is stored under ``simulation_id == run_id ==`` the
study.yaml run entry's ``name``. So two runs in one db must grade on *disjoint*
rows and can grade differently.

Run with:
  PYTHONPATH=<worktree> .venv/bin/python -m pytest tests/test_grade_scoped_to_run.py -v
"""
from __future__ import annotations

import json
import sqlite3
import textwrap
from pathlib import Path

import yaml

from discovery_engine.study import evaluator as se


def _init_db(conn: sqlite3.Connection) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS history ("
        " simulation_id TEXT NOT NULL, step INTEGER NOT NULL,"
        " global_time REAL, state TEXT NOT NULL,"
        " PRIMARY KEY (simulation_id, step))"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS simulations ("
        " simulation_id TEXT PRIMARY KEY, name TEXT, started_at TEXT NOT NULL,"
        " completed_at TEXT, elapsed_seconds REAL, composite_config TEXT, metadata TEXT)"
    )


def _write_sim(conn: sqlite3.Connection, sim_id: str, vals: list[float]) -> None:
    """Write one simulation's history (obs.val series) into the shared db."""
    conn.execute(
        "INSERT OR REPLACE INTO simulations (simulation_id, name, started_at)"
        " VALUES (?, ?, '2026-12-13T00:00:00Z')",
        (sim_id, sim_id),
    )
    for step, v in enumerate(vals):
        conn.execute(
            "INSERT OR REPLACE INTO history (simulation_id, step, global_time, state)"
            " VALUES (?, ?, ?, ?)",
            (sim_id, step, float(step), json.dumps({"obs": {"val": float(v)}})),
        )


def _make_shared_two_run_study(tmp_path: Path) -> Path:
    """A study whose two runs share ONE runs.db, with disjoint in/out-of-band data.

    - run ``in-band``  → obs.val = 5  (inside the [0, 10] band → PASS)
    - run ``out-band`` → obs.val = 50 (outside the band        → FAIL)

    Pooled (unscoped) they span both values and neither run grades cleanly as its
    own; scoped, they grade differently — the whole point of E0.1.
    """
    study_dir = tmp_path / "study"
    study_dir.mkdir()
    runs_db = study_dir / "runs.db"
    conn = sqlite3.connect(runs_db)
    try:
        _init_db(conn)
        _write_sim(conn, "in-band", [5.0, 5.0, 5.0])
        _write_sim(conn, "out-band", [50.0, 50.0, 50.0])
        conn.commit()
    finally:
        conn.close()

    (study_dir / "study.yaml").write_text(
        textwrap.dedent(f"""\
            schema_version: 4
            name: colony-scope-regression
            tests:
            - name: band-test
              measure:
                kind: range_check_per_generation
                path: obs.val
                window: full_lineage_from_gen_0
              pass_if:
                op: range
                low: 0
                high: 10
            runs:
            - name: in-band
              status: completed
              emitter:
                store: {runs_db}
            - name: out-band
              status: completed
              emitter:
                store: {runs_db}
            """),
        encoding="utf-8",
    )
    return study_dir


def test_two_runs_in_one_db_grade_differently(tmp_path: Path):
    """Done-when (E0.1): two runs sharing one db grade on their OWN rows."""
    study_dir = _make_shared_two_run_study(tmp_path)

    se.compute_outcomes(study_dir)

    doc = yaml.safe_load((study_dir / "study.yaml").read_text())
    runs = {r["name"]: r for r in doc["runs"]}
    co_in = runs["in-band"]["computed_outcomes"]["band-test"]
    co_out = runs["out-band"]["computed_outcomes"]["band-test"]

    # Each run is graded on its own simulation's rows only.
    assert co_in["result"] == "PASS", f"in-band run should PASS on its own data, got {co_in!r}"
    assert co_out["result"] == "FAIL", f"out-band run should FAIL on its own data, got {co_out!r}"
    # And therefore they differ — the pooled-grading bug made them identical.
    assert co_in["result"] != co_out["result"]
