# analyze-discovery — isolation & evaluation-role contract

The analyst (Agent 3) is a third party to a two-party paired trial. These boundaries are
non-negotiable and are enforced structurally in `discovery_engine.trials` (read-only library;
no write path into an investigator workspace).

## The three parties

| Role | Owns | Never does |
|---|---|---|
| Developer / coordinator (Agent 1) | engine source, trial infra, resource package, formal evaluation + fixed-version comparison, holdout sealing with operator | write the investigator workspace; see held-out outcomes |
| Investigator (Agent 2) | its own scientific workspace (models, studies, runs, findings, narratives) | modify the engine, deps, isolation harness, or eval infra; seek held-out answers |
| Analyst (Agent 3) | trial instrumentation, trajectory/metrics/replay/compare, corroborating evaluation read | edit engine core (routes changes as incidents); write to or feed anything back to the investigator |

## Investigator-isolation (asymmetric information flow)

- **Read** the investigator's *outputs*: its `workspace.yaml`, `investigations/`, `studies/`,
  `runs.db`, findings, narratives, and especially its `incidents/INC-*.md` (engine friction).
- **Never write** into the investigator workspace, and **never send content to the
  investigator session** (no messages carrying data, hints, answers, or developer context).
- **Never surface** developer/eval-side material to the investigator: the trial tree's
  `developer/data_extraction/`, `evaluation/sealed_holdout/`, `evaluation/scorer/`,
  `source_pdfs/`, engine internals/plans, and any sealed holdout outcomes.
- The investigator's only inputs are its neutral challenge drop and the pinned engine. Keep
  it that way even while `evaluation_mode == literature_grounded_first` (no sealed holdout
  yet) so the discipline is reflexive once a holdout IS sealed.

## Evaluation-role split (updated by operator, 2026-11-29)

The operator (Eran) assigned Agent 3 **both** roles for now: the instrumentation layer AND the
formal evaluator (independent scorer, fixed-version comparison, integrity gates). This is the
*stronger* independence arrangement, not a weaker one: the evaluator now lives in a session that
does **not** write engine source, so developer ≠ evaluator. The developer (Agent 1) owns engine
source, trial infra, and holdout *sealing mechanics* with the operator; the sealed holdout lives
with the analyst/evaluator + operator, out of the developer's view (the developer must not see
held-out outcomes, or it could tune the engine to them).

The scorer never reimplements scoring: it reuses `benchmark/gates.py::check_gates`,
`benchmark/rubric.py::score_rubric`, `benchmark/holdout.py::evaluate_holdout`, and
`discover lint`/`reconcile-evidence` — a separate process, outside the writable engine env.

### Dual-role predictive-validity invariant (NON-NEGOTIABLE)

Because Agent 3 is *both* deep-instrumentation (it knows the investigator's trajectory and
predictions) AND the scorer, a blind predictive score stays valid **only if all three hold**:

1. **Operator seals the holdout.** Eran *chooses* what outcomes are withheld — not the analyst.
   The analyst *holds* and *scores* the sealed artifact; it does not select it.
2. **Scoring contract frozen before predictions.** The scorer version + acceptance bands are
   frozen and hashed *before* the investigator submits predictions.
3. **Predictions precede any outcome reveal.** The investigator submits predictions for the
   designated conditions before any held-out outcome is revealed to anyone.

With (1)–(3), having watched the trajectory cannot bias the blind predictive score. The
evaluator must refuse to score a predictive challenge whose ordering it cannot verify
(contract-frozen-at ≤ predictions-submitted-at ≤ outcome-revealed-at), and record the gap
instead of emitting a score.

## Where analyst output goes

- Instrumentation findings (provenance, coverage, lineage, trajectory anomalies) →
  `exchange/traces/TRACE-*.md`.
- Engine defects → `developer/issues/INC-*.md` (for the developer to triage).
- Operator reports → the trial-status rollup (`analyze-discovery status --json`) or a report.
- **Never** → the investigator.
