"""Competing-hypotheses support roll-up (critique #6 + #16).

A skeptical reviewer of a multi-study investigation asks: *which competing
explanations did you actually put forward, and what does the accumulated
evidence do to each one?* The framework already records, per study, the
quantitative evidence (``findings[].evidence.observed`` keyed by measure) and
the Decide-phase competing explanations
(``discovery_implications.alternate_hypotheses``). This module folds those into
a per-hypothesis ``support_log`` — a transparent ▲supports / ▼weakens /
⊘excludes tally (NOT a Bayesian update).

Shapes (all OPTIONAL, additive)
-------------------------------
investigation.yaml::

    hypotheses:
      - id: closure-without-viability
        statement: "Operational closure can hold without viability."
        predictions:
          - observable: closure_gap
            expected: {low: 0.0, high: 0.1}
          - observable: survival_advantage
            expected: {op: "<=", value: 0.0}
        status: open
        support_log:        # COMPUTED by rollup_support — do not author
          - {study: study-1, observation: "closure_gap=0.04 vs {low:0,high:0.1}", delta: supports}

study.yaml (a study's Decide-phase synthesis can link to a hypothesis)::

    discovery_implications:
      alternate_hypotheses:
        - claim: "Survival gain is plain movement-to-resources."
          hypothesis_id: closure-without-viability   # links to inv hypothesis
          status: excluded                            # excluded | not-excluded | untested
          evidence_for: ["..."]
          evidence_against: ["non-sensing motile control still gains"]

Everything here is pure and deterministic (no LLM/AI) so the AI-free dashboard
can call it directly.
"""
from __future__ import annotations

from typing import Any

# The three delta verbs a support_log entry can carry (the #6 contract).
SUPPORTS = "supports"
WEAKENS = "weakens"
EXCLUDES = "excludes"

# Relative tolerance for matching an observed scalar to a scalar ``expected``
# (when no band / operator is given). Deterministic; documented for callers.
_SCALAR_REL_TOL = 0.05


def _as_list(v: Any) -> list:
    return v if isinstance(v, list) else ([] if v is None else [v])


def _study_slug(study: dict) -> str:
    s = study or {}
    return s.get("name") or s.get("slug") or "study"


def _findings(study: dict) -> list[dict]:
    out: list[dict] = []
    for f in _as_list((study or {}).get("findings")):
        if isinstance(f, dict):
            out.append(f)
        elif isinstance(f, str):
            out.append({"statement": f})
    return out


def _finding_measure_observed(finding: dict) -> tuple[str | None, Any]:
    """Return ``(measure_name, observed_value)`` for a finding.

    The measure name is keyed primarily off ``evidence.measure`` /
    ``evidence.observable`` / ``evidence.from_test`` (the per-finding contract),
    falling back to the finding's own ``measure`` / ``name``. The observed value
    is ``evidence.observed`` (written by the finding-observations pass), falling
    back to ``evidence.measured_value``. Either may be ``None`` when absent.
    """
    ev = finding.get("evidence") if isinstance(finding.get("evidence"), dict) else {}
    measure = None
    for k in ("measure", "observable", "from_test"):
        v = ev.get(k)
        if isinstance(v, str) and v.strip():
            measure = v.strip()
            break
    if measure is None:
        for k in ("measure", "observable", "name"):
            v = finding.get(k)
            if isinstance(v, str) and v.strip():
                measure = v.strip()
                break
    observed = ev.get("observed")
    if observed is None:
        observed = ev.get("measured_value")
    return measure, observed


def _to_float(v: Any) -> float | None:
    try:
        if isinstance(v, bool):
            return None
        return float(v)
    except (TypeError, ValueError):
        return None


