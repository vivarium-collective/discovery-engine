"""Shared primitives for the study evaluator package.

Foundational, dependency-free pieces used across the evaluator submodules:
the closed run-data measure-kind set, the two evaluator exceptions, the outcome
bucket constructors, small scalar utilities, and the closed pass_if operator set.
"""
from __future__ import annotations

from typing import Any


# ---------------------------------------------------------------------------
# Closed set: run-data-evaluable measure kinds
# ---------------------------------------------------------------------------

RUN_DATA_KINDS: frozenset[str] = frozenset({
    "range_check_per_generation",
    "generation_average",
    "derived",         # authored spelling in study.yaml; "derived_scalar" is the alias
    "derived_scalar",
    "per_generation_mass_ratio",
    "oric_initiations_per_generation",
    "rate_match",
    "snapshot_window",
    "count_over_lineage",
    "periodicity_check",
    "per_gen",
})


# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------

class ObservableNotFound(Exception):
    """Raised when a path token cannot be resolved via RunReader."""


class WindowNotSupported(Exception):
    """Raised when a window spec is not in the closed vocabulary."""


# ---------------------------------------------------------------------------
# Bucket constructors
# ---------------------------------------------------------------------------

def _agent(reason: str) -> dict:
    return {"evaluated_by": "agent", "reason": reason}


def _needs_rerun(reason: str) -> dict:
    return {"evaluated_by": "needs_rerun", "reason": reason}


# ---------------------------------------------------------------------------
# E0.5: convergence gate
# ---------------------------------------------------------------------------

# A graded scalar whose trajectory is still drifting at the end of the run is not
# yet final. Defaults: look at the change over the last 20% of steps relative to the
# full-series range; a change above 15% of the range means "not converged". Both are
# overridable per measure (``measure.convergence.{tail_frac,threshold}``) or globally.
_CONVERGENCE_TAIL_FRAC: float = 0.20
_CONVERGENCE_THRESHOLD: float = 0.15

# The gate only makes sense for a scalar graded on its settled LEVEL (a mean, a
# snapshot, a ratio, a banded value) — so it fires only for level/band comparison
# ops, and never for inherently-dynamic measures (per-generation doubling, periodic
# counts, rates, cumulative counts) whose trajectory is EXPECTED to keep changing.
_CONVERGENCE_GATE_OPS: frozenset[str] = frozenset({
    "<=", ">=", "<", ">", "==", "!=", "eq", "equals", "range",
})
_CONVERGENCE_EXEMPT_KINDS: frozenset[str] = frozenset({
    "periodicity_check", "periodicity", "per_generation_mass_ratio",
    "oric_initiations_per_generation", "rate_match", "count_over_lineage",
    "per_gen", "range_check_per_generation",
})


def _convergence_applies(measure: dict, op: str) -> bool:
    """Does the convergence gate apply to this measure? Only when it grades a settled
    level (a level/band comparison op) AND the kind is not inherently dynamic."""
    kind = measure.get("kind", "") if isinstance(measure, dict) else ""
    return op in _CONVERGENCE_GATE_OPS and kind not in _CONVERGENCE_EXEMPT_KINDS


def set_convergence_defaults(tail_frac: float | None = None,
                             threshold: float | None = None) -> None:
    """Tune the global convergence-gate defaults (tail window fraction / drift
    threshold). ``None`` leaves a value unchanged."""
    global _CONVERGENCE_TAIL_FRAC, _CONVERGENCE_THRESHOLD
    if isinstance(tail_frac, (int, float)) and not isinstance(tail_frac, bool) and 0 < tail_frac <= 1:
        _CONVERGENCE_TAIL_FRAC = float(tail_frac)
    if isinstance(threshold, (int, float)) and not isinstance(threshold, bool) and threshold >= 0:
        _CONVERGENCE_THRESHOLD = float(threshold)


def _conv_tail_frac(measure: dict) -> float:
    c = measure.get("convergence") if isinstance(measure, dict) else None
    v = c.get("tail_frac") if isinstance(c, dict) else None
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and 0 < v <= 1 \
        else _CONVERGENCE_TAIL_FRAC


def _conv_threshold(measure: dict) -> float:
    c = measure.get("convergence") if isinstance(measure, dict) else None
    v = c.get("threshold") if isinstance(c, dict) else None
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0 \
        else _CONVERGENCE_THRESHOLD


def _is_transient(measure: dict, test: dict) -> bool:
    """A measure (or its test) may declare the scalar intentionally transient — it is
    never expected to settle, so the convergence gate must not mark it unsettled."""
    for src in (measure, test):
        if isinstance(src, dict) and src.get("transient") is True:
            return True
        c = src.get("convergence") if isinstance(src, dict) else None
        if isinstance(c, dict) and c.get("transient") is True:
            return True
    return False


def _unsettled(reason: str, convergence: dict | None = None) -> dict:
    """Outcome bucket: a graded scalar whose trajectory had not converged by the end
    of the run (E0.5). Carries NO verdict (``result`` is None → never counted as
    evidence) and a convergence readout; advance emits a longer deterministic rerun."""
    out: dict = {"evaluated_by": "unsettled", "result": None, "reason": reason}
    if convergence is not None:
        out["convergence"] = convergence
    return out


