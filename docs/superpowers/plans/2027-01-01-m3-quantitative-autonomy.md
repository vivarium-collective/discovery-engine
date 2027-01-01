# M3 Quantitative-Autonomy (A1) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give the campaign loop a pure, ground-truth-free evidence-sufficiency rule that stops it early when every pursued claim is decisively settled (sparing budget) and labels the tie-halt an honest abstention.

**Architecture:** A pure `phases/evidence_sufficiency.py` (a `Sufficiency` dataclass + `assess_sufficiency`) decides from normalized decisiveness (`nearest_fail / tolerance`, rival-gated). `assess_against_observation` surfaces the favored prediction's band half-width as `comparison["tolerance"]`. `run_campaign` consults the rule as a new per-iteration early exit (`evidence_sufficient`) before the not-progressed block, and labels the existing tie-halt. A `benchmark --autonomy` track proves early-stop / abstain / keep-going, mirroring the M5 `--open` track.

**Tech Stack:** Python 3.12, pytest. Pure/AI-free modules in the style of `phases/open_integrity.py` and `phases/experiment_budget.py`.

**Spec:** `docs/superpowers/specs/2027-01-01-m3-quantitative-autonomy-design.md`

## Global Constraints

- Reduce representations or strengthen an invariant; **no new frontier kind, no duplicated YAML field, no new CLI verb** (the `--autonomy` benchmark flag mirrors the existing `--regenerate` / `--open` flags — same shape, not a new verb).
- The new `phases/evidence_sufficiency.py` is **pure and AI-free**: no ground truth, no `ground_truth` symbol, no LLM, no I/O.
- **Never change the commit path.** The rule only affects *when the loop stops spending* and *how an existing halt is labeled* — never which verdict is committed, never a run skipped that would run today when the rule is `undetermined`.
- Prose in any authored string is sentence-case, no ALL-CAPS emphasis.
- Work in the worktree `/Users/eranagmon/code/discovery-engine--m3-autonomy` (branch `feat/m3-quantitative-autonomy`, off `origin/main` `ceb8032`). Editable install points at the canonical checkout — run tests with `PYTHONPATH="$PWD"` prepended and verify `python -c "import discovery_engine; print(discovery_engine.__file__)"` resolves into the worktree. Local collection of ~13 unrelated test files is broken by a `nose` site-packages shadow; CI's clean env is authoritative for those. Run targeted suites.

## Review Focus

1. **`sufficient` leaking from a non-decisive comparison** — it must be unreachable from `indistinguishable`, from an uncontested `favored` (`separation == inf`, no failed rival), and from a `favored` below the bar. *Test: Task 1, the three anti-goal regressions.*
2. **The early exit must fire while the loop is still progressing**, not only in the not-progressed block — else it is a relabel, not a budget-sparing stop. *Test: Task 3, `test_stops_evidence_sufficient_while_progressing`.*
3. **Inertness when signals are absent** — `undetermined` ⇒ byte-identical loop behaviour, no run skipped. *Test: Task 3, `test_undetermined_is_byte_identical`.*
4. **Conservative aggregation** — one undecided open target keeps the loop going. *Test: Task 1, `test_one_undecided_target_blocks_sufficient`.*
5. **Decisiveness is normalized and dimensionless** (`nearest_fail / tolerance`), meaningful across observables in different units. *Test: Task 2, `test_tolerance_is_favored_band_half_width`; Task 1, `test_decisiveness_is_normalized`.*
6. **The rule never changes a committed verdict** — only stop timing / halt label. *Test: Task 3, `test_commit_path_unchanged`.*

---

## File Structure

- **Create** `discovery_engine/phases/evidence_sufficiency.py` — the pure rule (Task 1).
- **Modify** `discovery_engine/phases/assessment_view.py` — `assess_against_observation` attaches `tolerance` to the comparison; a `_band_half_width` helper (Task 2).
- **Modify** `discovery_engine/discover/campaign.py` — the early exit + abstain label + recorded sufficiency (Task 3).
- **Create** `discovery_engine/benchmark/autonomy_metrics.py`, `discovery_engine/benchmark/autonomy_run.py`; **modify** `discovery_engine/benchmark/report.py`, `discovery_engine/discover/cli.py` — the `--autonomy` track (Task 4).
- Tests: `tests/test_evidence_sufficiency.py`, `tests/test_assessment_view_tolerance.py`, `tests/test_campaign_evidence_sufficient_stop.py`, `tests/benchmark/test_autonomy_matrix.py`.

---

### Task 1: The pure evidence-sufficiency rule

**Files:**
- Create: `discovery_engine/phases/evidence_sufficiency.py`
- Test: `tests/test_evidence_sufficiency.py`