def _expected_band(expected: Any) -> dict | None:
    """Extract a structured band/operator from a prediction's ``expected``.

    Returns ``{"low": .., "high": ..}`` / ``{"threshold": ..}`` /
    ``{"op": "<=", "value": ..}`` / ``{"value": ..}`` when numeric bounds are
    present; ``None`` for a non-numeric / unparseable expected.
    """
    if isinstance(expected, dict):
        band: dict = {}
        for k in ("low", "high", "threshold", "value"):
            if isinstance(expected.get(k), (int, float)) and not isinstance(expected.get(k), bool):
                band[k] = float(expected[k])
        # A symmetric tolerance for zero-centred ops (consistent_with_zero): the
        # noise floor / epsilon the observed must fall within of zero.
        for k in ("tolerance", "epsilon"):
            if isinstance(expected.get(k), (int, float)) and not isinstance(expected.get(k), bool):
                band["tolerance"] = float(expected[k])
                break
        op = expected.get("op")
        if isinstance(op, str) and op.strip():
            band["op"] = op.strip()
        return band or None
    f = _to_float(expected)
    if f is not None:
        return {"value": f}
    # Tolerate a prose ``expected`` that LEADS with a comparator + number, e.g.
    # "<= 0 (closed) for the genuine loop" or "> 0 — opens the gap". Authors
    # write predictions as readable sentences; parse the machine-comparable head.
    if isinstance(expected, str):
        import re
        m = re.match(r"\s*(<=|>=|==|!=|<|>|=)?\s*(-?\d+(?:\.\d+)?)", expected)
        if m:
            op, num = m.group(1), float(m.group(2))
            if not op or op == "=":
                return {"value": num}
            return {"op": "==" if op == "=" else op, "value": num}
    return None


def _evaluate(observed: float, band: dict) -> bool:
    """Pure predicate: does ``observed`` satisfy the expected band/operator?"""
    op = band.get("op")
    if "low" in band and "high" in band:
        return band["low"] <= observed <= band["high"]
    if op in ("<=", "lte"):
        ref = band.get("value", band.get("threshold"))
        return ref is not None and observed <= ref
    if op in (">=", "gte"):
        ref = band.get("value", band.get("threshold"))
        return ref is not None and observed >= ref
    if op == "<":
        ref = band.get("value", band.get("threshold"))
        return ref is not None and observed < ref
    if op == ">":
        ref = band.get("value", band.get("threshold"))
        return ref is not None and observed > ref
    if op in ("==", "eq"):
        ref = band.get("value", band.get("threshold"))
        return ref is not None and observed == ref
    if op in ("!=", "ne"):
        ref = band.get("value", band.get("threshold"))
        return ref is not None and observed != ref
    if op in ("consistent_with_zero", "near_zero", "approx_zero", "approximately_zero"):
        # Zero-centred op: observed must fall within an epsilon band of zero. The
        # epsilon is the test's tolerance/value/threshold (ideally the measurement
        # noise floor). Without one the claim is unbounded and cannot be refuted
        # numerically, so return True rather than FALSE-CONTRADICT a run-backed
        # finding (the prior fall-through to `return False` did exactly that).
        eps = band.get("tolerance", band.get("value", band.get("threshold")))
        if eps is None:
            return True
        return abs(observed) <= abs(float(eps))
    if "threshold" in band:
        # Bare threshold with no operator → default to >= (the common "at least"
        # acceptance reading); documented contract.
        return observed >= band["threshold"]
    if "value" in band:
        ref = band["value"]
        if ref == 0:
            return observed == 0
        return abs(observed - ref) / abs(ref) <= _SCALAR_REL_TOL
    return False


def _conditions_match(when: Any, finding_conditions: Any) -> bool:
    """Does a finding measured under ``finding_conditions`` test a prediction made
    ``when`` a regime holds? An unconditional prediction (no ``when``) matches any
    finding. A conditional prediction matches only a finding whose ``conditions``
    name the same regime for every key in ``when`` — so a result measured in one
    regime neither confirms nor refutes a prediction made about another."""
    if not when:
        return True
    if not isinstance(when, dict) or not isinstance(finding_conditions, dict):
        return False
    for k, v in when.items():
        if k not in finding_conditions:   # the finding never established this regime
            return False
        if str(finding_conditions.get(k)).strip().lower() != str(v).strip().lower():
            return False
    return True


