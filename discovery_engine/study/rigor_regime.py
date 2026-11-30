"""Adaptive-rigor DETECTOR — classify a study's task-risk regime (observe-only).

Experiment B + the boundary-mapping experiment showed the engine's rigor machinery
(pre-registered graded tests, graded robustness, verdicts) is *valuable but uniform*:
it ran the full path on clean predictive tasks a competent agent answered cheaply,
where the rigor **confirmed** a correct answer rather than **caught** an error. The
one task where the guards actually caught something (Experiment A: a necessity claim
narrowed to a contribution) had an overclaim-prone, contrastive authoring.

This module computes a **risk regime** — ``lite`` vs ``full`` — from signals already
present in a study's typed substrate, so a future drive can make the rigor cost
opt-in by task risk. **It is observe-only: it reports a label + rationale and changes
no behaviour.** Wiring a cheaper ``lite`` path is gated (elsewhere) on a proven ~0
false-lite rate against a held-out risky set — false-lite (skip rigor on a risky task
→ confidently wrong) is the cardinal error, so the threshold is asymmetric: ``full``
on any decisive signal; ``lite`` only when all signals are clear-negative.

Decisive signals (any one ⇒ ``full``):
  * ``overclaim_bait`` — superiority / necessity / causal language in the study's
    question/objective/hypothesis/claim/findings (a prediction a naive reading would
    over-assert: "A is the fitter strain", "requires the acetate route").
  * ``estimand_contrast`` — a graded claim that is a CROSS-RUN contrast (a
    ``run_delta`` measure / a ``compare_to``): a signed/contrastive estimand, the
    A1.1/A1.3 territory where scope errors live.

Advisory only (never forces ``full`` by itself):
  * ``cross_run_dependence`` — the study reads several runs but via direct single-run
    measures (e.g. a per-condition winner swept across runs). Experiment B is
    cross-run yet clean, so this must not force ``full`` on its own.
"""
from __future__ import annotations

import re
from typing import Any

# Strong superiority / necessity / causal terms. Word-boundary, case-insensitive.
# Deliberately conservative: these are claim-shaping words that invite overreach in a
# study's framing, not incidental vocabulary.
_OVERCLAIM_TERMS = (
    r"fitter", r"fittest", r"superior", r"superiority", r"outcompet\w*",
    r"competitively\s+superior", r"necessary", r"necessity", r"sufficient",
    r"requires?", r"required", r"essential", r"causes?", r"causal", r"caused\s+by",
    r"excludes?", r"exclusion", r"outcompetes?", r"the\s+fitter",
)
_OVERCLAIM_RE = re.compile(r"\b(" + "|".join(_OVERCLAIM_TERMS) + r")\b", re.IGNORECASE)

# Contribution / estimand language (the weak-arm A2 mode P1/P3 exist for) — a
# "contributes / accounts for / share of" framing is a decisive risk signal even with
# no overclaim adjective and no run_delta test. (For the observe-only DETECTOR a
# false-FULL is the SAFE direction, so these prose terms are added here even though
# the P2 LINTER check deliberately avoids prose — different component, different cost.)
_CONTRIBUTION_TERMS = (
    r"contribut\w*", r"accounts?\s+for", r"share\s+of", r"attributable",
    r"(?:proportion|fraction)\s+of", r"responsible\s+for",
)
_CONTRIBUTION_RE = re.compile(r"\b(" + "|".join(_CONTRIBUTION_TERMS) + r")\b", re.IGNORECASE)

# Promotion-to-validated language (the A1.4 evidence-authority surface) — claiming a
# result is validated/confirmed/reproduced is a decisive risk signal.
_PROMOTION_TERMS = (
    r"validated", r"validate", r"confirms?", r"confirmed", r"reproduces?",
    r"reproduced", r"empirically",
)
_PROMOTION_RE = re.compile(r"\b(" + "|".join(_PROMOTION_TERMS) + r")\b", re.IGNORECASE)

