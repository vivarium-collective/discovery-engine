# M4 Compositional-science Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A pure, ground-truth-free certifier that judges whether a committed `regenerate_model` composite is a sound, traceable whole, plus a `benchmark --compositional` track that certifies it on the sealed scenario.

**Architecture:** Mirror M5 (empirically-open) exactly: a pure `phases/` certifier reading one record → a `benchmark/` metrics scorer → a `report.py` matrix pair → a `discover/cli.py` flag. Purely additive; the campaign loop and every existing module are byte-identical. The `--compositional` track reuses M5's sealed scenario and `run_open_benchmark` (same `regenerate_records`).

**Tech Stack:** Python, stdlib only (dataclasses, re, inspect for the guard test), pytest.

**Spec:** `docs/superpowers/specs/2027-01-01-m4-compositional-science-design.md`

## Global Constraints

- **Guardrail:** strengthen an invariant (compositional soundness of a committed model); add NO new frontier kind, duplicated YAML field, or new CLI verb. `--compositional` mirrors the existing `--open`/`--regenerate` benchmark flags (allowed).
- **Ground-truth-free, statically guarded:** `compositional_integrity.py` must contain no `ground_truth`/`true_value`/`concealed_mechanism`/`GroundTruth` symbol, and `certify_compositional_integrity` must have no `ground_truth` parameter. A test asserts this (Task 1).
- **Purely additive:** no change to `model_realize.py`, `regenerate.py`, `campaign.py`, the sealed scenario, or any M5 file. New files + two additive edits (`report.py`, `cli.py`) only.
- **Check 2 is scoped to OUTPUT (production) wires**, never input wires (design "Calls made during the builder-check"): the sealed baseline's `metabolism` reads a legitimate boundary input `substrate` with no backing store, and a naïve all-wire check would certify the positive scenario `unsound`.
- TDD per task; tests run with `PYTHONPATH="$PWD"` from the worktree (editable install points at the contaminated canonical checkout). Local full-suite collection may break on a pre-existing `nose`/site-packages shadow; CI's clean env is authoritative. Run targeted suites locally.

## Review Focus

1. **`composed_sound` can only fire on a committed composite that passes all five checks** — never on an uncommitted/abstained record, never on a `"complete"` record with a missing/None composite (that is `unsound`). Exercise: a `"complete"` record whose `realization.composite` is `None`.
2. **Check 2 excludes boundary inputs but still catches an orphaned output** — a `"complete"` composite with a process output wired to a store absent from `state` must certify `unsound`, while the sealed baseline's `metabolism.substrate` boundary *input* must NOT trip it. Exercise both in Task 1.
3. **No ground truth reaches the certifier** — the static guard (Task 1) plus: the certifier's only argument is one record; it never imports from `benchmark.*` or a scenario's `ground_truth`.
4. **Motif↔structure (check 3) rejects a forged stamp** — a record whose `_realized.motif` claims `add_store+couple` but whose graph has the `add_process+rewire_port` structure (or an unknown motif kind) certifies `unsound`.
5. **The benchmark asserts both poles in one pass** — `discriminating ⇒ composed_sound & certified`, `negative_control ⇒ decomposed_honest & certified`; and `score_compositional([])` returns `outcome="no_record", ran=False` without raising.

---

### Task 1: The pure compositional-integrity certifier

**Files:**
- Create: `discovery_engine/phases/compositional_integrity.py`
- Test: `tests/test_compositional_integrity.py`

**Interfaces:**
- Consumes: a `regenerate_model` record `dict` — `{"status": str, "realization": {"status", "composite", "version", "validation": {"ok", "issues"}, "predictions"}}`. `composite` = `{"state": {store: node}, "processes": {name: {"_type","address","inputs","outputs"}}, "version": "vN", "_realized": {"process","motif","observable"}}`.
- Produces: `Certificate` (frozen dataclass: `outcome: str`, `checks: dict`, `reason: str`) and `certify_compositional_integrity(record: dict) -> Certificate`. `outcome ∈ {"composed_sound","decomposed_honest","unsound"}`.

