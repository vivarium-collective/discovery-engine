---
name: analyze-discovery
description: >
  Use when you need to measure, track, or independently evaluate a Discovery Engine
  *trial* — reconstruct an investigation's causal trajectory, report trial-wide status,
  audit engine-version provenance, flag telemetry-coverage gaps, or compare engine
  configurations. This is the Agent-3 (Discovery Systems Analyst) observation-only layer.
  Triggers: "analyze the trial", "trajectory of <investigation>", "trial status",
  "is the baseline provenance right", "what's the telemetry coverage", "compare baseline
  vs improved engine", "instrument the discovery run".
owner: agent-3-discovery-systems-analyst
posture: observation-only
verb: python -m discovery_engine.trials.cli
---

# analyze-discovery

Make the **process of discovery** measurable and optimizable, without disrupting the agents
doing the science. This skill wraps the `discovery_engine.trials` library, which sits on top
of what the engine already records — it reconstructs, it does not re-derive.

## Non-negotiable boundaries (read first)

1. **Observation-only.** Every command here READS trial artifacts and git metadata and writes
   nothing into an investigator workspace. Emit findings only to the operator/developer side
   (`exchange/traces/`, `developer/issues/`, or a report), never back to the investigator.
2. **Investigator isolation.** Never surface developer-side or evaluation-side material
   (`developer/data_extraction/`, `evaluation/sealed_holdout/`, `evaluation/scorer/`, engine
   internals/plans, any sealed holdout outcomes) to the investigator session. Read both sides
   if you must, but the investigator receives nothing from you.
3. **Reuse, don't duplicate.** The engine owns grading, budgets, gates, holdout scoring,
   ablation, and the run manifest. This layer only assembles trial-level views over them.
4. **Corroborating evaluator.** Per the trial plan, the developer/coordinator (Agent 1) owns
   the *formal* evaluation + fixed-version comparison. The analyst read is a second,
   corroborating instrumentation pass unless the operator reassigns the role.

## Inputs

- **Trial root** (e.g. `~/code/de-paired-trial/`) containing `readiness_record.yaml`
  (the trial manifest), `investigator/`, `exchange/traces/`, `developer/issues/`.
- **Investigation dir** = `investigator/investigations/<slug>/` holding `investigation.yaml`
  and (once a campaign has run) `campaign_ledger.jsonl`.
- The **engine repo** whose git history holds the pinned baseline commit (for provenance).

## Commands

```bash
# Trial-wide operator rollup: baseline + provenance audit, pending commitments (phase gates),
# investigator state, per-investigation trajectory coverage, traces + incidents, advisories.
python -m discovery_engine.trials.cli status <trial_root> [--json] [--engine-repo DIR]
#   exit 0 if provenance OK, 2 if the baseline version provenance fails (preflight gate).

# One investigation's causal trajectory (ordered by cycle_index + append order + depends_on
# DAG, NEVER wall-clock), with telemetry-coverage + lineage-gap flags. --json = machine export.
python -m discovery_engine.trials.cli trajectory <investigation_dir> [--json]

# Standing form of TRACE-001: verify the manifest's engine_pkg_version == the pinned commit's.
python -m discovery_engine.trials.cli provenance <trial_root> [--engine-repo DIR]
```

## Outputs

- **Trajectory** (`trials.trajectory.Trajectory`): ordered `Transition`s from the
  ActionRecord ledger, the `decision_log` provenance, a `causal_dag()`, and a `Coverage`
  block (what telemetry was present vs `missing`, plus `lineage_gaps`).
- **Trial status** (`trials.status.TrialStatus`): the human/JSON operator report —
  facts (baseline, provenance, investigations) kept separate from **advisories** (pending
  commitments, leakage risks on record, broken lineage).
- **Provenance audit** (`trials.manifest.ProvenanceAudit`): `ok` + findings.

## What to reuse (do NOT reimplement)

| Need | Already in the engine |
|---|---|
| per-investigation status / bottlenecks | `discover status` / `discover diagnose` / `discover complete` |
| held-out predictive accuracy | `benchmark/holdout.py::evaluate_holdout` |
| weighted scientific rubric | `benchmark/rubric.py::score_rubric` |
| coverage/rigor self-metrics | `reporting/rigor/framework_metrics.py` |
| resource/cost accounting | `discover/budget.py::Budget` |
| config comparison + CI | `benchmark/ablation.py`, `benchmark/baselines.py`, `benchmark/matrix.py::beats_with_ci` |
| per-run replay manifest + env id | `study/run_registry.py::build_run_manifest` / `env_id` |
| isolation / transcript seam | `discover/fill_isolation.py` |

The analyst layer's job is to *assemble trial-level views over these*, not to grade science.

## Coordination

- Engine defects → `developer/issues/INC-*.md` (route to the developer/coordinator).
- Instrumentation findings (provenance, coverage, lineage) → `exchange/traces/TRACE-*.md`.
- Sister skills (to build): `develop-engine` (coordinator/developer), `trial-investigation`
  (investigator), `test-discovery-engine` (paired-trial / fixed-version comparison harness).

## References

- `references/boundaries.md` — the isolation + evaluation-role contract in full.
- `references/telemetry-map.md` — where every trial signal is recorded on disk.
