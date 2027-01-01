# M5 Empirically-Open Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ship a pure trace-integrity certifier that judges a discovery cycle as trustworthy (committed with a sound provenance chain) or honestly abstaining — without reading any sealed ground truth — and prove it on the existing scenario with the answer key withheld from scoring.

**Architecture:** One pure engine module (`phases/open_integrity.py`) reads a `regenerate_model` record and returns a typed `Certificate`. One additive change surfaces those records on `run_discovery_campaign`'s in-memory result (`regenerate_records`). A benchmark track (`benchmark/open_*` + CLI `--open`) drives the existing live regenerate loop on the existing scenario and certifies the records, passing iff discriminating ⇒ `committed_sound` and negative-control ⇒ `abstained_honest`.

**Tech Stack:** Python 3.12, stdlib `dataclasses`, pytest. No new dependencies.

**Spec:** `docs/superpowers/specs/2027-01-01-m5-empirically-open-design.md`

## Global Constraints

- **No AI attribution** in any commit message or PR body (no `Co-Authored-By`, no "Generated with" footer).
- **Guardrail:** strengthen an invariant; no new frontier kind, YAML field, durable-ledger field, or CLI subcommand (a `--open` flag on the existing `benchmark` parser is allowed). No new scoring path inside the engine — the certifier *reads* existing judgements.
- **The certifier never reads ground truth:** no import of `GroundTruth`/`scenario`, no `concealed_mechanism`/`true_value`/band value, no `ground_truth` parameter anywhere in `open_integrity.py` or `open_metrics.py`.
- **Worktree:** all work in `/Users/eranagmon/code/discovery-engine--m5-open` on branch `feat/m5-empirically-open` off clean `origin/main`. The canonical checkout is contaminated; never commit there.
- **Local tests:** run with `PYTHONPATH="$PWD"` prepended (editable install points at the contaminated canonical tree). Verify `python -c "import discovery_engine; print(discovery_engine.__file__)"` resolves inside the worktree.
- **CI is `facade` + `test` only.** ~13 test files fail *local* collection via the `unum`/`nose` site-packages shadow; CI's clean env is authoritative for those. New test files here import cleanly and run locally.
- **Record shape (consumed by the certifier), from `regenerate_model`:** `{status, stage, realization, selection, observation, evaluation, synthesis}` where
  - `realization = {status, version, predictions:[{ref, ...}], ...}`
  - `selection = {selected: bool, condition: {name}, control, ...}`
  - `observation = {id, observable, value, status, authority, condition?}` (`condition` added in Task 3)
  - `evaluation = {integrity_ok: bool, assessments:[{id, ...}], comparison}`, `comparison ∈ {favored, indistinguishable, anomaly, inconclusive}`
  - `synthesis = {committed:[{hypothesis, verdict, assessment, scope, model_version}], residual_persists: bool, successor_question, second_step, false_resolution_guarded: bool, ...}` (or `None` on an early stop)

## Review Focus

- **Early-stop record (`synthesis is None`, `status ∈ {invalid, smoke_failed}`):** the certifier must treat it as an abstention and not crash on `.get` into `None` → Task 1, `test_early_stop_invalid_is_abstention`.
- **Dangling assessment id** (a committed conclusion whose `assessment` id is absent from `evaluation.assessments`): must be `untrustworthy` via `scoped_conclusion` → Task 1, `test_dangling_assessment_untrustworthy`.
- **Observation with no `condition` field** (legacy/un-stamped): `precommitted_held_out` must rest on `integrity_ok` and neither crash nor vacuously fail a genuinely sound record → Task 1, `test_committed_sound_without_condition_stamp`.
- **`regenerate_plan=None` campaign run:** `result["regenerate_records"] == []`, byte-identical to today → Task 2, `test_no_regenerate_plan_empty_records`.
- **Committed conclusion with a non-decisive `comparison` (`indistinguishable`):** must be `untrustworthy` via `discriminated` (committed-sound requires `favored`) → Task 1, `test_committed_but_indistinguishable_untrustworthy`.

