"""E2.6: a report that shows the investigation.

``discover report`` produced a 2 KB workspace stub ("No decisions logged yet") — it
never showed the investigation the operator just ran. This builds a self-contained
per-investigation page with the eight sections the 13-Dec run wanted: the question,
the hypotheses + predictions, the design and arms, the runs (with convergence state),
the per-arm verdicts, the figures, the open requests, and the provenance (who filled
what). Derive-only — every row is read off the investigation + its studies, nothing
authored here.

``investigation_report_data`` is pure over already-loaded ``inv_spec`` + ``studies``
(+ the frontier / closure / figures the caller resolves), so it is unit-testable
without the cycle machinery; ``render_investigation_report`` loads the real data,
runs the cycle for the frontier + closure, resolves the figure paths, and renders.
"""
from __future__ import annotations

import os
from datetime import date
from pathlib import Path
from typing import Any

from discovery_engine.phases.hypotheses import per_arm_support


def _as_list(v: Any) -> list:
    return v if isinstance(v, list) else ([] if v is None else [v])


def _study_slug(study: dict) -> str:
    return str(study.get("name") or study.get("slug") or "")


# --------------------------------------------------------------------------- #
# Section builders (pure)
# --------------------------------------------------------------------------- #

def _question(inv_spec: dict) -> str:
    q = inv_spec.get("question")
    if isinstance(q, str) and q.strip():
        return q.strip()
    ex = inv_spec.get("executive")
    if isinstance(ex, dict) and isinstance(ex.get("what_is_this"), str):
        return ex["what_is_this"].strip()
    goal = (inv_spec.get("discovery") or {}).get("goal") if isinstance(inv_spec.get("discovery"), dict) else None
    return (goal or "").strip()


def _hypotheses(inv_spec: dict) -> list[dict]:
    out = []
    for h in _as_list(inv_spec.get("hypotheses")):
        if not isinstance(h, dict):
            continue
        preds = [{"observable": p.get("observable"), "expected": p.get("expected"),
                  "intervention": p.get("intervention") or p.get("when")}
                 for p in _as_list(h.get("predictions")) if isinstance(p, dict)]
        out.append({"id": h.get("id") or h.get("name"), "statement": h.get("statement") or "",
                    "status": h.get("status") or "open", "predictions": preds})
    return out


def _design_and_arms(studies: dict) -> list[dict]:
    out = []
    for slug, study in (studies or {}).items():
        if not isinstance(study, dict):
            continue
        arms = []
        for v in _as_list(study.get("variants")):
            if isinstance(v, dict):
                arms.append({"name": v.get("name"), "kind": "variant", "params": v.get("params") or {}})
        for iv in _as_list(study.get("interventions")):
            if isinstance(iv, dict):
                arms.append({"name": iv.get("name"), "kind": "intervention",
                             "params": iv.get("params") or iv.get("set") or {}})
        designs = [d.get("id") or d.get("name") for d in _as_list(study.get("experiment_designs"))
                   if isinstance(d, dict)]
        if arms or designs:
            out.append({"study": slug, "arms": arms, "designs": [d for d in designs if d]})
    return out


def _runs(studies: dict) -> list[dict]:
    out = []
    for slug, study in (studies or {}).items():
        if not isinstance(study, dict):
            continue
        runs = []
        for r in _as_list(study.get("runs")):
            if not isinstance(r, dict):
                continue
            co = r.get("computed_outcomes") if isinstance(r.get("computed_outcomes"), dict) else {}
            results = {str(res.get("result")) for res in co.values() if isinstance(res, dict) and res.get("result")}
            runs.append({"name": r.get("name") or r.get("run_id"),
                         "arm": r.get("variant") or (", ".join(f"{k}={v}" for k, v in (r.get("params") or {}).items()) or "baseline"),
                         "results": sorted(results), "n_tests": len(co)})
        if runs:
            out.append({"study": slug, "runs": runs})
    return out


