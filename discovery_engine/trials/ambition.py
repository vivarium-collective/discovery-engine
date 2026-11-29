"""Scientific-ambition assessment — the raised bar: sophisticated explanation + true multiscale.

The operator wants the trial to drive *deeper explanation* and *genuinely multiscale* models,
not just clean process. This is a FORWARD target, kept separate from the frozen process/integrity
contract (pi-1.0) that anchors the engine-version comparison: engine bug-fixes won't move these
dimensions; richer science will. The evaluator defines the bar mechanically so it is measurable
and so both agents know exactly what "more sophisticated / more multiscale" is scored on.

Each dimension is derived from objective on-disk signals where possible; where a dimension needs
model-structure judgement (how many coupled scales), the basis string states the evidence so the
score is auditable, not opaque.
"""
from __future__ import annotations

import dataclasses
import re
from pathlib import Path

from discovery_engine.trials.study_trajectory import reconstruct_study_trajectory

try:
    from discovery_engine.study.io import load_yaml as _load_yaml  # type: ignore
except Exception:  # pragma: no cover
    import yaml as _yaml

    def _load_yaml(path):
        p = Path(path)
        return _yaml.safe_load(p.read_text(encoding="utf-8")) if p.exists() else None

AMBITION_VERSION = "ambition-1.0"

# scale signals detected in MODEL SOURCE (not narrative prose): a scale counts only when the
# model actually imports/implements it. This is the honest test — narrative that mentions
# molecular biology does not make a lumped ODE multiscale.
_SCALE_SIGNALS = {
    # metabolic = flux/stoichiometry layer, whether genome-scale (viva-cobra) OR a hand-built
    # mechanistic reaction network (the investigator's provenance-clean, chosen path)
    "metabolic": ["cobra", "fba", "flux_balance", "flux balance", "genome-scale", "optlang",
                  "reframed", "stoichiometr", "fermentation", "secretion_flux", "uptake_flux",
                  "viva_cobra", "viva-cobra"],
    "molecular": ["michaelis", "menten", "vmax", "v_max", "k_cat", "kcat", "coa_transferase",
                  "cotransferase", "enzyme_kinetic", "reaction_network", "mass_action",
                  "gillespie", "tellurium", "sbml", "copasi"],
    "spatial": ["smoldyn", "fenics", "pde", "diffusion", "lattice", "agent_based", "agent-based",
                "biofilm", "viva_munk", "spatial_grid", "reaction_diffusion"],
    "population": ["solve_ivp", "odeint", "growth_rate", "mu_", "biomass", "logistic", "monod",
                   "community", "dydt", "derivative"],
}

DIMENSIONS = {
    "multiscale_depth": "distinct biological scales that are COUPLED in the model(s), with "
        "cross-scale coupling. 0=single scale; 0.5=two scales coupled (e.g. metabolic FBA ↔ "
        "population ODE); 1.0=≥3 scales or genome-scale metabolism ↔ population ↔ spatial, "
        "bidirectionally coupled.",
    "explanatory_sophistication": "mechanism DERIVED vs imposed. Rewards: all finding tiers "
        "(observation→mechanism→interpretation), emergent (not engineered) mechanism origin, "
        "quantitative (not merely directional) claims. 1.0 when the explanatory structure "
        "emerges from model components rather than tuned rate-knobs.",
    "cross_scale_causation": "explicit causal links ACROSS scales (molecular→metabolic→"
        "population→phenotype) stated and model-backed. 0 when all causation is within one scale.",
}


@dataclasses.dataclass
class AmbitionAssessment:
    version: str
    dimensions: dict          # dim -> {value, basis, target}
    total: float
    scales_detected: list
    is_multiscale: bool
    run_backed: bool          # does a graded study RUN actually use the multiscale model?
    status: str               # single-scale | multiscale: structural (not run-backed) | multiscale: run-backed
    gap: list                 # concrete next moves to raise the score
    inputs: dict

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)

    def render(self) -> str:
        L = [f"SCIENTIFIC AMBITION ({self.version}) = {self.total:.2f}   [{self.status}]",
             f"  scales={self.scales_detected} run_backed={self.run_backed}"]
        for d, dv in self.dimensions.items():
            L.append(f"  {d:28s} {dv['value']:.2f} / target {dv['target']:.2f}  — {dv['basis']}")
        for g in self.gap:
            L.append(f"  → {g}")
        return "\n".join(L)


