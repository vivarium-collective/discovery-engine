"""Visualization proposals (viz-loop decision §2F, §3.4): an uncovered gate / discriminating
observable / model disagreement becomes a typed, content-addressed ``VizProposal``.

Pure: proposes, never acts, never renders, no I/O, no ``scientific_judgment``. The engine
fills ``address`` only from the viz catalog (data); with no matching catalog class the
proposal is ``needs_author``. Non-blocking (never in ``_CLOSURE_BLOCKING``).

Triggers (kind-ordered, then by id; cap ``CAP`` per study per cycle):
  * ``gate_uncovered``           - a behavior-test gate whose source observables no declared
                                   viz covers          -> ``band_overlay``
  * ``discriminating_uncovered`` - ``discriminating_hypotheses(inv)[study].discriminable`` on
                                   an uncovered observable -> ``prediction_bands``
  * ``disagreement_uncovered``   - a ``model_disagreement_map`` row (``disagreement: true``)
                                   on an uncovered observable -> ``arm_comparison``
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from typing import Any

CAP = 2
TERMINAL = ("rejected", "built")
_KIND_ORDER = {"gate_uncovered": 0, "discriminating_uncovered": 1, "disagreement_uncovered": 2,
               "finding_uncovered": 3}
_FORM = {"gate_uncovered": "band_overlay", "discriminating_uncovered": "prediction_bands",
         "disagreement_uncovered": "arm_comparison", "finding_uncovered": "band_overlay"}


def _as_list(v: Any) -> list:
    return v if isinstance(v, list) else ([] if v is None else [v])


def _ev(f: dict) -> dict:
    """A finding's ``evidence`` as a mapping, for the structured reads below.

    ``evidence`` may be authored as a prose STRING (a plain description) or a
    LIST of source entries — both are supported conventions the investigation
    report renderer already tolerates. The structured reads here only make sense
    for the mapping form (``{measure, from_test, ...}``), so any non-mapping is
    treated as empty rather than crashing on ``str``/``list`` having no ``.get``.
    """
    ev = f.get("evidence")
    return ev if isinstance(ev, dict) else {}


def _hash8(payload: dict) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()[:8]


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-") or "viz"


def covered_observables(spec: dict, viz_catalog) -> set:
    """Observables a study's declared visualizations cover: ``covers`` U ``requires`` U
    ``config.inputs_map`` values. Catalog input PORT names are generic (``observable``, ``x``,
    ...), never observables, so they are deliberately not a coverage source."""
    from discovery_engine.viz.freshness import normalize_entry
    cov: set = set()
    for e in (spec or {}).get("visualizations") or []:
        if not isinstance(e, dict):
            continue
        ns = normalize_entry(e)
        cov |= set(ns["covers"]) | set(ns["requires"])
        cfg = e.get("config") if isinstance(e.get("config"), dict) else {}
        im = cfg.get("inputs_map") or e.get("inputs_map")
        if isinstance(im, dict):
            cov |= {str(v) for v in im.values() if isinstance(v, str)}
    return cov


def _catalog_match(form: str, viz_catalog) -> dict | None:
    """A catalog class that can take an observable series: prefer one declaring ``form``,
    else a form-less one with declared inputs. Sorted by address (deterministic)."""
    ents = sorted((c for c in viz_catalog or [] if isinstance(c, dict) and c.get("address")
                   and c.get("inputs")), key=lambda c: str(c["address"]))
    return (next((c for c in ents if c.get("form") == form), None)
            or next((c for c in ents if not c.get("form")), None))


def _tests(spec: dict) -> list[dict]:
    t = spec.get("tests") or spec.get("behavior_tests") or []
    return [x for x in _as_list(t) if isinstance(x, dict)]


def _build(kind, study, spec, observable, source, source_ref, viz_catalog, now) -> dict:
    form = _FORM[kind]
    ent = _catalog_match(form, viz_catalog)
    derivable = ent is not None
    runs = [r.get("run_id") or r.get("name") for r in _as_list(spec.get("runs")) if isinstance(r, dict)]
    runs = [r for r in runs if r]
    port = next(iter(ent["inputs"]), None) if ent else None
    finding = next((f.get("id") or f.get("name") for f in _as_list(spec.get("findings"))
                    if isinstance(f, dict) and source.get("behavior_test")
                    and _ev(f).get("from_test") == source["behavior_test"]), None)
    return {
        "id": f"vp:{study}:{_hash8({'kind': kind, 'study': study, 'observable': observable, 'ref': source_ref})}",
        "status": "proposed",
        "study": study,
        "source": {"kind": kind, **source, "observable": observable},
        "suggested": {
            "form": form,
            "title": f"{observable} ({form.replace('_', ' ')})",
            "data_source": {"observable": observable, "run_ids": runs},
            "address": ent["address"] if derivable else None,
            "inputs_map": {port: observable} if port else {},
            "needs_author": not derivable,
            "effort": ("render-only" if runs else "needs-run") if derivable else "needs-author",
        },
        "sharpens": {"finding": finding or source.get("finding"), "claim": f"claim:{study}"},
        "approval": "review",
        "history": [{"at": now, "event": "proposed", "by": "engine"}],
        "built": None,
        "derivable": derivable,
    }


def propose_visualizations(inv_spec: dict, studies: dict, cycle_result: dict | None,
                           viz_state: dict | None, viz_catalog: list | None, *,
                           now: str | None = None, ws_root: Any = None) -> list[dict]:
    """Derive ``VizProposal`` records (see module docstring). Content-addressed ids: the same
    inputs yield the same proposals, and any id already on ``inv_spec['viz_proposals']`` with
    a non-``proposed`` status is not re-emitted (rejected/built terminal; accepted persisted)."""
    from discovery_engine.phases.evaluation import model_disagreement_map
    from discovery_engine.phases.hypotheses import discriminating_hypotheses
    from discovery_engine.study.evaluator import required_observables_for_measure
    inv_spec = inv_spec or {}
    studies = studies or {}
    now = now or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    from discovery_engine.discover.cycle_proposals import cycle_proposals_view, by_kind
    done = {p.get("id") for p in by_kind(cycle_proposals_view(inv_spec), "viz")
            if p.get("status", "proposed") != "proposed"}
    cands: dict[str, dict] = {}

    def add(p):
        cands.setdefault(p["id"], p)

    for study in sorted(studies):
        spec = studies[study]
        if not isinstance(spec, dict):
            continue
        cov = covered_observables(spec, viz_catalog)
        for t in _tests(spec):
            obs_set = required_observables_for_measure(t.get("measure"), ws_root)
            for obs in sorted(o for o in obs_set if o not in cov):
                add(_build("gate_uncovered", study, spec, obs, {"behavior_test": t.get("name")},
                           t.get("name"), viz_catalog, now))
    for study, d in sorted(discriminating_hypotheses(inv_spec).items()):
        spec = studies.get(study)
        if not isinstance(spec, dict) or not d.get("discriminable"):
            continue
        obs = d.get("observable")
        if obs and obs not in covered_observables(spec, viz_catalog):
            hyps = sorted(str(c.get("hypothesis")) for c in d.get("competing") or [])
            add(_build("discriminating_uncovered", study, spec, obs, {"hypotheses": hyps},
                       hyps, viz_catalog, now))
    for r in model_disagreement_map(inv_spec, studies):
        study, obs = r.get("study"), r.get("observable")
        spec = studies.get(study)
        if not r.get("disagreement") or not obs or not isinstance(spec, dict):
            continue
        if obs not in covered_observables(spec, viz_catalog):
            add(_build("disagreement_uncovered", study, spec, obs, {}, None, viz_catalog, now))

    # A finding that MEASURES an observable the composite emits, with no viz covering it, is a
    # candidate for an auto-scaffolded chart of that observable — the figure its conclusion needs
    # (the proposal complement of the finding_without_figure linter gate). Deduped by (study,
    # observable) so a finding never double-proposes an observable a gate/discriminating/disagreement
    # trigger already covers; it fills only the findings those triggers miss.
    proposed = {(p["study"], p["source"]["observable"]) for p in cands.values()}
    for study in sorted(studies):
        spec = studies[study]
        if not isinstance(spec, dict):
            continue
        cov = covered_observables(spec, viz_catalog)
        for f in _as_list(spec.get("findings")):
            if not isinstance(f, dict):
                continue
            measure = _ev(f).get("measure")
            if not measure:
                continue
            # a finding's evidence.measure is a measure spec (dict) OR a bare observable path (str)
            obs_set = (required_observables_for_measure(measure, ws_root) if isinstance(measure, dict)
                       else {measure} if isinstance(measure, str) and measure.strip() else set())
            for obs in sorted(o for o in obs_set
                              if o not in cov and (study, o) not in proposed):
                add(_build("finding_uncovered", study, spec, obs, {"finding": f.get("id")},
                           f.get("id"), viz_catalog, now))
                proposed.add((study, obs))

    ordered = sorted((p for p in cands.values() if p["id"] not in done),
                     key=lambda p: (_KIND_ORDER[p["source"]["kind"]], p["id"]))
    out: list[dict] = []
    per: dict = {}
    for p in ordered:
        if per.get(p["study"], 0) >= CAP:
            continue
        per[p["study"]] = per.get(p["study"], 0) + 1
        out.append(p)
    return out
