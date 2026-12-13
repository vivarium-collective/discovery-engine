"""Task 8: propose_visualizations + ledger + accept/reject/close."""
import pytest
import yaml

from discovery_engine import discover as D
from discovery_engine.projection import engine as de
from discovery_engine.investigation.import_ import investigations_dir, studies_dir
from discovery_engine.viz.freshness import stamp_meta
from discovery_engine.viz.proposals import CAP, propose_visualizations

CAT = [{"address": "local:BandOverlayViz", "inputs": {"series": "timeseries"}, "form": "band_overlay"}]
RUNS = [{"run_id": "r1", "completed_at": 10.0}]


def _test(name, path):
    return {"name": name, "measure": {"kind": "final", "path": path}, "pass_if": {"low": 1, "high": 2}}


def _spec(tests, vis=()):
    return {"name": "s5", "behavior_tests": tests, "visualizations": list(vis),
            "findings": [{"id": "f-a", "evidence": {"from_test": "t-a"}}]}


INV = {"slug": "inv", "studies": ["s5"]}


def _prop(spec, cat=None, inv=INV):
    return propose_visualizations(inv, {"s5": spec}, {}, {"s5": {}}, cat, now="T")


def test_uncovered_gate_gives_one_proposal_needs_author_without_catalog():
    ps = _prop(_spec([_test("t-a", "pop/survivors")]))
    assert len(ps) == 1
    p = ps[0]
    assert p["id"].startswith("vp:s5:") and p["status"] == "proposed"
    assert p["source"] == {"kind": "gate_uncovered", "behavior_test": "t-a", "observable": "pop/survivors"}
    assert p["suggested"]["needs_author"] is True and p["suggested"]["address"] is None
    assert p["derivable"] is False and p["approval"] == "review"
    assert p["sharpens"]["finding"] == "f-a"
    assert "scientific_judgment" not in p


def test_catalog_makes_it_derivable():
    p = _prop(_spec([_test("t-a", "pop/survivors")]), CAT)[0]
    assert p["derivable"] is True and p["suggested"]["address"] == "local:BandOverlayViz"
    assert p["suggested"]["inputs_map"] == {"series": "pop/survivors"}


def test_covered_by_declared_viz_gives_none():
    for vis in ([{"name": "v", "address": "local:X", "covers": ["pop/survivors"]}],
                [{"name": "v", "address": "local:X", "requires": ["pop/survivors"]}],
                [{"name": "v", "address": "local:X", "config": {"inputs_map": {"series": "pop/survivors"}}}]):
        assert _prop(_spec([_test("t-a", "pop/survivors")], vis)) == []


def test_generic_catalog_ports_do_not_cover_but_inputs_map_does():
    # real catalogs name generic ports (observable/x/y), never observables: a declared class
    # must NOT suppress a proposal via its port names...
    cat = [{"address": "local:Cls", "inputs": {"observable": "timeseries", "x": "x", "y": "y"}}]
    spec = _spec([_test("t-a", "pop/survivors")], [{"name": "v", "address": "local:Cls"}])
    assert len(_prop(spec, cat)) == 1
    # a port name is never an observable, even when the strings collide
    cat2 = [{"address": "local:Cls", "inputs": {"pop/survivors": "timeseries"}}]
    assert len(_prop(spec, cat2)) == 1
    # ...real coverage comes from the authored inputs_map values
    spec = _spec([_test("t-a", "pop/survivors")],
                 [{"name": "v", "address": "local:Cls",
                   "config": {"inputs_map": {"observable": "pop/survivors"}}}])
    assert _prop(spec, cat) == []


def test_cap_two_per_study_ordered_by_id():
    spec = _spec([_test(f"t{i}", f"obs/{i}") for i in range(5)])
    ps = _prop(spec)
    assert len(ps) == CAP == 2
    assert [p["id"] for p in ps] == sorted(p["id"] for p in ps)


