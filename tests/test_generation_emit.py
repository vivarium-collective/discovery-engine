"""Phase 1 emission projection: opportunities -> GenerationRequests."""
from discovery_engine.phases.generation import GateConfig, skill_for
from discovery_engine.phases.generation_emit import generation_requests


def _opp(op, source="og-x", kind="k", value=None, oid=None, question="why"):
    return {"id": oid or f"{kind}:{source}", "source": source, "action_type": op,
            "kind": kind, "value": value or {"score": 0.5}, "question": question,
            "priority": 30, "state": "open"}


def test_op_to_kind_mapping_covers_the_vocabulary():
    pairs = {
        "branch": "propose_study", "test": "author_tests", "steer": "resolve_decision",
        "synthesize": "interpret_finding", "reconcile": "interpret_finding",
        "revise": "interpret_finding", "revise_model": "acquire_model",
        "build_process": "acquire_model", "build_viz": "visualize",
        "refine_viz": "visualize", "relocate_viz": "visualize",
    }
    for op, kind in pairs.items():
        reqs = generation_requests([_opp(op)])
        assert len(reqs) == 1, op
        assert reqs[0].kind == kind, op
        assert reqs[0].produces                      # every kind has a contract


def test_narrative_gap_branch_is_explain_not_propose():
    assert [r.kind for r in generation_requests([_opp("branch", kind="narrative_gap")])] == ["explain"]


def test_skips_revalidate_and_unknown_ops():
    reqs = generation_requests([_opp("revalidate"), _opp("no_such_op"), _opp("branch")])
    assert [r.kind for r in reqs] == ["propose_study"]   # revalidate = deterministic re-run, not a request


def test_resolved_investigation_gates_author_tests_to_review():
    """§7: on a genuinely-resolved investigation (``resolved=True``) author_tests is
    emitted as ``review`` (queued) instead of its ``auto`` default, so a resolved /
    model-adequate investigation stops AUTO-proposing new behavior tests — the
    frontier no longer pays a generation call for the filler to (correctly) abstain.
    It is the ONLY kind the flag changes; an unresolved investigation and every other
    kind keep their configured gate, and the request is queued, never dropped."""
    author = _opp("test")                                       # op "test" -> author_tests
    # default / explicitly-open: author_tests keeps its auto default
    assert generation_requests([author])[0].gate == "auto"
    assert generation_requests([author], resolved=False)[0].gate == "auto"
    # resolved: author_tests flips to review (queued — nothing lost, a human can approve)
    r = generation_requests([author], resolved=True)[0]
    assert r.kind == "author_tests" and r.gate == "review"
    # the flag touches ONLY author_tests — other kinds are unchanged under resolved
    assert generation_requests([_opp("build_viz")], resolved=True)[0].gate == "auto"     # visualize stays auto
    assert generation_requests([_opp("synthesize")], resolved=True)[0].gate == "review"  # interpret_finding already review
    # an EXPLICIT per-investigation author_tests gate wins over the §7 default (the gate
    # is a default, not a mandate — a deliberate override is honoured even when resolved).
    forced = generation_requests([author], gates=GateConfig(by_kind={"author_tests": "auto"}),
                                 resolved=True)[0]
    assert forced.gate == "auto"


def test_carries_target_value_rationale_provenance_and_gate():
    opp = _opp("steer", source="og-decide", value={"score": 0.9, "info": 0.3},
               oid="open_decision:og-decide", question="which prior?")
    r = generation_requests([opp], gates=GateConfig(default="auto"))[0]
    assert r.target == "og-decide"
    assert r.value == {"score": 0.9, "info": 0.3}
    assert r.rationale == "which prior?"
    assert r.provenance == {"source": "opportunities", "op": "steer",
                            "opportunity_id": "open_decision:og-decide"}
    assert r.gate == "auto"                                   # from the passed GateConfig
    assert generation_requests([opp])[0].gate == "review"     # default for resolve_decision


def test_order_preserved_and_malformed_items_skipped():
    reqs = generation_requests(["not a dict", {}, _opp("branch", source="a"),
                                _opp("steer", source="b")])
    assert [r.target for r in reqs] == ["a", "b"]


def test_empty_and_none_input():
    assert generation_requests([]) == []
    assert generation_requests(None) == []


def test_anomaly_opportunity_emits_hypothesize_with_trigger_context():
    opp = {"id": "anomaly:s3:colo", "source": "s3:colo", "action_type": "revise_model",
           "kind": "anomaly", "question": "colo=0.9 outside all live bands",
           "competing_predictions": None, "value": {"score": 0.5}}
    reqs = generation_requests([opp])
    assert [r.kind for r in reqs] == ["hypothesize"]
    r = reqs[0]
    assert r.produces == "hypothesis_proposal/v1"
    assert r.target == "s3:colo"
    assert r.gate == "review"                      # branch-point default
    assert r.context.get("kind") == "anomaly"      # trigger carried for the SKILL.md
    assert "0.9" in r.rationale                    # observed value reaches the filler


def test_model_disagreement_opportunity_emits_hypothesize():
    opp = {"id": "model_disagreement:s2:k", "source": "s2:k", "action_type": "revise_model",
           "kind": "model_disagreement", "value": {"score": 0.4}}
    assert [r.kind for r in generation_requests([opp])] == ["hypothesize"]


