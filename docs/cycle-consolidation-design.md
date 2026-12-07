# Cycle closed-loop consolidation — design (slice ②)

> **Status: SHIPPED.** All three collapses below have landed and are the authoritative
> on-disk shape: `discovery_ledger[]`, `cycle_proposals[]`, and `cycle_feedback[]` are the
> sole sources of truth (see `discover/{discovery_ledger,cycle_proposals,cycle_feedback}.py`,
> each with a `*_view` accessor), wired through `projection/engine.py`, `closure_states.py`,
> `phases/{evaluation,model_revision}.py`, and the schema. The legacy per-array fields
> (`finding_candidates[]`/`discoveries[]`/`review_decisions[]`, the four `*_proposals[]`/
> `capability_gaps[]`, `pending_feedback[]`/`applied_feedback[]`) are read only as one-time
> migration input. The text below is the historical design rationale; treat its
> future-tense/"ship last"/"not complete until…" framing as the original plan, not current
> status.

Part ② of the cycle-grounded field optimization. Collapses the closed-loop **array
sprawl** into a few typed containers, reducing the duplicated frontier logic the
`discover→investigate` loop carries. **Grounded in a read of the actual loop + frontier
code** (`projection/engine.py`, `discover/cycle.py`, `actions.py`, `feedback/compiler.py`).

This is deliberately a *design-first* slice: these arrays are the engine's core cycle
state, written and read across multiple subsystems (and in one case by **external**
tooling), so each collapse ships **back-compat-first** (read both shapes, migrate writers,
cut the old shape last) with the full not-slow suite green at each step.

---

## The three collapses

### ② -1 `cycle_feedback[]` ← `pending_feedback` + `applied_feedback`
One staged-feedback queue, each entry carrying its own applied flag, replacing the
separate `applied_feedback` marker list.

- **New shape:** `cycle_feedback[]{ id, actions, feedback, applied: {at} | null }`
- **Frontier reader** (`engine.py:407-416`): today emits a `pending_feedback` item (prio 59,
  op `reopen`) for each `pending_feedback` whose id is **not** in the `applied_feedback`
  id-set. New: emit for each `cycle_feedback` entry whose `applied` is null.
- **Applier** (`cycle.py:1077-1096`): today reads `pending_feedback` to find the entry,
  applies via `reconcile_and_reopen`, then **appends** `{feedback,at}` to `applied_feedback`
  on disk (idempotency). New: set `applied={at}` on the matching `cycle_feedback` entry.
- **⚠ External stager:** `pending_feedback` is **never written inside `discovery_engine/`** —
  it appears only as *reads*. It is staged by tooling outside the engine (the ingest path /
  workbench / human-authored YAML). *(Shipped: the authoring target is now `cycle_feedback[]`
  itself — an authored input slot carrying each entry's own `applied: {at}` flag; the engine
  still reads the legacy shape as one-time migration input for un-migrated instances.)*

### ② -2 `cycle_proposals[]{kind}` ← `viz_proposals` + `capability_gaps` + `model_acquisition_proposals` + `revision_proposals`
Four review-tier proposal arrays that already share `{id, status, source, suggested,
history, built}` and the **identical** "disk-status-wins, emit-only-if-`proposed`" frontier
pattern — repeated four times (`engine.py:258, 318, 328, 361`). `capability_gaps.py` literally
documents that it *"mirrors viz_proposals exactly."*

- **New shape:** `cycle_proposals[]{ kind: viz|capability|model_acquisition|revision, id,
  status, source, suggested, history, built, <kind-extras> }` where kind-extras preserve each
  type's specific fields: `capability`.{mechanism, resolution_route, accept}, `viz`.{sharpens,
  derivable}, `revision`.{inadequacy, affected_model_version}, `model_acquisition`.{…}.
- **Writers:** `cycle.py:472 (revision)`, `:482 (viz)`, `:494 (capability)`,
  `actions.py:262 (model_acquisition)` — each tags `kind` and appends to `cycle_proposals`.
- **Frontier reader:** the four per-kind blocks collapse to **one** loop over
  `cycle_proposals` that branches on `kind` only where behavior genuinely differs
  (`capability` has the `needs_author`/`failed` resurfacing; `viz` the `built` close). The
  shared "disk-status-wins + emit-if-proposed" becomes one code path.
- **Biggest win, biggest blast radius** — closes most of the duplicated frontier logic but
  touches the most readers/writers + the `resolution_route` typing. Ship last.

### ② -3 `discovery_ledger[]` ← `finding_candidates` → `review_decisions` → `discoveries`
One verdict-flip lifecycle currently split across three arrays (detect → decide → record).

- **New shape:** `discovery_ledger[]{ id, phase: candidate|decided|discovery, assessment,
  requires, scope, novelty, counterevidence, evidence_refs, fingerprint, consequence, decision }`
  — a single row that advances through phases.
- **Writers/readers:** `cycle.py:534 detect_finding_candidates` (write candidate),
  `actions.py:176 promote` + `:226/:227 review_findings` (advance to decided/discovery),
  `closure_states.py:118 active_discoveries` (read candidates), `benchmark/gates.py:33,36`
  (read discoveries + decisions — the **only** reader of `review_decisions`, so it barely
  earns its own array).
- Medium blast radius; `review_decisions` is nearly inert, which makes this collapse low-risk.

---

## Phased back-compat plan (per collapse)

1. **Add the new shape to the schema** (`investigation-extensions.schema.json`), keep the old
   blocks defined (deprecated) — additive, instances still validate.
2. **Readers read both** — the frontier/closure read the new container, falling back to the
   union of the old arrays. Non-breaking: old instances keep working.
3. **Writers write the new shape** (and, during transition, mirror to the old for one release
   so a reader that wasn't migrated still sees it).
4. **External stagers migrate** (the `cycle_feedback` case) — coordinate with whatever writes
   `pending_feedback`.
5. **One-shot instance migration** (viva-genesis + any workspace) via a `discover migrate-*`
   helper, then **cut the old arrays** from readers/writers/schema.

Order: **②-3 (low risk, review_decisions nearly inert) → ②-1 (small, but gated on the external
stager) → ②-2 (biggest win, biggest radius, ship last).**

## Test plan
- Each step runs the full not-slow suite green (the frontier + apply are covered by
  `test_discovery_*`, `test_feedback_compiler`, `test_closure_*`, `benchmark/gates`).
- Add a back-compat test per collapse: an old-shape instance and a new-shape instance must
  produce the **identical frontier** (byte-for-byte on the `{priority,op,kind,target}` list).
- Golden-check the crank output on eukaryogenesis before/after each step is unchanged.

## Risks / open calls
- **The external `pending_feedback` stager** must be located + migrated, or ②-1 can only land
  its reader half. Find it before starting ②-1.
- `resolution_route` (capability) and `affected_model_version` (revision) are kind-specific
  required fields — the unified `cycle_proposals` validator must branch on `kind`, not flatten.
- Keep `resolutions`, `cycle_flags`, `reconciliation_log`, `model_versions` **first-class**
  (the audit: they are not proposal queues and do not collapse).