def test_discriminating_and_disagreement_triggers():
    inv = {**INV, "hypotheses": [
        {"id": "h1", "study": "s5", "predictions": [{"observable": "o/d", "expected": {"low": 0, "high": 1}}]},
        {"id": "h2", "study": "s5", "predictions": [{"observable": "o/d", "expected": {"low": 5, "high": 6}}]}]}
    spec = {"name": "s5", "visualizations": [],
            "findings": [{"id": "f", "evidence": {"measure": "o/m", "by_arm": {"a": 1.0, "b": 2.0}}}]}
    ps = propose_visualizations(inv, {"s5": spec}, {}, {"s5": {}}, None, now="T")
    kinds = {p["source"]["kind"] for p in ps}
    assert {"discriminating_uncovered", "disagreement_uncovered"} <= kinds
    dis = [p for p in ps if p["source"]["kind"] == "disagreement_uncovered"][0]
    assert dis["suggested"]["form"] == "arm_comparison" and dis["source"]["observable"] == "o/m"
    disc = [p for p in ps if p["source"]["kind"] == "discriminating_uncovered"][0]
    assert disc["suggested"]["form"] == "prediction_bands" and disc["source"]["observable"] == "o/d"


def _mixed_inv():
    return {**INV, "hypotheses": [
        {"id": "h1", "study": "s5", "predictions": [{"observable": "o/d", "expected": {"low": 0, "high": 1}}]},
        {"id": "h2", "study": "s5", "predictions": [{"observable": "o/d", "expected": {"low": 5, "high": 6}}]}]}


def _mixed_spec(tests):
    return {"name": "s5", "visualizations": [], "behavior_tests": tests,
            "findings": [{"id": "f", "evidence": {"measure": "o/m", "by_arm": {"a": 1.0, "b": 2.0}}}]}


def test_cap_keeps_kind_ordered_proposals():
    ps = propose_visualizations(_mixed_inv(), {"s5": _mixed_spec([_test("t", "o/g")])}, {}, {"s5": {}},
                                None, now="T")
    assert [p["source"]["kind"] for p in ps] == ["gate_uncovered", "discriminating_uncovered"]


def test_cap_ties_break_by_id_within_kind():
    tests = [_test(f"t{i}", f"o/g{i}") for i in range(4)]
    ps = propose_visualizations(_mixed_inv(), {"s5": _mixed_spec(tests)}, {}, {"s5": {}}, None, now="T")
    assert all(p["source"]["kind"] == "gate_uncovered" for p in ps)
    all_gate = propose_visualizations(INV, {"s5": _spec(tests)}, {}, {"s5": {}}, None, now="T")
    assert [p["id"] for p in ps] == sorted(p["id"] for p in ps)
    assert len(ps) == 2 and [p["id"] for p in ps] == [p["id"] for p in all_gate]


def test_content_id_rederive_is_stable():
    spec = _spec([_test("t-a", "pop/survivors")])
    assert [p["id"] for p in _prop(spec)] == [p["id"] for p in _prop(spec)]


# ---- ledger through a workspace ---------------------------------------------------------

def _ws(tmp_path, monkeypatch, vis=()):
    ws = tmp_path
    inv = investigations_dir(ws) / "inv"
    inv.mkdir(parents=True)
    (inv / "investigation.yaml").write_text(yaml.safe_dump(INV))
    sd = studies_dir(ws) / "s5"
    (sd / "viz").mkdir(parents=True)
    spec = _spec([_test("t-a", "pop/survivors")], vis)
    spec["runs"] = [{"name": "r1"}]
    (sd / "study.yaml").write_text(yaml.safe_dump(spec))
    monkeypatch.setattr(D, "_load_runs_by_study", lambda w, i, s: {k: list(RUNS) for k in s})
    return ws, sd


def _cycle(ws):
    inv_path, inv, st = D.load_cycle_inputs(ws, "inv")
    res = D._cycle_with_evidence(ws, "inv", inv, st)
    D.persist_cycle(inv_path, inv, res, studies=st, viz_state=D.viz_inventory(ws, "inv", st))
    return _disk(ws), res


def _frontier(ws):
    _, inv, st = D.load_cycle_inputs(ws, "inv")
    return [i for i in de.frontier(D._cycle_with_evidence(ws, "inv", inv, st), inv)
            if i["kind"].startswith("viz_")]


