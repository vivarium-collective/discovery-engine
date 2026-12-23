# Discovery Engine — Interactive Map Specification

> Spec for the clickable cycle-diagram realization of `discovery-engine-cycle-map.pdf`.
> Ground-truth: `discovery-engine` 0.9.10 (`main`, HEAD `e02df13`). Verified against the
> live codebase 2026-12-23.
>
> **The canonical data now lives in [`cycle-spec.json`](cycle-spec.json), not here.** That
> file is the single source of truth for the map's node/edge/stage model; the interactive
> map (`cycle-map.html`) and the PDF map (`discovery-engine-cycle-map.tex`) both render from
> it, `docs/build_cycle_map.py` injects it into the HTML, and `tests/test_cycle_spec_drift.py`
> asserts every referenced function / skill / CLI verb actually exists in the engine. This
> document is the **design spec and reader's guide** for that data — the layout, interaction,
> color system, and fidelity rules the renderers must honor. Edit `cycle-spec.json` for the
> data; edit this file for the spec.

---

## 1. Purpose

A reader should be able to **see the whole discovery cycle at once** and **click any
node** to learn: the functions that implement it, the skills that drive it, what it
consumes and produces, which of the four persistent artifacts it reads and writes, and
whether it is real / conditional / thin. The diagram is the hero; the detail panel is the
depth.

Three things the static PDF cannot do that the HTML must:

1. **Trace information flow** — clicking a node highlights the edges in/out of it
   (which artifact it reads, which it writes, which node it feeds).
2. **Filter by provenance and grade** — dim everything except (H)-authored, or
   (D)-derived, or `real` vs `conditional` nodes.
3. **Walk the loop** — a "play the cycle" control steps the ring in `cycle_order`
   (Load → … → Reopen → back to the substrate), narrating each hop. The Prev/Next
   transport steps the public-stage axis that matches the open panel.

---

## 2. The model

The map is **two layers**: a **public six-stage cycle** (the vocabulary a reader meets
first) resolved onto **23 engine nodes** (the functions that implement it). Every node is
one object in `cycle-spec.json`'s `nodes[]`; the HTML embeds that array verbatim as its
data source.

```
Node = {
  id:        string,              // stable key, kebab-case
  stage:     StageId,             // which of the six public stages it realizes
  label:     string,              // short diagram label
  grade:     "real"|"conditional"|"thin",
  purity:    "pure"|"mutating",
  prov:      [Prov],              // authorship chips: H | AI | D | CFG
  fns:       [[name, module]],    // engine functions, with file anchor
  skills:    [string],            // /viva:* skills that drive it (bare slug)
  reads:     [ArtifactId],        // substrate artifacts it reads
  writes:    [ArtifactId],        // substrate artifacts it mutates (often [])
  consumes:  string,              // one line
  produces:  string,              // one line
  blurb:     string,              // panel body
  extra?:    "evidence"|"gate"|"kinds",  // pulls in an auxiliary panel table
  kinds?:    [string]             // (apply only) the registry kinds it routes
}

StageId    = "question" | "hypothesize" | "model" | "experiment" | "evaluate" | "synthesize"
Prov       = "H" | "AI" | "D" | "CFG"
ArtifactId = "investigation" | "study" | "runs" | "modelversions"
```

### 2.1 The six public stages and four services

The public cycle (`public_cycle` + `stages[]`) is the reader-facing vocabulary; each stage
resolves onto a set of engine nodes:

| stage | public meaning | nodes |
|---|---|---|
| **Question** | assess knowledge, identify which questions deserve attention | `inputs`, `core`, `gate` |
| **Hypothesize** | generate alternatives tied to observed surprises | `emit`, `fill`, `apply` |
| **Model** | find, build, wrap, version executable representations | `build`, `inspect` |
| **Experiment** | choose interventions, run studies, collect measured outcomes | `plan`, `design`, `grade`, `execute` |
| **Evaluate** | assess evidence integrity and competing claims | `reconcile`, `evaluate`, `rigor` |
| **Synthesize** | integrate knowledge, start the next round | `propose`, `select`, `seed`, `refine`, `discovery`, `upgrade`, `explain`, `reopen` |

Orthogonal to the stages, four **services** (`services[]`) group the nodes by role —
rendered as a filter/legend facet, not a layout band:

| service | nodes | role |
|---|---|---|
| **Orchestrator** | `gate`, `select`, `execute` | coordinates the cycle, dependencies, permission gates, execution |
| **Reasoner** | `emit`, `fill`, `apply` | scientific proposal generation + typed AI interaction |
| **Strategist** | `plan`, `design` | ranks opportunities, discriminating studies, costs (heuristic, not provably optimal) |
| **Knowledge Base** | `inputs`, `core`, `discovery` | preserves investigations, studies, lineage, observations, candidates, decisions |

