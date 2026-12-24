"""Increment 2 / Evidence spine, Step 4 (Master Blueprint): post-run observation materialization.

After grading, the per-arm Observation projection is persisted onto study.yaml — independently of
findings (machine evaluation runs without a finding skeleton), idempotently (a pure projection of
the graded runs, re-derived in full), and recoverably. "Ensure observation generation is idempotent
and recoverable even when finding/narrative write fails."
"""
from __future__ import annotations

from discovery_engine.study.finding_observations import materialize_observations
from discovery_engine.study.io import load_yaml_mapping

# A two-arm study, GRADED but with NO findings — observations must still materialize.
_STUDY = """\
name: multiarm

behavior_tests:
  - name: biomass
    measure:
      observable: mean_biomass
      version: 1

runs:
  - name: baseline
    run_id: run-001
    model_version: mv:base
    params: {carbon: low}
    computed_outcomes:
      _grader: {version: g1}
      biomass: {measured_value: 1.79071, evaluated_by: time_mean@1}
  - name: high_carbon
    run_id: run-002
    model_version: mv:hc
    params: {carbon: high}
    computed_outcomes:
      _grader: {version: g1}
      biomass: {measured_value: 3.86965, evaluated_by: time_mean@1}
"""


def _study(tmp_path):
    d = tmp_path / "multiarm"
    d.mkdir()
    (d / "study.yaml").write_text(_STUDY, encoding="utf-8")
    return d


def test_materializes_per_arm_observations_without_findings(tmp_path):
    d = _study(tmp_path)
    out = materialize_observations(d)
    assert out["materialized"] == 2
    obs = load_yaml_mapping(d / "study.yaml")["observations"]
    by_arm = {o["arm"]: o for o in obs}
    assert by_arm["baseline"]["value"] == 1.79071 and by_arm["baseline"]["status"] == "ok"
    assert by_arm["high_carbon"]["value"] == 3.86965
    assert by_arm["baseline"]["source"]["run_ref"] == "run-001"
    assert all(o["id"].startswith("obs:") for o in obs)


def test_materialization_is_idempotent(tmp_path):
    d = _study(tmp_path)
    materialize_observations(d)
    text1 = (d / "study.yaml").read_text(encoding="utf-8")
    ids1 = [o["id"] for o in load_yaml_mapping(d / "study.yaml")["observations"]]
    out2 = materialize_observations(d)
    text2 = (d / "study.yaml").read_text(encoding="utf-8")
    ids2 = [o["id"] for o in load_yaml_mapping(d / "study.yaml")["observations"]]
    assert out2["materialized"] == 2
    assert ids1 == ids2          # stable content-addressed identity
    assert text1 == text2        # unchanged projection rewrites nothing


def test_regrade_with_a_new_value_updates_the_observation(tmp_path):
    d = _study(tmp_path)
    materialize_observations(d)
    old = {o["arm"]: o["id"] for o in load_yaml_mapping(d / "study.yaml")["observations"]}
    # re-grade baseline with a different measured value
    s = (d / "study.yaml").read_text(encoding="utf-8").replace("1.79071", "2.5")
    (d / "study.yaml").write_text(s, encoding="utf-8")
    materialize_observations(d)
    new = {o["arm"]: o for o in load_yaml_mapping(d / "study.yaml")["observations"]}
    assert new["baseline"]["value"] == 2.5
    assert new["baseline"]["id"] != old["baseline"]      # a different measurement is a new observation
    assert new["high_carbon"]["id"] == old["high_carbon"]  # the untouched arm is unchanged


def test_no_graded_runs_materializes_nothing(tmp_path):
    d = tmp_path / "empty"
    d.mkdir()
    (d / "study.yaml").write_text("name: empty\nruns: []\n", encoding="utf-8")
    assert materialize_observations(d)["materialized"] == 0
    assert "observations" not in load_yaml_mapping(d / "study.yaml")
