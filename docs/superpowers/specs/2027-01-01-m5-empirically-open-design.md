# M5 — Empirically Open: a trace-integrity certifier for discovery runs

Status: DRAFT (awaiting approval)
Date: 2027-01-01
Owner: Eran (maintainer) · author: agent
Blueprint: forward milestone M5 of `Discovery_Engine_Master_Vision_and_Implementation_Blueprint.pdf`

## Intent and the why

The six-increment program (M0–M2) is complete and merged, and the Increment-6
regenerate loop is now live on the campaign and reachable in production through
the `$VIVA_REGENERATE_PLAN_CMD` seam. Everything that machinery proves, though,
it proves on a **sealed** benchmark: `benchmark/scenario.py` builds a
`GroundTruth` that names the `concealed_mechanism`, `true_value`,
`correct_composite`, and a `decoy_mechanism`, and every scorer
(`recovery_metrics`, `regenerate_metrics`) earns a pass by checking the engine
*recovered the planted answer* (`concealed in artifacts`). That is, by
construction, **empirically closed**: the harness knows the answer.

M5 "Empirically open" is the inverse: the engine must operate a case where **no
ground-truth answer is available to the scorer**, and success is judged by
**procedural integrity and traceability** rather than by matching a planted
mechanism. This is the only honest success metric on an open case — you cannot
score correctness without an answer key, so you score *trustworthiness*: did the
engine commit a conclusion backed by a complete, sound provenance chain, or did
it *abstain honestly* when nothing discriminated?

This directly operationalizes the blueprint's north-star release-review
question — "can a scientist select any accepted discovery and trace it back
through exact observations, conditions, predictions, model versions and
competing hypotheses to the originating question, and inspect the next question
it generated?" — as an automated certifier, and makes the negative bound
("abstain when evidence can't discriminate") an externally checkable property.

## Goals

1. A pure, reusable **certifier** that, given one regenerate-cycle record
   (`regenerate_model`'s output, or the campaign's recorded `regenerate` action),
   decides whether it is a *trustworthy* outcome — **without ever reading the
   sealed ground truth** — and returns a typed report naming which integrity
   properties held or failed.
2. An **open-case benchmark track** (`benchmark --open`) that drives the existing
   live regenerate loop on the existing scenario **with the answer key withheld
   from scoring**, in two cases: a discriminating case (engine should commit a
   *sound* conclusion) and a negative control (engine should *abstain honestly*).
