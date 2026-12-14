"""Phase 3: applying a filled GenerationResult through the canonical write op."""
import sys

import pytest
import yaml

from discovery_engine.phases.generation import (
    GenerationRequest,
    GenerationResult,
    validate_result,
)
from tests import _legacy_compat as _compat
from discovery_engine.phases.generation_apply import (
    apply_result,
    run_requests,
    subprocess_filler,
)


def _ws(tmp_path):
    (tmp_path / "investigations" / "demo").mkdir(parents=True)
    (tmp_path / "investigations" / "demo" / "investigation.yaml").write_text(
        yaml.safe_dump({"name": "demo", "studies": ["s1"]}))
    (tmp_path / "studies" / "s1").mkdir(parents=True)
    (tmp_path / "studies" / "s1" / "study.yaml").write_text(yaml.safe_dump({
        "name": "s1",
        "findings": [{"id": "f1", "evidence": {"from_test": "t", "observed": 1.0}}],
    }))
    return tmp_path


def test_apply_resolve_decision_records_a_resolution(tmp_path):
    ws = _ws(tmp_path)
    req = GenerationRequest(kind="resolve_decision", target="Which prior?",
                            produces="decision/v1", provenance={"op": "steer"})
    res = GenerationResult(request_id=req.id, artifact={"rationale": "use the Beulig prior"},
                           filler={"kind": "human", "id": "expert"})
    out = apply_result(req, res, ws_root=ws, inv_slug="demo")
    assert out["status"] == "applied"
    inv = yaml.safe_load((ws / "investigations" / "demo" / "investigation.yaml").read_text())
    rows = inv.get("resolutions") or []
    assert rows and rows[-1]["target"] == "Which prior?"
    assert rows[-1]["rationale"] == "use the Beulig prior"


def test_apply_interpret_finding_writes_prose_not_evidence(tmp_path):
    ws = _ws(tmp_path)
    req = GenerationRequest(kind="interpret_finding", target="claim:s1",
                            produces="finding/v1", provenance={"op": "synthesize"})
    res = GenerationResult(request_id=req.id, artifact={
        "study": "s1", "finding": "f1",
        "statement": "The measured rate sits inside the window.",
        "explanation": "At steady state the outlet rate stays within [40, 91].",
    })
    out = apply_result(req, res, ws_root=ws, inv_slug="demo")
    assert out["status"] == "applied"
    assert "findings[f1].statement" in out["applied_to"]
    s = yaml.safe_load((ws / "studies" / "s1" / "study.yaml").read_text())
    f = s["findings"][0]
    assert f["statement"].startswith("The measured rate")
    assert f["explanation"].startswith("At steady state")
    assert f["evidence"]["observed"] == 1.0          # numeric evidence untouched


def test_apply_author_tests_appends_and_is_idempotent(tmp_path):
    ws = _ws(tmp_path)
    req = GenerationRequest(kind="author_tests", target="s1",
                            produces="behavior_tests[]", provenance={"op": "test"})
    art = {"study": "s1", "tests": [
        {"name": "val_in_band", "measure": {"kind": "range_check", "path": "x"},
         "pass_if": {"low": 0.1, "high": 0.3}},
    ]}
    out = apply_result(req, GenerationResult(request_id=req.id, artifact=dict(art)),
                       ws_root=ws, inv_slug="demo")
    assert out["status"] == "applied"
    assert out["applied_to"] == ["behavior_tests[val_in_band]"]
    s = yaml.safe_load((ws / "studies" / "s1" / "study.yaml").read_text())
    names = [t["name"] for t in s["behavior_tests"]]
    assert names == ["val_in_band"]

    # idempotent: applying the same artifact again adds nothing, never duplicates
    out2 = apply_result(req, GenerationResult(request_id=req.id, artifact=dict(art)),
                        ws_root=ws, inv_slug="demo")
    assert out2["status"] == "applied"
    assert out2["applied_to"] == []
    s2 = yaml.safe_load((ws / "studies" / "s1" / "study.yaml").read_text())
    assert [t["name"] for t in s2["behavior_tests"]] == ["val_in_band"]