def _finding_run_id(finding: dict):
    """The id of the run that produced a finding — its ``provenance.run_ids[0]`` else
    ``evidence.from_run`` — carried into the anomaly's request context (E0.4). ``None``
    when the finding records no run."""
    prov = finding.get("provenance") if isinstance(finding.get("provenance"), dict) else {}
    rids = _as_list(prov.get("run_ids"))
    if rids:
        return str(rids[0])
    ev = finding.get("evidence") if isinstance(finding.get("evidence"), dict) else {}
    fr = ev.get("from_run")
    return str(fr) if fr else None


def _finding_arm_params(finding: dict, study: dict) -> dict:
    """The parameter settings of the ARM a finding was measured under — the
    ``evidence.params`` it carries, else the params of the ``evidence.variant`` arm
    resolved from the study's ``variants[]`` (which E1.4 fills). An empty dict means
    the baseline arm (no intervention)."""
    ev = finding.get("evidence") if isinstance(finding.get("evidence"), dict) else {}
    if isinstance(ev.get("params"), dict):
        return ev["params"]
    variant = ev.get("variant")
    if variant:
        for v in (study or {}).get("variants") or []:
            if isinstance(v, dict) and v.get("name") == variant and isinstance(v.get("params"), dict):
                return v["params"]
    return {}


def _intervention_match(intervention: Any, arm_params: dict) -> bool:
    """Does a finding measured under ``arm_params`` test a prediction made for the
    ``intervention`` arm (E0.3)? An EMPTY intervention is the BASELINE prediction — it
    is tested ONLY by the baseline finding (no arm params), never pooled across every
    arm (the colony bug: a 'when baseline' prediction scored against all four regimes).
    A non-empty intervention matches a finding whose arm sets the same value for every
    intervention key."""
    iv = intervention or {}
    ap = arm_params or {}
    if not iv:
        return not ap                      # baseline prediction ↔ baseline finding only
    if not isinstance(iv, dict):
        return False
    for k, v in iv.items():
        if k not in ap or str(ap[k]).strip().lower() != str(v).strip().lower():
            return False
    return True


def score_support(hypothesis: dict, study_specs: list[dict]) -> list[dict]:
    """Tally the quantitative support each study lends a hypothesis (#16).

    For each study finding carrying an ``evidence.observed`` keyed by a measure
    that matches one of the hypothesis ``predictions[].observable``, compare the
    observed value to the prediction's ``expected`` band/operator → a
    ``supports`` / ``weakens`` entry. A prediction may be **conditional**
    (``when: {regime: value}``); it is tested only by a finding whose
    ``evidence.conditions`` name the same regime, so a result measured in one
    regime does not spuriously confirm or weaken a claim about another. A
    transparent tally, NOT a Bayesian update.

    Returns ``list[{study, observation, delta, discriminating}]``. Only findings
    whose measure matches a prediction (under a compatible condition) AND carry a
    numeric observed value are included.
    """
    hypothesis = hypothesis or {}
    preds: list[dict] = []
    for p in _as_list(hypothesis.get("predictions")):
        if not isinstance(p, dict):
            continue
        obs = p.get("observable")
        if isinstance(obs, str) and obs.strip():
            preds.append({"obs": obs.strip().lower(), "expected": p.get("expected"),
                          "when": p.get("when"), "intervention": p.get("intervention")})
    if not preds:
        return []

    log: list[dict] = []
    for study in study_specs or []:
        if not isinstance(study, dict):
            continue
        slug = _study_slug(study)
        for finding in _findings(study):
            measure, observed = _finding_measure_observed(finding)
            if not measure:
                continue
            ov = _to_float(observed)
            if ov is None:
                continue
            ev = finding.get("evidence") if isinstance(finding.get("evidence"), dict) else {}
            conds = ev.get("conditions")
            # A prediction's ``observable`` may name the behavior-test OR the
            # underlying measure field; resolve both.
            candidates = {measure.lower()}
            field = _test_measure_field(study, measure)
            if field:
                candidates.add(field.lower())
            for pr in preds:
                if pr["obs"] not in candidates:
                    continue
                # E0.3: when the prediction names an arm (``intervention``, written by E1.4),
                # a finding tests it ONLY if its arm matches — baseline prediction ↔ baseline
                # finding, no pooling. A legacy prediction (no intervention) keeps the ``when``↔
                # ``conditions`` regime match, so existing tallies are unchanged.
                if pr.get("intervention") is not None:
                    if not _intervention_match(pr["intervention"], _finding_arm_params(finding, study)):
                        continue
                elif not _conditions_match(pr["when"], conds):
                    continue
                band = _expected_band(pr["expected"])
                if band is None:
                    continue
                cond = f" when {pr['when']}" if pr["when"] else ""
                log.append({
                    "study": slug,
                    "observation": f"{pr['obs']}={observed} vs expected {pr['expected']}{cond}",
                    "delta": SUPPORTS if _evaluate(ov, band) else WEAKENS,
                    "discriminating": True,
                })
    return log


