# M4 — Compositional-science: a pure compositional-integrity certifier

**Status:** design, approved approach A (2027-01-01)
**Milestone:** M4 Compositional science — the Compositional closure property of the four (Compositional, Evidential, Generative, Organizational). M3 (quantitative-autonomy) and M5 (empirically-open) are the sibling patterns this follows.

## Intent and why

The engine already *composes* models: `realize_mechanism` performs a real Process-Bigraph graph rewrite (add a process and rewire ports, or add a store and couple it) to realize a proposed mechanism, and `validate_realization` gates the rewrite before it runs. But nothing ever certifies, *after a cycle commits*, that the committed model is a **sound whole**. Two concrete holes:

1. **The gate's verdict is never re-read.** `validate_realization`'s `{ok, issues}` is stored on the record (`realization.validation`) but once the cycle commits a scoped conclusion, no downstream check consults it. M5's provenance certifier reads `realization.status == "realized"` — it trusts the *trace*, never re-examines the *graph* or the stored issues.
2. **The gate only inspects the single realized process** — not the whole composite. A pre-existing wire orphaned by the rewrite, a non-advanced version, or a `_realized` motif stamp that doesn't match the structure actually built all pass today.

M4 closes the Compositional closure gap the same way M5 closed the empirical one: a **pure, ground-truth-free certifier** that reads one `regenerate_model` record and judges whether the committed composite is a sound, traceable whole — with **zero** ground truth, statically guarded.

## Goals

