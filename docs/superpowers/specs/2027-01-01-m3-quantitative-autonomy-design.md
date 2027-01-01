# M3 — Quantitative autonomy: an evidence-sufficiency stop rule (A1, decisiveness-only)

**Status:** design, awaiting approval
**Date:** 2027-01-01
**Milestone:** M3 (forward milestone; M5 empirically-open shipped in #408)
**Branch:** `feat/m3-quantitative-autonomy`
**Spec author:** (engine)

> Revised after a builder-check. The first draft leaned on signals the campaign
> loop does not actually compute (ranked candidate-experiment gains are never on
> the campaign path; comparisons are per-observation, not one), placed the check
> where it would only *relabel* an existing stop, and left two anti-goal leaks in
> the raw `separation` signal. This revision takes the **decisiveness-only (A1)**
> reading: it drops the value-of-information / candidate-gain half entirely, fires
> the check **while the loop is still spending** (a real early stop), and measures
> decisiveness **normalized and rival-gated** so it can never fire on weak evidence.

---

## Intent / why

Every threshold in the engine's autonomy stack today is a **fixed, human-set
constant**. `compare_alternatives` takes a `min_separation` the caller supplies;
the `Budget` caps are fixed numbers from a manifest. The campaign loop spends to the
budget cap and stops for one of four reasons — `budget_exhausted`, `closed`,
`no_informative_experiment`, `max_iterations`. What the loop **never** does is
decide *how much evidence a given claim actually needs*: it cannot stop early
because the claims it is pursuing are already decisively established, and when a
comparison stays a tie it halts without naming that as an honest abstention. A
human sizes the effort by setting the knobs and the cap.

"Quantitative autonomy" closes that gap: the engine **sizes its own evidential
effort per claim**, from a quantity it already computes, rather than running to a
flat cap. For the claims the investigation is actively pursuing, it decides whether
the current evidence is **decisive** (stop early — every pursued claim is settled
beyond a normalized margin, so more spend is waste) or, when the loop is already out
of informative moves on a claim that stayed a tie, it labels that halt an **honest
abstention** rather than a bare "no informative experiment." This is the same
honesty spine M5 established — an engine that knows when to *stop* and when to
*abstain* — pushed one layer earlier, into how the loop spends.

## Goals

- A **pure, ground-truth-free, AI-free** evidence-sufficiency rule whose load-bearing
  quantity is **normalized decisiveness**: the margin by which the nearest *real*
  failed rival missed, divided by the observation's own predictive tolerance — a
  **dimensionless** "how many tolerances the rival missed by." The decision compares
  that quantity against a decisive-margin bar; the bar is a single interpretable
  constant the benchmark validates, and normalization is what makes the quantity
  comparable across observables in different units (the flaw a raw-separation float
  would have).
- **Wire it into the loop so it fires while the loop is still spending** — a new
  per-iteration early exit with stop reason `evidence_sufficient`, consulted
  *before* the existing not-progressed block. That is what makes it a real
  budget-sparing early stop rather than a relabel of a stop that would happen
  anyway.
- **Label the honest abstention.** When the loop reaches its existing
  not-progressed halt and the pursued comparison is a tie (`indistinguishable`),
  record that halt as `insufficient_abstain` — additive; it changes no control
  flow, only names an already-honest stop.
- **Prove it on the benchmark** with a `benchmark --autonomy` track: a
  strongly-separated scenario stops `evidence_sufficient` in **fewer runs than the
  flat cap** (early-stop), a no-signal scenario reaches the **abstain**-tagged halt,
  and a borderline scenario **does not early-stop** — all without reading any ground
  truth.
- Strengthen an invariant: after M3, **the loop stops spending on a set of claims
  only when they are all decisively settled, the budget is spent, or no informative
  move remains** — idle spend past decisiveness is gone.

## Non-goals

- **No value-of-information / candidate-gain half.** The dropped A2 reading scored
  the best remaining candidate experiment's expected gain against its cost. The
  builder-check showed candidate ranking is never computed on the campaign path (a
  new per-study subsystem), and that `experiment_utility` gain (already cost-divided)
  and `_spec_cost` (a run-count) are not naturally commensurable — the ratio would
  become the real load-bearing knob. A1 does not compute or depend on candidate
  gains at all.
- **Not touching the commit path.** The rule decides *when the loop stops spending*
  and *how an existing halt is labeled*; it never changes which verdict gets
  written, and never lets a claim be committed that the existing gates would not
  commit. Rigor is strengthened (spend is justified), never relaxed.
- **Not auto-tuning the existing thresholds** (`min_separation`, `min_score`). They
  stay exactly as they are (rejected Approach B).
- **Not a statistical sequential-analysis framework** (SPRT / Bayesian VoI over a
  probability model the engine does not have — interval bands, not distributions;
  rejected Approach C).
- No new frontier *kind*, no duplicated YAML field, no new CLI verb (the
  `--autonomy` benchmark flag is the same shape as the existing `--regenerate` /
  `--open` track flags).

## Anti-goals (what would make this a failure even if it "works")

- **Stopping early on weak evidence** — the single failure mode to prevent, exactly
  parallel to M5's tie-commit hole. Three guards, all enforced by tests:
  1. `sufficient` requires `outcome == "favored"`. It is **never** reachable from
     `indistinguishable`.
  2. `sufficient` requires a **real failed rival**: a finite `nearest_fail` that
     came from an actually-assessed, actually-failed competitor. The
     `separation == inf` / zero-rival case (an uncontested single hypothesis —
     "favored" but it never discriminated against anything) is **not** decisive →
     `undetermined`, loop unchanged.
  3. Decisiveness is the **normalized** margin (`nearest_fail / tolerance`), not a
     raw residual, so a barely-separated claim under a `min_separation=0.0` view can
     never pass the decisive bar.
- **Early-stopping while any pursued claim is unsettled.** Aggregation is
  **conservative**: `sufficient` requires that *every* comparison tied to an open
  target of the active investigation is favored-and-decisive. One undecided target
  keeps the loop going.
- **Silently reducing rigor to save budget.** If the needed signals are absent (no
  pursued comparison, tolerance not resolvable), the rule returns `undetermined`
  and the loop behaves **byte-identically to today** — inert until it can act, like
  the regenerate seam and M5's additive `regenerate_records`.
- **A fabricated decisiveness.** No invented number; every input traces to an
  existing computation (a comparison's `separation`/`nearest_fail`, the assessment's
  predictive tolerance).

## Constraints (the standing guardrail, every PR)

Reduce representations or strengthen an invariant; add no new frontier kind, no
duplicated YAML field, no new CLI verb. The new module is pure and AI-free, like
`phases/open_integrity.py` and `phases/experiment_budget.py`.

## Approaches considered

**A1 — Decisiveness-only evidence-sufficiency rule, fired while the loop spends.
(CHOSEN.)** Sufficiency rests solely on the current pursued comparison(s)' normalized
decisiveness (rival-gated). A new per-iteration early exit (`evidence_sufficient`)
stops the loop once every pursued target is decisive; the existing tie-halt is
labeled an honest abstention. No candidate ranking, nothing not already on the
campaign path, fully commensurable, anti-goal airtight. Chosen.

**A2 — Add the value-of-information / candidate-gain half.** Score the best
remaining candidate experiment's expected gain against its cost to decide
continue-vs-abstain. Rejected after the builder-check: candidate ranking is a new
per-study computation the loop does not do, and gain (already cost-divided) vs
`_spec_cost` (a run-count) are not commensurable — the ratio becomes an
unjustified load-bearing knob. The honesty the milestone needs is delivered by A1
without it.

**B — Auto-tune `min_separation` / `min_score` from the data.** Rejected: opaque
ML-tuning of load-bearing thresholds other call sites depend on; against the
interpretable-invariant guardrail.

**C — Full sequential-analysis / Bayesian VoI (SPRT).** Rejected: needs a
probability model over the hypotheses the engine does not have, and introduces a
statistical framework the guardrail discourages.

## How it works (the parts decided)

### 1. The pure rule — `discovery_engine/phases/evidence_sufficiency.py`

A frozen dataclass and one pure function, no ground-truth, no AI, mirroring the
style of `phases/open_integrity.py`:

```
DECISIONS = {"sufficient", "insufficient_get_more", "insufficient_abstain", "undetermined"}

@dataclass(frozen=True)
class Sufficiency:
    decision: str              # one of DECISIONS
    decisiveness: float | None # normalized nearest_fail / tolerance, when computable
    n_targets: int             # how many pursued comparisons were weighed
    reason: str                # human-readable, sentence-case

def assess_sufficiency(comparisons, *, min_decisive, no_moves_left=False) -> Sufficiency
```

- `comparisons` is the list of `compare_alternatives`-style result dicts for the
  investigation's **open targets** (the caller selects them — see §2). Each dict
  carries `outcome`, `separation`/`nearest_fail`, and the favored assessment's
  predictive `tolerance` (the builder surfaces `tolerance` onto the comparison if
  the view does not already carry it — additive; it lives on the assessment).
- **Per-comparison decisiveness** is `undetermined` unless: `outcome == "favored"`,
  the result came from ≥1 *failed* rival (finite `nearest_fail`, not `inf`), and a
  positive, resolvable `tolerance` exists. When all hold,
  `decisiveness = nearest_fail / tolerance` (dimensionless).
- **Decision**, by fixed precedence (first match wins):
  - **`undetermined`** — `comparisons` is empty, or any pursued comparison lacks a
    computable decisiveness for a reason other than being a clean tie (missing
    tolerance, uncontested `inf`). The loop does exactly what it does today.
  - **`insufficient_abstain`** — `no_moves_left` is true **and** at least one pursued
    comparison is a clean `indistinguishable` tie. (The loop is already halting with
    no informative move; name it an honest abstention.)
  - **`sufficient`** — **every** pursued comparison is `favored`, rival-gated, and
    `decisiveness >= min_decisive`. Decisively settled across the board; stop early.
    *Unreachable from any `indistinguishable` or uncontested comparison.*
  - **`insufficient_get_more`** — otherwise (some target is favored-but-not-yet-
    decisive, or a tie while moves remain). Keep going.

### 2. Loop wiring — `discovery_engine/discover/campaign.py`

Two additive touch-points in `run_campaign`:

- **A new per-iteration early exit, consulted while the loop is still progressing**,
  placed after grading/advance and **before** the existing not-progressed block. It
  selects the open-target comparisons from the data the loop already builds for
  closure/grading (`cyc["assessment_view"]["by_observation"][*]["comparison"]`
  filtered to the investigation's open acceptance criteria — the builder names the
  exact selector), calls `assess_sufficiency(...)`, and on `sufficient` sets
  `stop_reason = "evidence_sufficient"` and breaks. This is the budget-sparing stop.
- **In the existing not-progressed branch**, where `no_informative_experiment` is
  set, call `assess_sufficiency(..., no_moves_left=True)`; on `insufficient_abstain`
  tag the recorded stop as an honest abstention. No control-flow change — the loop
  still halts there; the stop is merely labeled truthfully.

The per-iteration `Sufficiency` is recorded on the cycle (additive, like
`regenerate_records`) so the report / certifier can read *why* the loop stopped.
`evidence_sufficient` joins the documented `stop_reason` set; the result dict shape
is otherwise unchanged (`stop_reason` is already a free string).

### 3. Benchmark track — `benchmark --autonomy`

Mirrors the `--regenerate` / `--open` tracks. Drives the live campaign with a
deliberately-generous budget and measures **runs-to-decision** and the **stop
reason / abstain tag**:

- **decisive** scenario (strong, rival-gated separation) → stops
  `evidence_sufficient` in **fewer runs than the cap** (early-stop proven).
- **null** scenario (tie, no discriminating signal) → reaches the not-progressed
  halt with the **abstain** tag.
- **borderline** scenario (favored but below the decisive bar) → does **not**
  early-stop (runs to the existing stop), proving the rule does not fire
  prematurely.

New files `discovery_engine/benchmark/autonomy_metrics.py` (a frozen
`AutonomyMetrics` + `score_autonomy(records)`) and
`discovery_engine/benchmark/autonomy_run.py` (`run_autonomy_benchmark(scenario)`),
plus a `run_autonomy_matrix` / `render_autonomy_matrix` pair in
`benchmark/report.py` and an `--autonomy` flag in `discover/cli.py` — exactly the
shape M5 added for `--open`. Reuses the sealed regenerate/benchmark scenario
machinery where it can; adds the null and borderline variants.

## What is left to the builder

- The concrete `min_decisive` bar (how many tolerances the nearest rival must miss
  by to count as decisive) — pinned in the plan with a test proving early-stop on
  the decisive scenario and no-early-stop on the borderline one. It is a single
  interpretable constant the benchmark validates, not a new load-bearing knob of
  the kind A2 would have introduced.
- The exact selector that turns `cyc["assessment_view"]` + the investigation's open
  acceptance criteria into the pursued-comparison list, and how `tolerance` is
  surfaced onto each comparison (from the favored assessment) if the view does not
  already carry it. The plan names the call sites; the builder wires them without a
  second grading computation.
- The abstain-tag field name on the recorded sufficiency (additive; the plan fixes
  it).

## Test plan (TDD, every task)

- `tests/test_evidence_sufficiency.py` — the pure rule: `undetermined` on empty /
  missing-tolerance / uncontested-`inf` inputs; `insufficient_abstain` on a clean
  tie with `no_moves_left=True`; `sufficient` only when **every** target is favored,
  rival-gated, and `>= min_decisive`; `insufficient_get_more` otherwise; and the
  **anti-goal regressions** — (a) an `indistinguishable` comparison with any inputs
  never yields `sufficient`; (b) a `favored` comparison with `separation == inf`
  (no rival) never yields `sufficient`; (c) a `favored` comparison below the bar is
  `insufficient_get_more`, not `sufficient`.
- `tests/test_campaign_evidence_sufficient_stop.py` — the loop stops
  `evidence_sufficient` while progressing on a decisive fixture; does **not**
  early-stop on a borderline one; labels the tie-halt `insufficient_abstain`; and is
  byte-identical when the rule returns `undetermined`.
- `tests/benchmark/test_autonomy_matrix.py` — the three scenarios produce
  early-stop / abstain / keep-going with runs-to-decision recorded.

## Review focus (the reviewer checks each deliberately)

1. **Can `sufficient` ever be reached from an `indistinguishable`, uncontested
   (`inf`), or below-bar comparison?** It must not — the anti-goal, three guards.
2. **Does the check actually fire while the loop is still spending** (a real
   early-stop), not only in the not-progressed block (a relabel)?
3. **Is the seam truly inert when signals are absent?** `undetermined` ⇒
   byte-identical loop behaviour; no run is skipped that would run today.
4. **Is aggregation conservative?** One undecided open target must keep the loop
   going; `sufficient` requires all pursued targets decisive.
5. **Does the rule ever change a committed verdict?** It must only affect *when the
   loop stops* and *how a halt is labeled*, never *what it commits*.
6. **Is decisiveness normalized and dimensionless** (`nearest_fail / tolerance`),
   so the bar is meaningful across observables in different units?