def per_arm_support(hypothesis: dict, study_specs: list[dict]) -> list[dict]:
    """The per-arm breakdown behind a hypothesis's tally (E0.3): every arm-labelled
    finding on a predicted observable, scored against the prediction for THAT arm when
    one exists, else reported separately.

    Returns ``list[{study, arm, observation, delta}]`` where ``arm`` is the arm's
    params (``{}`` = baseline) and ``delta`` is ``supports``/``weakens`` when a
    prediction's ``intervention`` matches the arm, else ``None`` — "another arm,
    reported separately, not pooled into the tally." The ``delta is not None`` rows are
    exactly what :func:`score_support` counts; the ``None`` rows are the other arms.
    """
    hypothesis = hypothesis or {}
    preds: list[dict] = []
    for p in _as_list(hypothesis.get("predictions")):
        if isinstance(p, dict) and isinstance(p.get("observable"), str) and p["observable"].strip():
            preds.append({"obs": p["observable"].strip().lower(), "expected": p.get("expected"),
                          "intervention": p.get("intervention")})
    if not preds:
        return []
    out: list[dict] = []
    for study in study_specs or []:
        if not isinstance(study, dict):
            continue
        slug = _study_slug(study)
        for finding in _findings(study):
            measure, observed = _finding_measure_observed(finding)
            if not measure:
                continue
            ov = _to_float(observed)
            if ov is None:
                continue
            candidates = {measure.lower()}
            field = _test_measure_field(study, measure)
            if field:
                candidates.add(field.lower())
            # predictions made on THIS finding's observable, with a usable band
            on_obs = [pr for pr in preds
                      if pr["obs"] in candidates and _expected_band(pr["expected"]) is not None]
            if not on_obs:
                continue
            arm = _finding_arm_params(finding, study)
            # the prediction whose intervention matches this finding's arm = the arm's own verdict
            own = next((pr for pr in on_obs if pr.get("intervention") is not None
                        and _intervention_match(pr["intervention"], arm)), None)
            if own is not None:
                band = _expected_band(own["expected"])
                out.append({"study": slug, "arm": dict(arm),
                            "observation": f"{own['obs']}={observed} vs expected {own['expected']}",
                            "delta": SUPPORTS if _evaluate(ov, band) else WEAKENS})
            else:
                # on a predicted observable but for an arm no prediction targets → reported,
                # not pooled into the tally (the "other arms reported separately" rule)
                out.append({"study": slug, "arm": dict(arm),
                            "observation": f"{measure.lower()}={observed}", "delta": None})
    return out


def _test_measure_field(study: dict, test_name: str) -> str | None:
    """Resolve a behavior-test name to its ``measure.field`` (so a prediction
    that names the measure field matches a finding keyed by the test name)."""
    if not isinstance(study, dict):
        return None
    for t in study.get("behavior_tests") or []:
        if isinstance(t, dict) and t.get("name") == test_name:
            m = t.get("measure")
            if isinstance(m, dict) and isinstance(m.get("field"), str):
                return m["field"].strip()
    return None


def _alt_entries(study: dict) -> list[dict]:
    """A study's competing explanations, DI-synthesis preferred, top-level
    fallback (same source preference as the rigor ``alternatives`` dimension)."""
    di = (study or {}).get("discovery_implications") or {}
    alts: list[dict] = []
    if isinstance(di, dict):
        alts = [a for a in _as_list(di.get("alternate_hypotheses")) if isinstance(a, dict)]
    if not alts:
        alts = [a for a in _as_list((study or {}).get("alternative_hypotheses")) if isinstance(a, dict)]
    return alts