def test_apply_study_write_is_minimal_diff_not_a_reflow(tmp_path):
    """interpret_finding / author_tests edit study.yaml IN PLACE (round-trip), not by a
    whole-file reflow — so an authored study's comments, block scalars, key order, and
    bool-like string values survive, keeping the diff reviewable (the #286 fix, extended
    to the study.yaml apply path)."""
    from discovery_engine.study.io import dump_yaml
    (tmp_path / "investigations" / "demo").mkdir(parents=True)
    (tmp_path / "investigations" / "demo" / "investigation.yaml").write_text(
        yaml.safe_dump({"name": "demo", "studies": ["s1"]}))
    sdir = tmp_path / "studies" / "s1"
    sdir.mkdir(parents=True)
    sp = sdir / "study.yaml"
    # Authored with the canonical writer (safe_dump), plus a leading comment. `status: 'no'`
    # is a bool-like string a reflow-with-safe_load round would corrupt to False.
    body = dump_yaml({
        "name": "s1",
        "question": ("A deliberately long authored question that a whole-file reflow would "
                     "re-wrap onto different lines, destroying the verbatim authored text."),
        "findings": [{"id": "f1", "status": "no",
                      "evidence": {"from_test": "t", "observed": 1.0}}],
    })
    sp.write_text("# authored study — keep this comment and the layout\n" + body, encoding="utf-8")
    before = sp.read_text(encoding="utf-8")

    req = GenerationRequest(kind="interpret_finding", target="claim:s1",
                            produces="finding/v1", provenance={"op": "synthesize"})
    res = GenerationResult(request_id=req.id, artifact={
        "study": "s1", "finding": "f1", "statement": "Interpreted.",
        "explanation": "Within the window."})
    out = apply_result(req, res, ws_root=tmp_path, inv_slug="demo")
    after = sp.read_text(encoding="utf-8")

    assert out["status"] == "applied"
    assert "# authored study" in after                       # comment survives
    for line in before.splitlines():
        assert line in after, f"study write reflowed/dropped an authored line: {line!r}"
    s = yaml.safe_load(after)
    assert s["findings"][0]["status"] == "no"                # bool-like string kept as a string
    assert s["findings"][0]["statement"] == "Interpreted."   # the interpretation landed


def test_apply_author_tests_malformed_raises(tmp_path):
    ws = _ws(tmp_path)
    req = GenerationRequest(kind="author_tests", target="s1", produces="behavior_tests[]")
    with pytest.raises(ValueError):                  # no named tests -> genuinely malformed
        apply_result(req, GenerationResult(request_id=req.id, artifact={"study": "s1", "tests": []}),
                     ws_root=ws, inv_slug="demo")
    # NB: a missing `study` is no longer malformed — the engine defaults it from the request
    # target (always present); see test_apply_author_tests_defaults_study_from_request_target.


def test_apply_author_tests_defaults_study_from_request_target(tmp_path):
    """A filler that omits `study` from the author_tests artifact still applies — the engine
    defaults it from the request target (the study the gate/question is on), rather than rejecting
    an otherwise-valid artifact (the #5 residual: /viva:reason sometimes omits the study)."""
    ws = _ws(tmp_path)
    req = GenerationRequest(kind="author_tests", target="s1", produces="behavior_tests[]")
    out = apply_result(req, GenerationResult(request_id=req.id,
                       artifact={"tests": [{"name": "t-injected"}]}),  # no `study`
                       ws_root=ws, inv_slug="demo")
    assert out["status"] == "applied" and "behavior_tests[t-injected]" in out["applied_to"]


def test_apply_explain_sets_finding_explanation_and_never_clobbers(tmp_path):
    ws = _ws(tmp_path)
    req = GenerationRequest(kind="explain", target="claim:s1",
                            produces="explanation/v1", provenance={"op": "branch"})
    res = GenerationResult(request_id=req.id, artifact={
        "study": "s1", "finding": "f1",
        "explanation": "The transition holds because the outlet rate stays in band.",
    })
    out = apply_result(req, res, ws_root=ws, inv_slug="demo")
    assert out["status"] == "applied"
    assert out["applied_to"] == ["findings[f1].explanation"]
    s = yaml.safe_load((ws / "studies" / "s1" / "study.yaml").read_text())
    assert s["findings"][0]["explanation"].startswith("The transition holds")
    assert s["findings"][0]["evidence"]["observed"] == 1.0   # numeric evidence untouched

    # derive-first: a non-empty existing explanation is NOT clobbered
    res2 = GenerationResult(request_id=req.id, artifact={
        "study": "s1", "finding": "f1", "explanation": "a different, overriding explanation"})
    out2 = apply_result(req, res2, ws_root=ws, inv_slug="demo")
    assert out2["applied_to"] == []
    s2 = yaml.safe_load((ws / "studies" / "s1" / "study.yaml").read_text())
    assert s2["findings"][0]["explanation"].startswith("The transition holds")