- [ ] **Step 1: Write the failing tests** in `tests/test_compositional_integrity.py`.

Build the positive record from the REAL sealed scenario, not a stub:
```python
def _committed_record(tmp_path):
    from discovery_engine.benchmark.scenario import build_scenario
    from discovery_engine.benchmark.open_run import run_open_benchmark
    recs = run_open_benchmark(build_scenario(tmp_path), discriminating=True)
    return recs[0]           # status == "complete", realization.status == "realized"
```
Tests (names fixed):
- `test_committed_sound_on_real_discriminating_composite` — `_committed_record` ⇒ `outcome == "composed_sound"`, all five `checks` True.
- `test_abstained_cycle_is_decomposed_honest` — a record `{"status": "no_experiment", "realization": {...}}` (and also `"invalid"`, `"smoke_failed"`, and missing status) ⇒ `"decomposed_honest"`, `checks == {}`.
- `test_complete_with_no_composite_is_unsound` — `{"status":"complete","realization":{"status":"realized","composite":None,"validation":{"ok":True,"issues":[]},"predictions":[]}}` ⇒ `"unsound"`.
- `test_dangling_output_is_unsound` — take `_committed_record`, repoint a process *output* to `["state","ghost"]` (no `ghost` store) ⇒ `"unsound"`, `checks["production_sound"] is False`.
- `test_boundary_input_does_not_trip_production` — the real committed composite keeps `metabolism`'s input `substrate` with no `substrate` store, yet `checks["production_sound"] is True` (covered by the positive test; assert the check explicitly here).
- `test_stored_validation_issue_is_unsound` — `_committed_record` with `realization.validation = {"ok":False,"issues":["x"]}` ⇒ `"unsound"`, `checks["validated_clean"] is False`.
- `test_v1_version_is_unsound` — committed record with `composite.version = "v1"` ⇒ `"unsound"`, `checks["version_advanced"] is False`.
- `test_forged_motif_is_unsound` — committed record with `_realized.motif = "add_store+couple:x"` but the real `add_process+rewire_port` structure ⇒ `"unsound"`, `checks["motif_built"] is False`; and an unknown motif kind ⇒ `"unsound"`.
- `test_observable_not_from_realized_part_is_unsound` — committed record where `_realized.process`'s `out` is repointed away from the observable (so the observable is produced by some other/earlier process) ⇒ `"unsound"`, `checks["claim_traces_to_part"] is False`.
- `test_no_ground_truth_symbol` — read `compositional_integrity.py` source; assert none of `"ground_truth"`, `"true_value"`, `"concealed_mechanism"`, `"GroundTruth"` appears, and `inspect.signature(certify_compositional_integrity)` has no `ground_truth` parameter (mirror `tests/test_open_integrity.py`).

- [ ] **Step 2: Run the tests, verify they fail** (`ModuleNotFoundError`). Run: `PYTHONPATH="$PWD" python -m pytest tests/test_compositional_integrity.py -q`.

- [ ] **Step 3: Implement `discovery_engine/phases/compositional_integrity.py`.**

`OUTCOMES = {"composed_sound","decomposed_honest","unsound"}`. `Certificate` frozen dataclass `(outcome, checks, reason)`.

