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


# A claim is detected by its CONSTRUCTION, not a bare word, so ubiquitous non-claim
# prose ("sufficient biomass", "necessary controls", "author contribution", "accounts
# for the lag", "lab responsible for the assay") does NOT fire — critical, since this
# is an ERROR under --strict (the same false-positive-credibility principle as P1).
#: necessity/sufficiency: a copula + the adjective + a "for <outcome>" binding
#: ("<factor> IS necessary FOR <outcome>"), not the bare adjective.
_NECESSITY_CLAIM_RE = re.compile(
    r"\b(?:is|are|was|were|be|being|remains?|appears?|proved?|proven|seems?)\s+"
    r"(?:\w+\s+){0,2}?(?:necessary|essential|indispensable|sufficient|required)\b"
    r"[^.]{0,25}?\bfor\b",
    re.I)
#: contribution as a VERB construction ("<factor> contributes / is responsible for …")
_CONTRIB_VERB_RE = re.compile(
    r"\b(?:contributes?\b|contribute to\b|(?:is|are|was|were)\s+responsible for\b|"
    r"attributable to\b)",
    re.I)
#: contribution words that fire only when QUANTITATIVE (a number/percent nearby)
_CONTRIB_QUANT_RE = re.compile(
    r"\b(?:contribut\w*|accounts? for|responsible for|attributable|share of)\b", re.I)
_NEARBY_NUMBER_RE = re.compile(r"[\d%]")
#: competitive superiority — already specific constructions
_SUPERIORITY_RE = re.compile(
    r"\b(?:outcompet\w*|competitively superior|the fitter(?:\b| strain))\b", re.I)


def _statement_makes_claim(statement: str) -> bool:
    """True if the prose makes a necessity / (quantitative or verb) contribution /
    superiority CLAIM — by construction, not a bare word (high precision)."""
    if _NECESSITY_CLAIM_RE.search(statement) or _SUPERIORITY_RE.search(statement):
        return True
    if _CONTRIB_VERB_RE.search(statement):
        return True
    for m in _CONTRIB_QUANT_RE.finditer(statement):  # noun forms only when quantitative
        window = statement[max(0, m.start() - 25): m.end() + 25]
        if _NEARBY_NUMBER_RE.search(window):
            return True
    return False


def validate_finding_typing(finding: dict) -> list[str]:
    """P2 — a finding whose statement makes a necessity / contribution / superiority
    CLAIM must declare ``claim_kind`` (and, for a quantitative claim, ``evidence.
    estimand``) so the typed guards can bind. A1.2/A1.3/A1.4/P1 all fire only on
    DECLARED fields, so an untyped claim in prose slips EVERY guard — this is the
    activation gap. The claim is detected by CONSTRUCTION (copula + "necessary … for",
    a contribution verb or a quantitative contribution, a specific superiority phrase),
    so incidental prose never fires. Returns a message when a claim-making finding is
    untyped, else [] (a descriptive finding, or one already typed, never fires)."""
    if not isinstance(finding, dict):
        return []
    statement = str(finding.get("statement") or "")
    if not _statement_makes_claim(statement):
        return []
    ev = finding.get("evidence") if isinstance(finding.get("evidence"), dict) else {}
    if finding.get("claim_kind") or ev.get("estimand"):
        return []  # typed enough for the estimand/authority/completeness guards to see it
    return [
        "makes a necessity/contribution/superiority claim in prose but declares no "
        "claim_kind or evidence.estimand — type the claim (set claim_kind, and "
        "evidence.estimand for a quantitative one) so the estimand (A1.3), authority "
        "(A1.4) and completeness (P1) guards can check it; an untyped claim bypasses "
        "every guard"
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