def compute_support_log(hypothesis: dict, study_specs: list[dict]) -> list[dict]:
    """The full support_log for one hypothesis: the #16 quantitative match plus
    the #6 prose fold from each study's ``alternate_hypotheses`` matched by
    ``hypothesis_id``.

    Returns ``list[{study, observation, delta}]`` (the quantitative entries also
    carry ``discriminating: True``).
    """
    hypothesis = hypothesis or {}
    hid = hypothesis.get("id")
    log: list[dict] = list(score_support(hypothesis, study_specs))

    if hid:
        for study in study_specs or []:
            if not isinstance(study, dict):
                continue
            slug = _study_slug(study)
            for alt in _alt_entries(study):
                if alt.get("hypothesis_id") != hid:
                    continue
                status = str(alt.get("status") or "").strip().lower()
                claim = alt.get("claim") or alt.get("discriminated_by") or "competing explanation"
                if status == "excluded":
                    log.append({
                        "study": slug,
                        "observation": f"alternative excluded: {claim}",
                        "delta": EXCLUDES,
                    })
                for ev in _as_list(alt.get("evidence_for")):
                    if str(ev).strip():
                        log.append({"study": slug, "observation": str(ev),
                                    "delta": SUPPORTS})
                for ev in _as_list(alt.get("evidence_against")):
                    if str(ev).strip():
                        log.append({"study": slug, "observation": str(ev),
                                    "delta": WEAKENS})
    return log


def rollup_support(inv_spec: dict, study_specs: list[dict]) -> dict:
    """Return a copy of ``inv_spec`` with each ``hypotheses[].support_log``
    populated by :func:`compute_support_log`.

    Pure: does not mutate the input. Hypotheses without an ``id`` still receive
    their quantitative (#16) support_log. A non-list / absent ``hypotheses`` is
    returned untouched.
    """
    inv_spec = inv_spec or {}
    hyps = inv_spec.get("hypotheses")
    if not isinstance(hyps, list):
        return dict(inv_spec)

    new_hyps: list[Any] = []
    for h in hyps:
        if not isinstance(h, dict):
            new_hyps.append(h)
            continue
        h2 = dict(h)
        h2["support_log"] = compute_support_log(h, study_specs)
        new_hyps.append(h2)

    out = dict(inv_spec)
    out["hypotheses"] = new_hyps
    return out


def support_summary(support_log: list[dict]) -> dict:
    """A ``{supports, weakens, excludes, net}`` tally over a support_log."""
    counts = {SUPPORTS: 0, WEAKENS: 0, EXCLUDES: 0}
    for entry in support_log or []:
        d = (entry or {}).get("delta")
        if d in counts:
            counts[d] += 1
    return {
        "supports": counts[SUPPORTS],
        "weakens": counts[WEAKENS],
        "excludes": counts[EXCLUDES],
        # Net = corroborating evidence (supports + a competitor excluded) minus
        # weakening evidence. A transparent scalar, not a probability.
        "net": counts[SUPPORTS] + counts[EXCLUDES] - counts[WEAKENS],
    }


# ---------------------------------------------------------------------------
# Discrimination — which studies carry competing hypotheses a single run separates
# ---------------------------------------------------------------------------
# A hypothesis is "live" (still in contention) unless its status retires it.
_RETIRED_STATUS = frozenset({"excluded", "rejected", "retired", "refuted"})


def _interval(expected: Any) -> tuple[float, float] | None:
    """The numeric interval ``[lo, hi]`` a prediction's ``expected`` asserts, or
    ``None`` when it is non-numeric. ``>=/> v`` -> ``(v, +inf)``; ``<=/< v`` ->
    ``(-inf, v)``; ``{low, high}`` -> ``(low, high)``; ``== v`` -> ``(v, v)``."""
    band = _expected_band(expected)
    if not band:
        return None
    inf = float("inf")
    if "low" in band or "high" in band:
        return (band.get("low", -inf), band.get("high", inf))
    op, v = band.get("op"), band.get("value")
    if v is None:
        return None
    if op in (">=", ">", "gte", "gt"):
        return (v, inf)
    if op in ("<=", "<", "lte", "lt"):
        return (-inf, v)
    if op in ("==", "="):
        return (v, v)
    return None


