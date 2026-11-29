"""Slice ②-2 — the unified `cycle_proposals[]{kind}` behaves identically to the four legacy
proposal arrays (viz_proposals + capability_gaps + model_acquisition_proposals +
revision_proposals).

The gate for the collapse: for EACH of the four kinds, an OLD-shape instance (the legacy
array) and the equivalent NEW-shape instance (cycle_proposals rows) must emit a BYTE-IDENTICAL
frontier — the same `{priority, op, kind, target}` items — including capability's
needs_author/failed resurfacing, viz's disk-status-wins terminal handling, and the
proposed/accepted/approved/built/rejected status transitions. The kind-specific extras
(capability's resolution_route, revision's affected_model_version) are preserved verbatim.
"""
from __future__ import annotations

from discovery_engine.discover.cycle_proposals import (
    by_kind, cycle_proposals_view, proposal_row, sync_cycle_proposals,
)
from discovery_engine.projection import engine as de

_PROP_KINDS = {"viz_proposed", "revision_proposed", "model_acquisition", "capability_gap"}


def _items(cycle_result: dict, inv_spec: dict) -> list[dict]:
    """The frontier's proposal items, reduced to the identity tuple the gate compares."""
    return [{k: i[k] for k in ("priority", "op", "kind", "target")}
            for i in de.frontier(cycle_result, inv_spec) if i["kind"] in _PROP_KINDS]


def _new_from(old: dict) -> dict:
    """Build the equivalent migrated (cycle_proposals) spec from an old-shape spec, using the
    same canonical row builder the writer mirror uses — so equality proves the concat, not a
    tautology. Carries over any non-proposal keys (signals live in cycle_result, not here)."""
    rows = []
    for kind, legacy in (("viz", "viz_proposals"), ("capability", "capability_gaps"),
                         ("model_acquisition", "model_acquisition_proposals"),
                         ("revision", "revision_proposals")):
        rows += [proposal_row(p, kind) for p in old.get(legacy) or []]
    new = {k: v for k, v in old.items()
           if k not in ("viz_proposals", "capability_gaps",
                        "model_acquisition_proposals", "revision_proposals")}
    new["cycle_proposals"] = rows
    return new


# ======================================================================== viz

def _viz(pid, status):
    return {"id": pid, "status": status, "study": "s1",
            "source": {"kind": "coverage", "observable": "flux"},
            "suggested": {"form": "timeseries", "needs_author": False},
            "sharpens": {"criterion": "c1"}, "derivable": True,
            "history": [{"at": "t", "event": "proposed", "by": "engine"}]}


def _viz_cycle():
    # the freshly-derived copies (always `proposed` — re-projected each cycle)
    return {"viz_proposals": [_viz("vp:aa11", "proposed"), _viz("vp:bb22", "proposed")]}


def test_viz_identical_old_vs_new():
    # on disk: vp:aa11 still proposed (emits), vp:bb22 accepted (disk wins -> drops)
    old = {"viz_proposals": [_viz("vp:aa11", "proposed"), _viz("vp:bb22", "accepted")]}
    new = _new_from(old)
    cr = _viz_cycle()
    assert _items(cr, old) == _items(cr, new)
    tgts = {i["target"] for i in _items(cr, old)}
    assert tgts == {"vp:aa11"}
    (it,) = [i for i in _items(cr, old) if i["kind"] == "viz_proposed"]
    assert it["op"] == "build_viz" and it["priority"] == 44


# ================================================================= capability

def _cap(pid, status, mechanism="viva_x.fluxer"):
    return {"id": pid, "status": status, "mechanism": mechanism,
            "source": {"kind": "required_mechanism"}, "accept": {"by": "human"},
            "derivable": False, "detail": "needs an uptake process",
            "resolution_route": {"routes": ["develop_method"], "mode": "any"},
            "history": [{"at": "t", "event": "proposed", "by": "engine"}]}