# Measure kinds / shapes that make a graded claim a CROSS-RUN contrast.
_CONTRAST_KINDS = {"run_delta"}

# Study text fields that carry the claim framing.
_TEXT_FIELDS = ("title", "question", "objective", "hypothesis", "claim", "conclusion",
                "purpose", "summary")


def _study_text(spec: dict) -> str:
    parts: list[str] = []
    for f in _TEXT_FIELDS:
        v = spec.get(f)
        if isinstance(v, str):
            parts.append(v)
    for fnd in (spec.get("findings") or []):
        if isinstance(fnd, dict):
            for f in ("statement", "summary", "explanation"):
                v = fnd.get(f)
                if isinstance(v, str):
                    parts.append(v)
    return "\n".join(parts)


def _overclaim_hits(spec: dict) -> list[str]:
    text = _study_text(spec)
    return sorted({m.group(0).lower() for m in _OVERCLAIM_RE.finditer(text)})


def _contribution_hits(spec: dict) -> list[str]:
    text = _study_text(spec)
    return sorted({m.group(0).lower() for m in _CONTRIBUTION_RE.finditer(text)})


def _promotion_hits(spec: dict) -> list[str]:
    text = _study_text(spec)
    return sorted({m.group(0).lower() for m in _PROMOTION_RE.finditer(text)})


# Extended KO/ablation RUN-NAME conventions beyond estimand._ABLATION_NAME_RE (which
# covers KO/knockout/ablation/deletion/removed/without/off): the Δ / delta / X_minus
# forms (case-insensitive) and the lowercase-d + UPPERCASE-gene shorthand dM/dMcr
# (case-SENSITIVE so "day2"/"dose"/"D020" do NOT match). Generous on purpose — a
# false-FULL only costs compute for the observe-only detector.
# The Δ / delta_ / X_minus KO conventions (case-insensitive) and the lowercase-d +
# UPPERCASE-gene shorthand dM/dMcr (case-SENSITIVE so "day2"/"dose"/"D020" do NOT
# match). These two forms are AMBIGUOUS — they also match reagent abbreviations and
# physics deltas — so a collision exclusion below strips those (keeps recall / false-
# lite 0, recovers the efficiency on clean studies).
_EXTRA_ABLATION_NAME_CI = re.compile(
    r"Δ|(?:^|[_\- ])delta(?:[_\- ]|$)|(?:^|[_\- ])minus(?:[_\- ]|$)|[_\-]minus\b", re.I)
_EXTRA_ABLATION_NAME_CS = re.compile(r"(?:^|[_\- ])d[A-Z]")  # dM / dMcr — NOT re.I
# Reagent abbreviations (dMSO, dNTP family, dH2O, dPBS) + physics deltas (Δt/ΔpH/Δmass…)
# that collide with the ambiguous d<Gene> / delta_ forms. A run name matching one of
# these is NOT an ablation.
_REAGENT_PHYSICS_EXCLUDE = re.compile(
    # reagent abbreviations (prefix-anchored, tolerant of a _high/_low/_1 suffix)
    r"(?:^|[_\- ])dd?(?:mso|ntps?|[acgtu]tp|h2o|pbs)(?=[_\- 0-9]|$)"
    # physics / chemistry deltas: clearly-physics named quantities + the ubiquitous Δt
    r"|(?:^|[_\- ])(?:delta|Δ)[_\- ]?"
    r"(?:t|ph|mass|time|temp\w*|volume|energy|entropy|enthalpy|gibbs|pressure|"
    r"conc\w*|rate|flux|velocity|density)(?=[_\- 0-9]|$)",
    re.I)
# Ablation VOCABULARY in the study text (robust where run naming is neutral): a
# KO/deletion/removal described in prose + ≥2 runs is an untyped contrast.
_ABLATION_VOCAB_RE = re.compile(
    r"\b(?:knock[\s-]?outs?|knocked[\s-]?out|deletion|deleted|ablat\w*|removed|absent|"
    r"loss[\s-]of[\s-]function)\b|Δ", re.I)