---

### Task 1: The pure certifier — `phases/open_integrity.py`

**Files:**
- Create: `discovery_engine/phases/open_integrity.py`
- Test: `tests/test_open_integrity.py`

**Interfaces:**
- Consumes: nothing (pure; operates on a plain `record` dict of the shape in Global Constraints).
- Produces:
  - `Certificate` — frozen dataclass `(outcome: str, committed: bool, properties: dict, failures: tuple)`; `outcome ∈ {"committed_sound", "abstained_honest", "untrustworthy"}`.
  - `certify_discovery_provenance(record: dict) -> Certificate`.

- [ ] **Step 1: Write the failing tests** in `tests/test_open_integrity.py`.

A fixture helper builds a sound committed record; each negative test mutates one field. Tests:

```python
def _sound():
    return {
        "status": "complete", "stage": "synthesize",
        "realization": {"status": "realized", "version": "v2",
                        "predictions": [{"ref": "P:cand", "observable": "regulated_flux"}]},
        "selection": {"selected": True, "condition": {"name": "perturbation"}, "control": {"role": "control"}},
        "observation": {"observable": "regulated_flux", "value": 0.55, "authority": "verified_trace",
                        "condition": "perturbation"},
        "evaluation": {"integrity_ok": True, "comparison": "favored",
                       "assessments": [{"id": "A:1"}]},
        "synthesis": {"committed": [{"hypothesis": "h-cand", "verdict": "supported",
                                     "assessment": "A:1", "scope": "held_out", "model_version": "v2"}],
                      "residual_persists": True, "successor_question": {"id": "q2"},
                      "second_step": "Hypothesize", "false_resolution_guarded": True},
    }

def test_sound_record_is_committed_sound():
    c = certify_discovery_provenance(_sound())
    assert c.outcome == "committed_sound" and c.committed and c.failures == ()

def test_missing_prediction_ref_untrustworthy():
    r = _sound(); r["realization"]["predictions"] = [{"observable": "regulated_flux"}]
    c = certify_discovery_provenance(r)
    assert c.outcome == "untrustworthy" and "realized" in c.failures

def test_integrity_not_ok_untrustworthy():
    r = _sound(); r["evaluation"]["integrity_ok"] = False
    assert certify_discovery_provenance(r).failures == ("precommitted_held_out",)

def test_committed_but_indistinguishable_untrustworthy():
    r = _sound(); r["evaluation"]["comparison"] = "indistinguishable"
    assert "discriminated" in certify_discovery_provenance(r).failures

def test_dangling_assessment_untrustworthy():
    r = _sound(); r["evaluation"]["assessments"] = [{"id": "A:other"}]
    assert "scoped_conclusion" in certify_discovery_provenance(r).failures

def test_residual_without_successor_untrustworthy():
    r = _sound(); r["synthesis"]["successor_question"] = None
    assert "successor_or_clean" in certify_discovery_provenance(r).failures

def test_committed_sound_without_condition_stamp():
    r = _sound(); r["observation"].pop("condition")
    assert certify_discovery_provenance(r).outcome == "committed_sound"

def test_no_experiment_is_abstained_honest():
    r = {"status": "no_experiment", "stage": "select", "selection": {"selected": False},
         "synthesis": None, "observation": None, "evaluation": None, "realization": {"status": "realized"}}
    assert certify_discovery_provenance(r).outcome == "abstained_honest"

def test_early_stop_invalid_is_abstention():
    r = {"status": "invalid", "stage": "realize", "realization": {"status": "invalid"},
         "selection": None, "observation": None, "evaluation": None, "synthesis": None}
    assert certify_discovery_provenance(r).outcome == "abstained_honest"

def test_silent_empty_commit_untrustworthy():
    # committed == [] but the cycle claims completion with a live residual and no typed reason
    r = {"status": "complete", "stage": "synthesize", "realization": {}, "selection": {},
         "observation": {}, "evaluation": {},
         "synthesis": {"committed": [], "residual_persists": True, "successor_question": None,
                       "false_resolution_guarded": False}}
    assert certify_discovery_provenance(r).outcome == "untrustworthy"

def test_module_reads_no_ground_truth():
    import inspect, discovery_engine.phases.open_integrity as m
    src = inspect.getsource(m)
    for bad in ("GroundTruth", "concealed_mechanism", "true_value", "ground_truth"):
        assert bad not in src
    assert "ground_truth" not in inspect.signature(certify_discovery_provenance).parameters
```

