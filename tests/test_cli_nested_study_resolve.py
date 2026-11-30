"""TRACE-014 — study-slug CLI verbs must resolve a study under the nested
investigation layout (investigations/<inv>/studies/<slug>/), not only the flat
studies/<slug>/. set-verdict, relate, and band-provenance previously errored on a
nested study, forcing callers to bypass the CLI (observed across Experiment B and
the s8-s14 studies)."""
import yaml

from discovery_engine.discover import cli


def _flat_study(tmp_path, slug="flatstud"):
    (tmp_path / "workspace.yaml").write_text("name: t\n")
    d = tmp_path / "studies" / slug
    d.mkdir(parents=True)
    (d / "study.yaml").write_text(yaml.safe_dump({"name": slug}))
    return tmp_path / "studies" / slug / "study.yaml"


def _nested_study(tmp_path, inv="inv1", slug="nstud", extra=None):
    (tmp_path / "workspace.yaml").write_text("name: t\n")
    d = tmp_path / "investigations" / inv / "studies" / slug
    d.mkdir(parents=True)
    spec = {"name": slug, "investigation": inv}
    if extra:
        spec.update(extra)
    (d / "study.yaml").write_text(yaml.safe_dump(spec))
    return d / "study.yaml"


# -- the resolver itself ----------------------------------------------------

def test_resolver_finds_nested(tmp_path):
    sp = _nested_study(tmp_path)
    got = cli._resolve_study_yaml(tmp_path, "nstud")
    assert got == sp and got.is_file()


def test_resolver_prefers_flat_then_falls_back(tmp_path):
    flat = _flat_study(tmp_path, "s")
    assert cli._resolve_study_yaml(tmp_path, "s") == flat  # flat wins when present
    nested = _nested_study(tmp_path, slug="only_nested")
    assert cli._resolve_study_yaml(tmp_path, "only_nested") == nested


def test_resolver_missing_returns_flat_path_for_error(tmp_path):
    (tmp_path / "workspace.yaml").write_text("name: t\n")
    got = cli._resolve_study_yaml(tmp_path, "ghost")
    assert got == tmp_path / "studies" / "ghost" / "study.yaml" and not got.exists()


# -- the verbs that regressed ----------------------------------------------

def test_set_verdict_resolves_nested_study(tmp_path, capsys):
    sp = _nested_study(tmp_path, slug="nstud")
    rc = cli.main(["--workspace", str(tmp_path), "set-verdict", "nstud",
                   "qualified", "--rationale", "nested resolve"])
    assert rc == 0
    assert "verdict=qualified" in capsys.readouterr().out
    assert (yaml.safe_load(sp.read_text()) or {}).get("verdict") == "qualified"


def test_set_verdict_still_resolves_flat_study(tmp_path, capsys):
    sp = _flat_study(tmp_path, "flatstud")
    rc = cli.main(["--workspace", str(tmp_path), "set-verdict", "flatstud",
                   "supported", "--rationale", "flat still works"])
    assert rc == 0
    assert (yaml.safe_load(sp.read_text()) or {}).get("verdict") == "supported"


def test_relate_resolves_nested_study(tmp_path):
    _nested_study(tmp_path, inv="inv1", slug="downstream")
    rc = cli.main(["--workspace", str(tmp_path), "relate", "downstream", "upstream",
                   "--relation", "builds-on"])
    assert rc == 0


def test_band_provenance_resolves_nested_study(tmp_path, capsys):
    _nested_study(tmp_path, slug="nstud")
    rc = cli.main(["--workspace", str(tmp_path), "band-provenance", "nstud", "--json"])
    # resolves + runs (rc 0); the point is it no longer errors "no study.yaml".
    assert rc == 0
    assert "no study.yaml" not in capsys.readouterr().out
