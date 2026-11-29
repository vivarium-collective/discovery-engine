"""Fixed-version comparison — apples-to-apples before/after under ONE frozen contract.

The Phase-4 comparison must re-score the improved-engine run under the SAME ruler as the
baseline, or the delta is meaningless. This comparator:

- REFUSES to compare two scores produced under different contracts/rulers (identity mismatch
  → verdict INVALID) — the single most important guard for a credible before/after;
- reports a per-dimension delta and flags any REGRESSION, treating a drop in an already-maxed
  dimension as critical (a real engine win must not regress the dimensions that were already 1.0);
- is generic over the trial's two scorecards: the pi-1.0 process/integrity score (identity =
  contract_hash) and the ambition score (identity = version).

It compares SCORES, never recomputes them — the scores come from the engine's own graded run
(pi-1.0) or the model-structure read (ambition), each recorded separately.
"""
from __future__ import annotations

import dataclasses
import json
from pathlib import Path

_MAXED = 0.999
_EPS = 1e-9


@dataclasses.dataclass
class DimDelta:
    dimension: str
    baseline: float
    improved: float
    delta: float
    regressed: bool
    was_maxed: bool

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)


@dataclasses.dataclass
class Comparison:
    axis: str
    identity_key: str
    identity_match: bool
    baseline_identity: str | None
    improved_identity: str | None
    baseline_total: float
    improved_total: float
    total_delta: float
    deltas: list
    regressions: list            # dimensions that dropped (critical ones flagged was_maxed)
    verdict: str                 # INVALID | REGRESSION | IMPROVED | DECLINED | FLAT

    def to_dict(self) -> dict:
        d = dataclasses.asdict(self)
        return d

    def render(self) -> str:
        if not self.identity_match:
            return (f"COMPARISON INVALID ({self.axis}): different {self.identity_key} — "
                    f"baseline {self.baseline_identity} vs improved {self.improved_identity}. "
                    "A before/after is only valid under one frozen ruler.")
        arrow = "▲" if self.total_delta > _EPS else ("▼" if self.total_delta < -_EPS else "=")
        L = [f"FIXED-VERSION COMPARISON ({self.axis}) — {self.verdict}",
             f"  total {self.baseline_total:.3f} → {self.improved_total:.3f}  "
             f"({arrow}{self.total_delta:+.3f})  under {self.identity_key} {self.baseline_identity}"]
        for d in self.deltas:
            flag = ("  ⚠ REGRESSION" + (" (was maxed!)" if d.was_maxed else "")) if d.regressed else ""
            L.append(f"    {d.dimension:28s} {d.baseline:.2f} → {d.improved:.2f} "
                     f"({d.delta:+.2f}){flag}")
        return "\n".join(L)


def _dims(score: dict) -> dict:
    """Normalize a score's dimensions to {name: float}, accepting {name:{value}} or {name:float}."""
    out = {}
    for k, v in (score.get("dimensions") or {}).items():
        out[k] = float(v["value"]) if isinstance(v, dict) and "value" in v else float(v)
    return out


def compare_scores(baseline: dict, improved: dict, *, identity_key: str = "contract_hash",
                   axis: str = "pi-1.0") -> Comparison:
    """Compare two recorded scorecards under one ruler. Refuses a cross-contract comparison."""
    bid, iid = baseline.get(identity_key), improved.get(identity_key)
    identity_match = bid is not None and bid == iid

    bdims, idims = _dims(baseline), _dims(improved)
    bt, it = float(baseline.get("total", 0.0)), float(improved.get("total", 0.0))

    deltas, regressions = [], []
    for dim in sorted(set(bdims) | set(idims)):
        bv, iv = bdims.get(dim, 0.0), idims.get(dim, 0.0)
        dd = DimDelta(dim, bv, iv, iv - bv, regressed=(iv < bv - _EPS), was_maxed=(bv >= _MAXED))
        deltas.append(dd)
        if dd.regressed:
            regressions.append(dim)

    if not identity_match:
        verdict = "INVALID"
    elif any(d.regressed and d.was_maxed for d in deltas):
        verdict = "REGRESSION"           # a maxed dimension dropped — disqualifying
    elif regressions:
        verdict = "REGRESSION"
    elif it - bt > _EPS:
        verdict = "IMPROVED"
    elif it - bt < -_EPS:
        verdict = "DECLINED"
    else:
        verdict = "FLAT"

    return Comparison(axis=axis, identity_key=identity_key, identity_match=identity_match,
                      baseline_identity=bid, improved_identity=iid,
                      baseline_total=bt, improved_total=it, total_delta=it - bt,
                      deltas=deltas, regressions=regressions, verdict=verdict)


def compare_score_files(baseline_path, improved_path, *, identity_key: str = "contract_hash",
                        axis: str = "pi-1.0") -> Comparison:
    b = json.loads(Path(baseline_path).read_text())
    i = json.loads(Path(improved_path).read_text())
    return compare_scores(b, i, identity_key=identity_key, axis=axis)
