"""M4: the --compositional report matrix certifies both poles of the sealed scenario in one pass."""
from __future__ import annotations

from dataclasses import fields

from discovery_engine.benchmark.compositional_metrics import CompositionalIntegrityMetrics
from discovery_engine.benchmark.report import (
    render_compositional_matrix, run_compositional_matrix)


def test_matrix_certifies_both_poles(tmp_path_factory):
    matrix = run_compositional_matrix(tmp_path_factory=tmp_path_factory)
    assert matrix["discriminating"].outcome == "composed_sound"
    assert matrix["discriminating"].certified is True
    assert matrix["negative_control"].outcome == "decomposed_honest"
    assert matrix["negative_control"].certified is True


def test_render_has_header_and_rows(tmp_path_factory):
    matrix = run_compositional_matrix(tmp_path_factory=tmp_path_factory)
    text = render_compositional_matrix(matrix)
    assert "config" in text
    for f in fields(CompositionalIntegrityMetrics):
        assert f.name in text
    assert "discriminating" in text and "negative_control" in text
