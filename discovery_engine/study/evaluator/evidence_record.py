"""EvidenceRecord — a quantitative predicted-vs-observed comparison with uncertainty.

Grading today answers pass/fail (``computed_outcomes``). The rubric and the out-of-sample
gate need the *quantitative* record: what the model/hypothesis predicted (with uncertainty),
what was observed, the signed residual, and whether the observation sits within the predicted
uncertainty — stamped with an immutable source (run, model version, grader).

This module DERIVES that record from data already on disk (``computed_outcomes`` +
``behavior_tests[].pass_if``); it does not touch the grading writer, so it adds no risk to the
measured path. ``holdout=True`` records are produced by the held-out evaluator
(``benchmark/holdout.py``) for conditions the engine never fit on. Pure; AI-free.
"""
from __future__ import annotations


def _num(v) -> float | None:
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, dict):
        for k in ("value", "mean", "scalar"):
            if k in v:
                return _num(v[k])
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def band_prediction(pass_if: dict) -> tuple[float | None, float | None]:
    """A ``(value, uncertainty)`` point prediction summarizing an acceptance band.

    range ``{low, high}`` -> (midpoint, half-width); threshold ``{op, value|threshold}`` ->
    (threshold, None); equality ``{value, tolerance|epsilon}`` -> (value, tolerance). Pure."""
    if not isinstance(pass_if, dict):
        return None, None
    lo, hi = _num(pass_if.get("low")), _num(pass_if.get("high"))
    if lo is not None and hi is not None:
        return (lo + hi) / 2.0, abs(hi - lo) / 2.0
    thr = _num(pass_if.get("threshold"))
    if thr is not None:
        return thr, None
    val = _num(pass_if.get("value"))
    if val is not None:
        unc = _num(pass_if.get("tolerance"))
        if unc is None:
            unc = _num(pass_if.get("epsilon"))
        return val, unc
    return None, None


def build_evidence_record(observable: str, *, predicted: dict, observed: dict,
                          source: dict | None = None, conditions=None,
                          holdout: bool = False) -> dict:
    """Assemble an EvidenceRecord, computing ``residual`` and ``within_uncertainty``.

    ``predicted`` / ``observed`` are mappings carrying at least ``value`` (and optional
    ``uncertainty``); ``predicted`` may also carry the summarized ``band``. Pure."""
    pred = predicted if isinstance(predicted, dict) else {"value": _num(predicted)}
    obs = observed if isinstance(observed, dict) else {"value": _num(observed)}
    pv, ov = _num(pred.get("value")), _num(obs.get("value"))
    unc = _num(pred.get("uncertainty"))
    residual = (ov - pv) if (ov is not None and pv is not None) else None
    within = (abs(residual) <= unc) if (residual is not None and unc is not None) else None
    rec: dict = {
        "observable": str(observable),
        "predicted": {"value": pv, **({"uncertainty": unc} if unc is not None else {}),
                      **({"band": pred["band"]} if isinstance(pred.get("band"), dict) else {})},
        "observed": {"value": ov,
                     **({"uncertainty": _num(obs.get("uncertainty"))}
                        if _num(obs.get("uncertainty")) is not None else {})},
        "residual": residual,
        "within_uncertainty": within,
        "holdout": bool(holdout),
        "source": dict(source or {}),
    }
    if conditions is not None:
        rec["conditions"] = conditions
    return rec


def _tests_by_name(study: dict) -> dict:
    out = {}
    for t in (study.get("behavior_tests") or study.get("tests") or []):
        if isinstance(t, dict) and t.get("name"):
            out[t["name"]] = t
    return out


def _observable_of(test: dict, name: str) -> str:
    measure = test.get("measure") if isinstance(test, dict) else None
    if isinstance(measure, dict):
        for k in ("observable", "path"):
            if str(measure.get(k) or "").strip():
                return str(measure[k])
    return name


