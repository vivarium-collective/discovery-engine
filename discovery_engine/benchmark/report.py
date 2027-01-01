"""Run the ablation matrix (fresh scenario per config) and render it."""
from __future__ import annotations

from dataclasses import asdict, fields

from discovery_engine.benchmark.ablation import CONFIGS
from discovery_engine.benchmark.metrics import Metrics, score
from discovery_engine.benchmark.recovery_metrics import RecoveryMetrics, score_recovery
from discovery_engine.benchmark.recovery_runner import RECOVERY_CONFIGS, run_recovery_benchmark
from discovery_engine.benchmark.recovery_scenario import build_recovery_scenario
from discovery_engine.benchmark.compositional_metrics import (
    CompositionalIntegrityMetrics, score_compositional)
from discovery_engine.benchmark.open_metrics import OpenIntegrityMetrics, score_open
from discovery_engine.benchmark.open_run import run_open_benchmark
from discovery_engine.benchmark.autonomy_metrics import AutonomyMetrics
from discovery_engine.benchmark.autonomy_run import AUTONOMY_CONFIGS, run_autonomy_benchmark
from discovery_engine.benchmark.regenerate_metrics import RegenerateMetrics, score_regenerate
from discovery_engine.benchmark.regenerate_run import run_regenerate_benchmark
from discovery_engine.benchmark.runner import run_benchmark
from discovery_engine.benchmark.scenario import build_scenario

# The regenerate track's two bundled configs: the discriminating positive case (the sealed concealed
# mechanism commits) and the negative control (nothing discriminates → the loop abstains).
REGENERATE_CONFIGS = {"discriminating": True, "negative_control": False}

# The open track's configs: same two cases, certified for provenance instead of scored against the
# sealed answer — discriminating must certify a sound commit, negative_control an honest abstention.
OPEN_CONFIGS = {"discriminating": True, "negative_control": False}
COMPOSITIONAL_CONFIGS = {"discriminating": True, "negative_control": False}


def run_matrix(configs=CONFIGS, *, tmp_path_factory, fill=None) -> dict:
    """Run the proposal ablation matrix.

    ``fill`` is an optional filler ``fill(request) -> GenerationResult | None`` used
    for EVERY config in place of the deterministic ground-truth oracle — e.g.
    ``generation_apply.subprocess_filler()`` to run against a real model behind
    ``$VIVA_FILLER_CMD``. When ``None`` (the default) each config uses its own perfect
    oracle, so the matrix stays deterministic. A real filler makes the result reflect
    that model's actual behaviour (it may NOT propose the concealed mechanism — that is
    the honest point), so a real-``fill`` run is not a deterministic pass/fail.
    """
    out = {}
    for name, cfg in configs.items():
        sc = build_scenario(tmp_path_factory.mktemp(f"bench_{name}"))
        oracle = fill if fill is not None else cfg.oracle(sc.ground_truth)
        out[name] = score(run_benchmark(sc, cfg, oracle=oracle), sc.ground_truth)
    return out


def render_matrix(matrix) -> str:
    cols = [f.name for f in fields(Metrics)]
    w = max([len("config")] + [len(n) for n in matrix])
    lines = [f"{'config':<{w}}  " + "  ".join(cols)]
    for name, m in matrix.items():
        d = asdict(m)
        lines.append(f"{name:<{w}}  " + "  ".join(f"{str(d[c]):<{len(c)}}" for c in cols))
    return "\n".join(lines)


def run_recovery_matrix(configs=RECOVERY_CONFIGS, *, tmp_path_factory) -> dict:
    out = {}
    for name, cfg in configs.items():
        sc = build_recovery_scenario(tmp_path_factory.mktemp(f"rec_{name}"))
        out[name] = score_recovery(run_recovery_benchmark(sc, cfg), sc.ground_truth)
    return out


def render_recovery_matrix(matrix) -> str:
    cols = [f.name for f in fields(RecoveryMetrics)]
    w = max([len("config")] + [len(n) for n in matrix])
    lines = [f"{'config':<{w}}  " + "  ".join(cols)]
    for name, m in matrix.items():
        d = asdict(m)
        lines.append(f"{name:<{w}}  " + "  ".join(f"{str(d[c]):<{len(c)}}" for c in cols))
    return "\n".join(lines)