def _discriminating(a: Any, b: Any) -> bool:
    """True when two predicted intervals are disjoint enough that one run's
    scalar lands in at most one — so a single measurement separates them.
    (Touching at a single boundary point counts: a scalar rarely lands exactly
    on it, and the two predictions still point opposite ways.)"""
    ia, ib = _interval(a), _interval(b)
    if not ia or not ib:
        return False
    return ia[1] <= ib[0] or ib[1] <= ia[0]


def discriminating_hypotheses(inv_spec: dict) -> dict:
    """Map each study slug to its discrimination state over its LIVE competing
    hypotheses: ``{observable, discriminable: bool, competing: [{hypothesis,
    observable, expected}]}``.

    A study is *discriminable* when two or more of its live hypotheses predict
    the SAME observable with disjoint expected intervals, so one run on that
    observable separates them. This is the heuristic information-value signal the
    engine uses to fill an opportunity's ``competing_predictions`` and to prefer
    the next experiment that best distinguishes the alternatives (spec stage 3 —
    report heuristic value, not a calibrated EIG). Pure; AI-free."""
    inv_spec = inv_spec or {}
    hyps = inv_spec.get("hypotheses")
    if not isinstance(hyps, list):
        return {}
    by_study: dict[str, dict[str, list[dict]]] = {}
    for h in hyps:
        if not isinstance(h, dict):
            continue
        if str(h.get("status", "open")).strip().lower() in _RETIRED_STATUS:
            continue
        slug = h.get("study")
        if not slug:
            continue
        for p in _as_list(h.get("predictions")):
            if not isinstance(p, dict) or not p.get("observable"):
                continue
            by_study.setdefault(slug, {}).setdefault(p["observable"], []).append(
                {"hypothesis": h.get("id"), "observable": p["observable"],
                 "expected": p.get("expected")})
    out: dict[str, dict] = {}
    for slug, by_obs in by_study.items():
        best = None
        for obs, preds in by_obs.items():
            if len(preds) < 2:
                continue
            disjoint = any(
                _discriminating(preds[i]["expected"], preds[j]["expected"])
                for i in range(len(preds)) for j in range(i + 1, len(preds)))
            if disjoint:
                best = {"observable": obs, "discriminable": True, "competing": preds}
                break
            best = best or {"observable": obs, "discriminable": False, "competing": preds}
        if best is not None:
            out[slug] = best
    return out


def investigation_discriminable(inv_spec: dict) -> "str | None":
    """The observable on which the investigation's LIVE hypotheses are discriminable
    (two or more predicting it with disjoint expected intervals), IGNORING study
    linkage — the signal that a discriminating study can be proposed even before any
    study names these hypotheses (E1.1 ``discriminable_without_study``). Returns that
    observable, else ``None``. Pure; AI-free."""
    inv_spec = inv_spec or {}
    hyps = inv_spec.get("hypotheses")
    if not isinstance(hyps, list):
        return None
    by_obs: dict[str, list] = {}
    for h in hyps:
        if not isinstance(h, dict):
            continue
        if str(h.get("status", "open")).strip().lower() in _RETIRED_STATUS:
            continue
        for p in _as_list(h.get("predictions")):
            if isinstance(p, dict) and p.get("observable"):
                by_obs.setdefault(p["observable"], []).append(p.get("expected"))
    for obs in sorted(by_obs):
        exps = by_obs[obs]
        if len(exps) >= 2 and any(_discriminating(exps[i], exps[j])
                                  for i in range(len(exps)) for j in range(i + 1, len(exps))):
            return obs
    return None