def test_apply_explain_malformed_raises(tmp_path):
    ws = _ws(tmp_path)
    req = GenerationRequest(kind="explain", target="claim:s1", produces="explanation/v1")
    with pytest.raises(ValueError):                  # missing study/finding
        apply_result(req, GenerationResult(request_id=req.id, artifact={"explanation": "x"}),
                     ws_root=ws, inv_slug="demo")
    with pytest.raises(ValueError):                  # no prose
        apply_result(req, GenerationResult(request_id=req.id,
                                           artifact={"study": "s1", "finding": "f1"}),
                     ws_root=ws, inv_slug="demo")


def test_unwired_kind_queues_for_review(tmp_path):
    ws = _ws(tmp_path)
    req = GenerationRequest(kind="propose_study", target="s1", produces="study.yaml/v4")
    out = apply_result(req, GenerationResult(request_id=req.id), ws_root=ws, inv_slug="demo")
    assert out["status"] == "queued_for_review"


def test_malformed_artifacts_raise(tmp_path):
    ws = _ws(tmp_path)
    rd = GenerationRequest(kind="resolve_decision", target="Q", produces="decision/v1")
    with pytest.raises(ValueError):                  # no rationale
        apply_result(rd, GenerationResult(request_id=rd.id, artifact={}), ws_root=ws, inv_slug="demo")
    inf = GenerationRequest(kind="interpret_finding", target="claim:s1", produces="finding/v1")
    with pytest.raises(ValueError):                  # missing study/finding
        apply_result(inf, GenerationResult(request_id=inf.id, artifact={"statement": "x"}),
                     ws_root=ws, inv_slug="demo")


def test_run_requests_drains_auto_queues_review_and_errors_safely(tmp_path):
    ws = _ws(tmp_path)
    reqs = [
        GenerationRequest(kind="resolve_decision", target="Q?", produces="decision/v1", gate="auto"),
        GenerationRequest(kind="interpret_finding", target="claim:s1", produces="finding/v1", gate="review"),
        GenerationRequest(kind="resolve_decision", target="Q2?", produces="decision/v1", gate="auto"),
    ]

    def fill(req):
        if req.kind == "resolve_decision" and req.target == "Q?":
            return GenerationResult(request_id=req.id, artifact={"rationale": "ok"})
        if req.kind == "resolve_decision" and req.target == "Q2?":
            return GenerationResult(request_id=req.id, artifact={})      # malformed -> error, must not block
        return None

    outcomes = run_requests(reqs, fill=fill, ws_root=ws, inv_slug="demo")
    assert len(outcomes) == 3
    assert [o["outcome"] for o in outcomes] == ["applied", "queued_for_review", "error"]
    # the review-gated interpret_finding was NOT filled/applied
    assert outcomes[1]["gate"] == "review"
    # the applied decision really landed
    inv = yaml.safe_load((ws / "investigations" / "demo" / "investigation.yaml").read_text())
    assert any(r.get("target") == "Q?" for r in (inv.get("resolutions") or []))
    assert not any(r.get("target") == "Q2?" for r in (inv.get("resolutions") or []))   # error never applied


def test_run_requests_survives_a_raising_filler(tmp_path):
    ws = _ws(tmp_path)
    req = GenerationRequest(kind="resolve_decision", target="Q?", produces="decision/v1", gate="auto")

    def boom(_):
        raise RuntimeError("filler blew up")

    out = run_requests([req], fill=boom, ws_root=ws, inv_slug="demo")
    assert out[0]["outcome"] == "error" and "blew up" in out[0]["reason"]


def test_subprocess_filler_runs_a_command_and_applies(tmp_path):
    ws = _ws(tmp_path)
    stub = tmp_path / "filler.py"   # a stub $VIVA_FILLER_CMD: request JSON in -> result JSON out
    stub.write_text(
        "import sys, json\n"
        "req = json.load(sys.stdin)\n"
        "print(json.dumps({'request_id': req['id'],"
        " 'artifact': {'rationale': 'auto: ' + req['target']},"
        " 'filler': {'kind': 'ai', 'id': 'stub'}}))\n"
    )
    fill = subprocess_filler(f"{sys.executable} {stub}")
    req = GenerationRequest(kind="resolve_decision", target="Which prior?",
                            produces="decision/v1", gate="auto")
    out = run_requests([req], fill=fill, ws_root=ws, inv_slug="demo")
    assert out[0]["outcome"] == "applied"
    inv = yaml.safe_load((ws / "investigations" / "demo" / "investigation.yaml").read_text())
    assert any(r.get("rationale") == "auto: Which prior?" for r in (inv.get("resolutions") or []))


