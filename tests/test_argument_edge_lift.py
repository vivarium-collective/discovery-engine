"""R2 — warranted investigation-level claim→claim edge lift (Regeneration PR1).

The argument projection used to derive claim→claim edges ONLY from study-level
``parent_relations``; investigation-level ``scientific_argument.claims[]`` were
projected as nodes with NO edges among them (the Wave-5 ``edges: 0`` stall). This
adds the missing lift: ``scientific_argument.claims[].relations[]`` normalize into
the one canonical edge set, under a load-bearing WARRANT GATE.

Invariants under test (the accept-test contract):
- POSITIVE: a structured, warranted relation lifts into one edge.
- WARRANT GATE: an edge is admitted ONLY with (i) a resolvable evidence ref OR
  (ii) an explicit provisional flag. Neither -> rejected.
- provisional vs evidence-backed edges stay visibly distinct.
- a dangling (unresolvable) evidence ref -> rejected, not silently admitted.
- a dangling target claim -> rejected.
- NO prose-scraping: revised_from / competing_frameworks prose / "see C1" -> 0 edges.
- NO co-citation density: shared ``cites`` without a relation -> 0 edges.
- single canonical set / no double count: the same relation authored via the
  per-claim sugar AND the canonical ``argument.edges`` block -> exactly ONE edge.
- an investigation with no structured relations -> 0 edges (honest).
"""
from __future__ import annotations

from discovery_engine.projection.argument import derive_argument, merge_argument
from discovery_engine.projection.claim_identity import claim_key


def nid(statement: str) -> str:
    """Node id the projection assigns an investigation-level claim."""
    return "claim:inv:" + claim_key(statement)


# Minimal claim propositions (distinct -> distinct nodes).
S1 = "butyrate increases Foxp3 Treg induction in mouse naive CD4 in vitro"
S2 = "at high dose butyrate induces T-bet and IFN-gamma in mouse CD4"
S3 = "the in-vivo colitis outcome is protective and IL-10 mediated"
S4 = "HDAC inhibition is the common core of butyrate's CD4 effect"


def _inv(claims, references=("ref-a", "ref-b"), argument=None):
    inv = {
        "references": [{"id": r} for r in references],
        "scientific_argument": {"claims": claims},
    }
    if argument is not None:
        inv["argument"] = argument
    return inv


def _edges(inv):
    """Full canonical edge set the pipeline produces (derive + authored merge)."""
    merged = merge_argument(inv.get("argument"), derive_argument(inv, {}))
    return merged["edges"]


def _claim_edges(edges):
    """Edges BETWEEN investigation claims (exclude arm-synthesis / study edges)."""
    return [e for e in edges if str(e.get("from", "")).startswith("claim:inv:")
            and str(e.get("to", "")).startswith("claim:inv:")]


# --------------------------------------------------------------------------- #
# POSITIVE
# --------------------------------------------------------------------------- #

def test_warranted_relation_with_evidence_lifts_one_edge():
    inv = _inv([
        {"id": "C1", "statement": S1, "cites": ["ref-a"]},
        {"id": "C2", "statement": S2, "cites": ["ref-b"],
         "relations": [{"to": "C1", "type": "refutes", "evidence": ["ref-b"]}]},
    ])
    ce = _claim_edges(_edges(inv))
    assert len(ce) == 1
    e = ce[0]
    assert e["from"] == nid(S2) and e["to"] == nid(S1)
    assert e["relation"] == "refutes"
    assert e.get("warrant") == "evidence"
    assert "ref-b" in (e.get("evidence") or [])


def test_provisional_relation_lifts_distinct_edge():
    inv = _inv([
        {"id": "C1", "statement": S1, "cites": ["ref-a"]},
        {"id": "C3", "statement": S3, "cites": ["ref-b"],
         "relations": [{"to": "C1", "type": "qualifies", "provisional": True}]},
    ])
    ce = _claim_edges(_edges(inv))
    assert len(ce) == 1
    e = ce[0]
    assert e.get("warrant") == "provisional"
    # provisional stays visibly distinct — never laundered as evidence-backed
    assert not e.get("evidence")


# --------------------------------------------------------------------------- #
# WARRANT GATE — the load-bearing invariant
# --------------------------------------------------------------------------- #

def test_relation_without_evidence_or_provisional_is_rejected():
    inv = _inv([
        {"id": "C1", "statement": S1, "cites": ["ref-a"]},
        {"id": "C4", "statement": S4, "cites": ["ref-b"],
         "relations": [{"to": "C1", "type": "supports"}]},  # no warrant
    ])
    assert _claim_edges(_edges(inv)) == []


def test_dangling_evidence_ref_is_rejected():
    inv = _inv([
        {"id": "C1", "statement": S1, "cites": ["ref-a"]},
        {"id": "C2", "statement": S2, "cites": ["ref-b"],
         "relations": [{"to": "C1", "type": "refutes", "evidence": ["ref-nope"]}]},
    ])
    assert _claim_edges(_edges(inv)) == []