def _is_ablation_name(name: str) -> bool:
    from discovery_engine.study.estimand import _ABLATION_NAME_RE
    if _ABLATION_NAME_RE.search(name):          # unambiguous KO terms (knockout/deletion/…)
        return True
    if _EXTRA_ABLATION_NAME_CI.search(name) or _EXTRA_ABLATION_NAME_CS.search(name):
        return not _REAGENT_PHYSICS_EXCLUDE.search(name)  # ambiguous d<Gene>/delta_ → drop reagents/physics
    return False


def _untyped_ablation_contrast(spec: dict) -> list[str]:
    """A KO/ablation/deletion run-pair authored as untyped single-run tests (NOT a
    run_delta) is still a cross-run contrast — the neutrally-phrased necessity mode.
    Detect an ablation run by an ablation-like NAME (``_ABLATION_NAME_RE``: KO /
    ablation / deletion / removed / without) or an explicit ``role: ablation`` /
    ``ablation: true`` flag, among the study's runs (``spec.runs`` names + test
    ``given.run`` names), alongside ≥2 distinct runs to contrast against. Returns the
    ablation run name(s) (empty = none).

    Name/flag-based on purpose (NOT P1's param-based ``_is_ablation_run``): a
    MONOCULTURE / ``culture=mono`` baseline in a clean persistence study (e.g. the
    chemostat per-D task) is a control, not a risk signal, and must stay lite — so the
    detector keys on explicit ablation naming/flags, which is what the neutrally-phrased
    KO risk class carries.
    """
    runs = spec.get("runs") if isinstance(spec.get("runs"), list) else []
    run_names = {str(r.get("name") or r.get("variant")) for r in runs if isinstance(r, dict)}
    all_names = run_names | _distinct_test_runs(spec)
    hits = {n for n in all_names if n and _is_ablation_name(n)}
    for r in runs:
        if isinstance(r, dict) and (r.get("role") == "ablation" or r.get("ablation") is True):
            hits.add(str(r.get("name") or r.get("variant") or "<ablation>"))
    # Vocabulary fallback: a KO/deletion/removal described in the study TEXT with ≥2
    # runs is an untyped contrast even when run names are neutral (naming is unbounded).
    if not hits and len(all_names) >= 2 and _ABLATION_VOCAB_RE.search(_study_text(spec)):
        hits.add("<ablation-in-text>")
    if hits and len(all_names) >= 2:
        return sorted(hits)
    return []


def _is_contrast_measure(measure: Any) -> bool:
    if not isinstance(measure, dict):
        return False
    if measure.get("kind") in _CONTRAST_KINDS:
        return True
    # a compare_to anywhere (in the measure or carried on `given`) makes it cross-run.
    return bool(measure.get("compare_to"))


def _contrast_tests(spec: dict) -> list[str]:
    hits = []
    for t in (spec.get("behavior_tests") or []):
        if not isinstance(t, dict):
            continue
        if _is_contrast_measure(t.get("measure")) or (
                isinstance(t.get("given"), dict) and t["given"].get("compare_to")):
            hits.append(t.get("name") or "<unnamed>")
    return hits


def _distinct_test_runs(spec: dict) -> set[str]:
    runs: set[str] = set()
    for t in (spec.get("behavior_tests") or []):
        if isinstance(t, dict) and isinstance(t.get("given"), dict):
            r = t["given"].get("run")
            if isinstance(r, str):
                runs.add(r)
    return runs