# Fidelity ranks for simulation evidence (higher = more mechanistically adequate).
# Evidence may carry ``fidelity: <level>``; an absent/unknown level is rank 0.
# The framework ships only generic tiers; workspaces add domain-specific level names via
# ``register_fidelity_ranks``.
_FIDELITY_RANK: dict[str, int] = {
    "heuristic": 1, "analytic": 1, "analytical": 1, "budget": 1,
    "reduced": 2,
    "continuum": 3, "mechanistic": 3, "dynamical": 3,
    "mesh": 4, "molecular": 4, "high_fidelity": 4,
}


def register_fidelity_ranks(mapping: dict[str, int], *, replace: bool = False) -> None:
    """Register fidelity-level -> rank entries (keys are lower-cased). ``replace``
    discards the generic defaults first."""
    if replace:
        _FIDELITY_RANK.clear()
    for k, v in mapping.items():
        _FIDELITY_RANK[str(k).strip().lower()] = int(v)


def _fidelity_rank(level: Any) -> int:
    if level is None:
        return 0
    return _FIDELITY_RANK.get(str(level).strip().lower(), 0)


def _has_multiple_values(ev: dict) -> bool:
    """Does the evidence record several values (e.g. ``by_topology``) rather than
    one ``observed`` scalar — i.e. a result gated on an unresolved choice?"""
    for k in ("by_topology", "by_arm", "by_scenario", "values"):
        v = ev.get(k)
        if isinstance(v, dict) and len(v) >= 2:
            return True
        if isinstance(v, list) and len(v) >= 2:
            return True
    return False


def fidelity_flags(inv_spec: dict, study_specs: list[dict], *,
                   min_support_rank: int = 2) -> list[dict]:
    """Automatic model-fidelity caveats on the hypothesis evidence (spec stage 4
    model-fidelity / stage 6 critique). The engine should not silently treat a
    coarse or wrong-mechanism run as support; this surfaces three caveats:

    - ``superseded_evidence``   a finding whose evidence carries a ``superseded``
      marker (a higher-fidelity arm replaced it);
    - ``gated_evidence``        evidence recording several values (``by_topology``
      etc.) with no single ``observed`` — unresolved pending a decision;
    - ``low_fidelity_support``  a finding that *does* support a hypothesis but whose
      declared ``fidelity`` rank is below ``min_support_rank`` — re-evaluate higher.

    Pure; AI-free; raises nothing. Returns ``{study, kind, measure, detail,
    hypotheses?}`` dicts."""
    inv_spec = inv_spec or {}
    hyps = inv_spec.get("hypotheses")
    hyps = hyps if isinstance(hyps, list) else []
    # (study, observable) -> [(hyp_id, band)]
    preds: dict[tuple, list] = {}
    for h in hyps:
        if not isinstance(h, dict) or str(h.get("status", "open")).strip().lower() in _RETIRED_STATUS:
            continue
        slug = h.get("study")
        for p in _as_list(h.get("predictions")):
            if isinstance(p, dict) and p.get("observable") and slug:
                band = _expected_band(p.get("expected"))
                if band:
                    preds.setdefault((slug, p["observable"]), []).append((h.get("id"), band))
    out: list[dict] = []
    for study in study_specs or []:
        if not isinstance(study, dict):
            continue
        sslug = _study_slug(study)
        for f in _findings(study):
            ev = f.get("evidence") if isinstance(f.get("evidence"), dict) else {}
            measure, observed = _finding_measure_observed(f)
            sup = ev.get("superseded")
            # An ADJUDICATED supersession — a higher-fidelity arm was run and
            # confirmed the replacement (``adjudicated_by`` names that run) — is
            # resolved history, not a live caveat. Only an open supersession gates.
            if sup and not (isinstance(sup, dict) and (sup.get("adjudicated_by") or sup.get("adjudicated"))):
                src = sup.get("source") if isinstance(sup, dict) else None
                out.append({"study": sslug, "kind": "superseded_evidence", "measure": measure,
                            "detail": f"evidence superseded by a higher-fidelity arm"
                                      + (f" (was: {src})" if src else "")})
            if observed is None and _has_multiple_values(ev):
                out.append({"study": sslug, "kind": "gated_evidence", "measure": measure,
                            "detail": "evidence records several values with no resolved primary — "
                                      "support is gated on an open decision"})
            val = _to_float(observed)
            if val is not None:
                rank = _fidelity_rank(ev.get("fidelity"))
                if 0 < rank < min_support_rank:
                    supported = [hid for hid, band in preds.get((sslug, measure), [])
                                 if _evaluate(val, band)]
                    if supported:
                        out.append({"study": sslug, "kind": "low_fidelity_support", "measure": measure,
                                    "hypotheses": supported,
                                    "detail": f"support rests on fidelity='{ev.get('fidelity')}' "
                                              f"(rank {rank} < {min_support_rank}) — re-evaluate at higher fidelity"})
    return out


