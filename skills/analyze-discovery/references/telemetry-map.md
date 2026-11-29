# analyze-discovery — telemetry map

Where every trial signal is recorded on disk by the engine (baseline 99532ba / 0.7.6). The
analyst layer reads these; it does not create new core schemas. "Workspace" = the dir holding
`workspace.yaml`.

## Event / action trails (append-only)

| Signal | On disk | Shape | Reader |
|---|---|---|---|
| Consequential actions | `investigations/<slug>/campaign_ledger.jsonl` | `ActionRecord{id, kind, target, cycle_index, policy_decision, execution_status, input_hash, artifacts[], depends_on[], detail}` | `trials.trajectory` |
| Why each action was allowed | `investigation.yaml::decision_log[]` | `{policy_version, actor, input_hashes, target, consequence, rationale, result, at}` | `trials.trajectory` (provenance) |
| Every agent proposal (incl. failures) | `investigation.yaml::agent_captures[]` | `{id, outcome, …}` | coverage count |
| Verdict-flip lifecycle | `investigation.yaml::discovery_ledger[]` | candidate→promoted→held | (metrics, planned) |
| Per-cycle projection + closure | `investigation.yaml::cycle_state` | `{closure_states, closure_reasons, evaluation_snapshot{fingerprint}, next_action, frontier_size, diagnosis, drift, freshness}` | `trials.trajectory` / `status` |
| Filler prompts+responses | `<transcript>.jsonl` (when `--transcript`) | `{ts, request, result}` | (replay, planned) |

`execution_status` taxonomy (`campaign.py::EXECUTION_STATES`): `completed, refuted,
inconclusive, failed_execution, blocked, applied, skipped, gated, executed`. Note
**progress ⊥ verdict**: a `refuted` run executed fine (the science said no); `failed_execution`
is the run itself failing.

## Trajectory ordering

Causal, never wall-clock: order by `(cycle_index, ledger append index)`; lineage via
`depends_on`. `decision_log.at` / transcript `ts` are provenance stamps only. A `depends_on`
id that nothing in the ledger produced is a **lineage gap** (flagged by `Coverage.lineage_gaps`).

## Metrics (reuse — do not reimplement)

| Metric | Source |
|---|---|
| held-out residuals (`n, mean_abs_residual, within_fraction`) | `benchmark/holdout.py::HoldoutScore` |
| weighted rubric (mechanism .25 / heldout .20 / experimental .15 / composition .15 / provenance .15 / clarity .10) | `benchmark/rubric.py::score_rubric` |
| framework self-metrics (coverage/rigor fraction triples) | `reporting/rigor/framework_metrics.py` |
| resource/cost (simulation_runs, model_builds, generation_calls) | `discover/budget.py::Budget` |
| config comparison + CI (mean ±1.96·SEM, `beats_with_ci`) | `benchmark/matrix.py` |
| evidence integrity tally | `phases/evidence_integrity.py::reconcile_evidence_state` |

## Replay / reproducibility

| Signal | Source |
|---|---|
| per-run replay manifest (v2: spec, params, env, code_version, seed*, result_fingerprint*) | `study/run_registry.py::build_run_manifest` |
| content-addressed env id (workspace_commit, dirty, sim_packages, lockfile hash) | `study/run_registry.py::capture_environment` / `env_id` |
| idempotent ingest / resume | `register_run` upsert + ledger de-dup by id |
| replay gate (identical snapshot fingerprints) | `benchmark/gates.py::SNAPSHOT_REPLAY` |

\* `seed` / `result_fingerprint` / `fingerprint_fields` are reserved-but-null in the run
manifest at this baseline — determinism-by-seed is **not yet computed**. This is a known gap
the analyst's execution-replay checks must treat as "nondeterminism not provable yet," not
assume determinism.

## Trial-level artifacts (paired-trial tree, NOT engine core)

| Path | Content | Visibility |
|---|---|---|
| `readiness_record.yaml` | trial manifest (baseline, commitments, eval mode, leakage risks, roles) | all |
| `challenge/visible/` (== neutral `crossfeeding-challenge/` drop) | investigator inputs | investigator |
| `developer/{data_extraction,issues,releases,reproductions}` | developer-side | **not** investigator |
| `evaluation/{scorer,sealed_holdout,results}` | eval-side | **not** investigator |
| `exchange/{traces,incidents,checkpoints,releases}` | coordination | operator/dev/analyst |
| investigator's own `workspace.yaml` tree (created by it, path relayed by coordinator) | the live science | read-only to analyst |