- A pure function `certify_compositional_integrity(record) -> Certificate` over ONE `regenerate_model` record (an element of the campaign result's `regenerate_records`), returning one of three outcomes: **`composed_sound`**, **`decomposed_honest`**, **`unsound`**.
- The certifier reads only `record["status"]` and `record["realization"]` (`composite`, `validation`, `version`, `predictions`). No baseline, no oracle, no ground truth.
- A `benchmark --compositional` track mirroring `--open`/`--regenerate`: on the sealed scenario, discriminating ⇒ `composed_sound`, negative-control ⇒ `decomposed_honest`; both are passing outcomes, an injected compositional defect ⇒ `unsound`.
- A static guard test that greps the module for ground-truth symbols and asserts the signature carries no `ground_truth` parameter, mirroring `tests/test_open_integrity.py`.

## Non-goals

- **Not** re-running, re-validating against a baseline, or re-executing the composite. The certifier is a pure read of what the record already carries (the record does not carry the baseline).
- **Not** touching the live `realize_mechanism` / `validate_realization` / campaign path (that is rejected Approach B). The campaign loop is byte-identical; M4 is purely additive.
- **Not** a new scenario fixture or a new run driver — the `--compositional` track reuses M5's sealed scenario and `run_open_benchmark` (both produce the same `regenerate_records`). Fewer representations, per the guardrail.
- Not a judgment about whether the mechanism is *scientifically correct* (that is M5's evidential chain and the held-out comparison). M4 judges only whether the *composition* is a sound, traceable whole.

## Anti-goals (what makes this a failure even if it runs)

- A certifier that imports or consults any ground truth — it must be impossible by construction (static guard).
- `composed_sound` firing on a record that did **not** commit a composite (an uncommitted or abstained cycle can never be "sound").
- `composed_sound` firing on a committed composite with a dangling wire, an unadvanced version, a motif stamp that doesn't match the built structure, or an observable not produced by the added part — the exact defects the existing gate misses.
- Any behavior change to the live realize/campaign path.

## Constraints (Global)

- **Guardrail (every PR):** reduce representations or strengthen an invariant; do NOT add a new frontier kind, duplicated YAML field, or new CLI verb. `--compositional` mirrors the existing `--open`/`--regenerate`/`--autonomy` benchmark flags (allowed, like `--autonomy`).
- **Ground-truth-free, statically guarded** — the defining constraint of this milestone family.
- **Purely additive** — the campaign loop and every existing module are unchanged; M4 adds a phase module, benchmark files, one CLI flag + dispatch arm, and tests.
- Python; TDD per task; no new dependencies.

## Approaches considered

- **A (chosen) — pure compositional-integrity certifier + `--compositional` benchmark track.** Faithful analog of M3/M5: reads one record, zero ground truth, additive, benchmarked. Least invasive, most demonstrable, matches the milestone shape and the guardrail.
- **B (rejected) — strengthen `validate_realization` in place.** Add the whole-graph checks to the existing pre-run gate so an unsound realization never earns `status: "realized"`. Harder invariant at creation time, but it is a *behavior change to the live realize path* (realizations that pass today could begin to fail), produces no certifiable/benchmarkable artifact, and does not match the "pure certifier over a record" milestone shape. A reasonable future complement, not this milestone.
- **C (rejected) — couple M4 into M5's commit gate.** Make `certify_discovery_provenance` additionally require compositional integrity. More reach, but it edits the just-shipped M5 module (regression risk) and blurs two distinct closure properties into one.

## The design

### The certifier — `discovery_engine/phases/compositional_integrity.py`

```python
@dataclass(frozen=True)
class Certificate:
    outcome: str            # "composed_sound" | "decomposed_honest" | "unsound"
    checks: dict            # check-name -> bool (the five; {} for decomposed_honest)
    reason: str             # one human-readable sentence

def certify_compositional_integrity(record: dict) -> Certificate: ...
```

**Outcome decision:**

- `record["status"]` not `"complete"` (i.e. `invalid` / `smoke_failed` / `no_experiment` / missing) ⇒ the cycle did **not** commit a composite ⇒ **`decomposed_honest`**. The engine honestly declined to commit a whole; there is nothing to certify as sound, and refusing is the correct compositional behavior. `checks = {}`.
- `record["status"] == "complete"` ⇒ a composite was committed ⇒ run the five checks over `record["realization"]`:
  - all five pass ⇒ **`composed_sound`**
  - any check fails (including a missing/None composite on a "complete" record) ⇒ **`unsound`**

### The five compositional checks (all pure reads of `record["realization"]`)

Let `r = record["realization"]`, `comp = r["composite"]`, `state = comp["state"]`, `procs = comp["processes"]`, `realized = comp["_realized"]` (`{process, motif, observable}`).

1. **`validated_clean`** — `r["validation"]["ok"] is True` and `r["validation"]["issues"] == []`. Re-reads the stored gate verdict so a commit-despite-issues is caught. *(Closes hole 1.)*
2. **`whole_graph_resolves`** — for **every** process in `procs`, every input/output wire whose path is `["state", <store>]` resolves to a store present in `state` (global no-dangling, not just the realized process), **and** `realized["observable"]` still has a producer. *(Closes hole 2 — global interface preservation.)*
3. **`motif_built`** — `realized["motif"]`'s kind matches the structure actually present:
   - `add_process+rewire_port` ⇒ store `"{observable}__overflow"` exists; the realized process has an `overflow` input wired to it and an `out` output wired to `["state", observable]`.
   - `add_store+couple` ⇒ store `"{observable}__cofactor"` exists; the realized process has a `cofactor` input wired to it and an `out` output to `["state", observable]`.
   - any other/unknown kind ⇒ fail. *(The claimed mechanism is the one built — calibrated to `realize_mechanism`'s two real motifs.)*
4. **`version_advanced`** — `comp["version"]` is a well-formed `"vN"` with **N ≥ 2**. `realize_mechanism` always bumps the baseline version (`_next_version`: `v1→v2`, missing→`v2`), so a real realization is never `v1`; a committed composite presenting `v1` or a malformed version is a defect. *(Record-local — the baseline is not on the record, so strict baseline comparison is out of scope; N ≥ 2 is the honest record-local assertion.)*
5. **`claim_traces_to_part`** — `realized["observable"]` is produced by the realized process's (`realized["process"]`) own `out` output port (wired to `["state", observable]`) — the committed whole's claim traces to the **added part**, not merely to a surviving pre-existing producer. *(The compositional-closure heart: the conclusion's observable is produced by the mechanism the engine added.)*

All five are pure dict reads; none needs the baseline, a run, or any oracle.

### Benchmark track — `benchmark --compositional`

Mirrors the `--open` four-part pattern, **reusing** M5's runner and sealed scenario (no new scenario, no new run driver — fewer representations):

- **`discovery_engine/benchmark/compositional_metrics.py`** — `@dataclass(frozen=True) class CompositionalIntegrityMetrics(outcome, composed_sound, decomposed_honest)`; `score_compositional(records) -> CompositionalIntegrityMetrics` calls `certify_compositional_integrity(records[0])`; passing iff `outcome in {"composed_sound", "decomposed_honest"}`.
- **`discovery_engine/benchmark/report.py`** (modify) — `COMPOSITIONAL_CONFIGS = {"discriminating": True, "negative_control": False}`; `run_compositional_matrix(configs=COMPOSITIONAL_CONFIGS, *, tmp_path_factory)` builds the sealed scenario per config and reuses `run_open_benchmark(scenario, discriminating=...)` for the records; `render_compositional_matrix(matrix)` renders text + JSON exactly as `render_open_matrix` does.
- **`discovery_engine/discover/cli.py`** (modify) — add `--compositional` (`dest="compositional_track"`) to the benchmark subparser; a run dispatch arm `elif getattr(args, "compositional_track", False): matrix = run_compositional_matrix(...)` and a render selection `render = render_compositional_matrix`, mirroring `--open`.

Expected on the sealed scenario: `discriminating=True` commits a real rewritten composite ⇒ `composed_sound` (pass); `negative_control=False` abstains ⇒ `decomposed_honest` (pass). A unit fixture with an injected defect (dangling wire / `v1` version / mismatched motif / observable not produced by the realized part) ⇒ `unsound`.

### Static guard

`tests/test_compositional_integrity.py` includes a guard mirroring `tests/test_open_integrity.py`: grep `compositional_integrity.py`'s source for `GroundTruth` / `true_value` / `concealed_mechanism` / `ground_truth` (none present) and assert `inspect.signature(certify_compositional_integrity)` has no `ground_truth` parameter.

## Primary implementation risk (calibration)

The one real risk: the five checks must certify the sealed **discriminating** scenario's committed composite as `composed_sound`. If `realize_mechanism`'s actual output for the scenario's motif diverges from checks 3/5's expectations, the discriminating config would certify `unsound` and the benchmark would fail. Mitigation: the checks above are written directly against `realize_mechanism`'s two real motifs (read at design time), and Task 1's tests grade the certifier against the **real** committed composite produced by the sealed scenario (via `run_open_benchmark(..., discriminating=True)`), not a hand-built stub — so a calibration miss fails a test immediately rather than silently.

## What is left to the builder

- The exact `Certificate` field layout may align to M5's `Certificate` for symmetry (confirm M5's shape during Task 1 and match it).
- Whether `score_compositional` records a count of records or only the first record's outcome (the `--open` twin scores `records[0]`; follow it).
- Defensive handling of a malformed record (missing keys) — degrade to `unsound` for a "complete" record, `decomposed_honest` otherwise; never raise.
