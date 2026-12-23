"""advance_cycle records a durable effect receipt for every external sim run (ADR-0002 A3.3).

The one external effect a YAML rollback cannot undo — a simulation run — is now recorded on
the live advance path as a version-keyed CommitRecord in a durable `commit_ledger.jsonl`
(review §14: "persist an effect receipt keyed by action_id"). This is additive: it records,
it does not yet change any run or skip decision. The receipt makes a completed external
effect distinguishable from un-run work, which the enforcement/orphan-reconciliation guard
(the follow-up) will act on.
"""
from __future__ import annotations

from discovery_engine import discover
from discovery_engine.discover.transition import CommitLedger
from discovery_engine.study.io import load_yaml, save_yaml_atomic


def _ws(tmp_path):
    (tmp_path / "workspace.yaml").write_text("name: t\n", encoding="utf-8")
    inv = tmp_path / "investigations" / "og"
    inv.mkdir(parents=True)
    save_yaml_atomic(inv / "investigation.yaml", {"studies": ["a"]})
    sdir = tmp_path / "studies" / "a"
    sdir.mkdir(parents=True)
    save_yaml_atomic(sdir / "study.yaml",
                     {"name": "a", "claim": "a holds", "emitter": {"kind": "sqlite"},
                      "runtime": {"default_n_steps": 40}})
    return inv, sdir


def _completing_runner(sdir):
    """A runner that persists a code-graded PASS run into study.yaml, as a real completing
    sim would, so the study is run once and then settled."""
    calls: list[str] = []

    def runner(cmd, ws, **_kw):
        rid = f"run-{len(calls) + 1}"
        calls.append(cmd)
        doc = load_yaml(sdir / "study.yaml")
        runs = list(doc.get("runs") or [])
        runs.append({"name": rid, "params": {},
                     "computed_outcomes": {"t1": {"evaluated_by": "code", "result": "PASS"}}})
        doc["runs"] = runs
        save_yaml_atomic(sdir / "study.yaml", doc)
        return {"ok": True, "returncode": 0, "run_id": rid, "tail": "sim complete"}

    return runner, calls


def test_advance_writes_a_sim_effect_receipt(tmp_path) -> None:
    inv, sdir = _ws(tmp_path)
    runner, calls = _completing_runner(sdir)

    discover.advance_cycle(tmp_path, "og", autonomous=True, runner=runner)
    assert len(calls) == 1                                   # the study ran once

    ledger = CommitLedger(inv / "commit_ledger.jsonl")
    rows = ledger._rows()
    sim = [r for r in rows.values() if r.get("operation") == "run" and r.get("effect_receipts")]
    assert len(sim) == 1
    rec = sim[0]
    assert rec["effect_receipts"][0]["kind"] == "simulation"
    assert rec["effect_receipts"][0]["ref"] == "run-1"      # the run_id the runner produced
    assert rec["target"]                                    # the study the effect belongs to


def test_the_receipt_is_idempotent_across_advances(tmp_path) -> None:
    # a second advance on the settled study performs no new run, so no duplicate receipt row
    inv, sdir = _ws(tmp_path)
    runner, calls = _completing_runner(sdir)

    discover.advance_cycle(tmp_path, "og", autonomous=True, runner=runner)
    discover.advance_cycle(tmp_path, "og", autonomous=True, runner=runner)
    assert len(calls) == 1                                   # settled — not re-run

    rows = (inv / "commit_ledger.jsonl").read_text().strip().splitlines()
    assert len(rows) == 1                                    # exactly one effect on record