def test_subprocess_filler_is_none_without_a_command(monkeypatch):
    monkeypatch.delenv("VIVA_FILLER_CMD", raising=False)
    fill = subprocess_filler(None)
    req = GenerationRequest(kind="resolve_decision", target="Q", produces="decision/v1", gate="auto")
    assert fill(req) is None


def test_subprocess_filler_rejects_a_malformed_result(tmp_path):
    stub = tmp_path / "bad.py"
    stub.write_text("print('{\"request_id\": \"x\", \"status\": \"bogus\"}')\n")   # invalid status enum
    fill = subprocess_filler(f"{sys.executable} {stub}")
    req = GenerationRequest(kind="resolve_decision", target="Q", produces="decision/v1", gate="auto")
    with pytest.raises(ValueError):
        fill(req)
    # and via the runner that malformed result is an isolated error, never applied
    out = run_requests([req], fill=fill, ws_root=_ws(tmp_path), inv_slug="demo")
    assert out[0]["outcome"] == "error"


def test_result_contract_and_schema():
    with pytest.raises(ValueError):
        GenerationResult(request_id="")
    validate_result(GenerationResult(request_id="gr-1", artifact={"a": 1},
                                     filler={"kind": "ai", "id": "f"}).to_dict())
    with pytest.raises(ValueError):
        validate_result({"request_id": "x", "status": "bogus"})


_HYP = {"statement": "s", "mechanism": "m",
        "predictions": [{"observable": "o", "expected": {"op": "<", "value": 0.2},
                         "falsifier": "o>=0.2"}],
        "provenance": {"trigger": "unexplained_anomaly"}}


def test_apply_hypothesize_routes_via_registry(tmp_path):
    ws = _ws(tmp_path)
    req = GenerationRequest(kind="hypothesize", target="anomaly", produces="hypothesis/v1")
    out = apply_result(req, GenerationResult(request_id=req.id, artifact=dict(_HYP)),
                       ws_root=ws, inv_slug="demo")
    assert out["status"] == "applied"
    assert out["applied_to"] == ["demo/hypothesis_proposals"]
    inv = yaml.safe_load((ws / "investigations" / "demo" / "investigation.yaml").read_text())
    assert inv["hypothesis_proposals"]


def test_apply_hypothesize_malformed_raises(tmp_path):
    ws = _ws(tmp_path)
    req = GenerationRequest(kind="hypothesize", target="anomaly", produces="hypothesis/v1")
    with pytest.raises(ValueError):
        apply_result(req, GenerationResult(request_id=req.id, artifact={"statement": "x"}),
                     ws_root=ws, inv_slug="demo")


_CRIT = {"target": "claim:s1",
         "unsupported_claims": ["rate is steady-state"],
         "provenance": {"trigger": "unexplained_anomaly"}}


def test_apply_critique_writes_critique_reports_block(tmp_path):
    ws = _ws(tmp_path)
    req = GenerationRequest(kind="critique", target="claim:s1", produces="critique_report/v1")
    out = apply_result(req, GenerationResult(request_id=req.id, artifact=dict(_CRIT)),
                       ws_root=ws, inv_slug="demo")
    assert out["status"] == "applied"
    assert out["applied_to"] == ["demo/critique_reports"]
    inv = yaml.safe_load((ws / "investigations" / "demo" / "investigation.yaml").read_text())
    assert inv["critique_reports"] and inv["critique_reports"][-1]["target"] == "claim:s1"
    assert "hypothesis_proposals" not in inv


_MA = {"mechanism": "distance-limited dispersal kernel",
       "expected_behavioral_test": {"behavior_test": "colonization_in_band",
                                    "pass_if": {"low": 0.1, "high": 0.3}},
       "provenance": {"trigger": "needs_author"}}


def test_apply_acquire_model_writes_block(tmp_path):
    ws = _ws(tmp_path)
    req = GenerationRequest(kind="acquire_model", target="mech", produces="model_spec/v1")
    out = apply_result(req, GenerationResult(request_id=req.id, artifact=dict(_MA)),
                       ws_root=ws, inv_slug="demo")
    assert out["status"] == "applied"
    assert out["applied_to"] == ["demo/model_acquisition_proposals"]
    inv = yaml.safe_load((ws / "investigations" / "demo" / "investigation.yaml").read_text())
    assert _compat.model_acquisition_proposals(inv)[0]["status"] == "proposed"


