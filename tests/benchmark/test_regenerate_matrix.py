"""The regenerate track: the live Increment-6 loop, scored on the sealed concealed-mechanism
benchmark. Mirrors the recovery-track matrix — a discriminating case that commits the concealed
mechanism and a negative control that abstains, both driven through the REAL campaign.
"""
import json
import os

from discovery_engine.benchmark.regenerate_metrics import RegenerateMetrics, score_regenerate
from discovery_engine.benchmark.report import render_regenerate_matrix, run_regenerate_matrix
from discovery_engine.discover import cli


def test_regenerate_matrix_commits_and_abstains(tmp_path_factory):
    m = run_regenerate_matrix(tmp_path_factory=tmp_path_factory)
    # the discriminating case regenerates the concealed mechanism through the live campaign
    assert m["discriminating"].mechanism_regenerated is True
    assert m["discriminating"].committed == 1
    assert m["discriminating"].ran is True
    # the negative control runs the loop but abstains — nothing committed
    assert m["negative_control"].mechanism_regenerated is False
    assert m["negative_control"].committed == 0
    assert m["negative_control"].ran is True
    assert "negative_control" in render_regenerate_matrix(m)


def test_score_regenerate_reads_only_the_recorded_commit():
    # a result whose regenerate record committed the concealed mechanism scores a pass
    class _GT:
        concealed_mechanism = "feedback_inhibition"

    committed = {"actions": [{"kind": "regenerate", "execution_status": "executed",
                              "artifacts": ["feedback_inhibition"]}],
                 "models_regenerated": 1}
    assert score_regenerate(committed, _GT()) == RegenerateMetrics(True, 1, True)

    # a cycle that ran but committed nothing (abstained) is not a regeneration
    abstained = {"actions": [{"kind": "regenerate", "execution_status": "no_experiment",
                              "artifacts": []}],
                 "models_regenerated": 0}
    assert score_regenerate(abstained, _GT()) == RegenerateMetrics(False, 0, True)

    # committing some OTHER mechanism does not count as recovering the sealed one
    other = {"actions": [{"kind": "regenerate", "execution_status": "executed",
                          "artifacts": ["something_else"]}],
             "models_regenerated": 1}
    assert score_regenerate(other, _GT()).mechanism_regenerated is False

    # no regenerate record at all -> did not run
    assert score_regenerate({"actions": [], "models_regenerated": 0}, _GT()).ran is False


def test_cli_regenerate_json(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert cli.main(["benchmark", "--regenerate", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["discriminating"]["mechanism_regenerated"] is True
    assert data["negative_control"]["mechanism_regenerated"] is False
    assert os.listdir(tmp_path) == []   # read-only: nothing written under cwd