def _sig6(x: Any, n: int = 6) -> Any:
    """Round a measured scalar to ``n`` SIGNIFICANT figures (not decimal places).

    Fixed-decimal ``round(x, 6)`` zeroes any value below ~1e-6, which silently
    destroyed small-magnitude observables (e.g. ~1e-22 metabolite fluxes) so their
    findings could never match ``observed`` and never verify. Significant-figure
    rounding preserves magnitude: ``3.34e-22`` stays ``3.34e-22``, ``0.536`` stays
    ``0.536``. Non-finite / None / non-numeric pass through unchanged."""
    import math
    xf = _as_float(x)
    if xf is None:
        return x
    if xf == 0 or not math.isfinite(xf):
        return xf
    return float(f"{xf:.{n}g}")


def _code_outcome(result: str, measured_value: Any, operator: str, detail: str) -> dict:
    return {
        "result": result,
        "measured_value": measured_value,
        "evaluated_by": "code",
        "operator": operator,
        "detail": detail,
    }


# ---------------------------------------------------------------------------
# Scalar utilities
# ---------------------------------------------------------------------------

def _as_float(x: Any) -> float | None:
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _equals_ok(measured: Any, target: Any, pass_if: dict) -> bool:
    """Equality with optional numeric tolerance; exact for categoricals."""
    m, t = _as_float(measured), _as_float(target)
    if m is not None and t is not None:
        tolf = pass_if.get("tolerance_fraction")
        if tolf is not None:
            return abs(m - t) <= abs(float(tolf)) * abs(t)
        tol = float(pass_if["tolerance"]) if pass_if.get("tolerance") is not None else 0.0
        return abs(m - t) <= tol
    return measured == target


# ---------------------------------------------------------------------------
# Closed pass_if operator set
# ---------------------------------------------------------------------------

_SUPPORTED_OPS: frozenset[str] = frozenset({
    "range",
    "in_range",
    "in_range_every_generation",
    "generation_average_in_range",
    "<=", ">=", "<", ">", "==", "!=", "eq", "equals",
    "in_set",
    "cv_below",
    "median_within_tolerance",
    "periodic_doubling_every_generation",
    "exactly_one_initiation_per_generation",
    "max_le", "max_lt", "min_ge", "min_gt",
    "rises_within_cycle",
})


def _op_supported(op: str) -> bool:
    return op in _SUPPORTED_OPS


# ---------------------------------------------------------------------------
# Numeric-threshold validation for the scalar/band ops
# ---------------------------------------------------------------------------
#
# Each op below coerces one or more pass_if keys with ``float(...)`` inside the
# reduction engine.  A key that is PRESENT but non-numeric (the classic
# authoring slip ``value: None`` from an unfinished scaffold) used to blow up as
# ``float(None)`` deep in ``_apply_op``; the exception was then swallowed into
# the agent bucket, so a typo was indistinguishable from an honest "needs an
# agent to grade".  ``_pass_if_numeric_error`` catches that up front and turns
# it into a legible refusal, without changing how a valid numeric value (or a
# ``config:`` reference, or an ABSENT key that legitimately defaults) grades.

_NUMERIC_PASS_IF_KEYS: dict[str, tuple[str, ...]] = {
    "range": ("low", "high"),
    "in_range": ("low", "high"),
    "in_range_every_generation": ("low", "high"),
    "generation_average_in_range": ("low", "high"),
    "<=": ("value", "threshold"),
    ">=": ("value", "threshold"),
    "<": ("value", "threshold"),
    ">": ("value", "threshold"),
    "==": ("value", "threshold", "target"),
    "!=": ("value", "threshold"),
    "eq": ("value", "target"),
    "equals": ("value", "target"),
    "max_le": ("value", "threshold"),
    "max_lt": ("value", "threshold"),
    "min_ge": ("value", "threshold"),
    "min_gt": ("value", "threshold"),
    "cv_below": ("cv_threshold", "value"),
    "median_within_tolerance": ("target", "tolerance_fraction"),
}


def _is_numeric_passif(v: Any) -> bool:
    """True when ``float(v)`` would succeed (so grading is unchanged for it).

    Covers ``int``/``float`` and float-coercible strings (e.g. ``"0.5"``); a
    ``None`` or non-numeric string is rejected.  ``bool`` is an ``int`` subclass
    and is deliberately treated as numeric so this guard never changes the
    grade of anything that already coerces cleanly."""
    if isinstance(v, (int, float)):
        return True
    if isinstance(v, str):
        try:
            float(v)
            return True
        except ValueError:
            return False
    return False


def _pass_if_numeric_error(op: str, pass_if: dict) -> str | None:
    """A legible diagnostic when a numeric op's threshold is present but not a
    number, else ``None``.

    Only keys actually PRESENT in ``pass_if`` are checked, so an absent key that
    the op defaults (e.g. ``min_gt`` → ``value`` defaults to ``0``) still grades
    exactly as before.  A ``config:`` reference supplies the expected value
    dynamically, so its presence defers the check to resolution time."""
    keys = _NUMERIC_PASS_IF_KEYS.get(op)
    if not keys or not isinstance(pass_if, dict):
        return None
    cfg = pass_if.get("config")
    if isinstance(cfg, str) and cfg.strip():
        return None
    bad = [(k, pass_if[k]) for k in keys
           if k in pass_if and not _is_numeric_passif(pass_if[k])]
    if not bad:
        return None
    parts = ", ".join(f"{k}={v!r}" for k, v in bad)
    return (f"pass_if needs a numeric value for op {op!r}: {parts} is not a number — "
            "fill in the threshold before grading (this test is an unfinished scaffold)")