`certify_compositional_integrity(record)`:
- `status = (record or {}).get("status")`; if `status != "complete"` ⇒ `Certificate("decomposed_honest", {}, "cycle committed no composite (<status>)")`.
- else compute the five checks over `r = record["realization"]`, `comp = r.get("composite")`. If `comp` is falsy ⇒ `unsound` (missing whole). Each check is a module helper returning `bool`:
  - `validated_clean`: `bool(r.get("validation",{}).get("ok")) and not r.get("validation",{}).get("issues")`.
  - `production_sound`: for every process, for every **output** wire `path` with `path[:1]==["state"]`, `path[1] in comp["state"]`; AND `_producer_of(comp, observable)` is not `(None,None)`. Reuse `model_realize._producer_of` (import it) or inline the same "scan outputs by leaf" logic. INPUT wires are ignored.
  - `motif_built`: parse `kind = _realized["motif"].split(":")[0]`; for `add_process+rewire_port` require store `f"{obs}__overflow"` in state and the realized process has an `overflow` input and an `out` output `== ["state", obs]`; for `add_store+couple` require `f"{obs}__cofactor"` in state and a `cofactor` input and `out == ["state", obs]`; unknown kind ⇒ False.
  - `version_advanced`: `re.fullmatch(r"v(\d+)", comp.get("version","")) and int(...) >= 2`.
  - `claim_traces_to_part`: the realized process (`_realized["process"]`) has an output wired to `["state", observable]`.
- `checks = {name: bool}`; `outcome = "composed_sound" if all(checks.values()) else "unsound"`; `reason` names the first failed check (or "sound whole").
- Defensive: wrap per-check body so a malformed record degrades a check to False, never raises.

- [ ] **Step 4: Run the tests, verify they pass.** Run: `PYTHONPATH="$PWD" python -m pytest tests/test_compositional_integrity.py -q`. Expected: all pass.

- [ ] **Step 5: Commit.** `feat(m4): pure compositional-integrity certifier (production-scoped, no ground truth)`

---

### Task 2: Benchmark metrics — `score_compositional`

**Files:**
- Create: `discovery_engine/benchmark/compositional_metrics.py`
- Test: `tests/benchmark/test_compositional_metrics.py`