def test_dangling_target_claim_is_rejected():
    inv = _inv([
        {"id": "C2", "statement": S2, "cites": ["ref-b"],
         "relations": [{"to": "C99", "type": "refutes", "evidence": ["ref-b"]}]},
    ])
    assert _claim_edges(_edges(inv)) == []


def test_self_loop_rejected_but_distinct_relation_kept():
    """A warranted self-relation (to == own claim) is NOT a consequential edge — it
    would break the tie vacuously (self-edge still scores impact). Drop it; a genuine
    distinct warranted relation on the same claim set still lifts."""
    inv = _inv([
        {"id": "C1", "statement": S1, "cites": ["ref-a"],
         "relations": [{"to": "C1", "type": "supports", "evidence": ["ref-a"]}]},   # self-loop -> drop
        {"id": "C2", "statement": S2, "cites": ["ref-b"],
         "relations": [{"to": "C1", "type": "refutes", "evidence": ["ref-b"]}]},    # distinct -> keep
    ])
    ce = _claim_edges(_edges(inv))
    assert len(ce) == 1
    assert ce[0]["from"] == nid(S2) and ce[0]["to"] == nid(S1)  # the distinct edge, not the self-loop
    assert all(e["from"] != e["to"] for e in ce)


# --------------------------------------------------------------------------- #
# OVER-CORRECTION / NEGATIVE CONTROLS
# --------------------------------------------------------------------------- #

def test_prose_relations_yield_no_edges():
    """revised_from / competing_frameworks prose / 'see C1' cross-refs are NOT scraped."""
    inv = _inv([
        {"id": "C1", "statement": S1, "cites": ["ref-a"]},
        {"id": "C2", "statement": S2, "cites": ["ref-b"],
         "revised_from": "Wave-1 C1; now refutes C1 at broad scope (see C1)"},
    ])
    inv["scientific_argument"]["competing_frameworks"] = [
        {"name": "F1 intrinsic pro-Treg", "relation": "REFUTED by Wave 2", "status": "refuted"},
    ]
    assert _claim_edges(_edges(inv)) == []


def test_distinct_relations_same_pair_survive_as_two_edges():
    """F2: two genuinely different relations between the same pair are not collapsed
    by coarse type (supports+generalizes both coarse-type 'support') — they survive
    as two edges keyed by relation."""
    inv = _inv([
        {"id": "C1", "statement": S1, "cites": ["ref-a"]},
        {"id": "C2", "statement": S2, "cites": ["ref-b"],
         "relations": [
             {"to": "C1", "type": "supports", "evidence": ["ref-b"]},
             {"to": "C1", "type": "generalizes", "evidence": ["ref-b"]},
         ]},
    ])
    ce = _claim_edges(_edges(inv))
    assert len(ce) == 2
    assert {e["relation"] for e in ce} == {"supports", "generalizes"}


def test_partial_dangling_evidence_is_rejected():
    """F3: if ANY listed evidence ref is dangling, reject the whole relation — never
    admit on the resolvable subset and silently drop the dangling ref."""
    inv = _inv([
        {"id": "C1", "statement": S1, "cites": ["ref-a"]},
        {"id": "C2", "statement": S2, "cites": ["ref-b"],
         "relations": [{"to": "C1", "type": "refutes", "evidence": ["ref-b", "ghost"]}]},
    ])
    assert _claim_edges(_edges(inv)) == []


def test_shared_citation_without_relation_yields_no_edges():
    """Co-citation density is not a relation."""
    inv = _inv([
        {"id": "C1", "statement": S1, "cites": ["ref-a", "ref-b"]},
        {"id": "C2", "statement": S2, "cites": ["ref-a", "ref-b"]},
    ])
    assert _claim_edges(_edges(inv)) == []


def test_no_structured_relations_zero_edges():
    inv = _inv([
        {"id": "C1", "statement": S1, "cites": ["ref-a"]},
        {"id": "C2", "statement": S2, "cites": ["ref-b"]},
    ])
    assert _claim_edges(_edges(inv)) == []


# --------------------------------------------------------------------------- #
# SINGLE CANONICAL SET — no double count across surfaces
# --------------------------------------------------------------------------- #

def test_same_edge_via_sugar_and_authored_block_dedups_to_one():
    inv = _inv(
        [
            {"id": "C1", "statement": S1, "cites": ["ref-a"]},
            {"id": "C2", "statement": S2, "cites": ["ref-b"],
             "relations": [{"to": "C1", "type": "refutes", "evidence": ["ref-b"]}]},
        ],
        argument={"edges": [
            {"from": nid(S2), "to": nid(S1), "type": "challenge",
             "relation": "refutes", "evidence": ["ref-b"], "warrant": "evidence"},
        ]},
    )
    ce = _claim_edges(_edges(inv))
    assert len(ce) == 1
