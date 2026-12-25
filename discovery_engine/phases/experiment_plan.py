"""Canonical run-spec normalization — the experiment-planning spine (Master Blueprint Increment 4,
Step 1: Normalize).

An experiment plan must not re-run an identical deterministic condition merely because two competing
hypotheses asked for it: one canonical run serves every prediction that shares the deterministic
effect. This module normalizes each requested condition into a canonical run specification whose
``spec_id`` is content-addressed over the DETERMINISTIC fields only (source/model, intervention,
initial state, protocol, horizon, solver, measure) — seed/replicate are kept out of it, so two
conditions with the same deterministic effect collapse to one spec (the dedup target) while
stochastic repeats stay distinct. Candidate-prediction runs and reference-measurement runs carry
distinct roles and are never deduped together.

Pure; AI-free. Consumes the Increment-3 registered-prediction condition (``prediction_ref`` +
``condition``), so each planned run is traceable to the predictions it serves.
"""
from __future__ import annotations

import hashlib
import json

CANDIDATE = "candidate_prediction"       # a run that tests a hypothesis prediction
REFERENCE = "reference_measurement"      # a run that establishes an empirical reference, not a test

#: The deterministic fields that fix a run's effect — the content of ``spec_id``. seed/replicate
#: are deliberately excluded so stochastic repeats of the same condition stay distinct.
_DETERMINISTIC = ("model", "intervention", "initial_state", "protocol", "horizon", "solver", "measure")


def _canon(payload) -> str:
    return json.dumps(payload, sort_keys=True, default=str)


def _norm_token(v) -> str:
    """Normalize a control/intervention token for EXACT matching (lowercase, strip, drop ``-``/``_``
    so ``passive-force`` ≡ ``passive_force``). Never used as a substring test."""
    return str(v).strip().lower().replace("-", "").replace("_", "")


def _norm_request(request: dict, *, role: str | None = None) -> dict:
    """The normalized deterministic fields of a requested condition, tolerant of legacy key names
    (``when``→intervention, ``source``/``composite``→model, ``observable``→measure)."""
    r = request or {}
    return {
        "model": r.get("model") or r.get("source") or r.get("composite"),
        "intervention": r.get("intervention") or r.get("when") or {},
        "initial_state": r.get("initial_state") or {},
        "protocol": r.get("protocol"),
        "horizon": r.get("horizon"),
        "solver": r.get("solver"),
        "measure": r.get("measure") or r.get("observable"),
        "role": role or r.get("role") or CANDIDATE,
    }


def _spec_id(norm: dict) -> str:
    key = {k: norm.get(k) for k in _DETERMINISTIC}
    key["role"] = norm.get("role")
    return "run:" + hashlib.sha256(_canon(key).encode()).hexdigest()[:12]


def _replicate_of(request: dict):
    """A distinct replicate token (seed/replicate) for a request, or ``None`` for a single
    deterministic run. Two requests that differ only here are stochastic repeats — kept distinct."""
    r = request or {}
    seed, rep = r.get("seed"), r.get("replicate")
    if seed is None and rep is None:
        return None
    return {k: v for k, v in (("seed", seed), ("replicate", rep)) if v is not None}


def canonical_run_spec(request: dict, *, role: str | None = None) -> dict:
    """Normalize one requested experimental condition into a canonical run specification. The
    ``spec_id`` is content-addressed over the deterministic fields + role, so an identical
    deterministic condition yields an identical id regardless of which prediction asked for it, and
    seed/replicate never change it. Pure."""
    norm = _norm_request(request, role=role)
    rep = _replicate_of(request)
    ref = (request or {}).get("prediction_ref")
    spec = {
        "spec_id": _spec_id(norm),
        **norm,
        "prediction_refs": [ref] if ref else [],
        "replicates": [rep] if rep else [],
    }
    if (request or {}).get("needs_author"):
        spec["needs_author"] = True
    return spec


def plan_runs(requests: list, *, role: str | None = None) -> list:
    """Group requested conditions into canonical run specs: one spec per deterministic effect (per
    role), carrying the union of the ``prediction_refs`` it serves and the distinct ``replicates``
    requested. Equivalent deterministic conditions across competing predictions collapse to a single
    run (0 unplanned equivalent deterministic repeats); distinct seeds stay as separate replicates.
    Returns specs sorted by ``spec_id``. Pure."""
    by_spec: dict = {}
    for req in requests or []:
        if not isinstance(req, dict):
            continue
        spec = canonical_run_spec(req, role=role)
        cur = by_spec.get(spec["spec_id"])
        if cur is None:
            by_spec[spec["spec_id"]] = spec
            continue
        for ref in spec["prediction_refs"]:
            if ref not in cur["prediction_refs"]:
                cur["prediction_refs"].append(ref)
        for rep in spec["replicates"]:
            if rep not in cur["replicates"]:
                cur["replicates"].append(rep)
    for spec in by_spec.values():
        spec["prediction_refs"].sort()
        spec["replicates"].sort(key=_canon)      # order-independent canonical spec
    return [by_spec[k] for k in sorted(by_spec)]


# --- Step 2: required-arm completion -----------------------------------------------------------

def _study_param_keys(study_spec: dict) -> set:
    """Every parameter key the study's baseline + variant arms expose — the port/parameter space an
    intervention key must resolve against."""
    keys: set = set()
    s = study_spec or {}
    for arm in (s.get("baseline") or []) + (s.get("variants") or []):
        if isinstance(arm, dict) and isinstance(arm.get("params"), dict):
            keys.update(arm["params"])
    return keys