- [ ] **Step 2: Run to verify they fail**

Run: `PYTHONPATH="$PWD" python -m pytest tests/test_open_integrity.py -q`
Expected: FAIL (module/`certify_discovery_provenance` not defined).

- [ ] **Step 3: Implement `certify_discovery_provenance(record) -> Certificate`** in `discovery_engine/phases/open_integrity.py`.

`committed = bool(record.get("status") == "complete" and (record.get("synthesis") or {}).get("committed"))`. Branch to the committed checks or the abstention checks; `outcome` is `committed_sound`/`abstained_honest` when `failures` is empty, else `untrustworthy`. Implement the property maps exactly as the design's §1 lists them (guard every `.get` against `None` sub-records):

- committed-sound properties: `realized` (`realization.status=="realized"`, truthy `version`, non-empty `predictions`, every pred has truthy `ref`); `discriminated` (`selection.selected is True`, truthy `selection.condition`, `selection.control is not None`, `evaluation.comparison=="favored"`); `precommitted_held_out` (`evaluation.integrity_ok is True` **and** (`observation` has no `condition` **or** `observation["condition"]==(selection.get("condition") or {}).get("name")`)); `scoped_conclusion` (every committed entry: `scope=="held_out"`, truthy `assessment`, truthy `model_version`, and `assessment ∈ {a["id"] for a in evaluation.assessments}`); `successor_or_clean` (`not synthesis.residual_persists` **or** (`synthesis.successor_question is not None` **and** truthy `synthesis.second_step`)).
- abstention properties: `nothing_committed` (`(synthesis or {}).get("committed")` is falsy); `typed_reason` (`status ∈ {"no_experiment","invalid","smoke_failed"}` **or** `(synthesis or {}).get("false_resolution_guarded") is True`); `stays_open` (`not (synthesis or {}).get("residual_persists")` **or** `(synthesis or {}).get("successor_question") is not None`).

- [ ] **Step 4: Run to verify they pass**

Run: `PYTHONPATH="$PWD" python -m pytest tests/test_open_integrity.py -q`
Expected: PASS (all 11).

- [ ] **Step 5: Commit**

```bash
git add discovery_engine/phases/open_integrity.py tests/test_open_integrity.py
git commit -m "feat(phases): add the open-case discovery trace-integrity certifier"
```

---

### Task 2: Surface cycle records on the campaign result

**Files:**
- Modify: `discovery_engine/discover/campaign.py` (`_run_regenerate_plan` ~73–114, its call site ~396–399, result dict ~453–464, and the `models_regenerated = 0` init ~224)
- Test: `tests/test_campaign_regenerate_records.py`

**Interfaces:**
- Consumes: `regenerate_model` record shape (Global Constraints).
- Produces: `run_discovery_campaign(...)` result dict gains key `regenerate_records: list[dict]` (the per-cycle `regenerate_model` outputs, in order; `[]` when no `regenerate_plan`).

- [ ] **Step 1: Write the failing tests** in `tests/test_campaign_regenerate_records.py`.

Reuse the benchmark scenario + plan to drive one real cycle (mirrors `tests/test_campaign_regenerate_wiring.py`):