def test_apply_acquire_model_malformed_raises(tmp_path):
    ws = _ws(tmp_path)
    req = GenerationRequest(kind="acquire_model", target="mech", produces="model_spec/v1")
    with pytest.raises(ValueError):
        apply_result(req, GenerationResult(request_id=req.id, artifact={"mechanism": "x"}),
                     ws_root=ws, inv_slug="demo")


# --- the unified dispatch contract ------------------------------------------
# Every apply-applicable kind resolves to exactly one uniform handler — the
# native table OR the registry adapter, never both, never neither — and the two
# CLI-verb kinds (propose_study/visualize) plus any unknown kind resolve to no
# handler (queued, never silently applied). This pins the single-seam invariant:
# wiring a new kind means adding a handler, not another branch.

def test_handler_resolves_for_every_applicable_kind():
    from discovery_engine.agents.skill_registry import default_registry
    from discovery_engine.phases.generation import KINDS
    from discovery_engine.phases.generation_apply import (
        _NATIVE_HANDLERS,
        _apply_registry_skill,
        _handler_for,
    )

    native = set(_NATIVE_HANDLERS)
    registry = set(default_registry().kinds())
    assert native.isdisjoint(registry)                      # one seam per kind, never both

    for kind in native:
        assert _handler_for(kind) is _NATIVE_HANDLERS[kind]
    for kind in registry:
        assert _handler_for(kind) is _apply_registry_skill

    # the CLI-verb kinds author via a /viva-* flow, not through apply_result
    # (author_design_arms now has a native apply handler — E1.4 — so it is NOT cli-verb)
    cli_verb = set(KINDS) - native - registry
    assert cli_verb == {"propose_study", "visualize"}
    for kind in cli_verb | {"no_such_kind"}:
        assert _handler_for(kind) is None


def test_applied_to_is_a_list_for_every_wired_kind(tmp_path):
    # the uniform handler contract: a successful apply always returns a list of
    # applied_to strings, whichever seam served it.
    ws = _ws(tmp_path)
    cases = [
        GenerationRequest(kind="resolve_decision", target="Which prior?", produces="decision/v1"),
        GenerationRequest(kind="hypothesize", target="anomaly", produces="hypothesis/v1"),
    ]
    arts = [{"rationale": "use the Beulig prior"}, dict(_HYP)]
    for req, art in zip(cases, arts):
        out = apply_result(req, GenerationResult(request_id=req.id, artifact=art),
                           ws_root=ws, inv_slug="demo")
        assert out["status"] == "applied"
        assert isinstance(out["applied_to"], list) and out["applied_to"]


# --- CLI-verb kinds: honest "queued for the skill", not a "not wired" TODO ----
# visualize / propose_study are DELIBERATELY authored via /viva-* skills (which
# render a figure / seed a study — things the pure engine does not do), not
# apply_result. The queued outcome must SAY that (naming the skill), and a bounded
# drive must NOT spend its generation budget filling them (that starved the wired
# kinds — a viz-heavy goal consumed the budget before interpret_finding ran).

def test_cli_verb_apply_result_names_the_skill_not_a_todo():
    for kind in ("visualize", "propose_study"):
        req = GenerationRequest(kind=kind, target="s1", produces=f"{kind}/v1", gate="auto")
        out = apply_result(req, GenerationResult(request_id=req.id, artifact={"title": "x"}),
                           ws_root="/x", inv_slug="demo")
        assert out["status"] == "queued_for_review"
        assert "not wired" not in out["reason"] and "yet" not in out["reason"]
        assert "/" in out["reason"]                       # names the /viva-* skill
        assert out["next_action"]["type"] == "skill"
        assert out["next_action"]["skill"] and out["next_action"]["kind"] == kind


def test_unknown_kind_apply_result_is_a_real_gap():
    req = GenerationRequest(kind="resolve_decision", target="Q?", produces="d/v1", gate="auto")
    object.__setattr__(req, "kind", "no_such_kind")      # a genuinely unknown kind
    out = apply_result(req, GenerationResult(request_id=req.id, artifact={}),
                       ws_root="/x", inv_slug="demo")
    assert out["status"] == "queued_for_review"
    assert "unknown kind" in out["reason"]
    assert "next_action" not in out                       # no skill to point at


