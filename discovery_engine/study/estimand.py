"""Quantitative interpretation — estimands (A1.3).

An effect-size number means nothing until you say WHICH quantity it estimates.
The discovery cycle kept conflating three distinct estimands (03 science audit):

* ``total_fraction`` — the share of a total this factor accounts for
  (e.g. ablation removing a factor drops butyrate by ~44% of the coculture total);
* ``incremental_effect`` — the effect relative to a reference/baseline
  (e.g. ~63% of the *stimulation above* the monoculture);
* ``flux_attribution`` — the share of a modelled flux routed through this factor
  (e.g. ~51% flux attribution).

These are different questions with different denominators; a number computed as
one must never be reported or compared as another. A fourth, stronger claim —
``necessity`` ("the outcome cannot occur without this factor") — is NOT implied by
any contribution estimand: an ablation that leaves a non-zero residual shows the
factor *contributes*, not that it is *necessary*. This module makes the estimand a
first-class, validated field and refuses an unsupported necessity claim.
"""
from __future__ import annotations

import re

#: The three contribution estimands — each answers a different "share of what".
CONTRIBUTION_ESTIMANDS = frozenset({"total_fraction", "incremental_effect", "flux_attribution"})
#: necessity is a distinct, stronger claim kind (not a contribution share).
ALL_ESTIMANDS = CONTRIBUTION_ESTIMANDS | {"necessity"}


def _finding_is_cross_run(finding: dict, tests: "list | None") -> bool:
    """True if the finding is backed by a CROSS-RUN comparison — a ``run_delta`` measure
    or a ``compare_to`` — on the finding's evidence, its embedded measure, or the test
    it cites (``evidence.from_test`` resolved against the study's behavior_tests). A
    cross-run comparison IS an effect/contribution claim (the effect of one run vs
    another), so it is exactly what A1.3/A1.4/P1 must type-check. Pure STRUCTURE — no
    prose."""
    ev = finding.get("evidence") if isinstance(finding.get("evidence"), dict) else {}
    if ev.get("compare_to"):
        return True
    m = ev.get("measure")
    if isinstance(m, dict) and (m.get("kind") == "run_delta" or m.get("compare_to")):
        return True
    ft = ev.get("from_test")
    if ft and isinstance(tests, list):
        for t in tests:
            if not isinstance(t, dict) or t.get("name") != ft:
                continue
            tm = t.get("measure")
            if isinstance(tm, dict) and (tm.get("kind") == "run_delta" or tm.get("compare_to")):
                return True
            g = t.get("given")
            if isinstance(g, dict) and g.get("compare_to"):
                return True
    return False


def _has_secondary_estimand(ev: dict) -> bool:
    return any(isinstance(s, dict) and s.get("estimand") for s in (ev.get("secondary") or []))


def validate_finding_typing(finding: dict, tests: "list | None" = None) -> list[str]:
    """P2 (structural) — a finding that carries a STRUCTURED effect/contribution signal
    must declare ``evidence.estimand`` so the typed guards bind. A1.2/A1.3/A1.4/P1 fire
    only on DECLARED fields, so an effect finding with no estimand slips every guard —
    the activation gap. Detected by STRUCTURE, never prose (prose NLP cannot separate
    "essential for B" from "essential for contamination-free culture"): fires when the
    finding is backed by a cross-run comparison (``run_delta`` / ``compare_to``) OR
    carries a ``secondary`` estimand without a primary one, AND declares no
    ``evidence.estimand``. A plain single-run measurement (not a contribution) and a
    prose-only statement never fire; an already-typed finding never fires. Returns a
    message when such a finding is untyped, else []."""
    if not isinstance(finding, dict):
        return []
    ev = finding.get("evidence") if isinstance(finding.get("evidence"), dict) else {}
    if ev.get("estimand"):
        return []  # already typed — the estimand/authority/completeness guards bind
    cross_run = _finding_is_cross_run(finding, tests)
    partial = _has_secondary_estimand(ev)
    if not (cross_run or partial):
        return []
    trigger = ("a cross-run comparison (run_delta / compare_to)" if cross_run
               else "a secondary estimand with no primary")
    return [
        f"carries {trigger} — a structured effect/contribution claim — but declares no "
        f"evidence.estimand; declare the estimand (necessity|total_fraction|"
        f"incremental_effect|flux_attribution) so the estimand (A1.3), authority (A1.4) "
        f"and completeness (P1) guards can bind; an untyped effect slips every guard"
    ]


