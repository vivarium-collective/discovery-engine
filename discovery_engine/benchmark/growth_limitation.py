"""Growth-limitation toy — the deterministic fixture for the regenerative demo (ADR-0002 A5).

From the unified-framework reference example (review §13): a normalized growth rate is the
minimum of a substrate-dependent and a biosynthetic capacity,

    mu(u, v) = min(u * s, v * b)

where (u, v) is an experimental condition and (s, b) are a hypothesis's capacity
coefficients. All observations are synthetic and all numbers are computed here, not
authored — so a test can assert that a successor question is *derived* from a measured
outcome rather than hand-written. This is a contract fixture, NOT an empirical biological
model.
"""
from __future__ import annotations

from dataclasses import dataclass


def growth_rate(u: float, v: float, s: float, b: float) -> float:
    """mu(u, v) = min(u*s, v*b). Pure."""
    return min(u * s, v * b)


@dataclass(frozen=True)
class Hypothesis:
    name: str
    s: float
    b: float

    def predict(self, u: float, v: float) -> float:
        return growth_rate(u, v, self.s, self.b)


def saturates_below(h: Hypothesis, u: float, v: float, *, linear_ref: float) -> bool:
    """True when the capacity term caps growth strictly below the substrate-linear
    reference — i.e. the model predicts *early saturation* at (u, v). This is the measured
    surprise cycle 1 leaves behind."""
    return h.predict(u, v) < linear_ref - 1e-9