def test_run_requests_reserves_budget_from_cli_verb_kinds(tmp_path):
    ws = _ws(tmp_path)
    reqs = [
        GenerationRequest(kind="visualize", target="s1", produces="viz/v1", gate="auto"),
        GenerationRequest(kind="propose_study", target="s1", produces="study/v1", gate="auto"),
        GenerationRequest(kind="resolve_decision", target="Q?", produces="d/v1", gate="auto"),
    ]
    filled: list[str] = []

    def fill(req):
        filled.append(req.kind)
        return GenerationResult(request_id=req.id, artifact={"rationale": "ok"})

    class _Budget:
        def __init__(self): self.charged = 0
        def charge(self, _k): self.charged += 1; return True

    budget = _Budget()
    outcomes = run_requests(reqs, fill=fill, ws_root=ws, inv_slug="demo", budget=budget)
    # the two CLI-verb kinds were queued WITHOUT filling or charging the budget;
    # only the wired resolve_decision filled + charged.
    assert filled == ["resolve_decision"]
    assert budget.charged == 1
    by_kind = {o["kind"]: o for o in outcomes}
    assert by_kind["visualize"]["outcome"] == "queued_for_review"
    assert by_kind["visualize"]["next_action"]["skill"]
    assert by_kind["propose_study"]["outcome"] == "queued_for_review"
    assert by_kind["resolve_decision"]["outcome"] == "applied"


# --- optional drive orchestration of the CLI-verb kinds (apply_cli_verb seam) --
# With an apply_cli_verb seam injected, run_requests ALSO lands visualize /
# propose_study end-to-end by invoking their skill (which renders a figure /
# seeds a study — things the pure engine does not do). The engine stays pure: the
# impure work lives in the injected command, exactly like `fill`.

def test_apply_cli_verb_orchestrates_cli_verb_kinds(tmp_path):
    ws = _ws(tmp_path)
    reqs = [
        GenerationRequest(kind="visualize", target="s1", produces="viz/v1", gate="auto"),
        GenerationRequest(kind="propose_study", target="s1", produces="study/v1", gate="auto"),
    ]
    seen = []

    def applier(req):
        seen.append(req.kind)
        return {"status": "applied", "applied_to": [f"{req.target}/{req.kind}"]}

    class _Budget:
        def __init__(self): self.charged = 0
        def charge(self, _k): self.charged += 1; return True

    b = _Budget()
    outs = run_requests(reqs, fill=lambda r: None, ws_root=ws, inv_slug="demo",
                        budget=b, apply_cli_verb=applier)
    assert seen == ["visualize", "propose_study"]
    assert b.charged == 2                          # orchestration charges like a fill
    assert [o["outcome"] for o in outs] == ["applied", "applied"]
    assert outs[0]["applied_to"] == ["s1/visualize"]


def test_apply_cli_verb_declining_falls_back_to_queued(tmp_path):
    ws = _ws(tmp_path)
    req = GenerationRequest(kind="visualize", target="s1", produces="viz/v1", gate="auto")
    out = run_requests([req], fill=lambda r: None, ws_root=ws, inv_slug="demo",
                       apply_cli_verb=lambda r: None)[0]          # applier declines
    assert out["outcome"] == "queued_for_review"
    assert out["next_action"]["skill"]             # still names the skill to apply with


def test_apply_cli_verb_raising_is_an_error_not_a_crash(tmp_path):
    ws = _ws(tmp_path)
    reqs = [
        GenerationRequest(kind="visualize", target="s1", produces="viz/v1", gate="auto"),
        GenerationRequest(kind="resolve_decision", target="Q?", produces="d/v1", gate="auto"),
    ]

    def boom(req):
        raise RuntimeError("skill blew up")

    outs = run_requests(reqs, fill=lambda r: GenerationResult(request_id=r.id, artifact={"rationale": "ok"}),
                        ws_root=ws, inv_slug="demo", apply_cli_verb=boom)
    # the raising applier becomes an error, and never blocks the wired kind after it
    assert outs[0]["outcome"] == "error" and "skill blew up" in outs[0]["reason"]
    assert outs[1]["outcome"] == "applied"


def test_without_apply_cli_verb_cli_verb_kinds_stay_queued(tmp_path):
    ws = _ws(tmp_path)
    req = GenerationRequest(kind="visualize", target="s1", produces="viz/v1", gate="auto")
    filled = []
    out = run_requests([req], fill=lambda r: filled.append(r) or None,
                       ws_root=ws, inv_slug="demo")[0]            # no applier
    assert out["outcome"] == "queued_for_review"
    assert filled == []                            # and still not filled (budget reserved)


