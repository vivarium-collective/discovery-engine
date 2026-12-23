# Architecture inventory — the `discover` surface against the six operations

> Work package **N1** from the Dec-2026 Architecture & Roadmap review. A source-grounded
> crosswalk of every registered `discover` CLI verb to one of the six canonical scientific
> operations, a cross-cutting service, a pure projection, or a non-scientific
> diagnostic/maintenance action. Verified against `discovery-engine` 0.9.10 (`main`).
>
> The machine-readable source is [`operation-crosswalk.json`](operation-crosswalk.json);
> `tests/test_operation_crosswalk.py` fails if a CLI verb is unmapped or an entry is stale
> (work package **N2**'s proliferation gate). This document is the analysis layer over that
> data. **This is a classification, not a rename** — no verb changes.

## The headline: the cycle is measurably unbalanced

Of the 53 verbs, 24 realize a scientific **operation**. Their distribution confirms the
review's central diagnosis with numbers:

| Operation | verbs | status |
|---|---:|---|
| **Question** | **0** | **absent** — no verb constructs a question |
| **Hypothesize** | 1 | partial (`hypothesize` only *surfaces where* one is needed) |
| Model | 5 | implemented |
| Experiment | 3 | 2 implemented, `design` partial (authored content) |
| Evaluate | 8 | implemented |
| Synthesize | 7 | 5 implemented, `suggest` + `review-findings` partial |

The remaining 29 verbs are cross-cutting services (14), pure projections (6), diagnostics
(6), and maintenance (3).

Two things fall straight out of the table:

1. **Question is not an operation the engine can perform.** Gap/discrepancy detection
   exists (`gap`, `diagnose`, `opportunities`, `discrepancy.schema.json`), but — as the
   review puts it — *gap detection is not question formulation*. There is no `Question`
   type and no constructor. This is the single largest structural hole.
2. **Every `partial` sits on the regeneration boundary.** The four partials —
   `hypothesize`, `design`, `suggest`, `review-findings` — are exactly the operations that
   would close the Question → Hypothesize → … → Synthesize → *next* Question loop:
   - `hypothesize` surfaces the need but doesn't construct the alternatives.
   - `suggest` produces the next **study**, never the next **question**.
   - `review-findings` promotes only *verdict-flip* candidates, not the broader class of
     knowledge changes a discovery can be.

The engine is strong where it reads and judges state (Evaluate, Model, Orchestration) and
weak exactly where it must *originate* new scientific objects (Question, and Synthesize's
regeneration half). That asymmetry is the thing to fix.

## By class

| Class | count | what it is |
|---|---:|---|
| operation | 24 | realizes one of the six scientific operations |
| service | 14 | Orchestrator (5), Strategist (4), KnowledgeBase (3), Reasoner (2) |
| projection | 6 | read-only views (`status`, `stage`, `report`, `linkage`, `profile`, `render-figures`) |
| diagnostic | 6 | integrity/presentation (`lint`, `diagnose`, `viz`, `band-provenance`, `provenance`, `benchmark`) |
| maintenance | 3 | schema/data healing (`backfill-sim-names`, `readout-migrate`, `ecosystem-refresh`) |

The service count (14) relative to operations (24) is healthy — the review's worry was not
too *many* services but that scientific semantics leak **into** UI/CLI/skill workflows
instead of living in the engine. The fix for that is work package N3 (one transition
lifecycle), not re-tagging.

## What this inventory already settles

- The six-operation + four-service model (`cycle-spec.json`) is **not aspirational** — 38
  of 53 verbs map cleanly to it today. Consolidation, not invention, is the near-term job.
- Several review "needs" are already implemented and should be reframed, not rebuilt:
  closure states (`projection/closure_states.py`), generalized evidence authority
  (`study/evidence_*`), the unified campaign controller (`run_discovery_campaign`), and
  content-addressed model identity (`bind_model_versions`). See ADR-0002 §"Already shipped".

## What stays open after N1

The crosswalk makes the gaps addressable but does not close them. The genuinely new work,
in priority order (ADR-0002):

1. A first-class **`Question`** type + a deterministic **`Formulate(Gap) → Question`**
   operator wired into Synthesize (fills the `Question: 0` cell).
2. One **transition contract** (Propose → Guard → Authorize → Execute → Check → Commit)
   over the existing apply/execute/ledger paths.
3. The **two-cycle regenerative demo** as the acceptance test that the loop closes.

Everything above preserves the current YAML / `runs.db` / Workbench surface and ships
behind compatibility aliases.