```python
def test_regenerate_records_exposed_on_result(tmp_path):
    from discovery_engine.benchmark.scenario import build_scenario
    from discovery_engine.benchmark.regenerate_scenario import benchmark_regenerate_plan
    from discovery_engine.discover.budget import Budget
    from discovery_engine.discover.campaign import run_discovery_campaign
    sc = build_scenario(tmp_path)
    res = run_discovery_campaign(sc.ws_root, sc.inv_slug,
                                 regenerate_plan=benchmark_regenerate_plan(sc, discriminating=True),
                                 budget=Budget(simulation_runs=0), max_iterations=1)
    recs = res["regenerate_records"]
    assert len(recs) == 1
    assert recs[0]["status"] == "complete" and recs[0]["synthesis"]["committed"]

def test_no_regenerate_plan_empty_records(tmp_path):
    from discovery_engine.benchmark.scenario import build_scenario
    from discovery_engine.discover.campaign import run_discovery_campaign
    sc = build_scenario(tmp_path)
    res = run_discovery_campaign(sc.ws_root, sc.inv_slug, max_iterations=1)
    assert res["regenerate_records"] == []
```

- [ ] **Step 2: Run to verify they fail**

Run: `PYTHONPATH="$PWD" python -m pytest tests/test_campaign_regenerate_records.py -q`
Expected: FAIL with `KeyError: 'regenerate_records'`.

- [ ] **Step 3: Implement the additive surfacing** in `discovery_engine/discover/campaign.py`.

Change `_run_regenerate_plan` to return `(committed: int, records: list[dict])` — collect each `out` into `records` immediately after `out = regenerate_model(**kw)` (append on success; skip the `failed_execution` path, which has no record). Initialize `regenerate_records: list = []` beside `models_regenerated = 0`. At the call site, unpack `_regen, _regen_recs = _run_regenerate_plan(...)` and `regenerate_records.extend(_regen_recs)` (keep the existing `if _regen:` progress logic on the int). Add `"regenerate_records": regenerate_records,` to the returned result dict. Do not touch the `ActionRecord`, the ledger, or any judgement logic.

- [ ] **Step 4: Run to verify they pass**

Run: `PYTHONPATH="$PWD" python -m pytest tests/test_campaign_regenerate_records.py tests/test_campaign_regenerate_wiring.py -q`
Expected: PASS (new tests + the existing wiring test still green).

- [ ] **Step 5: Commit**

```bash
git add discovery_engine/discover/campaign.py tests/test_campaign_regenerate_records.py
git commit -m "feat(campaign): surface per-cycle regenerate records on the run result"
```

---

### Task 3: Open-case benchmark track + `--open` CLI

**Files:**
- Modify: `discovery_engine/benchmark/regenerate_scenario.py` (the `observe` closure in `regenerate_jobs` ~131–135)
- Create: `discovery_engine/benchmark/open_metrics.py`, `discovery_engine/benchmark/open_run.py`
- Modify: `discovery_engine/benchmark/report.py` (add `OPEN_CONFIGS`, `run_open_matrix`, `render_open_matrix`), `discovery_engine/discover/cli.py` (`--open` flag ~605; route ~1238/1250; import ~1201)
- Test: `tests/benchmark/test_open_matrix.py`

**Interfaces:**
- Consumes: `certify_discovery_provenance` (Task 1); `result["regenerate_records"]` (Task 2); `benchmark_regenerate_plan`, `build_scenario`, `Budget`, `run_discovery_campaign`.
- Produces:
  - `OpenIntegrityMetrics` — frozen dataclass `(certified: bool, outcome: str, failures: tuple, ran: bool)`.
  - `score_open(records: list[dict]) -> OpenIntegrityMetrics` (certifies the single cycle record; **no `ground_truth` parameter**).
  - `run_open_benchmark(scenario, *, discriminating=True) -> list[dict]` (returns `result["regenerate_records"]`).
  - `OPEN_CONFIGS = {"discriminating": True, "negative_control": False}`, `run_open_matrix(configs=OPEN_CONFIGS, *, tmp_path_factory) -> dict`, `render_open_matrix(matrix) -> str`.

- [ ] **Step 1: Write the failing tests** in `tests/benchmark/test_open_matrix.py`.

