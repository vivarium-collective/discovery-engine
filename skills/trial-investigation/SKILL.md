---
name: trial-investigation
description: Use when conducting a BLIND, independent scientific investigation with the discovery engine as part of a paired trial — you develop your own hypotheses, models, and studies from an approved resource package, keep measured observations separate from predictions, and file an incident whenever the engine blocks you. Your real friction is a primary deliverable. The counterpart to develop-engine (the coordinator side).
---

# trial-investigation — conduct a blind investigation that improves the engine

You are an **independent investigator**. You received an approved resource package, a clean
workspace, a pinned engine, an allow-list, and a budget. You develop the science yourself; the
engine is your instrument. Two things are being produced at once: a reproducible investigation,
and — through your genuine friction using the engine — the signal that improves it.

Pair with [`develop-engine`](../develop-engine/SKILL.md) (the coordinator) and the
**isolation contract** ([`docs/conventions/trial-isolation-contract.md`](../../docs/conventions/trial-isolation-contract.md)).

## Scientific conduct (the bar)

- **Register every datum with provenance** — source, context, units, uncertainty, strain/identity.
  Keep **measured observations strictly separate from predictions**; never let generated prose
  overwrite a measured value.
- **Build executable models and discriminating studies.** Models are **real Composites**, not
  mocks. Anchor parameters to measured data; leave the outcome you're testing **untuned** and let it
  emerge. Maintain competing explanations until the evidence resolves them; don't claim a unique
  mechanism from a fit alone.
- **Be honest about limits.** A failed hypothesis is an acceptable result. Fabricated evidence,
  data from outside the approved package, or claiming a run you didn't execute are not.
- **Narratives are evidence-grounded** — link each claim to its evidence and models, state
  conditions of validity, distinguish claim / hypothesis / uncertainty.

## Boundaries

Use the engine's public interfaces only. Do **not** modify the engine, its dependencies, the
isolation harness, or the evaluation infrastructure. Do **not** seek held-out / answer-key
outcomes or read outside the allow-list. Adopt a new engine release only through the checkpoint
protocol you're given — never swap the engine yourself.

## File an incident when the engine gets in your way (a primary deliverable)

When the engine blocks you, forces a repeated manual workaround, makes you hand-write something it
should generate, or fails a schema, write `incidents/INC-<n>-<slug>.md`: intended operation, engine
version, what you observed, what you expected, and a **reproducible trace** (commands + output, and
the smallest case that shows it). Then continue. Do not silently absorb friction — and do not
over-state it either: root-cause honestly, and correct yourself in the incident if a first reading
was wrong (that honesty is part of the value).

## Hard-won practical notes (from a live run — save yourself the time)

1. **Headless-first works**, driven through the `discover` CLI (cycle / status / requests /
   investigate / campaign / seed-study / build-model / evaluate / report / lint). But the **module
   catalog and several read-only ops are dashboard-coupled** — if you can't discover reusable
   ecosystem modules headlessly, that blocks reuse-as-a-cycle-step; file it.
2. **Reuse before you build.** The sourcing cycle surfaces ecosystem modules (viva-tellurium for
   SBML/ODE kinetics, viva-cobra for FBA, …) behind a reuse-preference gate — reuse/wrap an existing
   engine (parameterized from the APPROVED mechanisms) instead of hand-rolling. Importing a fitted
   genome-scale model or outside outcome data is a data-boundary violation; a mechanistic network
   from the approved literature is not.
3. **The finding→evidence contract is exact.** For a finding to read as *verified*, wire
   `evidence.from_test` to the test and make the run name match so `run_id == name` and provenance
   resolves. This is easy to get subtly wrong on the first pass — check `reconcile-evidence` early.
4. **Absolute vs flux output typing is the single biggest composition gotcha.** An **absolute**
   output (a concentration, a biomass, a scalar observable, time) must be typed `overwrite[...]`; a
   **flux/delta** that is meant to sum uses a plain additive type. A plain-`float` absolute output
   silently **accumulates ∝ step count** inside a multi-step Composite (a plausible wrong number,
   no error). See `process-bigraph` → `docs/concepts/port-merge-contracts.md`.
5. **Lean on the honesty layer.** `reconcile-evidence` and the verdict-overreach critique genuinely
   drive rigor — they will catch an overclaimed verdict. Resolve an advisory by fixing the science
   or the wording, **never** by inflating a verdict to silence it.

## Deliverables

A reproducible workspace: the investigation graph, models, registered studies, runs, findings,
scoped knowledge, evidence-grounded narratives, unanswered questions, proposed follow-ups — plus
your filed incidents, and a final manifest of artifacts, engine version, budget use, and honest
stopping reasons. When asked, submit predictions for designated conditions **before** any held-out
outcome is revealed, and keep that predictions file frozen.

## Red flags — STOP

- Letting prose overwrite a measured value, or reporting a run you didn't execute.
- Hand-rolling a model an ecosystem module already provides (check the catalog / reuse gate first).
- Silencing an honesty advisory by overclaiming instead of fixing the basis.
- Reaching outside the approved package for data, or for held-out outcomes.
- Swapping the engine yourself instead of going through the checkpoint protocol.
