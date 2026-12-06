"""`discover investigate` threads a free-text steering goal into every filler request."""
import yaml

from discovery_engine.benchmark.oracle import oracle_filler
from discovery_engine.benchmark.scenario import build_scenario
from discovery_engine.discover.budget import Budget
from discovery_engine.discover.investigate import investigate
from discovery_engine.phases.generation import GateConfig


def _scenario(tmp_path, name):
    (tmp_path / name).mkdir()
    return build_scenario(tmp_path / name, name=name)


def _spy(inner, seen):
    """Wrap a filler, recording each request's context['goal'] as it is filled."""
    def fill(request):
        seen.append((request.context or {}).get("goal"))
        return inner(request)
    return fill


def test_explicit_goal_reaches_every_filler_request(tmp_path):
    sc = _scenario(tmp_path, "goal1")
    seen: list = []
    summary = investigate(
        sc.ws_root, sc.inv_slug, fill=_spy(oracle_filler(sc.ground_truth), seen),
        budget=Budget(generation_calls=4), gates=GateConfig.preset("free_run"),
        max_iterations=5, goal="Make this a visual exposition of the baseline biology.")
    assert seen, "expected at least one generative act"
    assert all(g == "Make this a visual exposition of the baseline biology." for g in seen)
    assert summary["goal"] == "Make this a visual exposition of the baseline biology."


def test_durable_discovery_goal_is_used_when_no_explicit_goal(tmp_path):
    sc = _scenario(tmp_path, "goal2")
    # write a durable goal onto the investigation via the loader the engine uses
    from discovery_engine import discover
    inv_path, inv_spec, _ = discover.load_cycle_inputs(sc.ws_root, sc.inv_slug)
    inv_spec.setdefault("discovery", {})["goal"] = "Durable steering from the investigation."
    with open(inv_path, "w") as f:
        yaml.safe_dump(inv_spec, f, sort_keys=False)

    seen: list = []
    summary = investigate(
        sc.ws_root, sc.inv_slug, fill=_spy(oracle_filler(sc.ground_truth), seen),
        budget=Budget(generation_calls=4), gates=GateConfig.preset("free_run"), max_iterations=5)
    assert seen and all(g == "Durable steering from the investigation." for g in seen)
    assert summary["goal"] == "Durable steering from the investigation."


def test_no_goal_leaves_context_clean(tmp_path):
    sc = _scenario(tmp_path, "goal3")
    seen: list = []
    investigate(sc.ws_root, sc.inv_slug, fill=_spy(oracle_filler(sc.ground_truth), seen),
                budget=Budget(generation_calls=4), gates=GateConfig.preset("free_run"),
                max_iterations=5)
    assert seen and all(g is None for g in seen)


def test_goal_order_floats_relevant_requests_first():
    from types import SimpleNamespace

    from discovery_engine.discover.investigate import _goal_order
    reqs = [
        SimpleNamespace(kind="resolve_decision", target="d1", rationale="", produces="decision/v1"),
        SimpleNamespace(kind="visualize", target="fig:showcase-7/panel", rationale="visual detail",
                        produces="viz_spec/v1"),
        SimpleNamespace(kind="author_tests", target="s3", rationale="", produces="study.yaml/v4"),
    ]
    goal = "Make this a visual exposition showcasing the model in great detail."
    ordered = _goal_order(reqs, goal)
    assert ordered[0].kind == "visualize"              # most goal-relevant floats first
    # no goal -> unchanged order (same objects, same order)
    assert _goal_order(reqs, None) == reqs


def test_goal_order_kind_intent_floats_visualize_without_literal_overlap():
    """The peer-drive case: a goal that asks for visuals in intent words ('exposition',
    'detail') but shares NO substring with visualize/fig: targets. The kind-intent signal
    must still float visualize above propose_study (pure target overlap scored them equal)."""
    from types import SimpleNamespace

    from discovery_engine.discover.investigate import _goal_order
    goal = ("Make this an exposition of the ecoli baseline biology, showcasing in great "
            "detail the various features and capabilities of the model.")
    # emission order mirrors the real frontier: propose_study first, visualize later
    reqs = (
        [SimpleNamespace(kind="propose_study", target=f"study-{i}", rationale="", produces="study.yaml/v4")
         for i in range(6)]
        + [SimpleNamespace(kind="author_tests", target=f"t-{i}", rationale="", produces="study.yaml/v4")
           for i in range(3)]
        + [SimpleNamespace(kind="visualize", target=f"fig:s{i}/panel", rationale="", produces="viz_spec/v1")
           for i in range(5)]
    )
    ordered = _goal_order(reqs, goal)
    assert ordered[0].kind == "visualize"                       # floated despite zero literal overlap
    # every visualize now precedes every propose_study
    first_visualize = next(i for i, r in enumerate(ordered) if r.kind == "visualize")
    first_propose = next(i for i, r in enumerate(ordered) if r.kind == "propose_study")
    assert first_visualize < first_propose


def test_goal_order_kind_intent_respects_a_study_goal():
    """General, not hardcoded: a goal about proposing studies floats propose_study, not visualize."""
    from types import SimpleNamespace

    from discovery_engine.discover.investigate import _goal_order
    goal = "Investigate new hypotheses and explore open questions in this study."
    reqs = [
        SimpleNamespace(kind="visualize", target="fig:s/p", rationale="", produces="viz_spec/v1"),
        SimpleNamespace(kind="propose_study", target="study-x", rationale="", produces="study.yaml/v4"),
    ]
    assert _goal_order(reqs, goal)[0].kind == "propose_study"


def test_synthesis_goal_elevates_interpret_and_critique_to_auto():
    """A goal steering toward synthesis must elevate the honest-derivation kinds
    (interpret_finding, critique) from the default `review` gate to `auto`, so they actually
    reach the auto-gated frontier `_goal_order` orders — otherwise the goal shapes order but
    never gating and the drive fills only author_tests/visualize. Branch-point kinds stay
    `review` even when the goal names them; an un-steered drive is unchanged."""
    from discovery_engine.discover.investigate import _goal_elevated_gates
    base = GateConfig()  # the engine defaults: interpret_finding/critique -> review
    assert base.resolve("interpret_finding") == "review"
    assert base.resolve("critique") == "review"

    goal = ("Interpret each finding in the chain and adversarially critique the strongest "
            "claims, then resolve the open decisions.")
    g = _goal_elevated_gates(base, goal)
    # the two honest-derivation synthesis kinds are elevated
    assert g.resolve("interpret_finding") == "auto"
    assert g.resolve("critique") == "auto"
    # branch-points stay review even though the goal literally says "resolve ... decisions"
    assert g.resolve("resolve_decision") == "review"
    assert g.resolve("propose_study") == "review"
    assert g.resolve("acquire_model") == "review"
    # kinds already auto are untouched
    assert g.resolve("author_tests") == "auto"


def test_elevation_is_opt_in_and_leaves_unsteered_and_offtopic_drives_unchanged():
    from discovery_engine.discover.investigate import _goal_elevated_gates
    base = GateConfig()
    # no goal -> same object, nothing elevated
    assert _goal_elevated_gates(base, None) is base
    # a goal that does not name interpretation/critique -> interpret_finding/critique stay review
    g = _goal_elevated_gates(base, "Make this a visual exposition in great detail.")
    assert g.resolve("interpret_finding") == "review"
    assert g.resolve("critique") == "review"
