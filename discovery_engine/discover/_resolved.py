"""The genuinely-resolved signal shared by the two drive paths (``investigate`` and
``campaign``).

An investigation is *resolved* only when all four §5 closure states hold on REAL
evidence — ``workflow_complete`` AND ``evidence_sufficient`` AND ``model_adequate``
AND ``scientifically_resolved``. Both drive paths use it for the same two purposes:

  - §7: gate ``author_tests`` emission — a resolved / model-adequate investigation
    stops auto-proposing new behavior tests.
  - the honest drive STOP signal — only a genuinely resolved investigation halts as
    ``closed``.

Deliberately NOT the closure-only boolean (``engine.closure(...)["closed"]``): that
can read ``closed`` while a claim still rests on provisional-only evidence, which
would both hide a live frontier at the stop AND over-gate test authoring on an
unverified investigation. Using this evidence-aware signal in BOTH callers keeps the
same investigation gated identically regardless of which path drives it.
"""
from __future__ import annotations

from pathlib import Path


def resolved_now(ws_root, inv_slug, cyc, inv_spec, studies) -> bool:
    """True iff the investigation is genuinely resolved: the evidence-aware four-state
    closure AND. Reads the studies' runs to reconcile the real evidence state, so the
    ``evidence_sufficient`` / ``model_adequate`` axes reflect verified outcomes rather
    than authored claims. Pure apart from that read."""
    from discovery_engine.discover.cycle import _load_runs_by_study
    from discovery_engine.phases import evidence_integrity as ei
    from discovery_engine.projection import engine as de
    from discovery_engine.projection.closure_states import closure_states_from_cycle

    evs = ei.reconcile_evidence_state(
        inv_spec, studies, _load_runs_by_study(Path(ws_root), inv_slug, studies))
    cs = closure_states_from_cycle(de.closure(cyc, inv_spec), inv_spec,
                                   studies=studies, evidence_state=evs)["states"]
    return bool(cs["workflow_complete"] and cs["evidence_sufficient"]
                and cs["model_adequate"] and cs["scientifically_resolved"])