def test_viz_proposed_item_review_tier_and_idempotent_across_cycles(tmp_path, monkeypatch):
    ws, _ = _ws(tmp_path, monkeypatch)
    disk1, _ = _cycle(ws)
    disk2, _ = _cycle(ws)
    assert len(disk1["viz_proposals"]) == 1
    assert disk2["viz_proposals"] == disk1["viz_proposals"]      # no duplicate, no churn
    items = _frontier(ws)
    assert [(i["kind"], i["op"], i["priority"]) for i in items] == [("viz_proposed", "build_viz", 44)]
    ex = de.execute_plan(D._cycle_with_evidence(ws, "inv", *D.load_cycle_inputs(ws, "inv")[1:]),
                         D.load_cycle_inputs(ws, "inv")[1])
    row = [e for e in ex if e["kind"] == "viz_proposed"][0]
    assert row["consequence"] == "review" and row["auto_safe"] is False
    assert "viz_proposed" not in de._CLOSURE_BLOCKING
    # advance never auto-executes it
    out = D.advance_cycle(ws, "inv", autonomous=True)
    assert out["runs"] == []


def test_accept_materializes_entry_and_item_becomes_viz_missing(tmp_path, monkeypatch):
    ws, sd = _ws(tmp_path, monkeypatch)
    disk, _ = _cycle(ws)
    vp = disk["viz_proposals"][0]["id"]
    with pytest.raises(ValueError):
        D.accept_viz_proposal(ws, "inv", vp, address="local:X", rationale="  ")
    with pytest.raises(ValueError):                         # needs_author: no address given
        D.accept_viz_proposal(ws, "inv", vp, rationale="yes")
    D.accept_viz_proposal(ws, "inv", vp, address="local:BandOverlayViz", rationale="reviewer wants it")
    ent = yaml.safe_load((sd / "study.yaml").read_text())["visualizations"][0]
    assert ent["origin"] == {"kind": "viz_proposal", "ref": vp}
    assert ent["address"] == "local:BandOverlayViz" and ent["covers"] == ["pop/survivors"]
    p = _disk(ws)["viz_proposals"][0]
    assert p["status"] == "accepted" and p["history"][-1]["event"] == "accepted"
    assert p["history"][-1]["rationale"] == "reviewer wants it"
    kinds = [(i["kind"], i["target"]) for i in _frontier(ws)]
    assert kinds == [("viz_missing", f"fig:s5/{ent['name']}")]
    # the declared entry now covers the observable: re-cycling does not re-propose
    disk2, _ = _cycle(ws)
    assert len(disk2["viz_proposals"]) == 1


def test_accepted_flips_built_when_fresh(tmp_path, monkeypatch):
    ws, sd = _ws(tmp_path, monkeypatch)
    disk, _ = _cycle(ws)
    vp = disk["viz_proposals"][0]["id"]
    D.accept_viz_proposal(ws, "inv", vp, address="local:BandOverlayViz", rationale="ok")
    disk, _ = _cycle(ws)
    assert disk["viz_proposals"][0]["status"] == "accepted"      # declared, not rendered yet
    name = yaml.safe_load((sd / "study.yaml").read_text())["visualizations"][0]["name"]
    chart = sd / f"viz/{name}.html"
    chart.write_text("<html>x</html>")
    stamp_meta(chart, source_run_id="r1", generation_id=None, rendered_at=20.0, command="x")
    disk, _ = _cycle(ws)
    p = disk["viz_proposals"][0]
    assert p["status"] == "built" and p["built"]["source_run_id"] == "r1"
    assert p["history"][-1]["event"] == "built" and p["history"][-1]["by"] == "engine"
    disk, _ = _cycle(ws)                                         # terminal
    assert disk["viz_proposals"][0]["status"] == "built"


def test_reject_is_terminal(tmp_path, monkeypatch):
    ws, _ = _ws(tmp_path, monkeypatch)
    disk, _ = _cycle(ws)
    vp = disk["viz_proposals"][0]["id"]
    with pytest.raises(ValueError):
        D.reject_viz_proposal(ws, "inv", vp, rationale="")
    D.reject_viz_proposal(ws, "inv", vp, rationale="not useful")
    assert _frontier(ws) == []
    disk, res = _cycle(ws)
    assert disk["viz_proposals"][0]["status"] == "rejected"
    assert not [p for p in res["viz_proposals"] if p["id"] == vp]
    assert _frontier(ws) == []
    with pytest.raises(ValueError):
        D.accept_viz_proposal(ws, "inv", vp, address="local:X", rationale="late")


