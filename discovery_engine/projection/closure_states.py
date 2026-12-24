"""R4 — explicit closure states (§5).

``engine.closure`` collapses "is the investigation scientifically settled?" into one boolean (no
unmet criterion, no open challenge, content present). §5 replaces that single bit with five
explicit states, so a reviewer sees *which* kind of done an investigation is — and the boolean
remains a compatibility view. A narrative gap (A7) gates only ``workflow_complete``, never
scientific resolution:

  - ``workflow_complete``       — no open operational items (criteria met, narrative gaps filled).
  - ``evidence_sufficient``     — no claim rests on provisional-only evidence.
  - ``model_adequate``          — no claim fails its model-adequacy gate.
  - ``scientifically_resolved`` — no open challenge and no inadequate claim.
  - ``discovery_active``        — a discovery is in progress (a pending FindingCandidate).

Pure; derives from ``engine.closure``'s result plus a few refining signals the caller supplies.
Domain-neutral.
"""
from __future__ import annotations

CLOSURE_STATES = ("workflow_complete", "evidence_sufficient", "model_adequate",
                  "scientifically_resolved", "discovery_active")


def closure_states(closure_result, *, provisional_claims=None, inadequate_claims=None,
                   active_discoveries=None) -> dict:
    """Project ``engine.closure``'s dict into the five explicit §5 states.

    ``closure_result``: ``{closed, unaddressed_criteria, open_gaps, open_challenges, …}``.
    ``provisional_claims`` / ``inadequate_claims`` / ``active_discoveries``: the refining signals
    (claims backed only by provisional evidence; claims that fail the adequacy gate; discoveries in
    progress). Returns ``{states, reasons, closed}`` where ``closed`` is the compatibility boolean."""
    cr = closure_result or {}
    unaddressed = cr.get("unaddressed_criteria") or []
    gaps = cr.get("open_gaps", 0) or 0
    challenges = cr.get("open_challenges", 0) or 0
    # E0.2: content preconditions carried on the closure dict. An investigation with
    # no graded run (or only unresolved/contested members) is not resolved, however
    # empty its frontier — "nothing to do" is not "resolved".
    missing_content = cr.get("missing_content") or []
    unresolved_members = cr.get("unresolved_members") or []
    provisional = list(provisional_claims or [])
    inadequate = list(inadequate_claims or [])
    active = list(active_discoveries or [])

    states = {
        "workflow_complete": not unaddressed and not gaps,
        "evidence_sufficient": not provisional,
        "model_adequate": not inadequate,
        # Evidence sufficiency is a PRECONDITION for resolution: a claim resting on provisional-only
        # (unverified) evidence is not scientifically resolved, even with no open challenge or
        # inadequate claim. Without this coupling the five states contradict (resolved yet evidence
        # insufficient), which let the autonomous controller close over a live frontier. E0.2 adds
        # the content coupling: no graded run / no settled claim / an unresolved member → not resolved.
        "scientifically_resolved": (not challenges and not inadequate and not provisional
                                    and not missing_content and not unresolved_members),
        "discovery_active": bool(active),
    }
    reasons = {
        "workflow_complete": ("no open operational items" if states["workflow_complete"]
                              else f"{len(unaddressed)} unmet criteria, {gaps} open gap(s)"),
        "evidence_sufficient": ("all claims rest on verified evidence" if states["evidence_sufficient"]
                                else f"{len(provisional)} claim(s) rest on provisional-only evidence"),
        "model_adequate": ("no claim fails its adequacy gate" if states["model_adequate"]
                           else f"{len(inadequate)} claim(s) overreach the model (missing mechanism)"),
        "scientifically_resolved": ("no open challenge, inadequate or provisional-only claim"
                                    if states["scientifically_resolved"]
                                    else ", ".join(filter(None, [
                                        f"{challenges} open challenge(s)" if challenges else "",
                                        f"{len(inadequate)} inadequate claim(s)" if inadequate else "",
                                        f"{len(provisional)} claim(s) on provisional-only evidence"
                                        if provisional else "",
                                        "; ".join(missing_content) if missing_content else "",
                                        f"unresolved member(s): {', '.join(unresolved_members)}"
                                        if unresolved_members else ""])) or "unresolved"),
        "discovery_active": (f"{len(active)} discovery/ies in progress" if active
                             else "no discovery in progress"),
    }

    closed = cr.get("closed")
    if closed is None:
        closed = states["workflow_complete"] and not challenges
    return {"states": states, "reasons": reasons, "closed": bool(closed)}


def _established_mechanisms(inv_spec, studies, evidence_state) -> set:
    """Mechanisms the evidence has established: a finding that declares a ``mechanism`` whose study's
    evidence is verified, plus any investigation-level ``established_mechanisms``. Pure."""
    by_study = (evidence_state or {}).get("by_study") or {}
    verified = {slug for slug, d in by_study.items() if (d or {}).get("status") == "verified"}
    est: set = set((inv_spec or {}).get("established_mechanisms") or [])
    for slug, spec in (studies or {}).items():
        if not isinstance(spec, dict):
            continue
        for f in spec.get("findings") or []:
            if not isinstance(f, dict):
                continue
            mech = f.get("mechanism")
            ev_verified = (f.get("evidence") or {}).get("status") == "verified"
            if mech and (slug in verified or ev_verified):
                est.add(mech)
    return est


def closure_states_from_cycle(closure_result, inv_spec=None, *, studies=None, evidence_state=None) -> dict:
    """Compute the five closure states from a cycle's closure + evidence + claim declarations,
    deriving the refining signals (§5):

    - ``provisional_claims`` — studies whose evidence is provisional-only (``evidence_state.by_study``);
    - ``inadequate_claims`` — hypotheses that declare ``requires`` whose required mechanisms are not
      all established (the model-adequacy gate; **opt-in** — fires only for claims that declare it);
    - ``active_discoveries`` — the investigation's tracked finding candidates.

    Pure. Returns :func:`closure_states`'s shape."""
    inv_spec = inv_spec or {}
    by_study = (evidence_state or {}).get("by_study") or {}
    provisional = [slug for slug, d in by_study.items() if (d or {}).get("status") == "provisional"]

    established = _established_mechanisms(inv_spec, studies, evidence_state)
    inadequate: list = []
    for h in inv_spec.get("hypotheses") or []:
        if not isinstance(h, dict) or not h.get("requires"):
            continue
        from discovery_engine.phases.model_adequacy import assess_model_adequacy
        a = assess_model_adequacy(h.get("statement") or h.get("id"),
                                  required_mechanisms=h["requires"], established_mechanisms=established)
        if a["verdict"] == "inadequate":
            inadequate.append(h.get("id") or h.get("statement"))

    # Unified discovery ledger (slice ②-3): one row per candidate, read via the view so an
    # old-shape instance (raw `finding_candidates`) and a migrated one behave identically.
    from discovery_engine.discover.discovery_ledger import candidates, discovery_ledger_view
    active = candidates(discovery_ledger_view(inv_spec))
    return closure_states(closure_result, provisional_claims=provisional,
                          inadequate_claims=inadequate, active_discoveries=active)
