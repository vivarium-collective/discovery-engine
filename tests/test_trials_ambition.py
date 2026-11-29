"""Tests for discovery_engine.trials.ambition (scientific-ambition assessment).

The critical property: multiscale depth is read from MODEL SOURCE, not narrative — prose that
mentions molecular biology must NOT inflate a single-scale ODE's score.
"""
from __future__ import annotations

import textwrap
from pathlib import Path

from discovery_engine.trials.ambition import assess_ambition


def _workspace(tmp_path: Path, model_src: str, background: str = "") -> Path:
    (tmp_path / "workspace.yaml").write_text("name: w\n", encoding="utf-8")
    pkg = tmp_path / "viva_demo"
    pkg.mkdir()
    (pkg / "model.py").write_text(model_src, encoding="utf-8")
    inv = tmp_path / "workspace" / "investigations" / "demo"
    inv.mkdir(parents=True)
    (inv / "investigation.yaml").write_text(
        f"name: demo\nbackground: {background!r}\n", encoding="utf-8")
    (inv / "studies").mkdir()
    s = inv / "studies" / "s1"
    s.mkdir()
    (s / "study.yaml").write_text(textwrap.dedent("""
        name: s1
        findings:
          - {tier: observation, mechanism_origin: engineered, summary: "butyrate 8 mM"}
          - {tier: mechanism, mechanism_origin: emergent, summary: "acetate ~44% at 5 mM"}
          - {tier: interpretation, summary: "two-gate on FOS"}
    """), encoding="utf-8")
    return inv


def test_single_scale_ode_scores_low_even_with_molecular_prose(tmp_path):
    # a lumped ODE whose BACKGROUND talks about enzymes/metabolism is still single-scale
    inv = _workspace(
        tmp_path,
        model_src="from scipy.integrate import solve_ivp\nmu_bado=0.2\ndef dydt(): ...\n",
        background="butyryl-CoA transferase and genome-scale metabolic flux balance biology")
    a = assess_ambition(inv)
    assert a.scales_detected == ["population"]      # NOT metabolic/molecular from prose
    assert a.is_multiscale is False
    assert a.dimensions["multiscale_depth"]["value"] == 0.10
    assert a.dimensions["explanatory_sophistication"]["value"] <= 0.60  # capped while knob-based
    assert a.total < 0.4
    assert any("MULTISCALE" in g for g in a.gap)


def test_comments_do_not_inflate_scale(tmp_path):
    # the exact regression: a COMMENT mentioning stoichiometry/michaelis-menten on a lumped ODE
    # must NOT register metabolic/molecular scales — only CODE counts
    inv = _workspace(
        tmp_path,
        model_src=('from scipy.integrate import solve_ivp\n'
                   '# biochemical stoichiometry and michaelis-menten kinetics (described, not coded)\n'
                   '"""This model could use flux_balance / cobra but does not."""\n'
                   'mu_bado = 0.2\ndef dydt(t, y): return y\n'))
    a = assess_ambition(inv)
    assert a.scales_detected == ["population"]
    assert a.is_multiscale is False


def test_coupled_metabolic_population_scores_multiscale(tmp_path):
    inv = _workspace(
        tmp_path,
        model_src=("import cobra\nfrom scipy.integrate import solve_ivp\n"
                   "# FBA flux_balance coupled to population growth_rate\n"))
    a = assess_ambition(inv)
    assert "metabolic" in a.scales_detected and "population" in a.scales_detected
    assert a.is_multiscale is True
    assert a.dimensions["multiscale_depth"]["value"] >= 0.5
    assert a.dimensions["cross_scale_causation"]["value"] >= 0.6
    assert a.total > 0.6