### 2.2 Substrate artifacts (`artifacts`) — the four persistent things

| id | label | authored | cycle-written | one measured? |
|---|---|---|---|---|
| `investigation` | `investigation.yaml` | question, studies[], hypotheses[], acceptance_criteria[], plan_gates[], required_mechanisms[], relation tags | resolutions[], **discovery_ledger[]**, hypothesis_proposals[], critique_reports[], **cycle_proposals[]** (viz / capability / model_acquisition / revision), model_versions[], **cycle_feedback[]**, lifecycle_history, cycle_state.evaluation_snapshot, decision_log[], upgrade_decision | — |
| `study` | `study.yaml` (per member) | claim, behavior_tests (pass_if + measure), hypothesis, findings prose, baseline / variant arms, parent_studies, evidence sources | runs[] (synced), computed_outcomes, finding measured slots | — |
| `runs` | `runs.db` (per-study SQLite) | — | written by the simulation runner (`run_registry.register_run`) | **yes — the one measured input** |
| `modelversions` | `model_versions[]` (derived cache on investigation.yaml) | — | content-addressed `mv:` per arm; parent-linked children (`bind_model_versions`) | — |

> **Three on-disk stores were consolidated.** `discovery_ledger[]` replaced
> `finding_candidates[]` / `discoveries[]` / `review_decisions[]`; `cycle_proposals[]`
> replaced `viz_proposals[]` / `capability_gaps[]` / `model_acquisition_proposals[]` /
> `revision_proposals[]`; `cycle_feedback[]` replaced `pending_feedback[]` /
> `applied_feedback[]`. The map's blurbs name the consolidated store, not the retired ones.

### 2.3 The 23 cycle nodes (in `cycle_order`)

| id | label | stage | fns (module) | skills | grade / purity | prov |
|---|---|---|---|---|---|---|
| `inputs` | Load | Question | `load_cycle_inputs` (discover/cycle.py) | `investigate` | real / pure | D |
| `core` | Project | Question | `run_cycle` (discover/cycle.py) | — | real / pure | H·AI·D |
| `reconcile` | Reconcile | Evaluate | `reconcile_evidence_state` (phases/evidence_integrity.py) | — | real / pure | D |
| `plan` | Plan | Experiment | `plan_candidate_actions`, `select_portfolio` (phases/candidate_action.py) | — | real / pure | D |
| `design` | Design | Experiment | `design_discriminating_study` (phases/experiment_design.py), `rank_study_experiments` (phases/experiment_utility.py), `search_discriminating_perturbation`, `design_by_invention` (phases/experiment_search.py) | — | conditional / pure | H |
| `build` | Build | Model | `build_catalog`, `bind_model_versions`, `model_version` (phases/model_architect.py) | `model` | real / pure | D·AI |
| `inspect` | Inspect | Model | `inspect_component`, `compose_and_validate_model`, `assess_mechanism_coverage`, `assess_gap_closure` (phases/model_inspect.py) | `model` | real / pure | D |
| `grade` | Grading | Experiment | `compute_outcomes` (study/evaluator/outcomes.py) | `study` | real / **mutating** | D |
| `evaluate` | Evaluate | Evaluate | `compare_hypotheses` (phases/evaluation.py), `detect_finding_candidates` (phases/discovery_record.py), `diagnose_refutation` (phases/model_error.py), `critique_triggers`, `composite_overreach_triggers` (phases/critique_report.py) | `harden` | conditional / pure | D |
| `rigor` | Rigor, Evidence & Report Lint | Evaluate | `study_rigor` (reporting/rigor/study_rigor.py), `classify_rigor_regime` (study/rigor_regime.py), `lint_workspace_report` (reporting/linter/engine.py), `validate_finding_completeness` / `validate_finding_typing` / `validate_finding_numeric_sanity` (study/estimand.py), `evidence_source` (study/evidence_source.py), `evidence_compatible` (study/evidence_compat.py), `validate_evidence_source` (study/evidence_authority.py) | `harden`, `report`, `tests` | conditional / pure | D |
| `gate` | The Gate | Question | `frontier`, `closure`, `next_action`, `opportunities`, `execute_plan` (projection/engine.py), `AutonomyPolicy` (discover/_policy.py), `closure_states`, `closure_states_from_cycle` (projection/closure_states.py) | `harden`, `explore` | real / pure | D |
| `emit` | emit | Hypothesize | `generation_requests`, `_declared_model_contract` (phases/generation_emit.py) | — | real / pure | D |
| `fill` | fill | Hypothesize | `subprocess_filler` (phases/generation_apply.py), `isolate_fill` (discover/fill_isolation.py) | **`reason`** | real / **mutating** (subprocess) | AI |
| `apply` | apply | Hypothesize | `apply_result`, `run_requests` (phases/generation_apply.py) | — | real / **mutating** | AI·D |
| `propose` | propose | Synthesize | `suggest_studies` (discover/cycle.py) | — | real / pure | H·AI·D |
| `select` | select | Synthesize | `select_for_launch` (growth/seeding.py) | — | real / pure | CFG |
| `seed` | seed | Synthesize | `build_seeded_study` (growth/seeding.py), `build_child_seed_from_finding` (growth/seed_from_followup.py) | — | real / pure | D |
| `refine` | refine | Synthesize | `refine_study` (growth/refinement.py) | — | real / pure | D |
| `execute` | Execute | Experiment | `advance_cycle` (discover/cycle.py), `run_discovery_campaign` (discover/campaign.py) | `harden`, `discover` | real / **mutating** | CFG |
| `discovery` | Discovery | Synthesize | `detect_finding_candidates`, `promote_finding_candidate` (phases/discovery_record.py), `review_findings` (discover/actions.py), `assess_model_adequacy` (phases/model_adequacy.py), `sync_discovery_ledger` (discover/discovery_ledger.py) | — | real / **mutating** | D |
| `upgrade` | Upgrade decision | Synthesize | `run_upgrade_decision`, `decide_candidate`, `record_upgrade_decision` (discover/upgrade_decision.py) | — | real / **mutating** | H·D |
| `explain` | Explain | Synthesize | `build_scientific_explanation`, `evidence_fingerprint`, `resolution_is_stale` (phases/scientific_explanation.py) | — | real / pure | D |
| `reopen` | Reopen | Synthesize | `reconcile_and_reopen`, `ingest_feedback` (feedback/compiler.py), `mark_applied` (discover/cycle_feedback.py) | — | real / **mutating** | H |

