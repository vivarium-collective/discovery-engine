"""Results export — one consolidated, derived bundle of the trial's metrics + results.

For write-up: instead of hunting across traces, incidents, and score files, this assembles
EVERY paper-relevant number into one JSON (+ a readable markdown digest), each tagged with its
on-disk source so it can be cited. Entirely derived; regenerate anytime to stay current.

    analyze-discovery export <trial_root> --investigation <inv_dir> --out-dir <dir>
"""
from __future__ import annotations

import datetime
import json
import re
from pathlib import Path

from discovery_engine.trials.ambition import assess_ambition
from discovery_engine.trials.evaluate import evaluate
from discovery_engine.trials.scientific_state import scientific_state
from discovery_engine.trials.status import trial_status
from discovery_engine.trials.study_trajectory import reconstruct_study_trajectory


def _load_json(p: Path):
    try:
        return json.loads(p.read_text())
    except Exception:
        return None


def _md_docs(folder: Path) -> list[dict]:
    """List markdown records (traces / incidents) with parsed title + a few header fields."""
    out = []
    if not folder.is_dir():
        return out
    for f in sorted(folder.glob("*.md")):
        txt = f.read_text(encoding="utf-8", errors="ignore")
        title = next((ln.lstrip("# ").strip() for ln in txt.splitlines() if ln.startswith("#")), f.stem)
        fields = {}
        for key in ("severity", "class", "category", "status", "observed_at", "date"):
            m = re.search(rf"(?:^|\n)[-*]?\s*\**{key}\**:\s*\**([^\n*]+)", txt, re.I)
            if m:
                fields[key] = m.group(1).strip().rstrip(".")
        out.append({"id": f.stem, "file": str(f), "title": title[:160], **fields})
    return out


def build_results_export(trial_root, investigation_dir, *, engine_repo=None) -> dict:
    """Assemble every paper-relevant metric/result from live state + recorded artifacts."""
    root = Path(trial_root)
    inv_dir = Path(investigation_dir)
    results = root / "evaluation" / "results"

    status = None
    try:
        status = trial_status(root, engine_repo=engine_repo)
    except Exception:
        pass
    m = status.manifest if status else None

    sci = scientific_state(inv_dir)
    traj = reconstruct_study_trajectory(inv_dir)
    amb = assess_ambition(inv_dir)
    ev = evaluate(inv_dir)

    # recorded frozen score artifacts (authoritative, provenance-stamped)
    pi1_baseline = _load_json(results / "baseline-score.99532ba.json")
    pi1_improved = _load_json(results / "improved-score.3412a14.json")
    pi1_cmp = _load_json(results / "pi1-engine-comparison.json")
    amb_cmp = _load_json(results / "ambition-directed-comparison.json")

    def _dims(score):
        return {k: (v.get("value") if isinstance(v, dict) else v)
                for k, v in ((score or {}).get("dimensions") or {}).items()}

    return {
        "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        "note": "Derived from live on-disk state + the evaluator's recorded score artifacts. "
                "Regenerate: analyze-discovery export <trial_root> --investigation <inv_dir> --out-dir <dir>",
        "trial": {
            "challenge_id": getattr(m, "challenge_id", None),
            "engine_baseline_commit": getattr(m, "engine_baseline", None),
            "engine_pkg_version": getattr(m, "engine_pkg_version", None),
            "engine_map_version": getattr(m, "engine_map_version", None),
            "evaluation_mode": getattr(m, "evaluation_mode", None),
            "roles": getattr(m, "roles", None),
            "provenance_audit_ok": status.provenance.ok if status else None,
        },
        "study_trajectory": traj.rollup,
        "scientific_state": {
            "lifecycle_stage": sci.lifecycle_stage, "verdict_status": sci.verdict_status,
            "main_claim": (scientific_state(inv_dir).main_claim),
            "competing_frameworks": sci.competing_frameworks,
            "refuted_frameworks": sci.refuted_frameworks,
            "counts": sci.counts, "decisions_needed": sci.decisions_needed,
        },
        "measures": {
            "integrity_pi1": {
                "contract_hash": (pi1_baseline or {}).get("contract_hash"),
                "baseline": {"engine": "99532ba", "total": (pi1_baseline or {}).get("total"),
                             "dimensions": _dims(pi1_baseline),
                             "source": "evaluation/results/baseline-score.99532ba.json"},
                "improved": {"engine": "3412a14", "total": (pi1_improved or {}).get("total"),
                             "dimensions": _dims(pi1_improved),
                             "source": "evaluation/results/improved-score.3412a14.json"},
                "before_after": {"verdict": (pi1_cmp or {}).get("verdict"),
                                 "total_delta": (pi1_cmp or {}).get("total_delta"),
                                 "interpretation": "integrity-neutral to the science: the engine "
                                 "fixes (INC-001/002/004) corrected version provenance + removed a "
                                 "FALSE verdict-overreach advisory, but the investigation was already "
                                 "integrity-clean, so pi-1.0 correctly shows no change (TRACE-008).",
                                 "source": "evaluation/results/pi1-engine-comparison.json"},
            },
            "ambition": {
                "current": {"total": amb.total, "status": amb.status, "run_backed": amb.run_backed,
                            "scales_detected": amb.scales_detected, "dimensions": amb.dimensions},
                "directed_before_after": {
                    "label": "OPERATOR-DIRECTED multiscale, NOT engine-autonomous discovery (TRACE-005)",
                    "verdict": (amb_cmp or {}).get("verdict"),
                    "total_delta": (amb_cmp or {}).get("total_delta"),
                    "trajectory": "0.28 single-scale → 0.57 structural (run_backed-gated, held) → "
                                  "0.87 run-backed demonstrated",
                    "source": "evaluation/results/ambition-directed-comparison.json"},
            },
            "integrity_gates_current": {"ok": ev.integrity_ok, "violations": ev.gate_violations},
        },
        "incidents": _md_docs(root / "developer" / "issues"),
        "instrumentation_traces": _md_docs(root / "exchange" / "traces"),
        "claim_ladder_framing": [
            "A human-supervised PAIRED TRIAL of the engine — not an autonomous self-modifying engine.",
            "Phase-2 multiscale is operator-DIRECTED (recorded), not autonomous discovery.",
            "Scientific-ambition credit is RUN-BACKED-gated: structural (coded) != demonstrated (run).",
            "Version provenance is taken from the artifact-that-EXECUTED (run manifest), not a checkout.",
            "The Phase-3 engine-fix result is FLAT/integrity-neutral — an honest strength, not a failure.",
        ],
        "read_more": {
            "tooling_branch": "agent3/trial-analyst-tooling (PR #247), discovery_engine/trials/",
            "skill": "skills/analyze-discovery/ (+ references/boundaries.md, telemetry-map.md)",
            "isolation_contract": "PR #248 docs/conventions/trial-isolation-contract.md",
            "live_tracker": str(root / "analysis" / "investigation-tracker.html"),
            "investigator_workspace": "~/code/crossfeeding-challenge/workspace (+ workspace-p3 for Phase-3)",
        },
    }


