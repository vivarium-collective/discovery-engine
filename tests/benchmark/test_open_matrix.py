"""The open (empirically-open) track: drive the live regenerate loop and CERTIFY its provenance,
with the sealed answer key withheld from scoring. A discriminating case must certify a sound
committed conclusion; a negative control must certify an honest abstention.
"""
import inspect
import json
import os

from discovery_engine.benchmark.open_metrics import score_open
from discovery_engine.benchmark.report import render_open_matrix, run_open_matrix
from discovery_engine.discover import cli


def test_open_matrix_certifies_commit_and_abstention(tmp_path_factory):
    m = run_open_matrix(tmp_path_factory=tmp_path_factory)
    assert m["discriminating"].certified is True
    assert m["discriminating"].outcome == "committed_sound"
    assert m["negative_control"].certified is True
    assert m["negative_control"].outcome == "abstained_honest"
    assert "negative_control" in render_open_matrix(m)


def test_score_open_takes_no_ground_truth():
    assert "ground_truth" not in inspect.signature(score_open).parameters
    # no record at all -> did not run, not certified
    m = score_open([])
    assert m.ran is False and m.certified is False


def test_cli_open_json(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert cli.main(["benchmark", "--open", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["discriminating"]["outcome"] == "committed_sound"
    assert data["negative_control"]["outcome"] == "abstained_honest"
    assert os.listdir(tmp_path) == []   # read-only: nothing written under cwd