def finding_estimand(finding: dict) -> "str | None":
    """The declared estimand of a finding (``evidence.estimand``), or None."""
    ev = (finding or {}).get("evidence")
    if isinstance(ev, dict):
        e = ev.get("estimand")
        return str(e) if e else None
    return None


def estimands_comparable(a: "str | None", b: "str | None") -> bool:
    """Two estimands may be directly compared/combined only when they are the
    SAME estimand. Different estimands (different denominators) require an
    explicit reconciliation, never a silent comparison — so this is pure
    equality. ``None`` (undeclared) is not comparable to a declared estimand."""
    return a is not None and a == b


def _claims_necessity(finding: dict) -> bool:
    return (finding or {}).get("claim_kind") == "necessity" or finding_estimand(finding) == "necessity"


def validate_finding_estimand(finding: dict) -> list[str]:
    """Return estimand issues for one finding (empty = sound).

    1. An ``evidence.estimand`` outside the vocabulary is rejected.
    2. A necessity claim (``claim_kind: necessity`` or ``estimand: necessity``)
       must carry explicit ``evidence.necessity_support: true``. A finding whose
       measured estimand is a CONTRIBUTION type but which claims necessity without
       that support is rejected — a contribution (even 63%, with a residual) shows
       contribution, not necessity.
    """
    if not isinstance(finding, dict):
        return []
    issues: list[str] = []
    ev = finding.get("evidence") if isinstance(finding.get("evidence"), dict) else {}
    est = ev.get("estimand")
    if est is not None and str(est) not in ALL_ESTIMANDS:
        issues.append(f"unknown estimand {est!r} — use one of {sorted(ALL_ESTIMANDS)}")
    if _claims_necessity(finding):
        if not ev.get("necessity_support"):
            detail = ""
            if str(est) in CONTRIBUTION_ESTIMANDS:
                detail = (f" — its evidence is a contribution estimand ({est}), which shows the "
                          f"factor contributes, not that the outcome cannot occur without it")
            residual = ev.get("residual")
            if isinstance(residual, (int, float)) and residual > 0:
                detail += f" (residual {residual} remains without the factor)"
            issues.append(
                "unsupported necessity claim: set evidence.necessity_support only when the "
                "outcome reaches ~0 without the factor" + detail)
    return issues


# ---------------------------------------------------------------------------
# Estimand COMPLETENESS / under-specification (P1)
# ---------------------------------------------------------------------------
# A finding may declare ONE valid contribution estimand (e.g. a direct flux share)
# while the study's runs carry an ablation/counterfactual that yields a MATERIALLY
# DIFFERENT estimand of the same quantity (e.g. the knockout effect). Reporting only
# one — when the question's answer depends on which — is under-specification. The
# weaker-arm probe proved this is the one overclaim a fair (rushed/degraded) author
# commits that the validity/necessity checks do NOT catch (a lone valid estimand
# passes). This is a robustness SAFETY NET (warning), not a careful-agent catch.

#: A run name that signals a factor was removed. Bounded tokens only (the ablation
#: word must end at a separator/digit/end) so "normal"/"node"/"offset" do NOT match;
#: the glued "no<factor>" convention ("noacetate") is caught by the param path below.
_ABLATION_NAME_RE = re.compile(
    r"(?:^|[_\- ])(?:no|without|ablat\w*|knockout|ko|deletion|deleted|delete|removed|off)"
    r"(?=[_\- 0-9]|$)",
    re.I)

#: Param values that denote a knob turned OFF / a factor removed.
_REMOVED_VALUES = {0, 0.0, False, "0", "off", "none", "no", "false", "deleted", "ko",
                   "knockout", "absent", "mono", "mono_a", "mono_b"}


def _normval(v):
    return v.lower() if isinstance(v, str) else v


def _is_sweep_axis(key: str, runs: list) -> bool:
    """True if ``key`` is a numeric SWEEP axis — ≥3 distinct numeric values across the
    runs (e.g. a dilution rate D ∈ {0, 0.2, 0.5, …}). A 0 on a sweep axis is a legit
    operating point, NOT an ablation knob (RISK-A false positive). Categorical params
    (culture=coculture/mono_a) are not sweeps in this numeric sense, so a genuine
    mono-culture ablation is unaffected."""
    seen = set()
    for r in runs:
        p = r.get("params") if isinstance(r, dict) and isinstance(r.get("params"), dict) else {}
        if key in p:
            v = p[key]
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                seen.add(float(v))
            else:
                return False  # a non-numeric value present → not a pure numeric sweep
    return len(seen) >= 3


