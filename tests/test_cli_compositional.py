"""M4: the `benchmark --compositional` CLI flag drives the track end-to-end."""
from __future__ import annotations

import json

from discovery_engine.discover.cli import main


def test_compositional_track_text(capsys):
    rc = main(["benchmark", "--compositional"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "discriminating" in out and "negative_control" in out
    assert "composed_sound" in out and "decomposed_honest" in out


def test_compositional_track_json(capsys):
    rc = main(["benchmark", "--compositional", "--json"])
    assert rc == 0
    data = json.loads(capsys.readouterr().out)
    assert data["discriminating"]["outcome"] == "composed_sound"
    assert data["discriminating"]["certified"] is True
    assert data["negative_control"]["outcome"] == "decomposed_honest"
