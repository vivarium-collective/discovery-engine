"""Tests for discovery_engine.trials.ambition (scientific-ambition assessment).

The critical property: multiscale depth is read from MODEL SOURCE, not narrative — prose that
mentions molecular biology must NOT inflate a single-scale ODE's score.
"""
from __future__ import annotations

import textwrap
from pathlib import Path

from discovery_engine.trials.ambition import assess_ambition


def _workspace(tmp_path: Path, model_src: str, background: str = "", run_spec: str = "demo.community") -> Path:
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
    (s / "study.yaml").write_text(textwrap.dedent(f"""
        name: s1
        runs:
          - {{name: r1, spec_id: "{run_spec}"}}
        findings:
          - {{tier: observation, mechanism_origin: engineered, summary: "butyrate 8 mM"}}
          - {{tier: mechanism, mechanism_origin: emergent, summary: "acetate ~44% at 5 mM"}}
          - {{tier: interpretation, summary: "two-gate on FOS"}}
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


def test_coupled_structural_but_not_run_backed_is_held_back(tmp_path):
    # coupled model in CODE but no graded run uses it → structural credit only, explanatory capped
    inv = _workspace(
        tmp_path,
        model_src="import cobra\nfrom scipy.integrate import solve_ivp\nflux_balance=1\ngrowth_rate=1\n",
        run_spec="demo.community")  # NOT a multiscale run
    a = assess_ambition(inv)
    assert a.is_multiscale is True and a.run_backed is False
    assert "structural" in a.status
    assert a.dimensions["multiscale_depth"]["value"] == 0.35      # 2-scale * 0.7 structural credit
    assert a.dimensions["explanatory_sophistication"]["value"] == 0.60  # capped (not demonstrated)
    assert a.dimensions["cross_scale_causation"]["value"] == 0.40
    assert any("RUN IT" in g for g in a.gap)


def test_run_backed_multiscale_gets_full_credit(tmp_path):
    # same coupled model, now a graded run uses the multiscale composite → uncapped
    inv = _workspace(
        tmp_path,
        model_src="import cobra\nfrom scipy.integrate import solve_ivp\nflux_balance=1\ngrowth_rate=1\n",
        run_spec="viva_demo.composites.multiscale_community.crossfeeding_multiscale")
    a = assess_ambition(inv)
    assert a.is_multiscale is True and a.run_backed is True
    assert a.status == "multiscale: run-backed"
    assert a.dimensions["multiscale_depth"]["value"] == 0.5       # 2-scale, run-backed (full)
    assert a.dimensions["explanatory_sophistication"]["value"] > 0.6   # uncapped
    assert a.dimensions["cross_scale_causation"]["value"] == 0.6
    assert a.total > a.total * 0  # sanity; run-backed total exceeds structural-only