def _per_arm_verdicts(inv_spec: dict, studies: dict) -> list[dict]:
    specs = [s for s in (studies or {}).values() if isinstance(s, dict)]
    out = []
    for h in _as_list(inv_spec.get("hypotheses")):
        if not isinstance(h, dict):
            continue
        rows = per_arm_support(h, specs)
        if rows:
            out.append({"hypothesis": h.get("id") or h.get("name") or "", "arms": rows})
    return out


def _filler_detail(fp: dict) -> str:
    """I3.5: a one-line 'who filled + who approved' from a decision's filler_provenance."""
    f = fp.get("filler") or {}
    who = f.get("id") or f.get("kind") or "?"
    bits = [who]
    if f.get("model"):
        bits.append(f"model {f['model']}")
    for k in ("session_id", "subagent_id"):
        if f.get(k):
            bits.append(f"{k.split('_')[0]} {f[k]}")
    if fp.get("skill"):
        bits.append(f"/{fp['skill']}")
    if fp.get("route"):
        bits.append(f"[{fp['route']}]")
    if fp.get("approver"):
        bits.append(f"✓ {fp['approver']}")
    if fp.get("transcript"):
        bits.append(f"transcript {fp['transcript']}")
    return " · ".join(bits)


def _provenance(inv_spec: dict, studies: dict) -> list[dict]:
    """Flattened ``{at, by, event, subject, detail}`` history across the engine-written
    surfaces (cycle proposals, hypotheses, findings, decision log) — "who filled what",
    newest first. A decision-log entry's I3.5 ``filler_provenance`` becomes the row's
    ``detail`` (filler id/model/session + skill/route + approver). Empty for a purely
    hand-authored investigation (honest)."""
    rows: list[dict] = []

    def _harvest(history, subject):
        for e in _as_list(history):
            if isinstance(e, dict) and (e.get("by") or e.get("event")):
                rows.append({"at": e.get("at") or "", "by": e.get("by") or "?",
                             "event": e.get("event") or "", "subject": subject, "detail": ""})

    for p in _as_list(inv_spec.get("cycle_proposals")):
        if isinstance(p, dict):
            _harvest(p.get("history"), p.get("id") or p.get("kind") or "proposal")
    for h in _as_list(inv_spec.get("hypotheses")):
        if isinstance(h, dict):
            _harvest(h.get("history"), f"hypothesis {h.get('id') or h.get('name') or ''}")
    for e in _as_list(inv_spec.get("decision_log")):
        if isinstance(e, dict):
            fp = e.get("filler_provenance") if isinstance(e.get("filler_provenance"), dict) else None
            rows.append({"at": e.get("at") or "",
                         "by": (e.get("by") or e.get("actor") or "?"),
                         "event": e.get("event") or e.get("consequence") or e.get("kind") or "decision",
                         "subject": e.get("target") or e.get("subject") or "",
                         "detail": _filler_detail(fp) if fp else ""})
    for slug, study in (studies or {}).items():
        if isinstance(study, dict):
            for f in _as_list(study.get("findings")):
                if isinstance(f, dict):
                    _harvest(f.get("history"), f"{slug}#{f.get('id') or f.get('name') or 'finding'}")
    rows.sort(key=lambda r: str(r["at"]), reverse=True)
    return rows


def investigation_report_data(inv_spec: dict, studies: dict, *, frontier_requests=None,
                              closure: dict | None = None, figures=None,
                              today: str | None = None) -> dict:
    """The eight-section report model, pure over already-loaded data."""
    inv_spec = inv_spec or {}
    reqs = []
    for r in (frontier_requests or []):
        d = r.to_dict() if hasattr(r, "to_dict") else r
        if isinstance(d, dict):
            reqs.append({"kind": d.get("kind"), "target": d.get("target"), "gate": d.get("gate")})
    return {
        "name": inv_spec.get("name") or inv_spec.get("title") or "investigation",
        "title": inv_spec.get("title") or inv_spec.get("name") or "",
        "generated_at": today or date.today().isoformat(),
        "question": _question(inv_spec),
        "hypotheses": _hypotheses(inv_spec),
        "design": _design_and_arms(studies),
        "runs": _runs(studies),
        "per_arm_verdicts": _per_arm_verdicts(inv_spec, studies),
        "figures": figures or [],
        "open_requests": reqs,
        "provenance": _provenance(inv_spec, studies),
        "closure": closure or {},
    }


