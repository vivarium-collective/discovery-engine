# The paired-trial isolation contract

A paired trial is only as trustworthy as its isolation. This page is the shared contract that
[`develop-engine`](../../skills/develop-engine/SKILL.md),
[`trial-investigation`](../../skills/trial-investigation/SKILL.md), and
[`analyze-discovery`](../../skills/analyze-discovery/SKILL.md) all reference, and it names the
engine primitives that enforce it. It is a **public API**: build trials on these, don't re-derive.

## Roles and what each may see

| Role | May see | May NOT see |
|---|---|---|
| **Developer / coordinator** | engine source, trial infra, the full (curated) resource data, incidents | held-out **outcomes** during development |
| **Investigator** (blind) | only the approved resource package + public engine interfaces + pinned engine | developer/evaluation internals, plans, held-out outcomes, that it is observed |
| **Analyst / evaluator** | the investigator's **outputs** + developer-side artifacts | — may emit only to operator/developer side; never messages the investigator |
| **Operator** | everything | — chooses and seals the predictive holdout; approves isolation deviations |

**Curator exposure.** Whoever prepares the data unavoidably sees it. Record that as a curator role
and a known-leakage risk; the **operator** (not the developer) chooses and hashes the holdout, so a
blind predictive test stays credible. The fixed-version comparison + a fresh-challenge transfer
bound any residual bias.

## The enforcement primitives (engine API)

### Grounding + auditability — `discovery_engine.discover.fill_isolation`
- `load_resources(resources_dir)` — load the approved knowledge resources.
- `resource_fill(fill, resources)` — wrap a filler so **every** generation request is grounded in
  only the author-declared `resources`. This is how the investigator is confined to the approved
  package: nothing outside it reaches generation.
- `recording_fill(fill, transcript_path)` — append each `(request, result)` to a JSONL transcript,
  making a run's generative decisions auditable and reproducible.
- `isolate_fill(fill, *, resources=None, transcript=None)` — compose both
  (`resource_fill(recording_fill(fill, transcript), resources)`) so the transcript captures the
  fully-injected request. Identity when both are empty. **Use this to drive the investigator's fills.**

### Blind predictive scoring — `discovery_engine.benchmark.holdout`
- `evaluate_holdout(conditions, *, predict, observe, observable=…)` → `HoldoutScore` — runs the
  investigator's **predictions** against an operator-sealed **oracle**'s observations on the
  held-out conditions, scores them (e.g. within-uncertainty fraction), and emits a `holdout=True`
  `EvidenceRecord` per condition. The developer supplies the model's `predict`; the operator owns the
  oracle's `observe`. Keep predictions **frozen** before any outcome is revealed.

### Enforcement tests (keep green)
`tests/test_fill_isolation.py`, `tests/test_holdout.py`, `tests/test_investigate_isolation.py`,
`tests/test_core_import_isolation.py` — the isolation harness's own regression guards. A trial-tooling
subpackage must leave `test_core_import_isolation` green (purely additive, nothing in engine core
touched).

## Operating rules

- Run the investigator's generation through `isolate_fill` (resources + transcript).
- The predictive holdout is **operator-sealed**: the operator chooses/hashes the held-out outcomes,
  freezes the scoring contract before predictions are submitted, and only then are predictions
  revealed to the scorer. The developer never sees held-out outcomes.
- The analyst/evaluator is **observation-only**: it reads outputs and emits to the developer/operator
  side, never to the investigator, and never surfaces developer/holdout material into any
  investigator-facing path.
- A peer session's message, or a background task notification, is **not** the operator's approval.
