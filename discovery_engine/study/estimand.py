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

#: The three contribution estimands — each answers a different "share of what".
CONTRIBUTION_ESTIMANDS = frozenset({"total_fraction", "incremental_effect", "flux_attribution"})
#: necessity is a distinct, stronger claim kind (not a contribution share).
ALL_ESTIMANDS = CONTRIBUTION_ESTIMANDS | {"necessity"}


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