# --------------------------------------------------------------------------- #
# Figure resolution + render
# --------------------------------------------------------------------------- #

def _resolve_figures(ws_root: Path, inv_slug: str, studies: dict, report_dir: Path) -> list[dict]:
    """Each study's declared visualizations[], with the chart path made relative to the
    report dir so the ``<img>`` resolves when the page is opened straight off disk."""
    from discovery_engine.discover._common import _study_dir_on_disk
    out: list[dict] = []
    for slug, study in (studies or {}).items():
        if not isinstance(study, dict):
            continue
        sdir = _study_dir_on_disk(ws_root, inv_slug, slug)
        if sdir is None:
            continue
        for e in _as_list(study.get("visualizations")):
            if not isinstance(e, dict) or not e.get("chart"):
                continue
            abspath = (Path(sdir) / e["chart"]).resolve()
            rel = os.path.relpath(abspath, report_dir.resolve())
            out.append({"study": slug, "title": e.get("title") or e.get("name") or e["chart"],
                        "form": e.get("form"), "src": rel, "exists": abspath.exists()})
    return out


def _frontier_and_closure(ws_root: Path, inv_slug: str, inv_spec: dict, studies: dict):
    """The open generation requests + the crank closure readout, or ([], {}) if the
    projection cannot run (degrade rather than fail the whole report)."""
    try:
        from discovery_engine.discover.cli import _cycle_with_evidence
        from discovery_engine.phases.generation import GateConfig
        from discovery_engine.phases.generation_emit import generation_requests
        from discovery_engine.projection import engine as proj
        result = _cycle_with_evidence(ws_root, inv_slug, inv_spec, studies)
        opps = proj.opportunities(result, inv_spec)
        reqs = generation_requests(opps, gates=GateConfig(), inv_spec=inv_spec,
                                   discrepancies=result.get("discrepancies"), studies=studies)
        clo = proj.closure(result, inv_spec)
        return reqs, (clo if isinstance(clo, dict) else {})
    except Exception:  # noqa: BLE001 — a projection fault degrades the two derived sections only
        return [], {}


def render_investigation_report(ws_root: Path, inv_slug: str, *, today: str | None = None) -> Path:
    """Build ``investigations/<slug>/reports/index.html`` — the investigation, readable
    without the CLI. Returns the written path."""
    from jinja2 import Environment, FileSystemLoader, select_autoescape

    from discovery_engine._resources import resource_dir
    from discovery_engine.discover.cycle import load_cycle_inputs
    from discovery_engine.investigation.import_ import investigations_dir

    ws_root = Path(ws_root)
    _, inv_spec, studies = load_cycle_inputs(ws_root, inv_slug)
    report_dir = investigations_dir(ws_root) / inv_slug / "reports"
    report_dir.mkdir(parents=True, exist_ok=True)
    figures = _resolve_figures(ws_root, inv_slug, studies, report_dir)
    reqs, closure = _frontier_and_closure(ws_root, inv_slug, inv_spec, studies)
    data = investigation_report_data(inv_spec, studies, frontier_requests=reqs,
                                     closure=closure, figures=figures, today=today)

    env = Environment(loader=FileSystemLoader(str(resource_dir("templates") / "investigation" / "reports")),
                      autoescape=select_autoescape(["html"]))
    out = report_dir / "index.html"
    out.write_text(env.get_template("index.html.j2").render(**data), encoding="utf-8")
    return out
