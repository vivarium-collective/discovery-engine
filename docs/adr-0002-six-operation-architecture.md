# ADR-0002 — Reframe the engine around six scientific operations and a transition contract

**Status:** accepted (2026-12-23) — direction approved; A1/A2 landed (this PR), A4/A5 in #340, A3 + A4-wiring next.

**Context:** The Dec-2026 *Architecture, Terminology & Roadmap* review argues the engine has
a strong foundation but an **unbalanced cycle**: it can advance an investigation extensively
without constructing its successor scientific question, and its canonical semantics are
partly defined by UI panels, CLI verbs and agent skills rather than by the engine. The
review's thesis — *reframe around transformations of scientific state, not a sequence of
administrative work items* — is sound. This ADR records the decision and the concrete
response. It writes no feature code; it commits to a direction and a sequence.

The N1 source audit the review itself front-loaded is done:
[`architecture-inventory.md`](architecture-inventory.md) +
[`operation-crosswalk.json`](operation-crosswalk.json) +
`tests/test_operation_crosswalk.py`. Its finding is quantitative and decides much of what
follows: of 24 operation-bearing verbs, **Question = 0, Hypothesize = 1 (partial)**, against
Evaluate 8 / Synthesize 7 / Model 5 / Experiment 3 — and all four `partial` verbs sit on the
Question → Synthesize regeneration boundary.

## Decision

**Adopt the six scientific operations (Question, Hypothesize, Model, Experiment, Evaluate,
Synthesize) as the engine's canonical spine, with Orchestrator / Strategist / Reasoner /
Knowledge Base as cross-cutting services — and consolidate the existing implementation under
that spine before extending it.** Concretely:

1. **Consolidate, don't rewrite.** The six-operation model already describes 38/53 verbs
   (inventory). The near-term job is to unify dispatch and vocabulary over the current
   functions, keeping YAML / `runs.db` / Workbench / CLI intact and shipping every rename as
   a **compatibility alias**. No irreversible migration before the contract tests exist.
2. **Close the regeneration loop.** The engine's defining capability is to produce a
   traceable epistemic change *and* regenerate the next question — not to close work items.
   That requires a first-class `Question` type and a deterministic `Formulate(Gap) →
   Question` operator the engine runs itself; today the successor question is only ever
   authored.
3. **One transition contract.** Operations become guarded transformations with a single
   idempotent lifecycle — Propose → Guard → Authorize → Execute → Check → Commit — over the
   *existing* apply / execute / campaign-ledger paths, keyed by `action_id` with effect
   receipts so an external sim/lab run is never re-executed on retry.
4. **The forcing function is a demo, not a doc.** Acceptance is a two-cycle regenerative
   investigation whose second and third questions are *produced by registered
   transformations with evidence references*, not pre-written.

## Already shipped — reframe, do not rebuild

The review lists these as needs; they exist and become aliasing/consolidation work:

| Review item | In code |
|---|---|
| Six operations + four services | `docs/cycle-spec.json` (canonical as of map PR #338) |
| Closure properties separated from runtime status | `projection/closure_states.py` (5 reasoned axes) |
| One evidence contract, multiple sources (retire "one measured input") | `study/evidence_source.py`, `evidence_compat.py`, `evidence_authority.py` |
| Unified execution controller | `run_discovery_campaign` (`discover/campaign.py`) |
| Model identity binds behavior-affecting deps | `bind_model_versions` content-addressed `mv:` |
| Diff-able epistemic-state view | `trials/scientific_state.py` (read-only seed for the canonical-state adapter) |

Several §15 documentation inconsistencies the review flags (version `0.9.10` vs `0.11`, `43`
vs `53` verbs) were corrected by map **PR #338**. The outstanding §15 item — rewrite the map
*around* the six-operation architecture — follows the actions below.

## Action plan (grounded in files)

Priorities use the review's own P0/P1 banding. `->` is the critical path.

**P0 — foundation**
- **A1 — Architecture inventory.** *Done* (this PR): crosswalk + drift test.
- **A2 — Proliferation gate.** *Done* (this PR): `test_operation_crosswalk.py` fails on an
  unmapped new verb or frontier kind. Extend to frontier kinds next.
- **A3 — Transition contract.** One `TransitionRequest/Result/Commit` lifecycle wrapping
  `apply_result` + `execute_action` + the campaign ledger; idempotent, effect-receipt keyed.
  *DoD:* `discover execute`/`campaign` dispatch through one commit path; replay / stale-request
  / failed-run / retry tests pass (review §14).
- **A4 — `Question` type + `Formulate` operator.** `question.schema.json` (`target_system,
  scope, estimand, resolution_criterion, uncertainty, motivating_evidence_refs, status`) +
  a deterministic `Formulate(Gap) → Question` with the §7 gap-type rules and a
  non-redundancy guard, wired into Synthesize so a *settled* assessment emits the successor
  question (which `suggest_studies` already turns into a study).

**P0 — acceptance**
- **A5 — Two-cycle regenerative demo.** The `μ(u,v)=min(us,vb)` growth-limitation fixture;
  demonstrate q1 → Study 1 → Synthesis → **q2 (constructed)** → Study 2 → **q3**. *DoD:* a
  test that fails if a successor question is hand-authored. Validates A3+A4 end-to-end.

**P1 — consolidation (parallel, after A1)**
- **A6 — Terminology aliases** (review §3–4): `scientific operation / primitive / transition
  / projection / obligation / diagnostic / action frontier` as aliases over current symbols;
  update public labels only.
- **A7 — Four frontier queues** (review §9): split scientific agenda / obligations /
  diagnostics / action frontier; stop treating `narrative_gap` as a blocker for scientific
  resolution (workflow-completion only).
- **A8 — `FindingCandidate -> DiscoveryCandidate`** (review §10): any traceable knowledge
  change, not only a verdict flip.

**Intermediate — deferred behind A5** (review I1–I5): question/search grammar; process-bigraph
rewrite contracts; real EIG experiment design (the current band-distance is a *heuristic*, not
EIG — honor the review's caution); downstream-premise invalidation on knowledge revision;
benchmark + empirical extension.

## Explicitly preserved / out of scope

- Persistence stays `investigation.yaml` / `study.yaml` / `runs.db`; the canonical state
  `S = (G, K, β, Q, Γ, B, L)` enters as an **adapter/projection** over those files, migrating
  only fields that cannot faithfully express the logical types (review §5).
- No universal abduction calculus, no automated lab operation, no persistence-backend
  replacement, no guarantee of novelty or truth. These are research ambitions, not
  prerequisites (review §12 "Not in scope yet").

## Consequences

- **Positive:** the `Question: 0` hole becomes testable (A4/A5); dispatch semantics stop
  depending on which surface invoked them (A3); the map and vocabulary converge on one spine.
- **Cost:** A3 touches the execute/commit path — the highest-risk change — and must land
  behind the replay/retry tests before anything migrates onto it.
- **Risk if declined:** the engine keeps growing frontier kinds and verbs (the failure mode
  the review names) while the defining regenerative capability stays unimplemented.

## North-star (adopted verbatim from the review)

A discovery engine is defined by its ability to produce traceable epistemic change and
regenerate the conditions for further inquiry while remaining open to independent evidence —
not by how many tasks it can close.