def _disk(ws):
    from tests import _legacy_compat as _compat
    d = yaml.safe_load((investigations_dir(ws) / "inv" / "investigation.yaml").read_text())
    d["viz_proposals"] = _compat.viz_proposals(d)   # reconstruct from the container for assertions
    return d


def test_cli_propose_accept_reject(tmp_path, monkeypatch, capsys):
    ws, sd = _ws(tmp_path, monkeypatch)
    assert D.main(["--workspace", str(ws), "viz", "inv", "--propose"]) == 0
    out = capsys.readouterr().out
    assert "vp:s5:" in out and "needs_author" in out
    vp = out.split()[0]
    assert D.main(["--workspace", str(ws), "viz", "inv", "--accept", vp, "--address", "local:BandOverlayViz",
                   "--rationale", "yes"]) == 0
    assert _disk(ws)["viz_proposals"][0]["status"] == "accepted"
    ent = yaml.safe_load((sd / "study.yaml").read_text())["visualizations"][0]
    assert ent["origin"] == {"kind": "viz_proposal", "ref": vp}


def test_cli_reject_persists_rejected(tmp_path, monkeypatch, capsys):
    ws, sd = _ws(tmp_path, monkeypatch)
    D.main(["--workspace", str(ws), "viz", "inv", "--propose"])
    vp = capsys.readouterr().out.split()[0]
    assert D.main(["--workspace", str(ws), "viz", "inv", "--reject", vp, "--rationale", "no"]) == 0
    p = _disk(ws)["viz_proposals"][0]
    assert p["status"] == "rejected" and p["history"][-1]["rationale"] == "no"
    assert not yaml.safe_load((sd / "study.yaml").read_text()).get("visualizations")


def _make_derivable(ws, vp):
    # out-of-band edit: make the viz proposal derivable in the authoritative cycle_proposals container
    path = investigations_dir(ws) / "inv" / "investigation.yaml"
    d = yaml.safe_load(path.read_text())
    for row in d.get("cycle_proposals") or []:
        if row.get("kind") == "viz" and row.get("id") == vp:
            row["suggested"].update(address="local:BandOverlayViz", needs_author=False,
                                    inputs_map={"series": "pop/survivors"})
    path.write_text(yaml.safe_dump(d))


def _decide(ws, vp, decider):
    return D.execute_action(ws, "inv", autonomous=True, decider=decider, target=vp, action="build_viz")


def test_decider_acts_on_derivable_proposal(tmp_path, monkeypatch):
    ws, sd = _ws(tmp_path, monkeypatch)
    vp = _cycle(ws)[0]["viz_proposals"][0]["id"]
    _make_derivable(ws, vp)
    rec = _decide(ws, vp, lambda t, d: {"choice": "accept", "rationale": "covers the gate"})
    assert rec["status"] == "executed"
    p = _disk(ws)["viz_proposals"][0]
    assert p["status"] == "accepted" and p["history"][-1]["by"] == "discovery-ai"
    assert yaml.safe_load((sd / "study.yaml").read_text())["visualizations"][0]["origin"]["ref"] == vp


def test_decider_reject_recorded(tmp_path, monkeypatch):
    ws, _ = _ws(tmp_path, monkeypatch)
    vp = _cycle(ws)[0]["viz_proposals"][0]["id"]
    _make_derivable(ws, vp)
    assert _decide(ws, vp, lambda t, d: {"choice": "reject", "rationale": "noise"})["status"] == "executed"
    assert _disk(ws)["viz_proposals"][0]["status"] == "rejected"


