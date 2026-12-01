# Design spec — generalized evidence providers (one evidence-authority contract, multiple admissible sources)

**Status:** DESIGN ONLY — not implemented. Ready to execute when trial-safe (a Round-3 checkpoint, a real incident, or explicit go). Writing this does NOT build the capability.
**Author:** Agent 1 / Developer · 2026-12-01
**Baseline:** `c9f0e13` (pkg 0.7.7). This is the **Round-3 P0** target ("generalized evidence providers").
**Related:** the field map (`field-map.html`) flagged `guidelines`, `inputs.references[]`, `expert_docs[]`, study `literature_anchors[]` as *authored, surfaced, but engine-ignored* (`e=none`). This spec would make them first-class evidence.

---

## The gap (what the field map surfaced)

Today the engine has exactly **one** measured input: a simulation run (`runs.db` → `computed_outcomes`). `study/evidence_authority.py` (A1.4) already distinguishes a run-backed **prediction** from an **empirically-validated** finding, and recognizes non-run anchors (`calibration_anchor.literature_target`, `expert_reference` citing a doc, `expected.cites`) — **but** those anchors only serve to *validate a prediction against*; they are not first-class evidence **sources** with their own provenance and authority. Literature/empirical observations that aren't tied to a sim run have nowhere authoritative to live, so authors either (a) leave them as inert prose (`guidelines`, `literature_anchors[]`) or (b) smuggle them into a `runs[]` record, where they masquerade as simulation output.

## Goal (acceptance, from the handoff)

Empirical observations + a literature register admissible **without `runs.db`** and **without masquerading as simulation runs**; **source authority preserved**; **incompatible context / measurement-semantics rejected**. `runs.db` stays authoritative for *simulation* provenance. One contract, multiple sources — **no second truth store.**

## Design — extend, don't add

### 1. A typed evidence-source on the existing evidence record
Generalize `schemas/evidence-record.schema.json` + `study/evaluator/evidence_record.py` so each evidence item carries a typed **source**:

```yaml
evidence:
  source:
    kind: simulation | empirical | literature        # was implicit (always simulation)
    authority: measured | reported | asserted         # how strong the grounding is
    provenance:                                        # source-specific, discriminated by kind
      # kind=simulation → { run_id, model_version, store }   (runs.db stays authoritative)
      # kind=empirical  → { dataset, instrument, observed_at, observer }
      # kind=literature → { cites, doi|url, locator }         (resolves against papers.bib)
    measurement_semantics:                             # what the number IS, for compatibility checks
      quantity: ""                                     # the observable measured
      units: ""
      context: {}                                      # conditions under which it holds (carbon source, pH, strain, …)
```

- **Simulation** keeps today's exact path (run_id → runs.db → computed_outcomes). Byte-identical; no regression.
- **Empirical / literature** are admitted **without** a `run_id` and **without** a `runs[]` record. They are graded/consumed as evidence by their own provider, not the sim grader.

### 2. A provider registry (mirrors the generation-seam pattern)
One `evidence_providers` seam, keyed by `source.kind`, each exposing a pure `admit(evidence) -> AdmittedEvidence | Rejection`:
- `simulation_provider` — wraps the existing `compute_outcomes` / runs.db path (authoritative for sim).
- `empirical_provider` — admits a dataset-backed observation; provenance must resolve.
- `literature_provider` — admits a `cites`-backed claim; resolves against `papers.bib` / `inputs.references[]`; **authority capped at `reported`** (never `measured` — literature can't be promoted to a measured result).
No provider may write `runs.db`. Simulation provenance stays sole-sourced there.

### 3. A compatibility gate (the teeth)
Before any evidence validates a claim or feeds a verdict, a pure `evidence_compatible(claim_context, evidence.measurement_semantics) -> bool | reason`:
- **quantity** must match (you can't validate a butyrate-flux claim with a growth-rate observation);
- **units** must be convertible;
- **context** must be compatible (an observation under a *different* condition than the claim is **rejected**, not silently accepted — this generalizes the existing 03-audit "glucose-coculture prediction has no matching coculture observation" case).
Incompatible → the evidence is **recorded but non-validating** (kept for audit, never upgrades the claim). This is the generalization of A1.4 from "needs *an* empirical anchor" to "needs a *compatible* one from an *admissible* source."

### 4. Authority ordering (who wins)
`measured (simulation or direct empirical) > reported (literature) > asserted (expert judgment)`. A claim's strongest **compatible** admitted evidence sets its authority; the verdict/rigor layer reads that instead of assuming "run-backed = the only grounding." Never lets `reported`/`asserted` masquerade as `measured`.

## What it touches (all additive)
- `schemas/evidence-record.schema.json` — add the `source` block (optional; absent ⇒ `kind: simulation`, back-compat).
- `study/evaluator/evidence_record.py` — read/normalize the source block.
- `study/evidence_authority.py` — generalize `has_empirical_observation` → `admissible_compatible_evidence`; keep A1.4 semantics as the `literature`/`empirical` special case.
- new `study/evidence_providers.py` (the registry + three providers) — pure, no heavy deps (keeps `test_core_import_isolation` green).
- new `study/evidence_compat.py` — the compatibility gate.
- the verdict/rigor readers (`reporting/rigor`, `projection/argument`) — read authority from admitted evidence.
- the linter — a new check: evidence claiming an authority its source can't support, or validating across incompatible context.

## What it does NOT do
No second graph DB / controller / truth store. No new simulation path (runs.db stays authoritative). No biological content — the providers are domain-neutral plumbing; the *values* are always author/run-supplied.

## Migration + rollback
- **Forward:** absent `source` ⇒ `kind: simulation` (every existing finding keeps its exact grading). A one-pass migration can stamp `source.kind: simulation` on existing run-backed findings; literature/empirical are opt-in as authors add them.
- **Rollback:** the `source` block is additive and ignorable; reverting the readers falls back to "run-backed = measured," losing only the new sources.

## Regression-first (when built)
1. failing: an empirical observation (no run_id) validates a compatible claim WITHOUT a `runs[]` record; and a literature observation under an incompatible context is REJECTED (non-validating).
2. failing: a `literature` source cannot reach `authority: measured`.
3. minimal providers + compat gate → green; legacy sim-only findings byte-identical; `test_core_import_isolation` green.

## Integrity note
This is the Round-3 P0 the investigator is meant to *discover* through use. Per the trial boundary it is **design-only** until a real sanitized incident (or a checkpoint) warrants building it — this doc is the ready-to-execute plan, not the build.