def test_capability_identical_old_vs_new():
    # one of every status: the 4 open statuses emit (incl. needs_author/failed resurfacing),
    # built + rejected are terminal and never re-raised.
    old = {"capability_gaps": [
        _cap("cg:01", "proposed"), _cap("cg:02", "accepted"),
        _cap("cg:03", "needs_author"), _cap("cg:04", "failed"),
        _cap("cg:05", "built"), _cap("cg:06", "rejected")]}
    new = _new_from(old)
    assert _items({}, old) == _items({}, new)
    tgts = {i["target"] for i in _items({}, old)}
    assert tgts == {"cg:01", "cg:02", "cg:03", "cg:04"}
    for i in _items({}, old):
        if i["kind"] == "capability_gap":
            assert i["op"] == "build_process" and i["priority"] == 43
    # the kind-specific resolution_route survives the collapse verbatim
    row = next(r for r in by_kind(cycle_proposals_view(new), "capability") if r["id"] == "cg:03")
    assert row["resolution_route"] == {"routes": ["develop_method"], "mode": "any"}
    # the needs_author / failed rationale (incl. the appended detail) is byte-identical
    rats_old = {i["target"]: i for i in de.frontier({}, old) if i["kind"] == "capability_gap"}
    rats_new = {i["target"]: i for i in de.frontier({}, new) if i["kind"] == "capability_gap"}
    assert {t: v["rationale"] for t, v in rats_old.items()} == {t: v["rationale"] for t, v in rats_new.items()}
    assert "needs an uptake process" in rats_old["cg:03"]["rationale"]  # detail appended


# ========================================================== model_acquisition

def _ma(pid, status):
    return {"id": pid, "status": status, "mechanism": "dispersal kernel",
            "history": [{"at": "t", "event": "proposed", "by": "agent"}]}


def test_model_acquisition_identical_old_vs_new():
    old = {"model_acquisition_proposals": [
        _ma("ma:aa", "proposed"), _ma("ma:bb", "accepted"), _ma("ma:cc", "declined")]}
    new = _new_from(old)
    assert _items({}, old) == _items({}, new)
    tgts = {i["target"] for i in _items({}, old)}
    assert tgts == {"ma:aa"}                       # only `proposed` emits
    (it,) = [i for i in _items({}, old) if i["kind"] == "model_acquisition"]
    assert it["op"] == "accept_model_acquisition" and it["priority"] == 43


# =================================================================== revision

def _rev(pid, status, study="s3", obs="enclosure_probability"):
    return {"id": pid, "status": status, "approval": "review",
            "source": {"kind": "model_disagreement", "study": study, "finding": "f", "observable": obs},
            "affected_model_version": "mv1", "inadequacy": "arms disagree",
            "history": [{"at": "t", "event": "proposed", "by": "engine"}]}


def _rev_cycle():
    return {"revision_proposals": [
        _rev("rp:aa", "proposed"), _rev("rp:bb", "proposed", obs="o2"),
        _rev("rp:cc", "proposed", obs="o3")]}


def test_revision_identical_old_vs_new():
    # on disk: rp:aa proposed (emits), rp:bb rejected (drops), rp:cc approved (approved stays)
    old = {"revision_proposals": [
        _rev("rp:aa", "proposed"), _rev("rp:bb", "rejected", obs="o2"),
        _rev("rp:cc", "approved", obs="o3")]}
    new = _new_from(old)
    cr = _rev_cycle()
    assert _items(cr, old) == _items(cr, new)
    tgts = {i["target"] for i in _items(cr, old)}
    assert tgts == {"rp:aa", "rp:cc"}
    for i in _items(cr, old):
        if i["kind"] == "revision_proposed":
            assert i["op"] == "revise_model" and i["priority"] == 58
    # the affected_model_version survives the collapse verbatim
    row = next(r for r in by_kind(cycle_proposals_view(new), "revision") if r["id"] == "rp:cc")
    assert row["affected_model_version"] == "mv1" and row["inadequacy"] == "arms disagree"