def evidence_records_for_run(study: dict, run: dict) -> dict:
    """Derive ``{test_name: EvidenceRecord}`` for one run, from its ``computed_outcomes``
    (observed) and the study's ``behavior_tests[].pass_if`` (predicted band). Pure."""
    tests = _tests_by_name(study or {})
    co = (run or {}).get("computed_outcomes") or {}
    grader = ((co.get("_grader") or {}).get("version")) if isinstance(co.get("_grader"), dict) else None
    source_base = {
        "run_id": run.get("run_id") or run.get("id") or run.get("name"),
        "model_version": run.get("model_version"),
        "grader": grader,
    }
    out: dict = {}
    for tname, entry in co.items():
        if tname.startswith("_") or not isinstance(entry, dict):
            continue
        test = tests.get(tname, {})
        value, unc = band_prediction(test.get("pass_if") or {})
        pred = {"value": value}
        if unc is not None:
            pred["uncertainty"] = unc
        if isinstance(test.get("pass_if"), dict):
            pred["band"] = test["pass_if"]
        out[tname] = build_evidence_record(
            _observable_of(test, tname),
            predicted=pred,
            observed={"value": _num(entry.get("measured_value"))},
            source={**source_base, "method": entry.get("evaluated_by")},
            conditions=run.get("params"))
    return out


# --------------------------------------------------------------------------------------------
# Observation spine (Master Blueprint Increment 2): a typed, per-arm, content-addressed
# measurement extracted from an EXACT recorded run. Where an EvidenceRecord joins a prediction to
# an observation (the Evaluate operation, Increment 3), an Observation is the measured side ALONE —
# an independent authority with a stable identity, so a finding becomes a projection OF
# observations rather than the only place a measurement lives. Pure, read-only: it never
# interpolates or invents a value; a missing/non-numeric measurement is a typed status, not a
# fabricated number.
# --------------------------------------------------------------------------------------------

import hashlib as _hashlib
import json as _json

OBS_OK = "ok"                      # a numeric measurement extracted from the trace
OBS_FAILED_MEASURE = "failed_measure"   # the arm ran/graded but the measurement is missing/non-numeric
OBS_MISSING_ARM = "missing_arm"    # a required (arm, observable) has no graded run at all

#: A graded simulation run is a MODEL implication, not an empirical measurement of the world
#: (blueprint W/M/P distinction). Runs may override via ``run["source_kind"]``.
_DEFAULT_SOURCE_KIND = "candidate_model_prediction"