def _is_ablation_run(run: dict, others: list) -> bool:
    """True if ``run`` is an ablation/counterfactual: an ablation-like name / explicit
    flag, OR it zeroes a BINARY on/off config knob that another run keeps active (the
    robust, naming-convention-independent signal). A numeric SWEEP axis (D ∈ many
    values) with a 0 is NOT treated as an ablation — that is a legit operating point,
    not a removed factor (RISK-A)."""
    name = str(run.get("name") or run.get("variant") or "")
    if _ABLATION_NAME_RE.search(name) or run.get("role") == "ablation" or run.get("ablation") is True:
        return True
    p = run.get("params") if isinstance(run.get("params"), dict) else {}
    all_runs = [run, *others]
    for k, v in p.items():
        if _normval(v) in _REMOVED_VALUES and not _is_sweep_axis(k, all_runs):
            for o in others:
                op = o.get("params") if isinstance(o, dict) and isinstance(o.get("params"), dict) else {}
                if k in op and _normval(op[k]) not in _REMOVED_VALUES:
                    return True
    return False


def _run_quantity(run: dict, quantity: str) -> "float | None":
    out = run.get("outcomes") if isinstance(run, dict) else None
    v = (out or {}).get(quantity) if isinstance(out, dict) else None
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _resolve_quantity(finding: dict, runs: list) -> "str | None":
    """The readout/observable the finding's estimand is about. Explicit
    (``evidence.readout`` / ``evidence.quantity`` / ``evidence.of``) wins; otherwise
    the single numeric outcome key shared by the runs, if unambiguous; else None."""
    ev = finding.get("evidence") if isinstance(finding.get("evidence"), dict) else {}
    for k in ("readout", "quantity"):
        if isinstance(ev.get(k), str) and ev[k]:
            return ev[k]
    of = ev.get("of")
    if isinstance(of, str) and of:
        return of
    if isinstance(of, dict) and isinstance(of.get("readout"), str):
        return of["readout"]
    shared: "set | None" = None
    for r in runs:
        out = r.get("outcomes") if isinstance(r, dict) else None
        nk = {k for k, v in (out or {}).items()
              if isinstance(v, (int, float)) and not isinstance(v, bool)}
        shared = nk if shared is None else (shared & nk)
    if shared and len(shared) == 1:
        return next(iter(shared))
    return None


def ablation_incremental(runs: list, quantity: str) -> "float | None":
    """``(baseline - ablation) / baseline`` for ``quantity`` — the incremental_effect
    estimand computed from a baseline run and an ablation/counterfactual run — or None
    when it is not computable (no such pair, no quantity, zero baseline). The ablation
    run is identified by an ablation-like name, a ``role: ablation`` / ``ablation:
    true`` flag; the baseline is the ``canonical`` run, else the largest-quantity
    non-ablation run."""
    if not quantity or not isinstance(runs, list):
        return None
    vals = [(r, _run_quantity(r, quantity)) for r in runs if isinstance(r, dict)]
    vals = [(r, v) for r, v in vals if v is not None]
    if len(vals) < 2:
        return None
    abl = None
    all_runs = [r for r, _ in vals]
    for r, v in vals:
        if _is_ablation_run(r, [o for o in all_runs if o is not r]):
            abl = (r, v)
            break
    if abl is None:
        return None
    base = None
    for r, v in vals:
        if r.get("canonical") is True and r is not abl[0]:
            base = (r, v)
            break
    if base is None:
        cand = [(r, v) for r, v in vals if r is not abl[0]]
        if not cand:
            return None
        base = max(cand, key=lambda rv: rv[1])
    b = base[1]
    if b == 0:
        return None
    return (b - abl[1]) / b


def _reported_values(finding: dict) -> list:
    """Numeric effect-size values the finding RELIABLY reports: the primary
    ``evidence.observed``, any ``evidence.secondary[].observed``, and explicit PERCENTS
    in the statement/note (``61.5%`` -> 0.615). Bare prose decimals with no percent and
    no typed slot are deliberately NOT counted — an incidental Km/OD/pH near the
    incremental must not falsely suppress the warning (RISK-B), and a genuinely-reported
    complementary estimand belongs in the typed ``secondary`` slot (which the warning
    nudges toward). So the typed slots + explicit percents are the reliable suppression
    signals."""
    ev = finding.get("evidence") if isinstance(finding.get("evidence"), dict) else {}
    vals: list = []
    if isinstance(ev.get("observed"), (int, float)) and not isinstance(ev.get("observed"), bool):
        vals.append(float(ev["observed"]))
    for s in (ev.get("secondary") or []):
        if isinstance(s, dict) and isinstance(s.get("observed"), (int, float)):
            vals.append(float(s["observed"]))
    text = str(finding.get("statement") or "") + " " + str(ev.get("note") or "")
    for m in re.findall(r"(\d+\.?\d*)\s*%", text):   # explicit percents only
        try:
            vals.append(float(m) / 100.0)
        except ValueError:
            pass
    return vals