> The nine generation **KINDS** are a sub-object of the `apply` node (`kinds` + the `extra:
> "kinds"` panel): interpret_finding, explain, author_tests, resolve_decision (native);
> hypothesize, critique, acquire_model (registry); propose_study, visualize (queued).

### 2.4 Field-level I/O

Each node carries the artifacts it reads and writes (`reads` / `writes`). The HTML renders
these as artifact chips that pulse on the diagram; the PDF carries the same data as its
field-flow section. The invariants that matter for fidelity:

- `interpret_finding` writes `findings[].statement/explanation/status` — **not `summary`**.
- `model_versions[]` write subfields: `id, composite, params, parent_ids, origin, bound_to`.
- The gate reads only `investigation.yaml` caches (`resolutions[]`, `cycle_feedback[]`, the
  `cycle_proposals[]` block, `cycle_flags`, …) — no `study.yaml` directly; study verdicts
  arrive via the in-memory cycle bundle.
- Phase functions (Evaluate, candidates, diagnosis) are pure — their results are **persisted
  by `persist_cycle`**, which writes `cycle_state.evaluation_snapshot` and the candidate
  rows of `discovery_ledger[]`; the reviewed promotion (`review-findings --promote`) is the
  only writer of a **promoted** `discovery_ledger[]` row.
- `build_seeded_study` / `refine_study` are pure spec builders; the disk writes live in
  `write_child_study` (new child + parent `findings[].seeded_study` stamp) and
  `execute_action` (member registration into `studies[]`).

### 2.5 Layered substrate (reflected in node blurbs)

Layered over the cycle (additive; the core projection stays pure):

- **Generalized evidence providers** (`study/evidence_source.py`, `evidence_compat.py`,
  `evidence_authority.py`) — one authority contract, multiple admissible sources. Evidence
  feeding Evaluate is **not only run-derived**: simulation (measured), lab (reported),
  external dataset (curated), and literature (asserted / directional) are all first-class,
  each carried with an uncertainty. Only a simulation finding with a registered, within-band
  run is auto-VERIFIED; a register-only (literature) study bypasses Execute entirely.
- **Rigor, Evidence & Report Lint** (the `rigor` node) — `study_rigor` scorecards,
  adaptive `classify_rigor_regime` (lite vs full), the `lint_workspace_report` over-claim
  linter, and the typed-estimand guards in `study/estimand.py`.
