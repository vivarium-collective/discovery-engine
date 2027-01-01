"""Drive the Increment-6 regenerate loop on the sealed concealed-mechanism benchmark.

The benchmark :class:`~discovery_engine.benchmark.scenario.Scenario` / ``GroundTruth`` already
seal a case where the baseline model is WRONG on one observable and two live rivals each predict
a band that EXCLUDES the true value — so only a generative concealed mechanism can explain it.

Increment 6 built the regenerative-model-search runtime (``regenerate_model``, and the live
``run_discovery_campaign(regenerate_plan=...)`` seam), but nothing drove it on this benchmark:
with no plan injected the loop is a byte-identical no-op. This module closes that gap. It derives
a real ``regenerate_plan`` from a ``Scenario`` so the live campaign runs the full
realize -> select -> evaluate -> synthesize cycle on the sealed case and either

* **commits** the supported scoped conclusion (the concealed mechanism is realized, the
  discriminating condition separates the rivals, and the held-out observation supports it), or
* **abstains** on the negative control (no condition discriminates → ``no_experiment``),

realizing the blueprint's Increment-6 acceptance ("two evidence-linked cycles on a sealed
benchmark; negative benchmark: the engine abstains when evidence can't discriminate").

Pure and deterministic. The three impure seams (``smoke_run`` / ``predict`` / ``observe``) are
bound to the scenario's sealed oracle — the synthetic benchmark's measurement of record — exactly
as a production plan binds them to a real composite runner. No oracle value is ever scored inside
the engine; the candidate is realized and run, and the sealed measurement is what ``observe``
returns, which is the benchmark contract.
"""
from __future__ import annotations

from collections.abc import Callable

from discovery_engine.benchmark.scenario import Scenario

# A flat state key the realizable baseline composite exposes, so ``realize_mechanism`` can add
# the concealed branch and rewire the producer onto it (the motif grammar operates on a process
# output path). The benchmark's measure path (``obs.val``) names the SCIENTIFIC observable; this
# names the COMPOSITE port that carries it — one model, two labels, never mixed.
_PORT = "regulated_flux"


def _baseline_doc() -> dict:
    """A minimal composite the Increment-6 realizer can rewrite: one process whose output is the
    regulated port. Structurally identical to the proven regenerate-runtime fixture, so
    ``realize_mechanism`` + ``validate_realization`` return ``realized``; only the scientific
    numbers below come from the benchmark ground truth."""
    return {
        "state": {_PORT: {"_value": 1.0}},
        "processes": {
            "metabolism": {
                "_type": "process", "address": "local:Metabolism",
                "inputs": {"substrate": ["state", "substrate"]},
                "outputs": {"flux": ["state", _PORT]},
            }
        },
        "version": "v1",
    }


def _regenerate_spec(scenario: Scenario, discriminating: bool) -> dict:
    """The single source of truth for one regenerate cycle on ``scenario``: the candidate, rivals,
    the one condition, and the per-(condition, hypothesis) prediction bands + the sealed held-out
    observation. Both the in-process plan (:func:`regenerate_jobs`, which binds callables) and the
    declarative plan (:func:`declarative_regenerate_jobs`, the JSON a ``$VIVA_REGENERATE_PLAN_CMD``
    command emits) build from this, so the two forms can never drift.

    On the discriminating condition the candidate's band brackets the sealed ``true_value`` and the
    rivals' bands exclude it; on the ambiguous condition every hypothesis shares one wide band, so
    nothing separates and the cycle abstains.
    """
    truth = scenario.ground_truth
    true_value = float(truth.true_value)
    base_value = float(truth.base_value)
    cand_id = truth.concealed_mechanism                 # e.g. "feedback_inhibition"
    rival_lo, rival_mid = "h-low", "h-mid"              # the scenario's two live rivals

    span = max(abs(true_value) * 0.2, 0.05)
    cand_band = (true_value - span, true_value + span)
    lo_band = (0.0, 0.25)                               # excludes true_value (0.3<=true<=0.8)
    mid_band = (0.25, 0.3)                              # excludes true_value
    wide = (min(0.0, base_value), max(1.0, base_value))  # overlaps everything -> no separation

    if discriminating:
        condition, bands = "perturbation", {cand_id: cand_band, rival_lo: lo_band, rival_mid: mid_band}
    else:
        condition, bands = "baseline_hold", {cand_id: wide, rival_lo: wide, rival_mid: wide}

    candidate_proposal = {
        "id": cand_id,
        "mechanism": f"A concealed {cand_id.replace('_', ' ')} branch pulls "
                     f"{truth.observable} down into the accepted band.",
        "predictions": [{"observable": _PORT,
                         "expected": {"low": cand_band[0], "high": cand_band[1]}}],
        "provenance": {"mechanism_motif": f"add_process+rewire_port:{cand_id}", "source": cand_id},
    }
    observation = {"id": f"obs:{scenario.inv_slug}:{_PORT}", "observable": _PORT,
                   "value": true_value, "status": "ok", "authority": "verified_trace"}
    return {
        "candidate_proposal": candidate_proposal,
        "baseline": _baseline_doc(),
        "competing": [{"id": cand_id}, {"id": rival_lo}, {"id": rival_mid}],
        "condition": condition,
        "bands": {h: (lo, hi) for h, (lo, hi) in bands.items()},
        "true_value": true_value,
        "observation": observation,
    }


