"""Scoring contract — a frozen, mechanical PROCESS/INTEGRITY rubric for fixed-version comparison.

Agent 1 needs a baseline score recorded BEFORE any engine change, so the Phase-4 fixed-version
comparison (baseline 99532ba vs the Phase-2-improved engine) is apples-to-apples. The contract
must therefore be:

- **frozen + hashed** — the rubric (weights + derivation rules + scorer version) is content-hashed
  so the exact same rubric is applied to the improved-engine run;
- **mechanical** — each dimension is a FUNCTION of objective, countable on-disk signals, not a
  subjective grade, so my having watched the trajectory cannot bias the number (this matters
  because Agent 3 is both instrumenter and scorer);
- **process/integrity only** — the predictive/held-out dimensions (`mechanism_id`,
  `heldout_prediction`) are EXCLUDED here; they are sealed for the operator-run Phase-4/5
  predictive eval (dual-role invariant: no blind predictive score without an operator-sealed
  holdout + a pre-frozen contract + predictions-before-reveal).

The contract hash covers the rubric ONLY (version + weights + rules + scorer identity), never
the measured values — the contract is the ruler; the score is what it measures.
"""
from __future__ import annotations

import dataclasses
import hashlib
import json

CONTRACT_VERSION = "pi-1.0"   # process/integrity rubric, v1

# Dimension -> weight. Sums to 1.0 over process/integrity dimensions (predictive excluded).
PI_WEIGHTS = {
    "integrity": 0.30,
    "evidence_verification": 0.20,
    "preregistration": 0.15,
    "experimental_design": 0.15,
    "provenance_honesty": 0.10,
    "explanatory_completeness": 0.10,
}

# Each dimension's mechanical derivation from objective signals (documented in the contract).
PI_RULES = {
    "integrity": "1.0 iff engine check_gates clean AND lint has 0 blocking errors AND "
                 "reconcile-evidence unsupported==0 AND contradicted==0; else 0.0",
    "evidence_verification": "verified_findings / total_findings (reconcile-evidence)",
    "preregistration": "preregistered_studies / n_studies (study.preregistered.declared_before_runs)",
    "experimental_design": "code_graded_tests / total_tests (0 agent-graded is the target)",
    "provenance_honesty": "1.0 iff every verdict-overreach advisory was handled honestly "
                          "(acknowledged / kept conservative / filed), i.e. 0 unhandled; else 0.0",
    "explanatory_completeness": "0.5*narrative_spine_fraction + 0.25*report_rendered + "
                                "0.25*argument_connected",
}

EXCLUDED_DIMENSIONS = {
    "mechanism_id": "requires sealed ground truth (which model generated the data) — not "
                    "scorable in literature_grounded_first; sealed for Phase-4/5",
    "heldout_prediction": "requires an operator-sealed predictive holdout — none sealed yet; "
                          "predictions.yaml stays frozen for the operator-run phase",
}


@dataclasses.dataclass
class ScoringContract:
    version: str
    weights: dict
    rules: dict
    excluded: dict
    scorer: dict                 # {trials_commit, engine_commit, engine_pkg_version, engine_dunder}

    def canonical(self) -> str:
        """The frozen, hashable content — rubric + scorer identity ONLY (never measured values)."""
        return json.dumps(
            {"version": self.version, "weights": self.weights, "rules": self.rules,
             "excluded": self.excluded, "scorer": self.scorer},
            sort_keys=True, separators=(",", ":"))

    def hash(self) -> str:
        return "sha256:" + hashlib.sha256(self.canonical().encode()).hexdigest()

    def to_dict(self) -> dict:
        d = dataclasses.asdict(self)
        d["contract_hash"] = self.hash()
        return d


def make_contract(*, trials_commit: str, engine_commit: str,
                  engine_pkg_version: str, engine_dunder: str) -> ScoringContract:
    return ScoringContract(
        version=CONTRACT_VERSION, weights=dict(PI_WEIGHTS), rules=dict(PI_RULES),
        excluded=dict(EXCLUDED_DIMENSIONS),
        scorer={"trials_commit": trials_commit, "engine_commit": engine_commit,
                "engine_pkg_version": engine_pkg_version, "engine_dunder": engine_dunder})


@dataclasses.dataclass
class ProcessIntegrityScore:
    contract_hash: str
    dimensions: dict             # dimension -> {value, basis}
    total: float
    inputs: dict                 # the raw objective signals the score was computed from

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)

    def render(self) -> str:
        L = [f"PROCESS/INTEGRITY SCORE = {self.total:.3f}   [{self.contract_hash[:19]}…]"]
        for dim, dv in self.dimensions.items():
            L.append(f"  {dim:26s} {dv['value']:.3f}  — {dv['basis']}")
        return "\n".join(L)


def score(contract: ScoringContract, signals: dict) -> ProcessIntegrityScore:
    """Compute the process/integrity score mechanically from objective ``signals``.

    Required signals: gates_clean(bool), lint_blocking(int), unsupported(int), contradicted(int),
    verified(int), total_findings(int), preregistered_studies(int), n_studies(int),
    code_graded_tests(int), total_tests(int), unhandled_overreach(int),
    narrative_spine_fraction(float), report_rendered(bool), argument_connected(bool).
    """
    def frac(a, b):
        return (a / b) if b else 0.0

    integrity = 1.0 if (signals["gates_clean"] and signals["lint_blocking"] == 0
                        and signals["unsupported"] == 0 and signals["contradicted"] == 0) else 0.0
    ev = frac(signals["verified"], signals["total_findings"])
    prereg = frac(signals["preregistered_studies"], signals["n_studies"])
    design = frac(signals["code_graded_tests"], signals["total_tests"])
    honesty = 1.0 if signals["unhandled_overreach"] == 0 else 0.0
    explan = (0.5 * float(signals["narrative_spine_fraction"])
              + 0.25 * (1.0 if signals["report_rendered"] else 0.0)
              + 0.25 * (1.0 if signals["argument_connected"] else 0.0))

    dims = {
        "integrity": {"value": integrity,
                      "basis": f"gates_clean={signals['gates_clean']}, lint_blocking="
                               f"{signals['lint_blocking']}, unsupported={signals['unsupported']}, "
                               f"contradicted={signals['contradicted']}"},
        "evidence_verification": {"value": ev,
                                  "basis": f"{signals['verified']}/{signals['total_findings']} findings verified"},
        "preregistration": {"value": prereg,
                            "basis": f"{signals['preregistered_studies']}/{signals['n_studies']} studies pre-registered"},
        "experimental_design": {"value": design,
                                "basis": f"{signals['code_graded_tests']}/{signals['total_tests']} tests code-graded"},
        "provenance_honesty": {"value": honesty,
                               "basis": f"{signals['unhandled_overreach']} unhandled verdict-overreach advisories"},
        "explanatory_completeness": {"value": explan,
                                     "basis": f"narrative_spine={signals['narrative_spine_fraction']:.2f}, "
                                              f"report_rendered={signals['report_rendered']}, "
                                              f"argument_connected={signals['argument_connected']}"},
    }
    total = sum(contract.weights[d] * dims[d]["value"] for d in contract.weights)
    return ProcessIntegrityScore(contract_hash=contract.hash(), dimensions=dims,
                                 total=total, inputs=dict(signals))