**Interfaces:**
- Produces:
  - `DECISIONS = {"sufficient", "insufficient_get_more", "insufficient_abstain", "undetermined"}`
  - `@dataclass(frozen=True) class Sufficiency: decision: str; decisiveness: float | None; n_targets: int; reason: str`
  - `assess_sufficiency(comparisons: list, *, min_decisive: float, no_moves_left: bool = False) -> Sufficiency`
  - `MIN_DECISIVE_DEFAULT = 3.0` (module constant; the default decisive bar, in tolerances).
- Consumes: plain `compare_alternatives`-shaped dicts — `{outcome, favored, separation?, tolerance?, ...}`. No imports from the loop.

**Decision semantics (fixed precedence, first match wins), over the list of pursued comparisons:**
- Per-comparison **decisiveness** is defined only when `outcome == "favored"`, `separation` is a finite number (not `inf`/missing — that is the uncontested no-rival case), and `tolerance` is a positive number: then `decisiveness = separation / tolerance`. Otherwise the comparison has no decisiveness.
- `undetermined` — `comparisons` empty, OR any pursued comparison is neither a clean `indistinguishable` tie nor has a computable decisiveness (missing tolerance, uncontested `inf`, or a non-favored/non-tie outcome like `anomaly`/`inconclusive`).
- `insufficient_abstain` — `no_moves_left` is true AND ≥1 pursued comparison is a clean `indistinguishable` tie.
- `sufficient` — **every** pursued comparison has a computable decisiveness `>= min_decisive`.
- `insufficient_get_more` — otherwise.
- `Sufficiency.decisiveness` = the **minimum** per-comparison decisiveness across targets when all are computable, else `None`. `n_targets = len(comparisons)`.

- [ ] **Step 1: Write the failing tests** in `tests/test_evidence_sufficiency.py`:

```python
FAV = lambda sep, tol=1.0: {"outcome": "favored", "favored": "P:x", "separation": sep, "tolerance": tol}
TIE = {"outcome": "indistinguishable", "favored": None}

def test_sufficient_when_all_targets_decisive():
    s = assess_sufficiency([FAV(6.0, 2.0)], min_decisive=3.0)   # 6/2 = 3.0
    assert s.decision == "sufficient" and s.decisiveness == 3.0

def test_below_bar_is_get_more():
    assert assess_sufficiency([FAV(2.0, 2.0)], min_decisive=3.0).decision == "insufficient_get_more"

def test_indistinguishable_never_sufficient():     # anti-goal (a)
    assert assess_sufficiency([TIE], min_decisive=3.0).decision != "sufficient"

def test_uncontested_inf_never_sufficient():       # anti-goal (b)
    import math
    assert assess_sufficiency([FAV(math.inf, 2.0)], min_decisive=3.0).decision == "undetermined"

def test_missing_tolerance_is_undetermined():
    assert assess_sufficiency([{"outcome": "favored", "separation": 9.0}], min_decisive=3.0).decision == "undetermined"

def test_one_undecided_target_blocks_sufficient():   # conservative aggregation
    assert assess_sufficiency([FAV(9.0, 2.0), FAV(1.0, 2.0)], min_decisive=3.0).decision == "insufficient_get_more"

def test_abstain_only_with_no_moves_left():
    assert assess_sufficiency([TIE], min_decisive=3.0, no_moves_left=True).decision == "insufficient_abstain"
    assert assess_sufficiency([TIE], min_decisive=3.0, no_moves_left=False).decision == "insufficient_get_more"

def test_empty_is_undetermined():
    assert assess_sufficiency([], min_decisive=3.0).decision == "undetermined"

def test_decisiveness_is_normalized():
    # same separation, different tolerance -> different decisiveness
    assert assess_sufficiency([FAV(6.0, 1.0)], min_decisive=3.0).decisiveness == 6.0
```

- [ ] **Step 2: Run the tests, verify they fail** — `PYTHONPATH="$PWD" pytest tests/test_evidence_sufficiency.py -q` → FAIL (module missing).
- [ ] **Step 3: Implement** `evidence_sufficiency.py` to the semantics above. Pure; a module docstring noting it consults no ground truth (like `open_integrity.py`).
- [ ] **Step 4: Run the tests, verify they pass.**
- [ ] **Step 5: Commit** — `feat(m3): pure evidence-sufficiency rule (normalized, rival-gated)`.

---

### Task 2: Surface the favored band's tolerance onto the comparison

**Files:**
- Modify: `discovery_engine/phases/assessment_view.py` (`assess_against_observation`; new `_band_half_width`)
- Test: `tests/test_assessment_view_tolerance.py`

**Interfaces:**
- Consumes: `compare_alternatives` output + the `predictions` list already in `assess_against_observation`, and `_expected_band` (already imported path `phases.hypotheses`).
- Produces: every `comparison` dict whose `outcome == "favored"` carries `tolerance: float` — the half-width of the **favored** prediction's expected band — when computable; absent otherwise. (Purely additive; no other field changes.)