def _study_measures(study_spec: dict) -> set:
    """The observables the study can measure — its declared ``observables`` plus the observable of
    each behavior test. An arm's ``measure`` must be one of these (measurement capability)."""
    s = study_spec or {}
    out = {str(o) for o in (s.get("observables") or [])}
    for t in s.get("behavior_tests") or []:
        if isinstance(t, dict):
            m = t.get("measure")
            obs = (m.get("observable") or m.get("path")) if isinstance(m, dict) else m
            if obs:
                out.add(str(obs))
    return out


def required_arms(specs: list) -> dict:
    """Partition planned run specs into ``controls`` (no intervention — the baseline/control) and
    ``interventions`` (a positive condition under test). Pure."""
    controls = [s for s in specs or [] if not (s.get("intervention") or {})]
    interventions = [s for s in specs or [] if (s.get("intervention") or {})]
    return {"controls": controls, "interventions": interventions}


def validate_plan(specs: list, study_spec: dict | None = None, *,
                  required_controls: list | None = None) -> dict:
    """Whether a run plan is COMPLETE enough to resolve its comparison — mandatory control, at least
    one intervention contrast, every arm resolvable (no unauthored arm, every intervention key in
    the study's parameter space, every measure emittable). Returns
    ``{complete, blocking, controls, interventions}``; an incomplete plan is BLOCKED, never patched
    with a fabricated arm (the blueprint's "incomplete cannot be resolved"). Pure."""
    specs = specs or []
    arms = required_arms(specs)
    blocking: list = []
    if not arms["controls"]:
        blocking.append({"issue": "missing_control", "detail": "no baseline/control arm (empty intervention)"})
    if not arms["interventions"]:
        blocking.append({"issue": "no_intervention_contrast", "detail": "no arm under test to contrast the control"})

    pkeys = _study_param_keys(study_spec) if study_spec is not None else None
    measures = _study_measures(study_spec) if study_spec is not None else None
    for s in specs:
        if s.get("needs_author"):
            blocking.append({"issue": "needs_author", "spec_id": s.get("spec_id"),
                             "detail": "arm needs hand authoring (a non-parameter condition)"})
        iv = s.get("intervention") or {}
        if pkeys is not None:
            for k in iv:
                if k not in pkeys:
                    blocking.append({"issue": "unresolved_parameter_key", "spec_id": s.get("spec_id"),
                                     "key": k, "detail": "intervention key is not in the study's parameter space"})
        m = s.get("measure")
        if measures is not None and m and str(m) not in measures:
            blocking.append({"issue": "measurement_capability", "spec_id": s.get("spec_id"),
                             "measure": m, "detail": "the model cannot emit this measure"})

    # Exact token match (never a substring: a required 'o2' must not be satisfied by a 'co2' key).
    present: set = set()
    for s in specs:
        for k, v in (s.get("intervention") or {}).items():
            present.add(_norm_token(k))
            present.add(_norm_token(v))
            present.add(_norm_token(f"{k}={v}"))
    for req in required_controls or []:
        if _norm_token(req) not in present:
            blocking.append({"issue": "missing_required_control", "control": req})

    return {"complete": not blocking, "blocking": blocking,
            "controls": arms["controls"], "interventions": arms["interventions"]}


# --- Step 5: the composed planner + runtime invariants -----------------------------------------

def plan_experiments(requests: list, *, study_spec: dict | None = None, budget: float | None = None,
                     completed_spec_ids=None, observations: list | None = None,
                     required_controls: list | None = None, cost_of=None) -> dict:
    """Compose the experiment-planning pipeline into one call: normalize + dedup (Step 1) →
    required-arm validation (Step 2) → reuse detection (Step 3) → budget reservation (Step 4) → the
    typed stop (Step 4). Returns ``{specs, validation, reuse_spec_ids, allocation, stop}``.

    The runtime invariants hold by construction: identical deterministic conditions across competing
    predictions become ONE spec (never rerun by hypothesis label); an arm in ``completed_spec_ids``
    is not re-reserved (crash-resume never duplicates completed work); an observation that already
    covers a condition is charged 0; and the ``stop`` names why the plan halts (or ``None`` to
    proceed). Pure; composes the existing stage functions — no new scoring path."""
    from discovery_engine.phases.experiment_budget import allocate_budget, plan_stop
    from discovery_engine.phases.experiment_utility import observation_reuse_sufficient

    specs = plan_runs(requests)
    reuse_spec_ids = set()
    if observations:
        for s in specs:
            if observation_reuse_sufficient(s.get("measure"), s.get("intervention") or {},
                                            observations).get("sufficient"):
                reuse_spec_ids.add(s.get("spec_id"))

    validation = validate_plan(specs, study_spec, required_controls=required_controls)
    allocation = allocate_budget(specs, budget=budget, completed_spec_ids=completed_spec_ids,
                                 reuse_spec_ids=reuse_spec_ids, cost_of=cost_of)
    runnable = bool(allocation["reserved"] or allocation["reused"] or allocation["already_complete"])
    stop = plan_stop(
        any_admissible=runnable,
        awaiting_author=any(b.get("issue") == "needs_author" for b in validation["blocking"]),
        within_budget=not allocation["partial"],
    )
    return {"specs": specs, "validation": validation, "reuse_spec_ids": sorted(reuse_spec_ids),
            "allocation": allocation, "stop": stop}