- **Upgrade decision** (the `upgrade` node, `discover/upgrade_decision.py`) — the gate that
  closes the last hop: nothing may upgrade the model until the verified-evidence ledger
  says so (go / insufficient / no-go, recordable).
- **Five closure states** (`projection/closure_states.py`) — `workflow_complete`,
  `evidence_sufficient`, `model_adequate`, `scientifically_resolved`, `discovery_active`,
  each with a stated reason, so a "closed" investigation can no longer hide an unmet gap.
  Evidence sufficiency is a precondition for resolution.
- **Unified campaign controller** (`run_discovery_campaign`, `discover/campaign.py`) —
  weaves generation and execution into one bounded loop, recording each step as a typed
  `ActionRecord` in a durable `campaign_ledger.jsonl`.
- **Bounded autonomy** (`discover/budget.py`, `_policy.py`, `discover investigate`) — a
  `Budget` (simulation_runs / model_builds / generation_calls), typed stop reasons, an
  optional free-text steering goal, and `investigation.yaml::decision_log[]`.

---

## 3. Information flow — the ring + the write edges

`cycle-spec.json` carries no explicit `edges[]` array; the renderers derive the flow from
two sources:

- **The projection ring** — the nodes in `cycle_order`, drawn stage → stage. This is the
  pure spine (solid, accent): Load → Project → Reconcile → Plan → Design → Build → Inspect →
  Grading → Evaluate → Rigor → Gate → emit → fill → apply → propose → select → seed →
  refine → Execute → Discovery → Upgrade → Explain → Reopen → (back to the substrate).
- **The read / write edges** — each node's `reads[]` and `writes[]` to the four substrate
  artifacts. `read` edges are thin and muted; `write` edges are bold and warn-colored (the
  mutating edges). The seven writers are `grade` → study, `build` → modelversions, `apply`
  → study + investigation, `seed` / `refine` → study, `execute` → runs + investigation +
  modelversions, `discovery` → investigation, `upgrade` → investigation, `reopen` →
  investigation. The one run-data **read** is `grade` ← runs (with `reconcile` also reading
  runs for provenance).

Edge kinds for styling: `flow` (ring), `read`, `write`, `feedback` (the loop-closing hops —
`seed`/`reopen` re-entering at `inputs`).

---

## 4. Layout

A **radial cycle**. The four substrate artifacts sit in a **center column**; the pure
projection ring wraps around them in `cycle_order`; the Hypothesize-seam, Synthesize, and
gate nodes are satellites tethered to their stage. The six public stages color the arcs;
the four services are a legend facet.

```
                        ┌──────────── pure projection ring ────────────┐
                        │   Load → Project → Reconcile → Plan → …       │
   ┌──────────────┐     │                      │                       │
   │ investigation │◀───┤                      ▼                       │
   │ study.yaml    │    │   Execute ◀ Gate ◀ Evaluate / Rigor          │
   │ runs.db       │───▶│      │       │          │                    │
   │ model_versions│    │      │       ├─▶ Hypothesize(emit→fill→apply) │
   └──────────────┘     │      │       └─▶ Synthesize(propose→…→reopen) │
      (substrate,       │      ▼                   │                    │
       center)          │   writes         Discovery / Upgrade / Reopen │
                        └───────────────────────────────────────────────┘
```

**Responsive:** at phone width the ring linearizes into a vertical stack (Load at top,
Reopen at bottom, substrate as a sticky header card); edges become left-rail connectors.
No horizontal scroll; 16px side gutter.

**Node size** encodes nothing; **stage** encodes arc color; a small **corner glyph**
encodes purity (● pure, ◆ mutating) and a **dot** encodes grade (green real / amber
conditional / red thin).

---

## 5. Color system (tokens)

Mirror the PDF palette. Define on `:root`; redefine under the two dark-mode guards.

| token | light | role |
|---|---|---|
| `--ink` | `#1F2937` | text |
| `--muted` | `#64748B` | secondary text, read edges |
| `--accent` | `#2563EB` | flow edges, links, core |
| `--good` | `#15803D` | `real` dot |
| `--warn` | `#B45309` | `conditional` dot, write edges, mutating glyph |
| `--bad` | `#B91C1C` | `thin` dot, blocking frontier kinds |
| stage `question` | `#E0E7FF` | Load, Project, Gate |
| stage `hypothesize` | `#F3E8FF` (seam) | emit / fill / apply |
| stage `model` | `#E0E7FF` | build / inspect |
| stage `experiment` | `#FEF3C7` (measured) | plan / design / grade / **execute** |
| stage `evaluate` | `#F1F5F9` | reconcile / evaluate / rigor |
| stage `synthesize` | `#DCFCE7` (derived) | propose … reopen, discovery, upgrade, explain |
| substrate | `#FFFFFF` / border | the four artifacts |

