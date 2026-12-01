"""Evidence compatibility gate (Round-3 P0).

Before any evidence VALIDATES a claim, it must be *compatible* with it: the same
quantity, convertible units, and a compatible context. This generalizes the
A1.4 motivating case (a glucose-coculture prediction validated against a
coculture observation taken under a DIFFERENT condition is not a validation) from
"needs an empirical anchor" to "needs a *compatible* one." Incompatible evidence
is recorded but NON-validating — kept for audit, never upgrades the claim.

Pure; no heavy deps.
"""
from __future__ import annotations


def _norm(v) -> str:
    return str(v).strip().lower()


def units_convertible(a, b) -> bool:
    """Conservative unit compatibility: equal after normalization, or one side
    undeclared (we don't guess a conversion we can't verify). A real unit-algebra
    can replace this later; today an explicit mismatch is the signal that matters."""
    if not a or not b:
        return True  # undeclared on either side — don't block on missing metadata
    return _norm(a) == _norm(b)


def context_compatible(claim_ctx, ev_ctx) -> tuple[bool, str]:
    """A claim's context and the evidence's context are compatible when they do not
    DISAGREE on any shared key. Keys present on only one side don't conflict (the
    evidence may be more or less specific); a shared key with differing values is
    the rejection (e.g. claim carbon_source=glucose vs evidence carbon_source=FOS)."""
    if not isinstance(claim_ctx, dict) or not isinstance(ev_ctx, dict):
        return True, ""
    for k in set(claim_ctx) & set(ev_ctx):
        if _norm(claim_ctx[k]) != _norm(ev_ctx[k]):
            return False, f"context mismatch on {k!r}: claim={claim_ctx[k]!r} vs evidence={ev_ctx[k]!r}"
    return True, ""


def evidence_compatible(claim_context: dict, evidence_semantics: dict) -> tuple[bool, str]:
    """True when ``evidence_semantics`` (quantity/units/context) can validate a claim
    made under ``claim_context`` (quantity/units/context). Returns ``(ok, reason)``;
    ``reason`` is empty when compatible, else names the incompatibility.

    Undeclared metadata never blocks (we don't reject on missing fields — only on an
    explicit disagreement), so this is additive: a finding that declares nothing is
    compatible exactly as today, and only a finding that declares a CONFLICTING
    quantity/units/context is gated out."""
    claim_context = claim_context or {}
    evidence_semantics = evidence_semantics or {}

    cq, eq = claim_context.get("quantity"), evidence_semantics.get("quantity")
    if cq and eq and _norm(cq) != _norm(eq):
        return False, f"quantity mismatch: claim measures {cq!r} but evidence measures {eq!r}"

    if not units_convertible(claim_context.get("units"), evidence_semantics.get("units")):
        return False, (f"unit mismatch: claim {claim_context.get('units')!r} vs "
                       f"evidence {evidence_semantics.get('units')!r}")

    ok, why = context_compatible(claim_context.get("context"), evidence_semantics.get("context"))
    if not ok:
        return False, why

    return True, ""