def _detect_scales(text: str) -> list:
    t = text.lower()
    return [scale for scale, kws in _SCALE_SIGNALS.items() if any(k in t for k in kws)]


def _model_source(investigation_dir: Path) -> str:
    """Concatenate the workspace model package source (viva_*/) — the MODEL, not the narrative.

    Walks up from the investigation dir to the workspace root (holds workspace.yaml), then reads
    the python package's source so scale detection tests model structure, not prose.
    """
    p = Path(investigation_dir).resolve()
    ws_root = None
    for anc in [p, *p.parents]:
        if (anc / "workspace.yaml").exists():
            ws_root = anc
            break
        if (anc.parent / "workspace.yaml").exists():
            ws_root = anc.parent
            break
    if ws_root is None:
        return ""
    srcs = []
    for pkg in ws_root.glob("viva_*"):
        if pkg.is_dir():
            for py in pkg.rglob("*.py"):
                try:
                    srcs.append(_strip_comments(py.read_text(encoding="utf-8", errors="ignore")))
                except OSError:
                    pass
    return "\n".join(srcs)


def _strip_comments(src: str) -> str:
    """Remove docstrings + comments so scale detection reads CODE, not prose.

    A model whose COMMENT mentions 'stoichiometry' or 'michaelis-menten' is not multiscale; one
    whose CODE computes it is. Stripping prose prevents vocabulary false-positives.
    """
    src = re.sub(r'"""(?:.|\n)*?"""', "", src)
    src = re.sub(r"'''(?:.|\n)*?'''", "", src)
    src = re.sub(r"#.*", "", src)
    return src


