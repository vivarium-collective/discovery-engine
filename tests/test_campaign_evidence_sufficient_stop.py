"""Task 3 — wire the evidence-sufficiency rule into the campaign loop (M3 quantitative autonomy).

Two things are proven. The seam helpers (`_pursued_comparisons` / `_assess_cycle_sufficiency`) read
the cycle's assessment view and call the pure rule. The loop, driven for real on a minimal workspace
with the evidence signal injected (the real `_cycle_with_evidence`, its assessment view replaced),
stops `evidence_sufficient` while it still had budget and iterations to spend (a real early stop),
labels a tie-halt an honest abstention, and is inert when the evidence is undetermined.

The injected assessment view is a test double for the *evidence signal only* — the loop's control
flow, the selector, and the rule are all the real code under test.
"""
from __future__ import annotations

from unittest.mock import patch

from discovery_engine import discover
from discovery_engine.discover.budget import Budget
from discovery_engine.discover.campaign import _assess_cycle_sufficiency, _pursued_comparisons
from discovery_engine.study.io import save_yaml_atomic

C2D = "json.tool.main"  # a composite id that resolves (stdlib)


def _view(comparison):
    return {"by_observation": {"o1": {"comparison": comparison}}} if comparison else {"by_observation": {}}


DECISIVE = _view({"outcome": "favored", "favored": "P:x", "separation": 0.65, "tolerance": 0.05})  # 13x
TIE = _view({"outcome": "indistinguishable", "favored": None})
EMPTY = _view(None)


# ---- seam helpers --------------------------------------------------------------------------------

def test_pursued_comparisons_extracts_from_view():
    assert _pursued_comparisons({"assessment_view": DECISIVE}) == [DECISIVE["by_observation"]["o1"]["comparison"]]
    assert _pursued_comparisons({"assessment_view": EMPTY}) == []
    assert _pursued_comparisons({}) == []


def test_assess_cycle_sufficiency_decisive_is_sufficient():
    assert _assess_cycle_sufficiency({"assessment_view": DECISIVE}).decision == "sufficient"


def test_assess_cycle_sufficiency_tie_needs_no_moves_left():
    assert _assess_cycle_sufficiency({"assessment_view": TIE}).decision == "insufficient_get_more"
    assert _assess_cycle_sufficiency({"assessment_view": TIE}, no_moves_left=True).decision == "insufficient_abstain"


def test_assess_cycle_sufficiency_empty_is_undetermined():
    assert _assess_cycle_sufficiency({"assessment_view": EMPTY}).decision == "undetermined"


def test_seam_does_not_mutate_the_cycle():
    cyc = {"assessment_view": DECISIVE}
    before = repr(cyc)
    _assess_cycle_sufficiency(cyc)
    assert repr(cyc) == before


# ---- loop integration ----------------------------------------------------------------------------

def _ws(tmp_path):
    (tmp_path / "workspace.yaml").write_text("name: t\n", encoding="utf-8")
    inv = tmp_path / "investigations" / "og"
    inv.mkdir(parents=True)
    save_yaml_atomic(inv / "investigation.yaml", {
        "name": "og", "studies": ["s3"],
        "hypotheses": [{"id": "h-s3", "study": "s3", "status": "open"}]})
    sd = tmp_path / "studies" / "s3"
    sd.mkdir(parents=True)
    save_yaml_atomic(sd / "study.yaml", {
        "name": "s3", "investigation": "og", "schema_version": 4,
        "claim": "c", "baseline": [{"name": "baseline", "composite": C2D}],
        "observables": ["obs.val"]})


def _run(tmp_path, view, **kw):
    import discovery_engine.discover.cycle as cyc_mod
    real = cyc_mod._cycle_with_evidence

    def fake(ws_root, inv_slug, inv_spec, studies, **k):
        c = real(ws_root, inv_slug, inv_spec, studies, **k)
        c["assessment_view"] = view
        return c

    with patch.object(cyc_mod, "_cycle_with_evidence", fake):
        return discover.run_discovery_campaign(
            tmp_path, "og", autonomous=True, budget=Budget(simulation_runs=4),
            max_iterations=5, **kw)


_CAA = "discovery_engine.discover.campaign._criteria_all_addressed"


def test_stops_evidence_sufficient_while_progressing(tmp_path):
    _ws(tmp_path)
    with patch(_CAA, return_value=True):  # every open criterion addressed
        res = _run(tmp_path, DECISIVE)
    # stopped for sufficiency, not because it ran out of budget or iterations
    assert res["stop_reason"] == "evidence_sufficient"
    assert res["iterations"] == 1 and res["runs"] < 4
    assert res["evidence_sufficiency"][-1]["decision"] == "sufficient"


def test_tie_halt_is_abstain_labeled(tmp_path):
    _ws(tmp_path)
    res = _run(tmp_path, TIE)
    assert res["stop_reason"] == "no_informative_experiment"  # the existing honest halt, unchanged
    assert any(r.get("abstained") for r in res["evidence_sufficiency"])


def test_undetermined_is_inert(tmp_path):
    _ws(tmp_path)
    res = _run(tmp_path, EMPTY)
    assert res["stop_reason"] != "evidence_sufficient"
    assert not any(r.get("abstained") for r in res["evidence_sufficiency"])


def test_early_stop_blocked_when_open_criteria_remain(tmp_path):
    # I1: a decisive measured comparison must NOT stop the loop while the investigation still has an
    # open acceptance criterion with no comparison yet (closure reports it as unaddressed).
    _ws(tmp_path)
    with patch(_CAA, return_value=False):  # an open criterion remains unaddressed
        res = _run(tmp_path, DECISIVE)
    assert res["stop_reason"] != "evidence_sufficient"
    assert res["evidence_sufficiency"][-1]["decision"] == "insufficient_get_more"


def test_criteria_all_addressed_reads_closure():
    # the gate reads the engine's own unaddressed-criteria accounting; fail-safe on None/error.
    from discovery_engine.discover.campaign import _criteria_all_addressed
    with patch("discovery_engine.projection.engine.closure", return_value={"unaddressed_criteria": ["c"]}):
        assert _criteria_all_addressed({}, {"x": 1}) is False
    with patch("discovery_engine.projection.engine.closure", return_value={"unaddressed_criteria": []}):
        assert _criteria_all_addressed({}, {"x": 1}) is True
    assert _criteria_all_addressed({}, None) is True  # no criteria declared
    with patch("discovery_engine.projection.engine.closure", side_effect=RuntimeError):
        assert _criteria_all_addressed({}, {"x": 1}) is False  # fail-safe: treat as unmet


def test_commit_path_unchanged(tmp_path):
    # M3 records advisory telemetry on the result and sets the stop reason; it emits no action and
    # writes no verdict. The decisive early-stop run carries no evidence-sufficiency *action*.
    _ws(tmp_path)
    with patch(_CAA, return_value=True):
        res = _run(tmp_path, DECISIVE)
    assert isinstance(res.get("evidence_sufficiency"), list) and res["evidence_sufficiency"]
    assert all(not a.get("kind", "").startswith("evidence_suffic") for a in res["actions"])
    assert res["applied_total"] == 0  # nothing was committed by the sufficiency seam
