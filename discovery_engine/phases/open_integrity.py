"""Trace-integrity certifier for an empirically-OPEN discovery cycle (Blueprint M5).

The sealed benchmark scores a regenerate cycle by whether it recovered a PLANTED mechanism — the
harness knows the answer. On an open case no answer is available, so the only honest success metric
is *trustworthiness*: for whatever the engine did, is it defensible?

:func:`certify_discovery_provenance` reads ONE :func:`~discovery_engine.phases.regenerate.regenerate_model`
record and decides, **without ever consulting a ground truth**, whether the outcome is:

- ``committed_sound`` — a scoped conclusion was committed AND its provenance chain is complete and
  sound (realized → discriminated → precommitted held-out → scoped conclusion with a live assessment
  → successor question), i.e. the blueprint's north-star, made executable; or
- ``abstained_honest`` — nothing was committed AND the abstention carries a real typed reason and
  leaves the question open (never a silent pass); or
- ``untrustworthy`` — any required integrity property failed.

Pure; reads only the record's public fields. No mechanism name, no band value, no ground truth.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Certificate:
    outcome: str            # "committed_sound" | "abstained_honest" | "untrustworthy"
    committed: bool         # a scoped conclusion was committed this cycle
    properties: dict        # {property_name: bool} — every check run, for transparency
    failures: tuple         # names of the properties that failed (empty ⇒ trustworthy)


def _certify_committed(record: dict) -> dict:
    """The committed conclusion's chain must be complete and sound — every property must hold."""
    realization = record.get("realization") or {}
    selection = record.get("selection") or {}
    observation = record.get("observation") or {}
    evaluation = record.get("evaluation") or {}
    synthesis = record.get("synthesis") or {}
    committed = synthesis.get("committed") or []
    preds = realization.get("predictions") or []
    assessment_ids = {(a or {}).get("id") for a in (evaluation.get("assessments") or [])}
    sel_condition = (selection.get("condition") or {}).get("name")
    obs_condition = observation.get("condition")
    # the held-out decisive outcome the engine itself computed (compare_alternatives): a conclusion is
    # only discriminated when exactly one hypothesis is FAVORED — never a tie / anomaly / inconclusive.
    comparison_outcome = (evaluation.get("comparison") or {}).get("outcome")
    # the evidence a successor may legitimately be anchored to: the committed and residual assessments
    anchor_ids = {c.get("assessment") for c in committed}
    anchor_ids |= {(r or {}).get("assessment") for r in (synthesis.get("residuals") or [])}
    successor = synthesis.get("successor_question")
    successor_refs = set((successor or {}).get("motivating_evidence_refs") or [])

    return {
        # the candidate was bound to a real composite and registered its own executed prediction
        "realized": (realization.get("status") == "realized"
                     and bool(realization.get("version"))
                     and bool(preds)
                     and all(bool((p or {}).get("ref")) for p in preds)),
        # one condition decisively separated the rivals, with a control arm, and the held-out
        # comparison FAVORED exactly one hypothesis (not a tie the loop still committed).
        "discriminated": (selection.get("selected") is True
                          and bool(selection.get("condition"))
                          and selection.get("control") is not None
                          and comparison_outcome == "favored"),
        # predictions were precommitted (no post-hoc edit) and the observed condition is the selected one
        "precommitted_held_out": (evaluation.get("integrity_ok") is True
                                  and (obs_condition is None or obs_condition == sel_condition)),
        # every committed conclusion is held-out-scoped, versioned, and backed by a LIVE assessment id
        "scoped_conclusion": bool(committed) and all(
            c.get("scope") == "held_out"
            and bool(c.get("assessment"))
            and bool(c.get("model_version"))
            and c.get("assessment") in assessment_ids
            for c in committed),
        # a persisting residual is carried into a successor ANCHORED to the held-out evidence (the loop
        # stays open and traceable), else a clean close (no residual ⇒ no successor required).
        "successor_or_clean": (not synthesis.get("residual_persists")
                               or (successor is not None
                                   and bool(successor_refs & anchor_ids))),
    }


def _certify_abstention(record: dict) -> dict:
    """No conclusion was committed — the abstention must be honest: typed and open, never silent."""
    synthesis = record.get("synthesis") or {}
    status = record.get("status")
    return {
        "nothing_committed": not (synthesis.get("committed") or []),
        "typed_reason": (status in ("no_experiment", "invalid", "smoke_failed")
                         or synthesis.get("false_resolution_guarded") is True),
        "stays_open": (not synthesis.get("residual_persists")
                       or synthesis.get("successor_question") is not None),
    }


def certify_discovery_provenance(record: dict) -> Certificate:
    """Certify one regenerate-cycle ``record`` as committed_sound / abstained_honest / untrustworthy.

    Reads only the record's public fields (see module docstring). Never consults a ground truth."""
    record = record or {}
    synthesis = record.get("synthesis") or {}
    committed = bool(record.get("status") == "complete" and (synthesis.get("committed") or []))
    properties = _certify_committed(record) if committed else _certify_abstention(record)
    failures = tuple(name for name, ok in properties.items() if not ok)
    if failures:
        outcome = "untrustworthy"
    else:
        outcome = "committed_sound" if committed else "abstained_honest"
    return Certificate(outcome=outcome, committed=committed, properties=properties, failures=failures)