def test_revision_covered_set_reads_disk_via_view():
    # the anomaly/model_disagreement suppression reads the disk proposals' (study, observable)
    # through the unified view: an anomaly already covered by a disk revision proposal is NOT
    # re-raised, identically in both shapes. (A proposal only on disk, not in cycle_result.)
    old = {"revision_proposals": [_rev("rp:xx", "proposed", study="sA", obs="obsA")]}
    new = _new_from(old)
    cr = {"signals": {"anomalies": [{"study": "sA", "observable": "obsA", "proposed_question": "?"}],
                      "model_disagreements": [{"study": "sB", "observable": "obsB",
                                               "disagreement": True, "spread": 1}]}}

    def _sig(inv):
        return sorted((i["kind"], i["target"]) for i in de.frontier(cr, inv)
                      if i["kind"] in ("anomaly", "model_disagreement"))
    assert _sig(old) == _sig(new)
    assert ("anomaly", "sA:obsA") not in _sig(old)          # covered by rp:xx -> suppressed
    assert ("model_disagreement", "sB:obsB") in _sig(old)   # uncovered -> raised


# ============================================================ all four at once

def test_all_four_kinds_together_identical():
    old = {
        "viz_proposals": [_viz("vp:z1", "proposed")],
        "capability_gaps": [_cap("cg:z1", "needs_author"), _cap("cg:z2", "built")],
        "model_acquisition_proposals": [_ma("ma:z1", "proposed")],
        "revision_proposals": [_rev("rp:z1", "proposed")],
    }
    new = _new_from(old)
    cr = {"viz_proposals": [_viz("vp:z1", "proposed")],
          "revision_proposals": [_rev("rp:z1", "proposed")]}
    assert _items(cr, old) == _items(cr, new)
    assert {(i["kind"], i["target"]) for i in _items(cr, old)} == {
        ("viz_proposed", "vp:z1"), ("capability_gap", "cg:z1"),
        ("model_acquisition", "ma:z1"), ("revision_proposed", "rp:z1")}
    # the FULL frontier (every field, every kind) is identical, not just the proposal items
    assert de.frontier(cr, old) == de.frontier(cr, new)


# ============================================================ view + accessors

def test_view_rows_identical_old_vs_new():
    old = {"viz_proposals": [_viz("vp:1", "proposed")],
           "capability_gaps": [_cap("cg:1", "proposed")],
           "model_acquisition_proposals": [_ma("ma:1", "proposed")],
           "revision_proposals": [_rev("rp:1", "proposed")]}
    assert cycle_proposals_view(old) == cycle_proposals_view(_new_from(old))


def test_by_kind_mirrors_the_raw_arrays():
    old = {"viz_proposals": [_viz("vp:1", "proposed"), _viz("vp:2", "accepted")],
           "capability_gaps": [_cap("cg:1", "proposed")]}
    v = cycle_proposals_view(old)
    assert {r["id"] for r in by_kind(v, "viz")} == {"vp:1", "vp:2"}
    assert {r["id"] for r in by_kind(v, "capability")} == {"cg:1"}
    assert by_kind(v, "model_acquisition") == [] and by_kind(v, "revision") == []
    assert all(r["kind"] == "viz" for r in by_kind(v, "viz"))


# ============================================================ writer-side mirror

def test_sync_mirror_matches_the_view():
    spec = {"viz_proposals": [_viz("vp:1", "proposed")],
            "capability_gaps": [_cap("cg:1", "needs_author")],
            "model_acquisition_proposals": [_ma("ma:1", "proposed")],
            "revision_proposals": [_rev("rp:1", "approved")]}
    expected = cycle_proposals_view(spec)
    sync_cycle_proposals(spec)
    assert spec["cycle_proposals"] == expected
    assert cycle_proposals_view(spec) == expected       # reading the mirror == reading legacy
    # a spec with no proposal data gets no empty block
    clean = {"name": "x"}
    assert sync_cycle_proposals(clean) is None and "cycle_proposals" not in clean


def test_sync_then_frontier_unchanged():
    # the real crank path: write legacy arrays, mirror into cycle_proposals, then the frontier
    # (preferring cycle_proposals) must match the pre-mirror frontier exactly.
    cr = _viz_cycle()
    old = {"viz_proposals": [_viz("vp:aa11", "proposed"), _viz("vp:bb22", "accepted")]}
    before = de.frontier(cr, old)
    mirrored = dict(old)
    sync_cycle_proposals(mirrored)
    assert "cycle_proposals" in mirrored
    assert de.frontier(cr, mirrored) == before