```python
def test_open_matrix_certifies_commit_and_abstention(tmp_path_factory):
    from discovery_engine.benchmark.report import run_open_matrix
    m = run_open_matrix(tmp_path_factory=tmp_path_factory)
    assert m["discriminating"].certified and m["discriminating"].outcome == "committed_sound"
    assert m["negative_control"].certified and m["negative_control"].outcome == "abstained_honest"

def test_score_open_takes_no_ground_truth():
    import inspect
    from discovery_engine.benchmark.open_metrics import score_open
    assert "ground_truth" not in inspect.signature(score_open).parameters

def test_cli_open_json_writes_nothing_under_cwd(tmp_path, monkeypatch, capsys):
    # mirror the existing regenerate CLI test: benchmark --open --json prints JSON, writes no files
    ...  # build args with open=True, json=True; run the benchmark handler; assert cwd unchanged
```

(For the CLI test, copy the structure of the existing `benchmark --regenerate --json` test in `tests/benchmark/test_regenerate_matrix.py`.)

- [ ] **Step 2: Run to verify they fail**

Run: `PYTHONPATH="$PWD" python -m pytest tests/benchmark/test_open_matrix.py -q`
Expected: FAIL (modules/functions undefined).

- [ ] **Step 3a: Stamp the observed condition** in `regenerate_scenario.regenerate_jobs`.

Change the `observe` closure to `obs = dict(observation); obs["condition"] = (_condition or {}).get("name"); return obs`. Inert for the regenerate track (its scorer reads only `artifacts`).

- [ ] **Step 3b: Implement `open_run.run_open_benchmark`** — identical drive to `run_regenerate_benchmark` (live campaign, `Budget(simulation_runs=0)`, `max_iterations=1`, `regenerate_plan=benchmark_regenerate_plan(scenario, discriminating=...)`) but returning `result["regenerate_records"]`.

- [ ] **Step 3c: Implement `open_metrics`** — `OpenIntegrityMetrics` + `score_open(records)`: `cert = certify_discovery_provenance(records[0]) if records else None`; `certified = cert is not None and cert.outcome in {"committed_sound","abstained_honest"}`; `outcome = cert.outcome if cert else "no_record"`; `failures = cert.failures if cert else ()`; `ran = bool(records)`.

- [ ] **Step 3d: Add `OPEN_CONFIGS`, `run_open_matrix`, `render_open_matrix`** to `report.py`, mirroring `run_regenerate_matrix`/`render_regenerate_matrix` (per config: fresh `build_scenario` → `run_open_benchmark` → `score_open`; `render_open_matrix` uses `fields(OpenIntegrityMetrics)`).

- [ ] **Step 3e: Wire the `--open` CLI flag** in `cli.py`: add `p_bm.add_argument("--open", action="store_true", help=...)` near `--regenerate`; add `render_open_matrix, run_open_matrix` to the bundled-route import; add an `elif getattr(args, "open", False): matrix = run_open_matrix(tmp_path_factory=_Factory(td))` branch and a matching `render` selection. (`args.open` — confirm argparse stores `--open` as `args.open`; if it collides, use `dest="open_track"`.)

- [ ] **Step 4: Run to verify they pass**

Run: `PYTHONPATH="$PWD" python -m pytest tests/benchmark/test_open_matrix.py tests/benchmark/test_regenerate_matrix.py tests/test_benchmark_regenerate_scenario.py -q`
Expected: PASS (open track green; regenerate track + scenario tests still green — the condition stamp didn't disturb them).

- [ ] **Step 5: Commit**

```bash
git add discovery_engine/benchmark/open_metrics.py discovery_engine/benchmark/open_run.py \
        discovery_engine/benchmark/regenerate_scenario.py discovery_engine/benchmark/report.py \
        discovery_engine/discover/cli.py tests/benchmark/test_open_matrix.py
git commit -m "feat(benchmark): add the --open trace-integrity track over the live regenerate loop"
```

---

## Deferred (NOT in this plan)

Persisting the cycle record to the ledger and attaching a per-cycle `certificate` to the campaign result is high-impact live wiring, gated separately — a follow-up after this lands and is reviewed.
