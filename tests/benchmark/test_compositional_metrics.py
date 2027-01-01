"""M4: score_compositional — the benchmark scorer over the compositional-integrity certifier."""
from __future__ import annotations

import copy

from discovery_engine.benchmark.compositional_metrics import (
    CompositionalIntegrityMetrics, score_compositional)


def _committed(tmp_path):
    from discovery_engine.benchmark.open_run import run_open_benchmark
    from discovery_engine.benchmark.scenario import build_scenario
    return run_open_benchmark(build_scenario(tmp_path), discriminating=True)


def test_empty_records_no_record():
    m = score_compositional([])
    assert isinstance(m, CompositionalIntegrityMetrics)
    assert m.outcome == "no_record"
    assert m.ran is False
    assert m.certified is False


def test_composed_sound_is_certified(tmp_path):
    m = score_compositional(_committed(tmp_path))
    assert m.outcome == "composed_sound"
    assert m.certified is True
    assert m.ran is True


def test_unsound_is_not_certified(tmp_path):
    recs = copy.deepcopy(_committed(tmp_path))
    procs = recs[0]["realization"]["composite"]["processes"]
    some = next(iter(procs.values()))
    some["outputs"][next(iter(some["outputs"]))] = ["state", "ghost_store"]
    m = score_compositional(recs)
    assert m.outcome == "unsound"
    assert m.certified is False
    assert m.ran is True


def test_decomposed_honest_is_certified():
    m = score_compositional([{"status": "no_experiment", "realization": {"composite": None}}])
    assert m.outcome == "decomposed_honest"
    assert m.certified is True
    assert m.ran is True