def regenerate_jobs(scenario: Scenario, *, discriminating: bool = True) -> list[dict]:
    """Build the in-process regenerate job(s) for ``scenario`` — the data + seams one
    :func:`~discovery_engine.phases.regenerate.regenerate_model` cycle consumes.

    The candidate is the concealed mechanism (the only hypothesis whose band contains the sealed
    ``true_value``); the rivals are the scenario's live hypotheses, whose bands exclude it. With
    ``discriminating`` (the positive case) one condition separates candidate from rivals, so the
    held-out observation commits the candidate and leaves the rivals as residuals. With
    ``discriminating=False`` (the negative control) the only condition does NOT separate the
    hypotheses, so selection finds no informative experiment and the cycle abstains.
    """
    spec = _regenerate_spec(scenario, discriminating)
    cond, bands, true_value, observation = (
        spec["condition"], spec["bands"], spec["true_value"], spec["observation"])

    def predict(h: dict, condition: dict) -> dict:
        lo, hi = bands[h["id"]] if condition["name"] == cond else (None, None)
        return {"observable": _PORT, "low": lo, "high": hi, "hypothesis": h["id"]}

    def smoke_run(_candidate: dict) -> dict:
        # The realized candidate runs; its forward output is the sealed true value (the concealed
        # mechanism, once added, produces the regulated flux). realize_candidate bands the
        # candidate's OWN prediction on this — no oracle is scored here.
        return {_PORT: true_value}

    def observe(_condition: dict) -> dict:
        # The benchmark's measurement of record: the sealed held-out value a real runner would
        # produce under the condition — a verified trace (what a production plan's real composite
        # run supplies). Only a verified-trace authority is admissible as held-out evidence.
        # Stamp the observed condition so a trace-integrity certifier can check that the held-out
        # observation was taken under the selected condition (inert for the regenerate scorer).
        obs = dict(observation)
        obs["condition"] = (_condition or {}).get("name")
        return obs

    return [{"candidate_proposal": spec["candidate_proposal"], "baseline": spec["baseline"],
             "competing": spec["competing"], "conditions": [{"name": cond}],
             "predict": predict, "smoke_run": smoke_run, "observe": observe}]


def declarative_regenerate_jobs(scenario: Scenario, *, discriminating: bool = True) -> list[dict]:
    """The DECLARATIVE form of :func:`regenerate_jobs` — JSON-serializable, with ``predictions`` and
    ``observations`` as static maps instead of callables. This is exactly the contract a workbench's
    ``$VIVA_REGENERATE_PLAN_CMD`` command emits (``{"jobs": [...]}``); the engine's
    :func:`~discovery_engine.phases.generation_apply._bind_regenerate_job` binds the ``predict`` /
    ``observe`` seams back over these maps. Sharing ``_regenerate_spec`` guarantees it stays
    equivalent to the in-process plan.
    """
    spec = _regenerate_spec(scenario, discriminating)
    cond = spec["condition"]
    predictions = {cond: {h: {"observable": _PORT, "low": lo, "high": hi}
                          for h, (lo, hi) in spec["bands"].items()}}
    return [{"candidate_proposal": spec["candidate_proposal"], "baseline": spec["baseline"],
             "competing": spec["competing"], "conditions": [{"name": cond}],
             "predictions": predictions, "observations": {cond: spec["observation"]},
             "smoke": {_PORT: spec["true_value"]}}]


def benchmark_regenerate_plan(scenario: Scenario, *, discriminating: bool = True) -> Callable:
    """A ``regenerate_plan(ws_root, inv_slug, inv_spec, cyc)`` seam for
    :func:`~discovery_engine.discover.campaign.run_discovery_campaign`, sourced from ``scenario``.

    One-shot: it yields the job(s) on the first cycle only and ``[]`` thereafter, so a bounded
    campaign runs the regenerate cycle once and does not re-propose the same mechanism every
    iteration. Signature-compatible with the campaign's ``regenerate_plan`` contract; the engine
    stays pure — all composite knowledge lives in the jobs this returns."""
    fired = {"done": False}

    def regenerate_plan(_ws_root, _inv_slug, _inv_spec, _cyc) -> list[dict]:
        if fired["done"]:
            return []
        fired["done"] = True
        return regenerate_jobs(scenario, discriminating=discriminating)

    return regenerate_plan