def anomalies(inv_spec: dict, study_specs: list[dict]) -> list[dict]:
    """Observed values that satisfy NONE of the live competing hypotheses'
    predicted bands for their observable — surprises the current hypothesis set
    did not anticipate (e.g. a value in the gap between two opposed predictions).

    Each is a seed for a new question (spec stage 7 FR-07.05 / stage 8 FR-08.03:
    generate follow-ups from anomalies), returned as ``{study, observable,
    observed, note, proposed_question}``. Only fires where a study actually
    measured the observable (findings' ``evidence.observed``) and >=2 live
    hypotheses make a prediction on it. Pure; AI-free; raises nothing."""
    inv_spec = inv_spec or {}
    hyps = inv_spec.get("hypotheses")
    if not isinstance(hyps, list):
        return []
    # bands keyed by (slug, observable-lower) → each {band, iv (intervention/condition), expected}
    bands: dict[tuple[str, str], list[dict]] = {}
    for h in hyps:
        if not isinstance(h, dict):
            continue
        if str(h.get("status", "open")).strip().lower() in _RETIRED_STATUS:
            continue
        slug = h.get("study")
        if not slug:
            continue
        for p in _as_list(h.get("predictions")):
            if not isinstance(p, dict):
                continue
            band = _expected_band(p.get("expected"))
            obs = p.get("observable")
            if obs and band:
                bands.setdefault((slug, str(obs).strip().lower()), []).append(
                    {"band": band, "iv": p.get("intervention"), "expected": p.get("expected")})
    out: list[dict] = []
    for study in study_specs or []:
        if not isinstance(study, dict):
            continue
        sslug = _study_slug(study)
        for f in _findings(study):
            measure, observed = _finding_measure_observed(f)
            val = _to_float(observed)
            if measure is None or val is None:
                continue
            # Resolve the observable key like score_support: a prediction may name the
            # behavior-test OR the underlying measure field (the colony finding was keyed by
            # the test name, so the raw-measure lookup found no bands and missed the anomaly).
            candidates = {measure.lower()}
            field = _test_measure_field(study, measure)
            if field:
                candidates.add(field.lower())
            # E0.4 × E0.3: a finding is checked against the bands predicted FOR ITS condition.
            # A prediction with an ``intervention`` (E1.4) applies only to the matching arm; a
            # legacy prediction (none) applies to any arm (unchanged behavior).
            arm = _finding_arm_params(f, study)
            applicable: list[dict] = []
            for key in candidates:
                for entry in bands.get((sslug, key)) or []:
                    iv = entry["iv"]
                    if iv is None or _intervention_match(iv, arm):
                        applicable.append(entry)
            if len(applicable) < 2:                 # a genuine competing-hypotheses gap
                continue
            if any(_evaluate(val, e["band"]) for e in applicable):
                continue
            out.append({
                "study": sslug,
                "observable": measure,
                "observed": val,
                "bands": [e["expected"] for e in applicable],   # both bands it fell outside (E0.4)
                "run_id": _finding_run_id(f),                    # the run that produced it (E0.4)
                "note": "observed outside all competing predictions — a surprise the "
                        "current hypotheses did not anticipate",
                "proposed_question": f"What mechanism produces {measure} = {val} in "
                                     f"{sslug}? It falls outside every competing hypothesis's "
                                     "predicted band — a new hypothesis is needed.",
            })
    return out