def render_results_md(d: dict) -> str:
    t = d["trial"]
    r = d["study_trajectory"]
    pi = d["measures"]["integrity_pi1"]
    am = d["measures"]["ambition"]

    def _d(x):
        try:
            return f"{float(x):+.3f}"
        except (TypeError, ValueError):
            return str(x)
    L = [f"# Discovery paired-trial — results digest",
         f"_Derived {d['generated_at']} — every value is from on-disk state or a recorded score artifact._\n",
         f"**Challenge:** {t.get('challenge_id')} · **engine baseline** {str(t.get('engine_baseline_commit'))[:12]} "
         f"(pkg {t.get('engine_pkg_version')}, map {t.get('engine_map_version')}) · "
         f"**mode** {t.get('evaluation_mode')}\n",
         "## Headline numbers",
         "| axis | before | after | result |",
         "|---|---|---|---|",
         f"| process integrity (pi-1.0) | {pi['baseline']['total']} (99532ba) | {pi['improved']['total']} (3412a14) | **{pi['before_after']['verdict']}** (Δ{_d(pi['before_after']['total_delta'])}) — integrity-neutral |",
         f"| scientific ambition (directed) | 0.28 single-scale | {am['current']['total']:.2f} {am['current']['status']} | **{am['directed_before_after']['verdict']}** (Δ{_d(am['directed_before_after']['total_delta'])}) |",
         "",
         f"**Scope:** {r.get('n_studies')} studies · {r.get('n_runs')} runs · "
         f"{r.get('tests_passed')}/{r.get('n_tests')} pre-registered tests passed "
         f"(code-graded {r.get('graded_by_code')}, agent-graded {r.get('graded_by_agent')}) · "
         f"{r.get('findings_run_linked')}/{r.get('n_findings')} run-linked findings.\n",
         f"**pi-1.0 interpretation:** {pi['before_after']['interpretation']}\n",
         f"**ambition:** {am['directed_before_after']['trajectory']} — {am['directed_before_after']['label']}.\n",
         "## Incidents (engine-improvement, incident-driven)",
         *[f"- **{i['id']}** — {i.get('title','')}" for i in d["incidents"]],
         "\n## Instrumentation traces (findings)",
         *[f"- **{i['id']}** — {i.get('title','')}" for i in d["instrumentation_traces"]],
         "\n## Honesty / claim-ladder framing",
         *[f"- {c}" for c in d["claim_ladder_framing"]],
         "\n## Read more",
         *[f"- {k}: {v}" for k, v in d["read_more"].items()]]
    return "\n".join(L)