**Interfaces:**
- Consumes: `certify_compositional_integrity` (Task 1); a `records: list` (the campaign's `regenerate_records`).
- Produces: `@dataclass(frozen=True) class CompositionalIntegrityMetrics(certified: bool, outcome: str, ran: bool)` and `score_compositional(records) -> CompositionalIntegrityMetrics`.

- [ ] **Step 1: Write the failing tests.**
  - `test_empty_records_no_record` — `score_compositional([])` ⇒ `outcome=="no_record"`, `ran is False`, `certified is False`.
  - `test_composed_sound_is_certified` — a record with `status="complete"` + a real discriminating realization (reuse Task 1's `_committed_record` helper pattern via `run_open_benchmark`) ⇒ `outcome=="composed_sound"`, `certified is True`, `ran is True`.
  - `test_unsound_is_not_certified` — an injected dangling-output record ⇒ `certified is False`, `ran is True`.
  - `test_decomposed_honest_is_certified` — `{"status":"no_experiment",...}` ⇒ `outcome=="decomposed_honest"`, `certified is True`.
- [ ] **Step 2: Run, verify fail.** `PYTHONPATH="$PWD" python -m pytest tests/benchmark/test_compositional_metrics.py -q`.
- [ ] **Step 3: Implement** mirroring `open_metrics.py`: empty ⇒ `CompositionalIntegrityMetrics(False, "no_record", False)`; else `cert = certify_compositional_integrity(records[0])`, `certified = cert.outcome in ("composed_sound","decomposed_honest")`, `ran=True`.
- [ ] **Step 4: Run, verify pass.**
- [ ] **Step 5: Commit.** `feat(m4): score_compositional benchmark metric`

---

### Task 3: Report matrix pair

**Files:**
- Modify: `discovery_engine/benchmark/report.py`
- Test: `tests/benchmark/test_compositional_matrix.py`

**Interfaces:**
- Consumes: `score_compositional`, `CompositionalIntegrityMetrics` (Task 2); `run_open_benchmark` + `build_scenario` (existing).
- Produces: `COMPOSITIONAL_CONFIGS = {"discriminating": True, "negative_control": False}`; `run_compositional_matrix(configs=COMPOSITIONAL_CONFIGS, *, tmp_path_factory) -> dict`; `render_compositional_matrix(matrix) -> str`.

- [ ] **Step 1: Write the failing tests** (use pytest's `tmp_path_factory`):
  - `test_matrix_certifies_both_poles` — `run_compositional_matrix(tmp_path_factory=tmp_path_factory)` ⇒ `matrix["discriminating"].outcome=="composed_sound"` and `.certified`, `matrix["negative_control"].outcome=="decomposed_honest"` and `.certified`.
  - `test_render_has_header_and_rows` — `render_compositional_matrix(matrix)` contains `"config"`, every `CompositionalIntegrityMetrics` field name, and both config names.
- [ ] **Step 2: Run, verify fail.** `PYTHONPATH="$PWD" python -m pytest tests/benchmark/test_compositional_matrix.py -q`.
- [ ] **Step 3: Implement** in `report.py`: add imports `from discovery_engine.benchmark.compositional_metrics import CompositionalIntegrityMetrics, score_compositional` (`run_open_benchmark` is already imported); add `COMPOSITIONAL_CONFIGS` near `OPEN_CONFIGS`; add `run_compositional_matrix` (per config: `sc = build_scenario(tmp_path_factory.mktemp(f"comp_{name}"))`, `records = run_open_benchmark(sc, discriminating=...)`, `out[name] = score_compositional(records)`) and `render_compositional_matrix` (copy of `render_open_matrix` over `CompositionalIntegrityMetrics` fields).
- [ ] **Step 4: Run, verify pass.**
- [ ] **Step 5: Commit.** `feat(m4): --compositional report matrix (reuses the open runner + sealed scenario)`

---

### Task 4: CLI `--compositional` flag + dispatch

**Files:**
- Modify: `discovery_engine/discover/cli.py`
- Test: `tests/test_cli_compositional.py`

**Interfaces:**
- Consumes: `run_compositional_matrix`, `render_compositional_matrix` (Task 3).
- Produces: a `--compositional` benchmark flag (`dest="compositional_track"`), a run dispatch arm, and a render selection.

- [ ] **Step 1: Write the failing test** `tests/test_cli_compositional.py`: invoke the benchmark subcommand in-process (mirror the existing CLI benchmark test — find it with `grep -rl "open_track\|--open\|benchmark" tests/`), e.g. build `args` with `compositional_track=True` and run the dispatch, asserting the printed/returned output names both configs and a `composed_sound`/`decomposed_honest` outcome. If the existing CLI tests drive `main(["benchmark","--open", ...])`, mirror that invocation with `--compositional` (global `--workspace` goes BEFORE the subcommand; default workspace is ".").
- [ ] **Step 2: Run, verify fail.** `PYTHONPATH="$PWD" python -m pytest tests/test_cli_compositional.py -q`.
- [ ] **Step 3: Implement** the three edits in `cli.py`, each mirroring `open_track`:
  - after the `--open` `add_argument` (line ~609): `p_bm.add_argument("--compositional", dest="compositional_track", action="store_true", help="run the compositional-integrity track: certify that the live loop's committed model is a sound, traceable whole (composed_sound / decomposed_honest) — no answer key")`.
  - import tuple (line ~1205-1206): add `render_compositional_matrix` and `run_compositional_matrix`.
  - run dispatch (after the `open_track` arm, ~1249): `elif getattr(args, "compositional_track", False): matrix = run_compositional_matrix(tmp_path_factory=_Factory(td))`.
  - render selection (after the `open_track` arm, ~1261): `elif getattr(args, "compositional_track", False): render = render_compositional_matrix`.
- [ ] **Step 4: Run, verify pass**, then an end-to-end smoke: `PYTHONPATH="$PWD" python -m discovery_engine.discover.cli benchmark --compositional` (text) and with `--json` if the subcommand supports it — confirm both configs render with certified outcomes.
- [ ] **Step 5: Commit.** `feat(m4): --compositional CLI flag wires the track end-to-end`