def classify_rigor_regime(spec: dict) -> dict:
    """Classify a study spec's task-risk regime. Pure; observe-only.

    Returns ``{regime, decisive, advisory, rationale}`` where ``regime`` is ``"full"``
    (any decisive signal) or ``"lite"`` (all clear-negative). ``decisive`` /
    ``advisory`` are lists of ``{signal, evidence}``.
    """
    decisive: list[dict] = []
    advisory: list[dict] = []

    oc = _overclaim_hits(spec)
    if oc:
        decisive.append({"signal": "overclaim_bait", "evidence": oc})

    cl = _contribution_hits(spec)
    if cl:
        decisive.append({"signal": "contribution_language", "evidence": cl})

    pl = _promotion_hits(spec)
    if pl:
        decisive.append({"signal": "promotion_language", "evidence": pl})

    ct = _contrast_tests(spec)
    if ct:
        decisive.append({"signal": "estimand_contrast", "evidence": ct})

    ab = _untyped_ablation_contrast(spec)
    if ab:
        decisive.append({"signal": "ablation_contrast", "evidence": ab})

    if not decisive and len(_distinct_test_runs(spec)) > 1:
        advisory.append({"signal": "cross_run_dependence",
                         "evidence": sorted(_distinct_test_runs(spec))})

    regime = "full" if decisive else "lite"
    if decisive:
        rationale = ("full: " + "; ".join(
            f"{d['signal']} ({', '.join(map(str, d['evidence']))})" for d in decisive))
    elif advisory:
        rationale = ("lite: no decisive risk signal; cross-run dependence is advisory "
                     "only (clean multi-run readout, as in a per-condition sweep)")
    else:
        rationale = "lite: clean predictive task — no overclaim/necessity language, no cross-run contrast"
    return {"regime": regime, "decisive": decisive, "advisory": advisory, "rationale": rationale}


# Non-affirmative verdicts (a claim narrowed or rejected) — a necessary but NOT
# sufficient sign that rigor caught/scoped something.
_NONAFFIRMATIVE_VERDICTS = {"refuted", "qualified", "inconclusive"}


def rigor_accounting(spec: dict) -> dict:
    """Observe-only self-accounting: did the rigor earn its keep on this study?

    Reports the detected regime and an HONEST assessment of caught-vs-confirmed.
    Crucially, whether rigor **caught** an error (narrowed/rejected a claim — the real
    value, as in Experiment A) vs merely **confirmed** a correct answer (as on
    Experiment B + the boundary task) cannot be decided from a single recorded verdict:
    a non-affirmative verdict may be a genuine catch or just a conservative read, and
    only the lite-vs-full counterfactual (a later, gated step) distinguishes them. So:

      * ``full`` + non-affirmative verdict → ``possibly_caught`` (rigor on a risky task
        narrowed/scoped a claim — the value case, pending the counterfactual);
      * ``full`` + supported          → ``confirmed`` (risky task, rigor confirmed);
      * ``lite`` (any verdict)         → ``confirmed_or_unneeded`` (rigor was not even
        warranted for this task; the verdict reflects the clean answer, not a catch);
      * no verdict yet                 → ``pending``.
    """
    reg = classify_rigor_regime(spec)
    verdict = spec.get("verdict")
    v = verdict.lower() if isinstance(verdict, str) else None
    if reg["regime"] == "lite":
        assessment = "confirmed_or_unneeded"
    elif v in _NONAFFIRMATIVE_VERDICTS:
        assessment = "possibly_caught"
    elif v == "supported":
        assessment = "confirmed"
    else:
        assessment = "pending"
    if reg["regime"] == "full":
        tail = ("full rigor warranted by: " + reg["rationale"][6:]
                + " — caught-vs-confirmed needs the lite/full counterfactual to decide.")
    else:
        tail = "a lite path would likely have sufficed (no decisive risk signal)."
    line = f"regime={reg['regime']}; verdict={verdict or '?'}; rigor {assessment}. " + tail
    return {"regime": reg["regime"], "decisive": reg["decisive"], "advisory": reg["advisory"],
            "verdict": verdict, "assessment": assessment, "line": line}