def test_decider_needs_author_or_no_rationale_is_gated(tmp_path, monkeypatch):
    ws, sd = _ws(tmp_path, monkeypatch)
    vp = _cycle(ws)[0]["viz_proposals"][0]["id"]
    ok = lambda t, d: {"choice": "accept", "rationale": "sure"}  # noqa: E731
    assert _decide(ws, vp, ok)["status"] == "gated-human"          # needs_author
    _make_derivable(ws, vp)
    assert _decide(ws, vp, lambda t, d: {"choice": "accept", "rationale": ""})["status"] == "gated-human"
    assert _decide(ws, vp, None)["status"] == "gated-human"
    assert _disk(ws)["viz_proposals"][0]["status"] == "proposed"
    assert not yaml.safe_load((sd / "study.yaml").read_text()).get("visualizations")


# --- finding_uncovered: a figure proposed for a finding's measured observable ----------------

def _finding_spec(measure, vis=()):
    return {"name": "s5", "behavior_tests": [], "runs": RUNS, "visualizations": list(vis),
            "findings": [{"id": "f-fig", "evidence": {"measure": measure}}]}


def test_finding_measuring_uncovered_observable_is_proposed():
    ps = _prop(_finding_spec("obs/ppGpp"))
    assert len(ps) == 1
    p = ps[0]
    assert p["source"] == {"kind": "finding_uncovered", "finding": "f-fig", "observable": "obs/ppGpp"}
    assert p["sharpens"]["finding"] == "f-fig"
    assert p["suggested"]["form"] == "band_overlay"
    assert p["approval"] == "review"


def test_finding_measure_as_dict_resolves_its_path():
    assert [p["source"]["observable"] for p in _prop(_finding_spec({"kind": "final", "path": "obs/ppGpp"}))] \
        == ["obs/ppGpp"]


def test_finding_without_a_measure_is_not_proposed():
    spec = {"name": "s5", "behavior_tests": [], "visualizations": [], "runs": RUNS,
            "findings": [{"id": "f1", "evidence": {"source": "reasoning"}}]}
    assert _prop(spec) == []


def test_finding_observable_already_covered_is_not_proposed():
    assert _prop(_finding_spec("obs/ppGpp",
                               vis=[{"address": "v", "inputs_map": {"observable": "obs/ppGpp"}}])) == []


def test_finding_does_not_double_propose_a_gated_observable():
    # the same observable driven by a behavior_test (gate) AND measured by a finding -> ONE
    # proposal (gate_uncovered), not also finding_uncovered.
    spec = {"name": "s5", "runs": RUNS, "visualizations": [],
            "behavior_tests": [_test("t-a", "obs/ppGpp")],
            "findings": [{"id": "f1", "evidence": {"measure": "obs/ppGpp", "from_test": "t-a"}}]}
    kinds = [p["source"]["kind"] for p in _prop(spec) if p["source"]["observable"] == "obs/ppGpp"]
    assert kinds == ["gate_uncovered"]


def test_non_dict_evidence_does_not_crash_and_is_skipped():
    """A finding's ``evidence`` may be a prose STRING or a LIST of sources — both
    are authoring conventions the investigation report renderer already tolerates
    (vivarium_workbench ... investigation_report: "evidence may be a plain string").
    The structured proposal reads only apply to the mapping form, so a non-mapping
    evidence must be SKIPPED, never crash with ``'str'/'list' object has no
    attribute 'get'`` (observed on cd2-pnnl-01-bundle-scenarios and mbp-06).
    """
    for ev in ("Exit status and traceback of each scenario, with matched controls.",
               [{"source_kind": "behavior_test_result", "source_ref": "mbp-07:wcm-growth"}]):
        spec = {"name": "s5", "behavior_tests": [], "runs": RUNS, "visualizations": [],
                "findings": [{"id": "f1", "statement": "x", "evidence": ev}]}
        assert _prop(spec) == []          # skipped, and — crucially — no exception


def test_non_dict_evidence_does_not_break_the_from_test_finding_link():
    """The other structured read (the _build finding<-behavior_test link) must also
    tolerate non-dict evidence: a gate proposal still forms, it just carries no
    sharpened finding from the prose-evidence finding."""
    spec = {"name": "s5", "runs": RUNS, "visualizations": [],
            "behavior_tests": [_test("t-a", "obs/ppGpp")],
            "findings": [{"id": "f1", "statement": "prose-only", "evidence": "a bare description"}]}
    ps = _prop(spec)
    assert [p["source"]["kind"] for p in ps] == ["gate_uncovered"]   # no crash