def test_subprocess_cli_applier_parses_outcome_and_declines_without_cmd(monkeypatch):
    from discovery_engine.phases.generation_apply import subprocess_cli_applier
    req = GenerationRequest(kind="visualize", target="s1", produces="viz/v1", gate="auto")
    # no command -> declines (None)
    monkeypatch.delenv("VIVA_CLI_APPLIER_CMD", raising=False)
    assert subprocess_cli_applier()(req) is None
    # a command that prints an outcome JSON -> parsed
    applier = subprocess_cli_applier(cmd="printf '{\"status\":\"applied\",\"applied_to\":[\"s1/viz\"]}'")
    assert applier(req) == {"status": "applied", "applied_to": ["s1/viz"]}


def test_filler_json_tolerates_fences_and_prose_and_diagnoses_garbage():
    """The filler/applier parse is tolerant of the LLM output quirks that violate the raw-JSON
    contract (a markdown code fence, or prose around the object) — the common cause of a
    'char 0' json.loads failure — and raises a DIAGNOSTIC error (with a snippet of the raw
    output) when no JSON object is present, instead of an opaque parse error (#5)."""
    from discovery_engine.phases.generation_apply import _filler_json
    obj = '{"artifact": {"study": "s1"}}'
    for out in (obj, f"```json\n{obj}\n```", f"```\n{obj}\n```", f"Here you go:\n{obj}\nDone."):
        assert _filler_json(out, context="$VIVA_FILLER_CMD")["artifact"]["study"] == "s1"
    import pytest
    with pytest.raises(ValueError) as ei:
        _filler_json("I cannot fill this honestly for author_tests.", context="$VIVA_FILLER_CMD")
    assert "first 200 chars" in str(ei.value) and "author_tests" in str(ei.value)


def test_subprocess_filler_injects_request_id_when_llm_omits_it():
    """The engine echoes the request_id it already knows (it sent the request) rather than
    rejecting an otherwise-valid GenerationResult for a field the LLM failed to round-trip —
    the residual after #238 killed the char-0 crash (a filler emitted valid JSON sans request_id)."""
    from discovery_engine.phases.generation_apply import subprocess_filler
    from discovery_engine.phases.generation import GenerationRequest
    cmd = r'''printf '```json\n{"artifact": {"study": "s1"}, "status": "applied"}\n```' '''  # fenced + no request_id
    fill = subprocess_filler(cmd)
    req = GenerationRequest(id="gr-xyz", kind="author_tests", target="s1",
                            produces="behavior_tests[]", gate="auto")
    res = fill(req)
    assert res is not None and res.request_id == "gr-xyz"


# --- E1.4: author_design_arms -------------------------------------------------

def _ws_design(tmp_path):
    """A workspace whose study has empty materialized arms (when: {} / needs_author)
    and whose investigation hypotheses carry predictions without an intervention."""
    (tmp_path / "investigations" / "demo").mkdir(parents=True)
    (tmp_path / "investigations" / "demo" / "investigation.yaml").write_text(yaml.safe_dump({
        "name": "demo", "studies": ["s1"],
        "hypotheses": [
            {"id": "h-wave", "study": "s1", "status": "open",
             "predictions": [{"observable": "final_radius", "expected": {"low": 400, "high": 600}}]},
            {"id": "h-diff", "study": "s1", "status": "open",
             "predictions": [{"observable": "final_radius", "expected": {"low": 50, "high": 200}}]},
        ]}))
    (tmp_path / "studies" / "s1").mkdir(parents=True)
    (tmp_path / "studies" / "s1" / "study.yaml").write_text(yaml.safe_dump({
        "name": "s1",
        "baseline": [{"composite": "pkg.Colony", "params": {"glucose_diffusion": 0.5}}],
        "variants": [
            {"name": "arm-1-h-wave", "base": "baseline", "hypothesis": "h-wave",
             "when": {}, "needs_author": True},
            {"name": "arm-2-h-diff", "base": "baseline", "hypothesis": "h-diff",
             "when": {}, "needs_author": True},
        ]}))
    return tmp_path


def _design_req_res(**artifact):
    req = GenerationRequest(kind="author_design_arms", target="s1",
                            produces="study.yaml/variants", provenance={"op": "author_arms"})
    return req, GenerationResult(request_id=req.id, artifact=artifact)