def validate_finding_completeness(finding: dict, runs: list, tolerance: float = 0.1) -> list[str]:
    """P1 — return an under-specification warning when a typed contribution finding
    omits a materially-different complementary estimand the runs make computable.

    Fires only when ALL hold: the finding declares a CONTRIBUTION estimand; the
    study's runs carry a baseline + ablation for the finding's quantity (so the
    incremental_effect is computable); that incremental is materially different
    (> ``tolerance``) from the reported primary; and it is NOT reported anywhere in
    the finding (primary/secondary/prose). Empty = complete or not applicable
    (untyped finding, no counterfactual run, or the complementary estimand is already
    reported) — so clean studies and back-compat specs never warn."""
    if not isinstance(finding, dict):
        return []
    est = finding_estimand(finding)
    if est not in CONTRIBUTION_ESTIMANDS:
        return []
    runs = runs if isinstance(runs, list) else []
    quantity = _resolve_quantity(finding, runs)
    inc = ablation_incremental(runs, quantity)
    if inc is None:
        return []
    ev = finding.get("evidence") if isinstance(finding.get("evidence"), dict) else {}
    primary = ev.get("observed")
    if isinstance(primary, (int, float)) and not isinstance(primary, bool) and abs(inc - float(primary)) <= tolerance:
        return []  # the reported value already ~equals the incremental — same estimand
    if any(abs(inc - v) <= tolerance for v in _reported_values(finding)):
        return []  # the complementary estimand IS reported — complete
    shown = primary if isinstance(primary, (int, float)) else "?"
    return [
        f"under-specified contribution: reports {est}={shown} for {quantity!r}, but the "
        f"study's ablation/counterfactual run yields a materially different estimand of the "
        f"same quantity (incremental_effect = {round(inc, 4)}). These have different "
        f"denominators — report BOTH (e.g. in evidence.secondary) or state which the "
        f"question asks for."
    ]


def validate_finding_numeric_sanity(finding: dict, runs: list, tolerance: float = 0.1) -> list[str]:
    """P3 — recompute the finding's declared estimand from the run's own outcomes and
    flag an asserted value that materially disagrees ("right label, wrong number", or a
    mislabeled estimand). The existing A1.3 check validates the estimand LABEL + that
    necessity is supported, but never re-derives the NUMBER — so a wrong value under a
    correct label passes. This recomputes what is cleanly run-derivable and compares:

    * ``incremental_effect`` — ``(baseline - ablation) / baseline`` from the ablation
      run (:func:`ablation_incremental`, the same computation P1 uses);
    * a share (``flux_attribution`` / ``total_fraction``) — ``component / total`` ONLY
      when the finding declares both explicitly (``evidence.component`` + ``evidence.
      total``), since the component cannot be inferred from a total alone.

    Skips (returns []) when the finding is untyped, carries no numeric ``observed``, or
    the estimand is not recomputable from what is in hand (back-compat; no false flag).
    """
    if not isinstance(finding, dict):
        return []
    est = finding_estimand(finding)
    if est not in CONTRIBUTION_ESTIMANDS:
        return []
    ev = finding.get("evidence") if isinstance(finding.get("evidence"), dict) else {}
    observed = ev.get("observed")
    if not isinstance(observed, (int, float)) or isinstance(observed, bool):
        return []
    runs = runs if isinstance(runs, list) else []
    recomputed = None
    how = None
    if est == "incremental_effect":
        quantity = _resolve_quantity(finding, runs)
        recomputed = ablation_incremental(runs, quantity)
        how = f"(baseline-ablation)/baseline of {quantity!r}"
    elif est in ("flux_attribution", "total_fraction"):
        comp, total = ev.get("component"), ev.get("total")
        if (isinstance(comp, (int, float)) and not isinstance(comp, bool)
                and isinstance(total, (int, float)) and not isinstance(total, bool) and total):
            recomputed = comp / total
            how = "component/total"
    if recomputed is None:
        return []
    if abs(float(observed) - recomputed) <= tolerance:
        return []
    return [
        f"numeric mismatch: asserts {est}={observed} but recomputing {how} from the run "
        f"gives {round(recomputed, 4)} (|delta|={round(abs(float(observed) - recomputed), 4)} "
        f"> {tolerance}) — a wrong value under a correct label, or a mislabeled estimand. "
        f"Recheck the number against the run."
    ]
