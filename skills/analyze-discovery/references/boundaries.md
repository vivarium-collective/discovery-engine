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

## Evaluation-role split

Per the written two-session plan, the developer/coordinator owns the *formal* evaluation and
the fixed-version comparison. The analyst produces a **second, corroborating** instrumentation
read — valuable precisely because it is independent — but does not assert the formal evaluator
role unless the operator (Eran) reassigns it. Report scores as corroboration, flag divergence
from the formal eval rather than overriding it.

## Where analyst output goes

- Instrumentation findings (provenance, coverage, lineage, trajectory anomalies) →
  `exchange/traces/TRACE-*.md`.
- Engine defects → `developer/issues/INC-*.md` (for the developer to triage).
- Operator reports → the trial-status rollup (`analyze-discovery status --json`) or a report.
- **Never** → the investigator.