def assess_ambition(investigation_dir: str | Path) -> AmbitionAssessment:
    """Assess the investigation's explanatory sophistication + multiscale depth (read-only).

    Multiscale depth is measured from the MODEL SOURCE (which scales it actually implements),
    not from narrative keywords — a lumped ODE whose prose mentions molecular biology is still
    single-scale.
    """
    d = Path(investigation_dir)
    inv = _load_yaml(d / "investigation.yaml") or {}
    study = reconstruct_study_trajectory(d)

    tiers, origins, quantitative = set(), set(), 0
    run_specs = []
    for sdir in sorted((d / "studies").glob("*")) if (d / "studies").is_dir() else []:
        doc = _load_yaml(sdir / "study.yaml") or {}
        for r in (doc.get("runs") or []):
            run_specs.append(str((r or {}).get("spec_id", "")))
        for f in (doc.get("findings") or []):
            f = f or {}
            tiers.add(f.get("tier"))
            if f.get("mechanism_origin"):
                origins.add(f.get("mechanism_origin"))
            if re.search(r"\d+\s*(%|mM|/h)", str(f.get("summary", ""))):
                quantitative += 1

    scales = sorted(set(_detect_scales(_model_source(d))))
    # population-only single-ODE models register just 'population'
    coupled = [s for s in scales if s in ("metabolic", "spatial", "molecular")]
    is_multiscale = "population" in scales and len(coupled) >= 1 and len(scales) >= 2
    # run_backed: a GRADED study run actually uses the multiscale model — not just code that exists.
    # Without this a coupled Composite that has never run would over-credit "demonstrated" sophistication.
    run_backed = is_multiscale and any("multiscale" in s.lower() for s in run_specs)
    if not is_multiscale:
        status = "single-scale"
    elif run_backed:
        status = "multiscale: run-backed"
    else:
        status = "multiscale: structural (coded + couples, NOT yet run in a graded study)"

    # multiscale_depth — credit the coded, coupled structure; discount if not yet run-backed
    if not is_multiscale:
        ms = 0.1 if scales else 0.0
        ms_basis = (f"single-scale model (scales: {scales or ['population']}); mechanism realized "
                    "by lumped rate-knobs, not coupled to a lower scale")
    else:
        struct = 1.0 if len(scales) >= 3 else 0.5
        ms = struct if run_backed else round(struct * 0.7, 3)   # structural-only = 70% credit
        ms_basis = (f"{len(scales)} coupled scales {scales} — "
                    + ("run-backed" if run_backed else
                       "STRUCTURAL ONLY: coded + couples (INC-005 verified the flux flows) but no "
                       "graded run uses it yet → 70% credit until demonstrated"))

    # explanatory_sophistication: tiers + emergent origin + quantitative claims.
    tier_cov = len({"observation", "mechanism", "interpretation"} & tiers) / 3.0
    emergent = 1.0 if "emergent" in origins else 0.0
    quant = min(1.0, quantitative / 3.0)
    es_raw = 0.5 * tier_cov + 0.25 * emergent + 0.25 * quant
    # uncap ONLY when the multiscale model is RUN-BACKED: a coded-but-un-run coupled model has
    # not DEMONSTRATED derived mechanism — its findings are still the single-scale ones.
    es = es_raw if run_backed else min(es_raw, 0.6)
    es_basis = (f"tiers {sorted(t for t in tiers if t)}, emergent={bool(emergent)}, "
                f"{quantitative} quantitative findings"
                + ("" if run_backed else " — CAPPED at 0.6: derived mechanism not yet "
                   "demonstrated (findings are still single-scale; multiscale model not run)"))

    # cross_scale_causation — functional coupling verified (INC-005) but not yet run in a study
    if not is_multiscale:
        csc, csc_basis = 0.15, "all stated causation is within the single population scale"
    elif run_backed:
        csc, csc_basis = 0.6, "cross-scale causal chain run-backed in a graded study"
    else:
        csc, csc_basis = 0.4, "cross-scale coupling coded + verified functional (INC-005), not yet run-backed"

    dims = {
        "multiscale_depth": {"value": ms, "basis": ms_basis, "target": 0.7},
        "explanatory_sophistication": {"value": es, "basis": es_basis, "target": 0.85},
        "cross_scale_causation": {"value": csc, "basis": csc_basis, "target": 0.6},
    }
    total = sum(v["value"] for v in dims.values()) / len(dims)

    gap = []
    if not is_multiscale:
        gap.append("MULTISCALE: couple a mechanistic lower scale — a hand-specified reaction "
                   "network (fermentation stoichiometry + Michaelis-Menten uptake/secretion + "
                   "butyryl-CoA:acetate CoA-transferase kinetics) — to the population dynamics so "
                   "acetate + butyrate fluxes are SOLVED, not preset, and the two-gate structure "
                   "emerges from flux feasibility. (An external genome-scale model, e.g. viva-cobra, "
                   "would be an approved-resources input — register as proposed_input with provenance.)")
        gap.append("EXPLANATION: replace the lumped 'gate' rate-knobs with mechanism that produces "
                   "the gates; derive the ~44% acetate contribution (s3) from flux, not an ablation delta.")
        gap.append("CROSS-SCALE: state and model the molecular→metabolic→population→phenotype chain "
                   "so causation crosses scales.")
    elif not run_backed:
        gap.append("RUN IT: the multiscale model is coded + couples (INC-005 verified), but no "
                   "graded study uses it yet. Run discriminating studies on the multiscale composite "
                   "so the emergent two-gate + flux-decomposed ~44% are DEMONSTRATED, not just "
                   "designed. Until then explanatory/cross-scale credit is held back (not run-backed).")
    return AmbitionAssessment(
        version=AMBITION_VERSION, dimensions=dims, total=total, scales_detected=scales,
        is_multiscale=is_multiscale, run_backed=run_backed, status=status, gap=gap,
        inputs={"tiers": sorted(t for t in tiers if t), "origins": sorted(o for o in origins if o),
                "quantitative_findings": quantitative, "n_studies": study.rollup["n_studies"],
                "run_specs_multiscale": [s for s in run_specs if "multiscale" in s.lower()]})