**`_band_half_width(band: dict | None) -> float | None`:** `(high - low) / 2` for `{low, high}`; the value for `{tolerance}`/`{epsilon}`; `None` for a bare `{threshold}`/`{value}`/operator band (no natural half-width → tolerance unresolvable → the rule stays `undetermined`, which is safe).

- [ ] **Step 1: Write the failing tests** in `tests/test_assessment_view_tolerance.py`: build two hypotheses predicting the same observable with `expected: {low, high}` bands placed so one is supported and one fails, plus a matching observation; call `assess_against_observation(predictions, observation)`; assert the returned `comparison["outcome"] == "favored"` and `comparison["tolerance"] == (high - low) / 2` of the favored prediction. A second test: a favored comparison whose favored band is a bare `{threshold}` has **no** `tolerance` key. A third: `_band_half_width({"low": 0.0, "high": 0.4}) == 0.2` and `_band_half_width({"threshold": 5}) is None`.
- [ ] **Step 2: Run the tests, verify they fail** — `PYTHONPATH="$PWD" pytest tests/test_assessment_view_tolerance.py -q` → FAIL.
- [ ] **Step 3: Implement** — add `_band_half_width`; in `assess_against_observation`, after computing `comparison`, when `outcome == "favored"` find the favored prediction (its `ref`/`id` equals `comparison["favored"]`), compute its band half-width via `_expected_band` + `_band_half_width`, and set `comparison["tolerance"]` when not `None`. Do not mutate any other case.
- [ ] **Step 4: Run the tests, verify they pass**, and run `tests/test_assessment_view*.py` / any existing assessment-view suite to confirm no regression.
- [ ] **Step 5: Commit** — `feat(m3): surface favored band tolerance onto the comparison`.

---

### Task 3: Wire the rule into the campaign loop

**Files:**
- Modify: `discovery_engine/discover/campaign.py` (`run_campaign`)
- Test: `tests/test_campaign_evidence_sufficient_stop.py`

