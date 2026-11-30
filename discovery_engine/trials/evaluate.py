"""Formal evaluation — the independent scorer (separate process), reusing the engine's gates.

Per the operator's assignment, Agent 3 also runs the FORMAL evaluation. The discipline from
the evaluation plan is non-negotiable: the scorer is an independent process, OUTSIDE the
writable engine env, and it NEVER reimplements scoring — it reuses the engine's own pure
functions:

- hard integrity gates : benchmark/gates.py::check_gates  (unreviewed promotion, missing
                         held-out report, snapshot-replay) — runnable on a live investigation
- weighted rubric      : benchmark/rubric.py::score_rubric (honest renormalization)
- held-out accuracy    : benchmark/holdout.py::evaluate_holdout (Phase-4, needs a sealed holdout)

What is ACTIVE now (literature_grounded_first, nothing run, no sealed holdout): the integrity
gates. What is PENDING: held-out predictive scoring (needs the operator-sealed holdout) and
the fixed-version comparison (needs a second engine version — Phase 3/4). The report states
active vs pending explicitly rather than emitting a fake score.

Independence/isolation: this reads the investigator's OUTPUTS and (later) the sealed holdout;
it emits only to the operator/developer side and never feeds the investigator.
"""
from __future__ import annotations

import dataclasses
from pathlib import Path

from discovery_engine.benchmark.gates import check_gates
from discovery_engine.benchmark.rubric import RubricScore, score_rubric

try:
    from discovery_engine.trials._safe_yaml import load_yaml as _load_yaml  # type: ignore
except Exception:  # pragma: no cover
    import yaml as _yaml

    def _load_yaml(path):  # type: ignore
        p = Path(path)
        return _yaml.safe_load(p.read_text(encoding="utf-8")) if p.exists() else None


@dataclasses.dataclass
class EvaluationReport:
    investigation: str
    integrity_ok: bool
    gate_violations: list          # [{gate, detail}] from the engine's check_gates
    rubric: dict | None            # RubricScore.__dict__ or None when nothing is scorable yet
    holdout: dict | None           # HoldoutScore summary or None (no sealed holdout yet)
    active_signals: list           # what was actually evaluated
    pending_signals: list          # what cannot be evaluated yet, with why
    notes: list

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)

    def render(self) -> str:
        L = [f"FORMAL EVALUATION — {self.investigation}",
             f"  integrity gates : {'PASS' if self.integrity_ok else 'FAIL'}"]
        for v in self.gate_violations:
            L.append(f"      ✗ {v['gate']}: {v['detail']}")
        if self.rubric is not None:
            L.append(f"  rubric          : {self.rubric['total']:.3f} "
                     f"(measured: {sorted(self.rubric['categories'])}; "
                     f"not measured: {list(self.rubric['missing'])})")
        else:
            L.append("  rubric          : not scorable yet (no gradable categories supplied)")
        L.append(f"  active signals  : {self.active_signals}")
        L.append(f"  pending signals : {self.pending_signals}")
        for n in self.notes:
            L.append(f"  note: {n}")
        return "\n".join(L)


def evaluate(
    investigation_dir: str | Path,
    *,
    holdout_run: dict | None = None,
    categories: dict | None = None,
    snapshot_fingerprints: list | None = None,
    evaluation_mode: str = "literature_grounded_first",
) -> EvaluationReport:
    """Run the formal evaluation over one investigation's outputs.

    - ``holdout_run``: a held-out report/score to attach (Phase-4). Its presence also lets the
      engine's MISSING_HOLDOUT_REPORT gate pass for promoted discoveries.
    - ``categories``: gradable rubric categories (name -> 0..1 or None). Omitted → the rubric
      is reported as not-yet-scorable rather than a fabricated 0.
    - ``snapshot_fingerprints``: fingerprints under identical evaluator versions (replay gate).
    """
    d = Path(investigation_dir)
    inv = _load_yaml(d / "investigation.yaml") or {}
    name = inv.get("name") or d.name

    run = {"inv": inv}
    if holdout_run is not None:
        run["holdout"] = holdout_run
    if snapshot_fingerprints is not None:
        run["snapshot_fingerprints"] = snapshot_fingerprints

    violations = [dataclasses.asdict(v) for v in check_gates(run)]
    integrity_ok = not violations

    rubric_obj: RubricScore | None = None
    if categories:
        rubric_obj = score_rubric(categories)

    active = ["integrity_gates"]
    pending = []
    notes = []
    if rubric_obj is not None:
        active.append("rubric")
    else:
        pending.append("rubric: no gradable categories supplied yet")
    if holdout_run is not None:
        active.append("held_out_accuracy")
    else:
        pending.append("held_out_accuracy: no sealed holdout (evaluation_mode="
                       f"{evaluation_mode}); sealed for the Phase-4/5 predictive eval")
    pending.append("fixed_version_comparison: needs a second engine version (Phase 3/4) — "
                   "run trials.compare once an improved engine checkpoint exists")

    if evaluation_mode == "literature_grounded_first":
        notes.append("literature-grounded phase: the MISSING_HOLDOUT_REPORT gate only triggers "
                     "on a promoted discovery; no predictive holdout is expected yet.")

    return EvaluationReport(
        investigation=str(name), integrity_ok=integrity_ok, gate_violations=violations,
        rubric=(dataclasses.asdict(rubric_obj) if rubric_obj else None),
        holdout=(dict(holdout_run) if isinstance(holdout_run, dict) else None),
        active_signals=active, pending_signals=pending, notes=notes)