def test_revision_proposed_still_emits_acquire_model():
    opp = {"id": "revision_proposed:rp1", "source": "rp1", "action_type": "revise_model",
           "kind": "revision_proposed", "value": {"score": 0.6}}
    assert [r.kind for r in generation_requests([opp])] == ["acquire_model"]


def test_overreaching_verdict_opportunity_emits_critique():
    opp = {"id": "verdict_overreach:claim:x", "source": "claim:x", "action_type": "synthesize",
           "kind": "verdict_overreach", "value": {"score": 0.3}}
    assert [r.kind for r in generation_requests([opp])] == ["critique"]


def test_competing_predictions_carried_into_hypothesize_context():
    preds = [{"model": "a", "value": 0.1}, {"model": "b", "value": 0.8}]
    opp = {"id": "model_disagreement:s2:k", "source": "s2:k", "action_type": "revise_model",
           "kind": "model_disagreement", "competing_predictions": preds,
           "value": {"score": 0.4}}
    reqs = generation_requests([opp])
    assert reqs[0].kind == "hypothesize"
    assert reqs[0].context["competing_predictions"] == preds


# --- #1: each request is stamped with the /viva-* skill a filler triggers -------

def test_each_request_is_stamped_with_its_filler_skill():
    # the op -> kind -> skill chain reaches the request envelope, so a filler
    # knows what to trigger instead of seeing skill=(none).
    assert generation_requests([_opp("build_viz")])[0].skill == "viz"
    assert generation_requests([_opp("test")])[0].skill == "study"
    assert generation_requests([_opp("steer")])[0].skill == "explore"
    assert generation_requests([_opp("branch")])[0].skill == "investigate"
    assert generation_requests([_opp("synthesize")])[0].skill == "tests"
    rp = {"id": "rp:1", "source": "rp1", "action_type": "revise_model",
          "kind": "revision_proposed", "value": {"score": 0.5}}
    assert generation_requests([rp])[0].skill == "model"   # acquire_model


def test_skill_map_is_overridable_per_workspace():
    inv = {"discovery": {"skill_map": {"visualize": "my-custom-viz"}}}
    assert generation_requests([_opp("build_viz")], inv_spec=inv)[0].skill == "my-custom-viz"
    # a kind the workspace did not remap still uses the default
    assert generation_requests([_opp("test")], inv_spec=inv)[0].skill == "study"


def test_skill_for_default_override_and_unmapped():
    assert skill_for("visualize") == "viz"
    assert skill_for("visualize", {"visualize": "x"}) == "x"
    assert skill_for("no_such_kind") == ""
    assert skill_for("visualize", {"visualize": "  "}) == "viz"   # blank override ignored


# --- model contract into the generation context (declared interface, honest) ----------------

from discovery_engine.phases.generation_emit import _declared_model_contract

_STUDY = {"conditions": {"baseline": {"composite": "pkg.mod.gen"}},
          "observables": ["obs.ppGpp", "obs.growth"],
          "process_contracts": [{"port": "ppGpp", "unit": "uM"}]}


def test_declared_model_contract_from_declared_fields():
    mc = _declared_model_contract(_STUDY)
    assert mc == {"composite": "pkg.mod.gen",
                  "observables": ["obs.ppGpp", "obs.growth"],
                  "contracts": [{"port": "ppGpp", "unit": "uM"}]}


def test_declared_model_contract_legacy_baseline_and_contracts_field():
    mc = _declared_model_contract({"baseline": [{"composite": "pkg.legacy"}],
                                   "contracts": [{"port": "x"}]})
    assert mc == {"composite": "pkg.legacy", "contracts": [{"port": "x"}]}


def test_declared_model_contract_none_when_nothing_declared():
    assert _declared_model_contract({"name": "s"}) is None
    assert _declared_model_contract(None) is None
    assert _declared_model_contract("nope") is None


def test_request_for_a_study_carries_its_declared_model_contract():
    r = generation_requests([_opp("test", source="grc-06")], studies={"grc-06": _STUDY})[0]
    assert r.kind == "author_tests"
    assert r.context["model_contract"] == {
        "composite": "pkg.mod.gen", "observables": ["obs.ppGpp", "obs.growth"],
        "contracts": [{"port": "ppGpp", "unit": "uM"}]}


def test_model_contract_surfaces_for_other_study_scoped_kinds():
    # acquire_model ("revise_model") also reasons from the model interface
    r = generation_requests([_opp("revise_model", source="grc-06")], studies={"grc-06": _STUDY})[0]
    assert r.kind == "acquire_model" and "model_contract" in r.context


def test_no_model_contract_without_studies_or_on_unknown_target():
    # back-compat: no studies map → context unchanged
    assert "model_contract" not in generation_requests([_opp("test", source="grc-06")])[0].context
    # a target that is not a study in the map → no enrichment
    r = generation_requests([_opp("test", source="other")], studies={"grc-06": _STUDY})[0]
    assert "model_contract" not in r.context


def test_no_model_contract_when_study_declares_none():
    r = generation_requests([_opp("test", source="bare")],
                            studies={"bare": {"name": "bare"}})[0]
    assert "model_contract" not in r.context
