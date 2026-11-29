"""Study-execution trajectory — reconstruct the evidence trajectory of a study-driven run.

An investigation can be driven two ways. The `campaign` path writes a `campaign_ledger.jsonl`
action spine (see `trials.trajectory`). The `study` path — which the live crossfeeding-butyrate
investigation used — drives discrete studies (`design`/`build`/`run` + `reconcile-evidence`),
and the real execution/evidence trajectory lives in each `studies/<slug>/study.yaml`: the runs,
the graded behavior-tests, the tiered findings with run-linked provenance, and the conclusion
verdicts. This module reconstructs that, read-only, and rolls it up across the investigation.

It captures the signals that matter for both the instrumentation view (runs executed, tests
graded, pass rate, code- vs agent-graded, pre-registration) and the formal evaluation
(pre-registered + code-graded tests are the evidence for experimental_value / provenance_honesty).
It reports structure that is ON DISK — it does not recompute the engine's verified/provisional
verification status (that is `discover reconcile-evidence`); it counts run-linked, evidenced findings.
"""
from __future__ import annotations

import dataclasses
from pathlib import Path

try:
    from discovery_engine.study.io import load_yaml as _load_yaml  # type: ignore
except Exception:  # pragma: no cover
    import yaml as _yaml

    def _load_yaml(path):  # type: ignore
        p = Path(path)
        return _yaml.safe_load(p.read_text(encoding="utf-8")) if p.exists() else None


def _as_list(v) -> list:
    return list(v) if isinstance(v, (list, tuple)) else ([] if v is None else [v])


@dataclasses.dataclass
class StudyExecution:
    slug: str
    phase: str | None
    status: str | None
    kind: str | None
    n_runs: int
    runs_complete: int
    n_tests: int
    tests_passed: int
    tests_failed: int
    graded_by_code: int            # evaluated_by == "code"
    graded_by_agent: int           # evaluated_by == "agent"
    preregistered: bool            # declared_before_runs
    n_findings: int
    findings_run_linked: int       # finding has evidence.observed + provenance.run_ids
    findings_by_tier: dict
    report_verdict: str | None
    conclusion_verdicts: dict      # axis -> result

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)


@dataclasses.dataclass
class StudyTrajectory:
    investigation: str
    studies: list                  # list[StudyExecution]
    rollup: dict

    def to_dict(self) -> dict:
        return {"investigation": self.investigation,
                "studies": [s.to_dict() for s in self.studies], "rollup": self.rollup}

    def render(self) -> str:
        r = self.rollup
        L = [f"STUDY-EXECUTION TRAJECTORY — {self.investigation}",
             f"  studies={r['n_studies']} runs={r['n_runs']} "
             f"tests={r['tests_passed']}/{r['n_tests']} passed "
             f"(code-graded={r['graded_by_code']}, agent-graded={r['graded_by_agent']}) "
             f"| preregistered studies={r['preregistered_studies']}/{r['n_studies']}",
             f"  findings={r['n_findings']} (run-linked={r['findings_run_linked']})"]
        for s in self.studies:
            cv = ",".join(f"{k}={v}" for k, v in s.conclusion_verdicts.items())
            L.append(f"    - {s.slug} [{s.phase}/{s.status}] runs={s.n_runs} "
                     f"tests={s.tests_passed}/{s.n_tests} verdict={s.report_verdict}"
                     + (f"  ({cv})" if cv else ""))
        return "\n".join(L)


def _study_execution(study_dir: Path) -> StudyExecution | None:
    doc = _load_yaml(study_dir / "study.yaml")
    if not doc:
        return None
    runs = _as_list(doc.get("runs"))
    n_runs = len(runs)
    runs_complete = sum(1 for r in runs if (r or {}).get("status") == "complete")

    # grade each behavior_test from its computed_outcomes entry across runs
    passed = failed = by_code = by_agent = 0
    test_names = {(t or {}).get("name") for t in _as_list(doc.get("behavior_tests"))}
    seen_results: dict = {}
    for r in runs:
        co = (r or {}).get("computed_outcomes") or {}
        for key, val in co.items():
            if not isinstance(val, dict) or "result" not in val:
                continue  # skip _grader + non-test metadata
            seen_results[key] = val  # last grading wins
    for key, val in seen_results.items():
        res = val.get("result")
        if res == "PASS":
            passed += 1
        elif res == "FAIL":
            failed += 1
        if val.get("evaluated_by") == "code":
            by_code += 1
        elif val.get("evaluated_by") == "agent":
            by_agent += 1

    prereg = bool((doc.get("preregistered") or {}).get("declared_before_runs"))

    findings = _as_list(doc.get("findings"))
    by_tier: dict = {}
    run_linked = 0
    for f in findings:
        f = f or {}
        tier = f.get("tier", "unknown")
        by_tier[tier] = by_tier.get(tier, 0) + 1
        ev = f.get("evidence") or {}
        prov = f.get("provenance") or {}
        if ev.get("observed") is not None and _as_list(prov.get("run_ids")):
            run_linked += 1

    cv = {axis: (v or {}).get("result")
          for axis, v in (doc.get("conclusion_verdicts") or {}).items()
          if isinstance(v, dict)}

    return StudyExecution(
        slug=doc.get("name", study_dir.name), phase=doc.get("phase"), status=doc.get("status"),
        kind=doc.get("kind"), n_runs=n_runs, runs_complete=runs_complete,
        n_tests=len(seen_results), tests_passed=passed, tests_failed=failed,
        graded_by_code=by_code, graded_by_agent=by_agent, preregistered=prereg,
        n_findings=len(findings), findings_run_linked=run_linked, findings_by_tier=by_tier,
        report_verdict=(doc.get("report") or {}).get("verdict"), conclusion_verdicts=cv)


def reconstruct_study_trajectory(investigation_dir: str | Path) -> StudyTrajectory:
    """Reconstruct the study-execution trajectory for one investigation (read-only).

    Reads ``<investigation_dir>/studies/<slug>/study.yaml`` for each study. Never raises on
    missing studies — an investigation with none yields an empty trajectory.
    """
    d = Path(investigation_dir)
    studies_dir = d / "studies"
    execs: list[StudyExecution] = []
    if studies_dir.is_dir():
        for sub in sorted(studies_dir.iterdir()):
            if sub.is_dir() and (sub / "study.yaml").exists():
                se = _study_execution(sub)
                if se:
                    execs.append(se)

    rollup = {
        "n_studies": len(execs),
        "n_runs": sum(s.n_runs for s in execs),
        "runs_complete": sum(s.runs_complete for s in execs),
        "n_tests": sum(s.n_tests for s in execs),
        "tests_passed": sum(s.tests_passed for s in execs),
        "tests_failed": sum(s.tests_failed for s in execs),
        "graded_by_code": sum(s.graded_by_code for s in execs),
        "graded_by_agent": sum(s.graded_by_agent for s in execs),
        "preregistered_studies": sum(1 for s in execs if s.preregistered),
        "n_findings": sum(s.n_findings for s in execs),
        "findings_run_linked": sum(s.findings_run_linked for s in execs),
    }
    inv = _load_yaml(d / "investigation.yaml") or {}
    name = inv.get("name") or d.name
    return StudyTrajectory(investigation=str(name), studies=execs, rollup=rollup)