**Interfaces:**
- Consumes: Task 1 `assess_sufficiency` / `Sufficiency`; Task 2's `comparison["tolerance"]`; the loop's existing `cyc["assessment_view"]["by_observation"][*]["comparison"]`.
- Produces:
  - A new `stop_reason` value `"evidence_sufficient"` (documented in the `run_campaign` docstring's stop-reason list).
  - A reusable fixture helper in the test module, `build_autonomy_scenario(tmp_path, variant)` with `variant in {"decisive", "null", "borderline"}`, that Task 4 imports — it returns a `Scenario`/inputs whose graded cycle yields, respectively, a decisive favored comparison, a clean tie, and a below-bar favored comparison. (If an existing benchmark/regenerate scenario builder can be parameterized to these three, reuse it rather than authoring a new one — a Ruling either way.)
- **Pursued-comparison selector:** the comparisons for observations tied to the investigation's **open** acceptance criteria (not yet resolved). The builder names the exact field it reads from the cycle/inv_spec to decide "open"; if the simplest correct selector is "all `by_observation` comparisons with a computable decisiveness or a clean tie", use that and record a Ruling — the conservative aggregation makes over-inclusion safe (an extra undecided target only *delays* `sufficient`, never causes a premature stop).
- **Placement:** compute `suff = assess_sufficiency(pursued, min_decisive=MIN_DECISIVE_DEFAULT)` each iteration **after** `_advance_and_record`, **before** the `if not progressed:` block; on `suff.decision == "sufficient"` set `stop_reason = "evidence_sufficient"` and `break`. Inside the existing not-progressed branch (where `no_informative_experiment` is set), call `assess_sufficiency(pursued, min_decisive=MIN_DECISIVE_DEFAULT, no_moves_left=True)` and, on `insufficient_abstain`, tag the recorded stop (an additive key on the persisted sufficiency / a `detail` on the action — the plan fixes the name as `abstained: True`). Record the per-iteration `Sufficiency` on the cycle state additively (like `regenerate_records`).

- [ ] **Step 1: Write the failing tests** in `tests/test_campaign_evidence_sufficient_stop.py`:
  - `test_stops_evidence_sufficient_while_progressing`: run `run_campaign` on `build_autonomy_scenario(tmp, "decisive")` with a generous `Budget`; assert `result["stop_reason"] == "evidence_sufficient"` and `result["runs"] < <cap>` (it did not exhaust the budget).
  - `test_borderline_does_not_early_stop`: on `"borderline"`, assert `result["stop_reason"] != "evidence_sufficient"`.
  - `test_tie_halt_is_abstain_labeled`: on `"null"`, assert the recorded stop carries the abstain tag.
  - `test_undetermined_is_byte_identical`: a scenario with no computable comparisons yields the **same** `stop_reason` and `runs` as a run with the rule force-disabled (parameterize via an env/kwarg the test sets, or compare against the pre-existing expected stop) — proving inertness.
  - `test_commit_path_unchanged`: the set of committed verdicts/actions on the decisive scenario is identical with and without the early stop having fired earlier (the same claims commit; only timing differs).
- [ ] **Step 2: Run the tests, verify they fail.**
- [ ] **Step 3: Implement** the selector, the early exit, the abstain label, and the additive cycle record. Keep every change guarded so `undetermined` leaves the existing control flow exactly as-is.
- [ ] **Step 4: Run the tests, verify they pass**; run `tests/test_campaign*.py` (the campaign suite) to confirm no regression in the existing stop reasons.
- [ ] **Step 5: Commit** — `feat(m3): evidence_sufficient early-stop + honest abstain label in the loop`.

---

### Task 4: The `benchmark --autonomy` track

**Files:**
- Create: `discovery_engine/benchmark/autonomy_metrics.py`, `discovery_engine/benchmark/autonomy_run.py`
- Modify: `discovery_engine/benchmark/report.py`, `discovery_engine/discover/cli.py`
- Test: `tests/benchmark/test_autonomy_matrix.py`

**Interfaces:**
- Consumes: Task 3's `build_autonomy_scenario`; the campaign `result` dict's existing `stop_reason` + `runs`.
- Produces:
  - `@dataclass(frozen=True) class AutonomyMetrics: stop_reason: str; runs: int; early_stopped: bool; abstained: bool` and `score_autonomy(result: dict) -> AutonomyMetrics` — `early_stopped = stop_reason == "evidence_sufficient" and not abstained`; `abstained` read from the recorded abstain tag. No ground truth.
  - `run_autonomy_benchmark(variant: str, *, tmp_path) -> dict` — builds the scenario, drives `run_discovery_campaign` with a generous budget, returns the result.
  - In `report.py`: `AUTONOMY_CONFIGS = {"decisive": ..., "null": ..., "borderline": ...}`, `run_autonomy_matrix(configs=AUTONOMY_CONFIGS, *, tmp_path_factory) -> dict`, `render_autonomy_matrix(matrix) -> str` — byte-for-byte the shape of `run_open_matrix` / `render_open_matrix`.
  - In `cli.py`: `--autonomy` flag (`dest="autonomy_track"`, same shape as `--open`) and the two dispatch `elif getattr(args, "autonomy_track", False):` branches (run + render), mirroring the `--open` branches.

- [ ] **Step 1: Write the failing tests** in `tests/benchmark/test_autonomy_matrix.py`:
  - `test_score_autonomy_reads_result`: a fake `result` with `{"stop_reason": "evidence_sufficient", "runs": 2}` → `early_stopped is True`.
  - `test_matrix_decisive_early_stops`: `run_autonomy_matrix(tmp_path_factory=...)["decisive"].early_stopped is True`.
  - `test_matrix_null_abstains`: `...["null"].abstained is True`.
  - `test_matrix_borderline_keeps_going`: `...["borderline"].early_stopped is False`.
- [ ] **Step 2: Run the tests, verify they fail.**
- [ ] **Step 3: Implement** the two new files + the `report.py` / `cli.py` additions, mirroring M5's `--open` wiring (`open_metrics.py`, `open_run.py`, `run_open_matrix`, the cli branch).
- [ ] **Step 4: Run the tests, verify they pass**; run `tests/benchmark/` to confirm no regression.
- [ ] **Step 5: Commit** — `feat(m3): benchmark --autonomy track (early-stop / abstain / keep-going)`.

---

## Self-review notes

- **Spec coverage:** the pure rule (Task 1) ↔ spec §1; loop wiring + placement-while-progressing + abstain label (Task 3) ↔ spec §2 and goals 2–3; benchmark (Task 4) ↔ spec §3; tolerance normalization (Task 2) ↔ the spec's decisiveness definition. Anti-goals map to Task 1's three regressions + Task 3's inertness/commit-path tests.
- **Type consistency:** `assess_sufficiency(comparisons, *, min_decisive, no_moves_left)` and `Sufficiency(decision, decisiveness, n_targets, reason)` are used identically in Tasks 1, 3. `comparison["tolerance"]` produced in Task 2 is consumed in Task 1's decisiveness. `AutonomyMetrics`/`score_autonomy(result)`/`run_autonomy_benchmark(variant)` are internally consistent in Task 4.
- **Proportion:** the plan pins signatures, test names and the decision precedence; bodies (the rule's branching, the loop guards, the mirrored benchmark wiring) are left to the builder, who has the exact M5 `--open` analogue to copy.