def run_regenerate_matrix(configs=REGENERATE_CONFIGS, *, tmp_path_factory) -> dict:
    """Drive the live-campaign regenerate loop once per config (fresh sealed scenario each),
    scoring what it committed. ``discriminating`` should regenerate the concealed mechanism;
    ``negative_control`` should abstain — the matrix asserts both in one pass."""
    out = {}
    for name, discriminating in configs.items():
        sc = build_scenario(tmp_path_factory.mktemp(f"regen_{name}"))
        result = run_regenerate_benchmark(sc, discriminating=discriminating)
        out[name] = score_regenerate(result, sc.ground_truth)
    return out


def render_regenerate_matrix(matrix) -> str:
    cols = [f.name for f in fields(RegenerateMetrics)]
    w = max([len("config")] + [len(n) for n in matrix])
    lines = [f"{'config':<{w}}  " + "  ".join(cols)]
    for name, m in matrix.items():
        d = asdict(m)
        lines.append(f"{name:<{w}}  " + "  ".join(f"{str(d[c]):<{len(c)}}" for c in cols))
    return "\n".join(lines)


def run_open_matrix(configs=OPEN_CONFIGS, *, tmp_path_factory) -> dict:
    """Drive the live regenerate loop once per config (fresh scenario each) and CERTIFY its provenance
    without the answer key. ``discriminating`` should certify ``committed_sound``; ``negative_control``
    should certify ``abstained_honest`` — the matrix asserts both in one pass."""
    out = {}
    for name, discriminating in configs.items():
        sc = build_scenario(tmp_path_factory.mktemp(f"open_{name}"))
        records = run_open_benchmark(sc, discriminating=discriminating)
        out[name] = score_open(records)
    return out


def render_open_matrix(matrix) -> str:
    cols = [f.name for f in fields(OpenIntegrityMetrics)]
    w = max([len("config")] + [len(n) for n in matrix])
    lines = [f"{'config':<{w}}  " + "  ".join(cols)]
    for name, m in matrix.items():
        d = asdict(m)
        lines.append(f"{name:<{w}}  " + "  ".join(f"{str(d[c]):<{len(c)}}" for c in cols))
    return "\n".join(lines)


def run_compositional_matrix(configs=COMPOSITIONAL_CONFIGS, *, tmp_path_factory) -> dict:
    """Drive the live regenerate loop once per config (fresh scenario each) and certify its COMPOSITION
    without the answer key. ``discriminating`` should certify ``composed_sound``; ``negative_control``
    should certify ``decomposed_honest`` — the matrix asserts both in one pass. Reuses the open-track
    runner (same ``regenerate_records``) and the sealed scenario — no new fixture."""
    out = {}
    for name, discriminating in configs.items():
        sc = build_scenario(tmp_path_factory.mktemp(f"comp_{name}"))
        records = run_open_benchmark(sc, discriminating=discriminating)
        out[name] = score_compositional(records)
    return out


def render_compositional_matrix(matrix) -> str:
    cols = [f.name for f in fields(CompositionalIntegrityMetrics)]
    w = max([len("config")] + [len(n) for n in matrix])
    lines = [f"{'config':<{w}}  " + "  ".join(cols)]
    for name, m in matrix.items():
        d = asdict(m)
        lines.append(f"{name:<{w}}  " + "  ".join(f"{str(d[c]):<{len(c)}}" for c in cols))
    return "\n".join(lines)


def run_autonomy_matrix(configs=AUTONOMY_CONFIGS) -> dict:
    """Score the evidence-sufficiency rule once per config (M3 quantitative autonomy). ``decisive``
    should early-stop, ``null`` should abstain, ``borderline`` should keep going — asserted in one
    pass. Pure: no workspace, no ground truth."""
    return {name: run_autonomy_benchmark(cfg) for name, cfg in configs.items()}


def render_autonomy_matrix(matrix) -> str:
    cols = [f.name for f in fields(AutonomyMetrics)]
    w = max([len("config")] + [len(n) for n in matrix])
    lines = [f"{'config':<{w}}  " + "  ".join(cols)]
    for name, m in matrix.items():
        d = asdict(m)
        lines.append(f"{name:<{w}}  " + "  ".join(f"{str(d[c]):<{len(c)}}" for c in cols))
    return "\n".join(lines)