def _canon_hash(payload) -> str:
    return _hashlib.sha256(_json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()[:12]


def condition_ref(run: dict) -> str:
    """Stable content-addressed id for a run's experimental condition (canonical params +
    model version). The SAME conditions yield the SAME ref, so observations are comparable by
    condition without matching prose or file names. Pure."""
    params = run.get("params") if isinstance(run.get("params"), dict) else {}
    return "C:" + _canon_hash({"params": params, "model_version": run.get("model_version")})


def observation_record(study: dict, run: dict, test_name: str, entry: dict) -> dict:
    """One typed per-arm Observation from a graded ``computed_outcomes`` entry.

    The ``id`` is content-addressed over ``(run_ref, measure_ref, value, extraction_method)``, so
    re-grading the UNCHANGED trace under the SAME method yields the SAME observation identity
    (idempotence), while a different measured value is correctly a different observation. Pure."""
    test = _tests_by_name(study or {}).get(test_name, {})
    observable = _observable_of(test, test_name)
    value = _num(entry.get("measured_value"))
    run_ref = run.get("run_id") or run.get("id") or run.get("name")
    co = (run or {}).get("computed_outcomes") or {}
    grader = ((co.get("_grader") or {}).get("version")) if isinstance(co.get("_grader"), dict) else None
    mv = None
    measure = test.get("measure") if isinstance(test.get("measure"), dict) else {}
    if measure.get("version") is not None:
        mv = str(measure["version"])
    measure_ref = observable + (f"@{mv}" if mv else "")
    method = entry.get("evaluated_by")
    status = OBS_OK if value is not None else OBS_FAILED_MEASURE
    rec: dict = {
        "id": "obs:" + _canon_hash([run_ref, measure_ref, value, method]),
        "status": status,
        "arm": run.get("name"),
        "observable": observable,
        "measure_ref": measure_ref,
        "condition_ref": condition_ref(run),
        "source": {"kind": run.get("source_kind") or _DEFAULT_SOURCE_KIND,
                   "run_ref": run_ref, "model_version": run.get("model_version"), "grader": grader},
        "value": value,
        "extraction_method": method,
        # a measurement is a verified_trace only when it actually came from a recorded run with a value
        "authority": "verified_trace" if (run_ref and value is not None) else "unverified",
    }
    unc = _num(entry.get("uncertainty"))
    if unc is not None:
        rec["uncertainty"] = {"value": unc}
    return rec


def observations_for_run(study: dict, run: dict) -> dict:
    """``{test_name: Observation}`` for one run/arm, over its graded tests. Keyed by the TEST, not
    the observable, so two tests that resolve to the SAME observable never collide (last-wins). Pure."""
    co = (run or {}).get("computed_outcomes") or {}
    out: dict = {}
    for tname, entry in co.items():
        if tname.startswith("_") or not isinstance(entry, dict):
            continue
        out[tname] = observation_record(study, run, tname, entry)
    return out


def observations_for_study(study: dict) -> dict:
    """``{arm_key: {test_name: Observation}}`` across a study's graded runs. Keyed by test (not
    observable) so same-observable tests stay distinct. Pure."""
    out: dict = {}
    for run in (study or {}).get("runs") or []:
        if not isinstance(run, dict):
            continue
        key = run.get("name") or run.get("run_id") or run.get("id")
        if key is None:
            continue
        recs = observations_for_run(study, run)
        if recs:
            out[key] = recs
    return out


def required_arm_coverage(study: dict, required: list) -> list:
    """Coverage of a required ``[(arm, observable)]`` set against the study's graded runs.

    Returns one record per requirement: the matching Observation, or a typed ``missing_arm`` /
    ``failed_measure`` status when no graded value exists. A missing or failed measurement stays
    EXPLICIT — never a silently invented finding (blueprint acceptance: coverage + failure
    semantics). Pure, read-only."""
    by_arm = observations_for_study(study)
    out: list = []
    for arm, observable in required or []:
        obs = next((o for o in (by_arm.get(arm) or {}).values()
                    if o.get("observable") == observable), None)
        if obs is None:
            out.append({"status": OBS_MISSING_ARM, "arm": arm, "observable": observable,
                        "reason": "no graded run for this required arm/observable"})
        else:
            out.append(obs)
    return out


def observation_evidence_parity(study: dict) -> list:
    """Parity check (Master Blueprint Increment 2, Step 5): every per-arm Observation value must
    equal the legacy EvidenceRecord observed value for the same ``(run, observable)``. Returns the
    list of mismatches — empty when the measured spine and the legacy evidence path agree, as they
    must. A regression guard: if a future change lets observation extraction diverge from evidence
    extraction (range/threshold/time-dependent readouts included), this surfaces it. Pure."""
    out: list = []
    for run in (study or {}).get("runs") or []:
        if not isinstance(run, dict):
            continue
        key = run.get("name") or run.get("run_id") or run.get("id")
        obs_by = observations_for_run(study, run)        # {test_name: Observation}
        for tname, ev in evidence_records_for_run(study, run).items():
            obs = obs_by.get(tname)                        # match per TEST, immune to observable collision
            ev_val = (ev.get("observed") or {}).get("value")
            obs_val = obs.get("value") if obs else None
            if obs is None or obs_val != ev_val:
                out.append({"run": key, "test": tname, "observable": ev.get("observable"),
                            "observation_value": obs_val, "evidence_value": ev_val})
    return out


def observations_available_to_evaluation(study: dict) -> dict:
    """The graded measurements a study exposes to Evaluate, ``{arm: {observable: value}}``, derived
    from the Observation spine (Increment 2 Step 5 acceptance: "graded formerly finding-less runs
    available to evaluation"). A graded run contributes its measurements even with NO finding
    skeleton, and a failed/missing measurement is simply absent — never a fabricated value. Pure."""
    out: dict = {}
    for arm, by_test in observations_for_study(study).items():
        vals: dict = {}
        for rec in by_test.values():
            if rec.get("status") == OBS_OK and rec.get("value") is not None:
                vals[rec.get("observable")] = rec.get("value")
        if vals:
            out[arm] = vals
    return out


def evidence_records_for_study(study: dict) -> dict:
    """Derive ``{run_key: {test_name: EvidenceRecord}}`` across all of a study's runs. Pure."""
    out: dict = {}
    for run in (study or {}).get("runs") or []:
        if not isinstance(run, dict):
            continue
        key = run.get("name") or run.get("run_id") or run.get("id")
        if key is None:
            continue
        recs = evidence_records_for_run(study, run)
        if recs:
            out[key] = recs
    return out