3. The certifier is reusable by the **live campaign**, not benchmark-only — it
   certifies an engine invariant ("a committed discovery is fully traceable;
   an abstention is honest"), so it is a strengthened guarantee, not scaffolding.

## Non-goals

- Not scoring *correctness* of the mechanism on an open case (impossible without
  an answer key; that is exactly what M5 rejects).
- Not sourcing real empirical data or a real simulator (approaches B and C below)
  — those are future *input sources* that feed this same certifier; this project
  builds the certifier and proves it on a withheld-answer case.
- No new frontier kind, YAML field, or CLI verb beyond a benchmark mode flag; no
  new scoring path inside the engine (the certifier *reads* existing judgements).
- Not changing the regenerate *judgement* logic (the evidence spine, the
  assessment kernel, `evaluate_held_out`, `synthesize`). **One additive change to
  the campaign is in scope and is in fact the core of M5:** `run_discovery_campaign`
  currently computes each cycle's full `regenerate_model` record and *discards* it,
  persisting only bare hypothesis names on the `regenerate` action. Since the
  north-star ("trace any accepted discovery") is literally unsatisfiable while the
  chain is thrown away, surfacing that already-computed record on the campaign's
  in-memory result is additive, strengthens the traceability invariant (guardrail-
  positive), and is required for the certifier to certify a live discovery. This is
  NOT a new YAML field, a durable-ledger change, or new judgement logic.

## Anti-goals (what would make this a failure even if it technically works)

- A certifier that passes by secretly consulting the ground truth (e.g. importing
  `GroundTruth`, reading `concealed_mechanism`/`true_value`). That would re-seal
  the case and defeat the milestone. The certifier module must not import or
  receive the ground truth at all.
- A certifier that rubber-stamps — passes a committed conclusion with a broken or
  missing link in its chain, or passes a *silent* abstention (one that closed the
  question without a successor or an honest reason). It must *fail* those.
- A certifier that only works on the synthetic record shape and can't be pointed
  at a live-campaign `regenerate` action record.

## Constraints

- **Guardrail (every PR):** reduce representations or strengthen an invariant;
  build on existing components; no rewrite; no new sim framework; LLM/UI stay
  providers. This project adds one invariant certifier + one benchmark mode.
- **Worktree discipline:** all work in `discovery-engine--m5-open` off clean
  `origin/main`; the canonical checkout is contaminated and read-only.
- **No AI attribution** in commits/PRs. Draft-first PRs, one small step per PR,
  never merge without an explicit instruction.
- **CI is `facade` + `test` only**; the `unum`/`nose` site-packages shadow breaks
  ~13 test files' *local* collection — CI's clean env is the authority.
- The certifier must read **only** the regenerate record's public fields
  (documented below), never a config name, band value, or ground-truth field.

## Approaches considered

- **A — Trace-integrity certifier + open-case track (CHOSEN).** Add a pure
  `certify_discovery_provenance(record) -> Certificate` in `phases/`, and a
  `benchmark --open` track that drives the existing regenerate loop on the
  existing scenario with the `GroundTruth` withheld from scoring, passing iff the
  certifier certifies (commit ⇒ sound chain) and (no-discrimination ⇒ honest
  abstention). Guardrail-clean; the honest metric for an open case; foundation for
  B and C.
- **B — Real-simulator oracle.** Point `$VIVA_REGENERATE_PLAN_CMD` at a real
  workbench composite so observations come from genuine dynamics. Rejected as the
  *first* step: heavier (workbench round-trip), and conflates "real data" with
  "open answer" — a real simulator's answer is often still known, so it is not
  purely open, and without the certifier it has no rigorous pass/fail. Becomes a
  future input source for A's certifier.
- **C — Held-out empirical dataset.** Feed real measured observations with no
  known mechanism. Most scientifically real, by far the heaviest, needs domain
  framing from the maintainer; drifts into a research project rather than an
  engine milestone. Future input source for A's certifier.

**Chosen: A.** Rationale in Intent + Approaches above. The maintainer delegated
the reading and the build approach; A is the author's call, recorded here.

## The design (how)

### 1. The certifier — `discovery_engine/phases/open_integrity.py` (new, pure)

A new pure module, no I/O, no ground truth. One public entry point:

```
certify_discovery_provenance(record: dict) -> Certificate
```

`record` is a `regenerate_model` output (the full
`{status, stage, realization, selection, observation, evaluation, synthesis}`).
The campaign's persisted `regenerate` *action* record is deliberately NOT the
input: it keeps only `execution_status` + bare hypothesis names, which is enough
for the abstained-honest branch but not the committed-sound branch. The real
records reach the certifier via the campaign result's new `regenerate_records`
(design §1b). `Certificate` is a frozen dataclass:

```
Certificate(
    outcome: str,          # "committed_sound" | "abstained_honest" | "untrustworthy"
    committed: bool,       # a scoped conclusion was committed this cycle
    properties: dict,      # {property_name: bool} — every check, for transparency
    failures: tuple,       # names of the properties that failed (empty ⇒ trustworthy)
)
```

The certifier branches on whether the cycle **committed** (`status == "complete"`
and `synthesis.committed` non-empty):

**Committed ⇒ certify the chain is SOUND (all must hold):**

- `realized` — `realization.status == "realized"`, `realization.version` advanced,
  and the candidate's own executed prediction is present
  (`realization.predictions` non-empty, each carrying a content-addressed `P:` id).
- `discriminated` — `selection.selected is True`, a `condition` chosen, a control
  arm present (`selection.control`), and the evaluation's `comparison` is a
  decisive `favored` (not a tie/inconclusive/anomaly).
- `precommitted_held_out` — `evaluation.integrity_ok is True` (no post-hoc
  prediction edit) is the primary, load-bearing guarantee. Additionally, **if** the
  observation carries a condition ref, it must equal the selected condition
  (`selection.condition`). The benchmark `observe` seam today returns an observation
  with no condition field, so to make this check bite rather than vacuously pass, the
  benchmark seam is enriched to **stamp the observed condition** onto the observation
  (additive; see §2). A live caller whose observations already carry a condition get
  the check for free. This is not rubber-stamping: `integrity_ok` alone already
  refuses post-hoc edits; the condition match is the extra belt.
- `scoped_conclusion` — every `synthesis.committed[]` entry has
  `scope == "held_out"`, a non-empty `assessment` (`A:` id), and a
  `model_version`; and each such `assessment` id appears in
  `evaluation.assessments` (no dangling conclusion).
- `successor_or_clean` — if `synthesis.residual_persists`, a
  `successor_question` is present and its `motivating_evidence_refs` reference a
  committed/residual `assessment` id (the loop stays open with a derived next
  question); if no residual persists, no successor is required (clean resolution).

`outcome = "committed_sound"` iff all hold; else `"untrustworthy"` with the failed
property names in `failures`.

**Did NOT commit ⇒ certify the abstention is HONEST (all must hold):**

- `nothing_committed` — `synthesis.committed == []` (or `synthesis is None` for an
  early stop).
- `typed_reason` — the abstention carries a real typed cause, exactly one of:
  `stage == "select"` / `status == "no_experiment"` (nothing discriminated),
  `synthesis.false_resolution_guarded is True` (integrity refused a commit), or an
  early `status in {"invalid", "smoke_failed"}` (unrealizable/didn't run). Never a
  silent empty.
- `stays_open` — where a residual persists the cycle still derives a
  `successor_question` (does not falsely close). For a pure no-experiment stop this
  is vacuously satisfied (nothing ran to leave a residual).

`outcome = "abstained_honest"` iff all hold; else `"untrustworthy"`.

The certifier **never** reads a mechanism name, band value, or any `GroundTruth`
field. It is the north-star question, executable.

### 1b. Surface the cycle record on the campaign result (the one campaign change)

In `discover/campaign.py`, `_run_regenerate_plan` computes each job's full
`regenerate_model` output `out` and currently keeps only an `int` count + a bare-
names `regenerate` ActionRecord. Change it **additively** to also collect each
`out` and have `run_discovery_campaign` expose them on its returned result dict:

```
result["regenerate_records"]  # list[dict] — the per-cycle regenerate_model outputs, in order
```

Default empty (no regenerate_plan ⇒ `[]`, byte-identical to today for every existing
caller). This is in-memory only — the durable `campaign_ledger.jsonl` /
`commit_ledger.jsonl` and the `regenerate` ActionRecord are **unchanged**, so no
ledger bloat and no new persisted field. What the certifier certifies is exactly the
record the live loop computed. (Persisting the record to the ledger, and attaching a
`certificate` per cycle, are deferred follow-ups — see §5 / PR slicing.)

### 2. Open-case scenario — withhold the answer key

No new scenario file, and the scenario's *scientific content* (ground truth,
bands, hypotheses, composites) is reused exactly via
`benchmark/scenario.build_scenario` and
`benchmark/regenerate_scenario.benchmark_regenerate_plan`. Two additive touches to
the benchmark *plumbing* (not the scientific content) are in scope:

1. The `observe` seam in `regenerate_scenario` stamps the observed condition name
   onto the observation dict it returns (a `condition`/`condition_ref` field). This
   is inert for the regenerate track (its scorer reads only `artifacts`) and makes
   the certifier's `precommitted_held_out` condition-match check meaningful (§1).
2. A thin `benchmark/open_run.py` drives the live campaign and reads the records:

```
run_open_benchmark(scenario, *, discriminating=True) -> list[dict]
    # identical drive to run_regenerate_benchmark: live campaign, Budget(simulation_runs=0),
    # max_iterations=1, regenerate_plan = benchmark_regenerate_plan(scenario, discriminating=...)
    # returns result["regenerate_records"] — the regenerate_model outputs the certifier scores
```

The open track does **not** pass `ground_truth` anywhere. If `run_open_benchmark`
would be a trivial one-liner over `run_regenerate_benchmark` + `["regenerate_records"]`,
the builder may inline it.

### 3. Scoring the open track — `benchmark/open_metrics.py` (new, pure)

```
OpenIntegrityMetrics(certified: bool, outcome: str, failures: tuple, ran: bool)
score_open(records: list[dict]) -> OpenIntegrityMetrics
```

`score_open` takes the `regenerate_records` list (§1b), certifies the cycle record
(the single regenerate cycle in the one-iteration benchmark) via
`certify_discovery_provenance`, and reports. **It takes no `ground_truth`
argument** — that signature difference is the whole point and is asserted in a
test. A config is certified when: discriminating ⇒ `outcome == "committed_sound"`;
negative control ⇒ `outcome == "abstained_honest"`. `ran` is `bool(records)`.

### 4. Report matrix + CLI — mirror the regenerate track

- `benchmark/report.py`: add `OPEN_CONFIGS = {"discriminating": True,
  "negative_control": False}`, `run_open_matrix(*, tmp_path_factory)` (fresh
  scenario per config → `run_open_benchmark` → `score_open`), and
  `render_open_matrix(matrix)` (mirrors `render_regenerate_matrix`).
- `discover/cli.py`: add a `--open` flag to the `benchmark` parser; route the
  manifest and bundled paths to `run_open_matrix` / `render_open_matrix`, exactly
  as `--regenerate` was wired. No new subcommand.

### 5. Live reuse (engine invariant, not benchmark-only)

`certify_discovery_provenance` lives in `phases/` and is import-safe for the
campaign. This project does **not** wire it into the live loop (that is a
follow-up, gated like all high-impact wiring), but placing it in `phases/` and
giving it the campaign-action record shape is deliberate: M5 ships an engine
invariant that the benchmark is merely the first caller of. A follow-up can have
`run_discovery_campaign` attach a per-cycle `certificate` to its result.

## Tests (the acceptance)

New, each verified to fail before its fix and pass after, CI clean env authoritative:

- `tests/test_open_integrity.py` — pure certifier:
  - a hand-built *sound committed* record ⇒ `committed_sound`, no failures;
  - each single broken link (missing `P:` id; `integrity_ok False`; tie comparison;
    dangling `assessment` id; residual persists but no successor) ⇒ `untrustworthy`
    with exactly that property in `failures`;
  - a *no_experiment* record ⇒ `abstained_honest`;
  - a *silent empty* (committed == [] with no typed reason and a live residual) ⇒
    `untrustworthy`;
  - **guard test:** the module source imports no `GroundTruth`/`scenario` symbol
    (static assert), and `certify_discovery_provenance` accepts no ground-truth arg.
- `tests/test_campaign_regenerate_records.py` (PR 2) — a campaign run with a
  regenerate_plan exposes `result["regenerate_records"]` as the full per-cycle
  records; a run with no regenerate_plan returns `[]` (byte-identical contract).
- `tests/benchmark/test_open_matrix.py` (PR 3) — end-to-end over the live campaign:
  - `discriminating` ⇒ `certified True`, `outcome == "committed_sound"`;
  - `negative_control` ⇒ `certified True`, `outcome == "abstained_honest"`;
  - `score_open`'s signature takes no `ground_truth` (introspection assert);
  - CLI `benchmark --open --json` writes nothing under cwd (mirrors the existing
    regenerate CLI test).

## What's left to the builder

- Exact `P:`/`A:` id field names: confirmed by the builder-check — predictions
  carry `ref`, assessments carry `id`, and `comparison` ∈
  `favored`/`indistinguishable`/`anomaly`/`inconclusive` (no literal `"tie"`). Wire
  the certifier's decisive-comparison check to `favored`.
- Whether `run_open_benchmark` is a thin helper or inlined (drop if a one-liner).
- Naming: `open_integrity.py` / `open_metrics.py` / `open_run.py` are proposed;
  adjust to repo conventions if a better fit exists.

## PR slicing (draft-first, one small step each)

1. **`phases/open_integrity.py`** — the pure certifier + `tests/test_open_integrity.py`.
   Self-contained; no campaign/benchmark dependency (unit-tested on hand-built records).
2. **Campaign surfacing** — `run_discovery_campaign` result gains `regenerate_records`
   (§1b), + a test that a regenerate cycle now exposes its full record (and that a
   no-regenerate run still returns `[]`, byte-identical).
3. **Open benchmark track** — `observe`-seam condition stamp (§2), `benchmark/open_run.py`
   + `open_metrics.py`, `report.py` matrix, CLI `--open`, `tests/benchmark/test_open_matrix.py`.
4. **Deferred / separate** — persist the record to the ledger and attach a per-cycle
   `certificate` to the campaign result (high-impact live wiring; gated, not in this project).
