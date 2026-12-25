"""Increment 6: the live loop ACCUMULATES confirmed mechanisms into the knowledge base.

`learn_supported_mechanisms` harvests every mechanism the inference kernel confirmed (a 'supported'
assessment) and posts it to the KB with that assessment as the evidence ref — so that as the engine
is used and findings are made, its knowledge base grows and future hypotheses improve. Unit coverage
here; the campaign wires it in (test_run_discovery_campaign-style harvest is exercised via the view).
"""
from discovery_engine.phases.mechanism_library import (
    learn_supported_mechanisms,
    learned_mechanisms,
    propose_from_library,
)

_HYPS = [
    {"id": "H_overflow", "statement": "Acetate overflow sets the flux.",
     "mechanism": "An overflow branch diverts carbon to acetate once the TCA cycle saturates.",
     "provenance": {"mechanism_motif": "add_process+rewire_port:overflow_feedback"}},
    {"id": "H_other", "statement": "Something else.", "mechanism": "An unrelated cause."},
]


def _view(*assessments):
    return {"assessments": list(assessments)}


def test_only_supported_assessments_are_learned(tmp_path):
    kb = tmp_path / "mechanism_library.jsonl"
    view = _view(
        {"id": "A:1", "hypothesis": "H_overflow", "legacy_verdict": "supported"},
        {"id": "A:2", "hypothesis": "H_other", "legacy_verdict": "refuted"},     # not learned
        {"id": "A:3", "hypothesis": "H_other", "legacy_verdict": "inconclusive"}, # not learned
    )
    learned = learn_supported_mechanisms(view, _HYPS, kb_path=kb)
    assert len(learned) == 1
    recs = learned_mechanisms(kb)
    assert len(recs) == 1 and recs[0]["evidence_ref"] == "A:1"
    assert recs[0]["source"] == "H_overflow"
    assert "overflow branch diverts carbon" in recs[0]["mechanism"]


def test_accumulation_is_idempotent_across_repeated_cycles(tmp_path):
    kb = tmp_path / "mechanism_library.jsonl"
    view = _view({"id": "A:1", "hypothesis": "H_overflow", "legacy_verdict": "supported"})
    learn_supported_mechanisms(view, _HYPS, kb_path=kb)
    learn_supported_mechanisms(view, _HYPS, kb_path=kb)   # the next cycle re-harvests the same support
    assert len(learned_mechanisms(kb)) == 1               # no duplication


def test_a_confirmed_mechanism_then_shapes_a_later_proposal(tmp_path):
    kb = tmp_path / "mechanism_library.jsonl"
    # the engine confirms H_overflow on acetate work...
    view = _view({"id": "A:9", "hypothesis": "H_overflow", "legacy_verdict": "supported"})
    learn_supported_mechanisms(view, _HYPS, kb_path=kb)
    # ...so a LATER acetate anomaly is proposed from that confirmed, evidence-backed mechanism
    p = propose_from_library({"study": "s2", "observable": "acetate_flux", "observed": 2.0},
                             learned=learned_mechanisms(kb))
    assert p["provenance"]["supporting_evidence_ref"] == "A:9"
    assert "overflow branch diverts carbon" in p["mechanism"]


def test_empty_or_unsupported_view_learns_nothing(tmp_path):
    kb = tmp_path / "mechanism_library.jsonl"
    assert learn_supported_mechanisms({}, _HYPS, kb_path=kb) == []
    assert learn_supported_mechanisms(None, _HYPS, kb_path=kb) == []
    assert not kb.exists()                                # nothing written when nothing confirmed