Provenance chips in panels: **(H)** ink, **(AI)** seam-purple, **(D)** good-green, **(CFG)** muted.

---

## 6. Interaction

1. **Default** — full diagram, nothing selected, legend visible.
2. **Hover node** — tooltip (label + one-line role); incident edges brighten.
3. **Click node** — opens the **detail panel** (right rail on desktop, bottom sheet on
   mobile) with: title, stage + service tags, grade + purity badges, Functions (name →
   `module` as monospace), Skills (`/viva:*` chips), Consumes / Produces, Reads / Writes-to
   (artifact chips that pulse on the diagram), and the blurb. For `apply`, also the
   nine-KINDS table (`extra: "kinds"`). For `gate`, the frontier-kinds table + the five
   closure states (`extra: "gate"`). For `reconcile`, the evidence-sources table (`extra:
   "evidence"`). Non-incident nodes dim to 25%.
4. **Filters** (top bar, multi-select):
   - **Stage**: the six public stages — isolate one arc of the cycle.
   - **Service**: Orchestrator / Reasoner / Strategist / Knowledge Base.
   - **Provenance**: H / AI / D / CFG — dims nodes whose authorship chip doesn't match.
   - **Grade**: real / conditional / thin.
   - **Purity**: pure / mutating (one click to see "what touches disk" — the mutating set).
   - **Writes**: pick an artifact → highlight only the nodes that write it (answers "what
     can change my investigation.yaml?").
5. **Play the cycle** — a transport that walks the ring in `cycle_order`, opening each
   panel ~1.2s, drawing the active edge, then the feedback edge back to the substrate.
   Prev/Next step the public-stage axis matching the open panel.
6. **Deep link** — `#<node-id>` opens that node's panel on load (shareable).
7. **Search** — a box that matches node labels, function names, and skill names; Enter
   selects the first match.

Keyboard: arrow keys move selection along the ring; Esc closes the panel; `/` focuses search.

---

## 7. Content fidelity rules

- Every function name and module path must match the live code (the tables in §2 are the
  verified set as of 0.9.10 HEAD `e02df13`). The canonical copy is `cycle-spec.json`; if the
  engine moves, edit that file and re-run `docs/build_cycle_map.py`, do not hand-patch the
  HTML. `tests/test_cycle_spec_drift.py` fails if a referenced symbol disappears.
- **Do not** describe `detect_discoveries` as live — it is retired; the path is
  `detect_finding_candidates` → `review-findings --promote`.
- **Do not** name the retired stores — use `discovery_ledger[]`, `cycle_proposals[]`,
  `cycle_feedback[]` (not `finding_candidates[]` / `discoveries[]` / `viz_proposals[]` /
  `pending_feedback[]`, etc.).
- **Do not** say changed measured inputs make a snapshot stale — only grader/resolver
  **version** drift does.
- `propose_study` and `visualize` are **queued** at the apply seam, not native-wired.
- The three blocking frontier kinds are exactly `unaddressed_criterion`, `narrative_gap`,
  `open_challenge`.
- Evidence is **not only run-derived** — lab / dataset / literature are first-class
  source-backed evidence; only a registered simulation run is auto-VERIFIED.
- Closure is five explicit states, not a single boolean; `evidence_sufficient` is a
  precondition for `scientifically_resolved`.
- Skill slugs are bare (`harden`, `report`, `tests`, `reason`, `model`, `study`,
  `investigate`, `explore`, `discover`); render them as `/viva:<slug>`. The old
  `/viva:validate` label is retired (its work split across `harden` / `tests` / `report`).
- Keep `/viva:suggest` and `/viva:run` labeled "not part of the cycle."

---

## 8. Build notes

- Single self-contained HTML file; inline SVG for the diagram (no chart lib needed). The
  canonical node/stage/edge data is the `<script type="application/json" id="cycle-spec">`
  block, injected from `cycle-spec.json` by `docs/build_cycle_map.py` (`--check` in CI).
- Title (2–4 words): "Discovery Engine Map". Explanation goes in `<meta name=description>`.
- Works at phone width; both light and dark mode; `body` has an explicit background.
- The visible version label is driven from `cycle-spec.json`'s `version` — do not hardcode
  it. Footer line mirrors the PDF: `discovery-engine 0.9.10 · derive-first · one measured
  input · one LLM seam · the loop closes`.