def test_author_design_arms_fills_variant_params_and_clears_needs_author(tmp_path):
    ws = _ws_design(tmp_path)
    req, res = _design_req_res(study="s1", arms=[
        {"name": "arm-1-h-wave", "hypothesis": "h-wave", "params": {"glucose_diffusion": 0.9}},
        {"name": "arm-2-h-diff", "hypothesis": "h-diff", "params": {"glucose_diffusion": 0.1}},
    ], control={"name": "well-mixed", "params": {"glucose_diffusion": 1.0}})
    out = apply_result(req, res, ws_root=ws, inv_slug="demo")
    assert out["status"] == "applied"
    s = yaml.safe_load((ws / "studies" / "s1" / "study.yaml").read_text())
    by = {v["name"]: v for v in s["variants"]}
    # existing arms updated in place: params + when set, needs_author cleared
    assert by["arm-1-h-wave"]["params"] == {"glucose_diffusion": 0.9}
    assert by["arm-1-h-wave"]["when"] == {"glucose_diffusion": 0.9}
    assert "needs_author" not in by["arm-1-h-wave"]
    # the control arm was appended and flagged
    assert by["well-mixed"]["control"] is True
    assert by["well-mixed"]["params"] == {"glucose_diffusion": 1.0}


def test_author_design_arms_no_empty_interventions_remain(tmp_path):
    ws = _ws_design(tmp_path)
    req, res = _design_req_res(study="s1", arms=[
        {"name": "arm-1-h-wave", "hypothesis": "h-wave", "params": {"glucose_diffusion": 0.9}},
        {"name": "arm-2-h-diff", "hypothesis": "h-diff", "params": {"glucose_diffusion": 0.1}},
    ])
    apply_result(req, res, ws_root=ws, inv_slug="demo")
    s = yaml.safe_load((ws / "studies" / "s1" / "study.yaml").read_text())
    for v in s["variants"]:
        if not v.get("control"):
            assert v.get("when"), f"{v['name']} still has an empty intervention"
            assert not v.get("needs_author")


def test_author_design_arms_sets_prediction_interventions_for_e0_3(tmp_path):
    ws = _ws_design(tmp_path)
    req, res = _design_req_res(study="s1", arms=[
        {"name": "arm-1-h-wave", "hypothesis": "h-wave", "params": {"glucose_diffusion": 0.9}},
        {"name": "arm-2-h-diff", "hypothesis": "h-diff", "params": {"glucose_diffusion": 0.1}},
    ])
    out = apply_result(req, res, ws_root=ws, inv_slug="demo")
    inv = yaml.safe_load((ws / "investigations" / "demo" / "investigation.yaml").read_text())
    hyp = {h["id"]: h for h in inv["hypotheses"]}
    assert hyp["h-wave"]["predictions"][0]["intervention"] == {"glucose_diffusion": 0.9}
    assert hyp["h-diff"]["predictions"][0]["intervention"] == {"glucose_diffusion": 0.1}
    assert any("intervention" in a for a in out["applied_to"])


def test_author_design_arms_defaults_study_from_request_target(tmp_path):
    ws = _ws_design(tmp_path)
    # artifact omits `study`; the engine supplies it from the request target
    req, res = _design_req_res(arms=[
        {"name": "arm-1-h-wave", "hypothesis": "h-wave", "params": {"glucose_diffusion": 0.9}}])
    out = apply_result(req, res, ws_root=ws, inv_slug="demo")
    assert out["status"] == "applied"


def test_author_design_arms_rejects_an_artifact_with_no_params(tmp_path):
    ws = _ws_design(tmp_path)
    req, res = _design_req_res(study="s1", arms=[{"name": "arm-1-h-wave", "hypothesis": "h-wave"}])
    with pytest.raises(ValueError):
        apply_result(req, res, ws_root=ws, inv_slug="demo")


def test_author_design_arms_does_not_leak_into_measured_evidence(tmp_path):
    # the evidence-authority guard wraps this kind: a finding's observed is untouched
    ws = _ws_design(tmp_path)
    s = yaml.safe_load((ws / "studies" / "s1" / "study.yaml").read_text())
    s["findings"] = [{"id": "f1", "evidence": {"from_test": "t", "observed": 1.0}}]
    (ws / "studies" / "s1" / "study.yaml").write_text(yaml.safe_dump(s))
    req, res = _design_req_res(study="s1", arms=[
        {"name": "arm-1-h-wave", "hypothesis": "h-wave", "params": {"glucose_diffusion": 0.9}}])
    out = apply_result(req, res, ws_root=ws, inv_slug="demo")
    assert out["status"] == "applied"
    after = yaml.safe_load((ws / "studies" / "s1" / "study.yaml").read_text())
    assert after["findings"][0]["evidence"]["observed"] == 1.0
