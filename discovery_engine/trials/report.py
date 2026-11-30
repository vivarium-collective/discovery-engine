"""Trial progress report — a reproducible dashboard assembled from live on-disk state.

Everything here is DERIVED from the trial tree + investigation workspace + the evaluator's
written artifacts — no hand-entered numbers. Re-running `analyze-discovery report` regenerates
it from the current state, so it tracks progress as the trial advances. `build_report_data`
returns the snapshot dict (reproducible, testable); `render_dashboard_html` renders a
self-contained, theme-aware page.
"""
from __future__ import annotations

import datetime
import html
import json
from pathlib import Path

from discovery_engine.trials.ambition import assess_ambition
from discovery_engine.trials.scientific_state import scientific_state
from discovery_engine.trials.status import trial_status
from discovery_engine.trials.study_trajectory import reconstruct_study_trajectory

try:
    from discovery_engine.trials._safe_yaml import load_yaml as _load_yaml  # type: ignore
except Exception:  # pragma: no cover
    import yaml as _yaml

    def _load_yaml(path):
        p = Path(path)
        return _yaml.safe_load(p.read_text(encoding="utf-8")) if p.exists() else None


def _collect_science(investigation_dir) -> dict:
    """Pull the narrative, discovery arc, run-backed evidence, and visuals from the workspace."""
    d = Path(investigation_dir)
    inv = _load_yaml(d / "investigation.yaml") or {}
    arg = inv.get("scientific_argument") or {}
    execu = inv.get("executive") or {}
    narrative = {
        "main_claim": arg.get("main_claim"),
        "hypothesis": inv.get("hypothesis"),
        "background": (inv.get("background") or "")[:700],
        "verdict_detail": execu.get("verdict_detail"),
        "decisions": [{"question": x.get("question"), "context": (x.get("context") or "")[:220]}
                      for x in (execu.get("decisions_needed") or [])],
    }
    arc, evidence, visuals, run_outcomes = [], [], [], []
    seen = set()
    for sdir in sorted((d / "studies").glob("*")) if (d / "studies").is_dir() else []:
        doc = _load_yaml(sdir / "study.yaml") or {}
        if not doc:
            continue
        arc.append({"slug": doc.get("name"), "question": doc.get("question"),
                    "claim": doc.get("claim"),
                    "verdict": (doc.get("report") or {}).get("verdict"),
                    "verdict_detail": (doc.get("report") or {}).get("verdict_detail"),
                    "remaining": (doc.get("discovery_implications") or {}).get("remaining")})
        for f in (doc.get("findings") or []):
            ev = f.get("evidence") or {}
            prov = f.get("provenance") or {}
            if ev.get("observed") is not None:
                evidence.append({"study": doc.get("name"), "tier": f.get("tier"),
                                 "statement": (f.get("statement") or f.get("summary") or "")[:200],
                                 "observed": ev.get("observed"),
                                 "run_ids": prov.get("run_ids") or [],
                                 "model_version": prov.get("model_version")})
        for r in (doc.get("runs") or []):
            o = (r or {}).get("outcomes") or {}
            name = (r or {}).get("name")
            nums = {k: float(v) for k, v in o.items() if isinstance(v, (int, float))}
            if nums and name not in seen:
                seen.add(name)
                run_outcomes.append((name, nums))
        vz = [v.get("name") if isinstance(v, dict) else v for v in (doc.get("visualizations") or [])]
        if vz:
            visuals.append({"study": doc.get("name"), "charts": vz})
    # pick a primary numeric observable generically (most frequent across runs) to chart
    freq: dict = {}
    for _, nums in run_outcomes:
        for k in nums:
            freq[k] = freq.get(k, 0) + 1
    primary = max(freq, key=lambda k: (freq[k], k)) if freq else None
    chart = [{"label": name, "value": nums[primary]} for name, nums in run_outcomes
             if primary in nums] if primary else []
    return {"narrative": narrative, "arc": arc, "evidence": evidence, "chart": chart,
            "chart_observable": primary, "visuals": visuals,
            "report_html": (d / "reports" / "report.html").exists()}

# the paired-trial run schedule (Field Protocol §9); `done`/`active` are inferred from state
_PHASES = [
    ("0", "Prepare", "Resources, isolation, baseline smoke tests, sealed score contract"),
    ("1", "Fixed baseline", "Fresh investigator run on the frozen engine; archive artifacts"),
    ("2", "Adaptive trial", "Engine dev: fix observed friction at logged checkpoints"),
    ("3", "Freeze & rerun", "Improved engine fixed; clean rerun; matched budget"),
    ("4", "Evaluate", "Score integrity + compare baseline vs improved under one contract"),
    ("5", "Transfer", "A second unseen challenge tests generality"),
]


def _list_md(d: Path) -> list[str]:
    return sorted(p.name for p in d.glob("*.md")) if d.is_dir() else []


def build_report_data(trial_root, investigation_dir=None, *, engine_repo=None) -> dict:
    """Assemble the reproducible report snapshot from the live trial + investigation state."""
    root = Path(trial_root)
    now = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")

    # trial-wide status (manifest + provenance + traces + incidents)
    status = None
    try:
        status = trial_status(root, engine_repo=engine_repo)
    except Exception as e:  # pragma: no cover - defensive
        status_err = str(e)
    else:
        status_err = None

    traces = _list_md(root / "exchange" / "traces")
    incidents = _list_md(root / "developer" / "issues")

    sci = study = None
    science = ambition = None
    if investigation_dir and (Path(investigation_dir) / "investigation.yaml").exists():
        sci = scientific_state(investigation_dir)
        study = reconstruct_study_trajectory(investigation_dir)
        science = _collect_science(investigation_dir)
        try:
            ambition = assess_ambition(investigation_dir).to_dict()
        except Exception:  # pragma: no cover
            ambition = None

    # the evaluator's frozen baseline score, if recorded
    baseline = None
    bdir = root / "evaluation" / "results"
    bfiles = sorted(bdir.glob("baseline-score*.json")) if bdir.is_dir() else []
    if bfiles:
        try:
            baseline = json.loads(bfiles[0].read_text())
        except Exception:  # pragma: no cover
            baseline = None

    # infer phase progress
    phase_state = {}
    for num, _, _ in _PHASES:
        phase_state[num] = "pending"
    phase_state["0"] = "done"
    if baseline is not None:
        phase_state["1"] = "done"
        phase_state["2"] = "active"

    return {
        "generated_at": now,
        "trial": {
            "challenge_id": getattr(status.manifest, "challenge_id", None) if status else None,
            "engine_commit": (getattr(status.manifest, "engine_baseline", None) or "")[:12] if status else None,
            "engine_pkg_version": getattr(status.manifest, "engine_pkg_version", None) if status else None,
            "engine_map_version": getattr(status.manifest, "engine_map_version", None) if status else None,
            "evaluation_mode": getattr(status.manifest, "evaluation_mode", None) if status else None,
            "provenance_ok": status.provenance.ok if status else None,
            "provenance_findings": status.provenance.findings if status else [],
            "pending_commitments": status.pending_commitments if status else [],
            "status_error": status_err,
        },
        "phases": [{"num": n, "name": nm, "detail": d, "state": phase_state[n]} for n, nm, d in _PHASES],
        "scientific_state": sci.to_dict() if sci else None,
        "study_trajectory": study.to_dict() if study else None,
        "science": science,
        "ambition": ambition,
        "baseline_evaluation": baseline,
        "findings": {
            "traces": traces,
            "incidents": incidents,
        },
    }


# ---------------------------------------------------------------- HTML render

def _esc(x) -> str:
    return html.escape(str(x), quote=True)


def _pct(v) -> str:
    try:
        return f"{float(v) * 100:.0f}%"
    except (TypeError, ValueError):
        return "—"


def _svg_bars(chart: list) -> str:
    """Inline, theme-aware horizontal bar chart of a run-backed observable by run/condition."""
    if not chart:
        return '<div class="sub">no run outcomes yet</div>'
    rows = chart[:12]
    maxv = max((abs(c["value"]) for c in rows), default=1.0) or 1.0
    labelw, barw, rowh, pad = 186, 330, 24, 8
    w = labelw + barw + 52
    h = len(rows) * rowh + pad * 2
    parts = [f'<svg viewBox="0 0 {w} {h}" width="100%" role="img" '
             f'aria-label="observable by condition" style="max-width:100%">']
    for i, c in enumerate(rows):
        y = pad + i * rowh
        bw = max(1.0, (abs(c["value"]) / maxv) * barw)
        parts.append(
            f'<text x="{labelw-6}" y="{y+rowh/2+4}" text-anchor="end" '
            f'font-size="11" font-family="monospace" fill="var(--muted)">{_esc(c["label"])}</text>'
            f'<rect x="{labelw}" y="{y+4}" width="{bw:.1f}" height="{rowh-10}" rx="2" '
            f'fill="var(--accent)"/>'
            f'<text x="{labelw+bw+6:.1f}" y="{y+rowh/2+4}" font-size="11" '
            f'font-family="monospace" fill="var(--fg)">{c["value"]:.2f}</text>')
    parts.append('</svg>')
    return "".join(parts)


def _ambition_bars(ambition: dict) -> str:
    if not ambition:
        return '<div class="sub">—</div>'
    out = ""
    for dim, dv in (ambition.get("dimensions") or {}).items():
        val, tgt = dv.get("value", 0), dv.get("target", 1)
        out += (f'<div class="bar-row"><div class="bar-label">{_esc(dim)}</div>'
                f'<div class="bar-track"><div class="bar-fill amb" style="width:{_pct(val)}"></div></div>'
                f'<div class="bar-val">{val:.2f}</div></div>'
                f'<div class="bar-basis">{_esc(dv.get("basis",""))} <b>· target {tgt:.2f}</b></div>')
    for g in (ambition.get("gap") or []):
        out += f'<div class="gap-move">→ {_esc(g)}</div>'
    return out


def render_dashboard_html(data: dict) -> str:
    t = data["trial"]
    sci = data.get("scientific_state") or {}
    study = data.get("study_trajectory") or {}
    roll = (study.get("rollup") or {}) if study else {}
    base = data.get("baseline_evaluation") or {}
    dims = (base.get("dimensions") or {})

    # KPI tiles (all sourced from live state)
    tiles = [
        ("Baseline score", f"{base.get('total', 0):.3f}" if base else "—", "process / integrity · frozen contract"),
        ("Studies", roll.get("n_studies", "—"), "discriminating studies"),
        ("Runs", roll.get("n_runs", "—"), "executed, env captured"),
        ("Tests", f"{roll.get('tests_passed', 0)}/{roll.get('n_tests', 0)}" if roll else "—", "pre-registered, code-graded"),
        ("Verified findings", f"{roll.get('findings_run_linked', 0)}/{roll.get('n_findings', 0)}" if roll else "—", "run-linked evidence"),
        ("Incidents routed", len(data["findings"]["incidents"]), "engine-improvement cluster"),
    ]
    tiles_html = "\n".join(
        f'<div class="tile"><div class="tile-v">{_esc(v)}</div>'
        f'<div class="tile-k">{_esc(k)}</div><div class="tile-s">{_esc(s)}</div></div>'
        for k, v, s in tiles)

    # phase strip
    ph_html = "\n".join(
        f'<div class="phase {p["state"]}"><div class="ph-num">{_esc(p["num"])}</div>'
        f'<div class="ph-name">{_esc(p["name"])}</div>'
        f'<div class="ph-state">{_esc(p["state"])}</div></div>'
        for p in data["phases"])

    # evaluation dimension bars
    dim_rows = ""
    for name, dv in dims.items():
        val = dv.get("value", 0)
        basis = dv.get("basis", "")
        dim_rows += (f'<div class="bar-row"><div class="bar-label">{_esc(name)}</div>'
                     f'<div class="bar-track"><div class="bar-fill" style="width:{_pct(val)}"></div></div>'
                     f'<div class="bar-val">{_esc(f"{val:.2f}")}</div></div>'
                     f'<div class="bar-basis">{_esc(basis)}</div>')
    contract_hash = _esc((base.get("contract_hash") or "")[:23])

    # frameworks
    fw_rows = ""
    for f in (sci.get("competing_frameworks") or []):
        refuted = f.get("name") in (sci.get("refuted_frameworks") or [])
        cls = "fw refuted" if refuted else "fw"
        tag = "refuted by data" if refuted else _esc(f.get("relation") or "")
        fw_rows += f'<div class="{cls}"><span class="fw-name">{_esc(f.get("name"))}</span><span class="fw-rel">{tag}</span></div>'

    # per-study rows
    study_rows = ""
    for s in (study.get("studies") or []):
        cv = s.get("conclusion_verdicts") or {}
        verdict = s.get("report_verdict") or "—"
        vcls = "ok" if verdict == "passed" else "warn"
        axes = " ".join(f'<span class="axis {("ok" if r=="passed" else "warn")}">{_esc(a.split("_")[0])}</span>'
                        for a, r in cv.items())
        study_rows += (f'<tr><td class="mono">{_esc(s.get("slug"))}</td>'
                       f'<td>{_esc(s.get("n_runs"))}</td>'
                       f'<td>{_esc(s.get("tests_passed"))}/{_esc(s.get("n_tests"))}</td>'
                       f'<td><span class="pill {vcls}">{_esc(verdict)}</span></td>'
                       f'<td>{axes}</td></tr>')

    # findings table (traces + incidents)
    def _rows(items, kind):
        out = ""
        for name in items:
            out += f'<tr><td><span class="pill {("trace" if kind=="trace" else "inc")}">{kind}</span></td><td class="mono">{_esc(name)}</td></tr>'
        return out
    findings_rows = _rows(data["findings"]["incidents"], "incident") + _rows(data["findings"]["traces"], "trace")

    # narrative + discovery arc + evidence (from the science collector)
    science = data.get("science") or {}
    ambition = data.get("ambition") or {}
    narr = science.get("narrative") or {}

    dec_html = "".join(
        f'<li><b>{_esc(x.get("question"))}</b><br><span class="sub">{_esc(x.get("context"))}</span></li>'
        for x in (narr.get("decisions") or []))
    arc_html = ""
    for a in (science.get("arc") or []):
        vcls = "ok" if a.get("verdict") == "passed" else "warn"
        arc_html += (
            f'<div class="arc-step"><div class="arc-head"><span class="mono">{_esc(a.get("slug"))}</span>'
            f'<span class="pill {vcls}">{_esc(a.get("verdict") or "—")}</span></div>'
            f'<div class="arc-claim">{_esc(a.get("claim") or a.get("question") or "")}</div>'
            + (f'<div class="arc-next">↳ open: {_esc(a.get("remaining"))}</div>' if a.get("remaining") else "")
            + '</div>')
    ev_rows = ""
    for e in (science.get("evidence") or [])[:10]:
        runs = ",".join(e.get("run_ids") or [])
        ev_rows += (f'<tr><td class="mono">{_esc(e.get("study"))}</td>'
                    f'<td><span class="tier">{_esc(e.get("tier"))}</span> {_esc(e.get("statement"))}</td>'
                    f'<td class="mono">{_esc(e.get("observed"))}</td>'
                    f'<td class="mono sub">{_esc(runs)}</td></tr>')
    viz_names = ", ".join(v for grp in (science.get("visuals") or []) for v in grp.get("charts", []))
    chart_svg = _svg_bars(science.get("chart") or [])
    chart_obs = science.get("chart_observable") or "observable"
    ambition_html = _ambition_bars(ambition)
    amb_total = (ambition.get("total") if ambition else None)
    amb_badge = (f'{amb_total:.2f}' if amb_total is not None else '—')
    amb_ms = "multiscale" if (ambition or {}).get("is_multiscale") else "single-scale"

    prov_cls = "ok" if t.get("provenance_ok") else "warn"
    prov_txt = "verified" if t.get("provenance_ok") else "see findings"
    pending = ", ".join(t.get("pending_commitments") or []) or "none"

    return f"""<meta name="claude:viewport-fit-sides" content="cover">
<title>Discovery Trial Monitor</title>
<style>
  /* layout: a scannable operations dashboard — summary tiles, phase strip, evaluation + evidence panels */
  :root {{
    --bg:#f6f7f9; --panel:#ffffff; --fg:#1b2430; --muted:#5e6b7a; --line:#e3e7ec;
    --accent:#2f6f6a; --ok:#2e7d55; --warn:#b4791f; --crit:#b4452f;
    --mono:ui-monospace,"SF Mono",Menlo,Consolas,monospace;
    --sans:"Inter",system-ui,-apple-system,sans-serif; --head:"Space Grotesk","Inter",sans-serif;
  }}
  @media (prefers-color-scheme:dark){{:root:not([data-theme="light"]){{
    --bg:#0f1418; --panel:#161c22; --fg:#e7edf3; --muted:#93a1b0; --line:#273039;
    --accent:#58b0a8; --ok:#5fcf93; --warn:#e0a84e; --crit:#e97a63; color-scheme:dark;}}}}
  :root[data-theme="dark"]{{
    --bg:#0f1418; --panel:#161c22; --fg:#e7edf3; --muted:#93a1b0; --line:#273039;
    --accent:#58b0a8; --ok:#5fcf93; --warn:#e0a84e; --crit:#e97a63; color-scheme:dark;}}
  *{{box-sizing:border-box}}
  body{{background:var(--bg);color:var(--fg);font-family:var(--sans);line-height:1.5;margin:0;
    font-variant-numeric:tabular-nums}}
  .wrap{{max-width:1080px;margin:0 auto;
    padding-left:max(16px,env(safe-area-inset-left,0px));padding-right:max(16px,env(safe-area-inset-right,0px));
    padding-block:28px}}
  h1{{font-family:var(--head);font-size:1.5rem;margin:0;letter-spacing:-.01em}}
  .sub{{color:var(--muted);font-size:.9rem;margin-top:4px}}
  .chips{{display:flex;flex-wrap:wrap;gap:8px;margin-top:12px}}
  .chip{{background:var(--panel);border:1px solid var(--line);border-radius:999px;padding:4px 11px;
    font-size:.78rem;color:var(--muted)}}
  .chip b{{color:var(--fg);font-weight:600}}
  .chip.ok b{{color:var(--ok)}} .chip.warn b{{color:var(--warn)}}
  h2{{font-family:var(--head);font-size:1rem;margin:30px 0 12px;letter-spacing:.01em}}
  .grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px}}
  .tile{{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:14px 16px}}
  .tile-v{{font-family:var(--head);font-size:1.7rem;font-weight:600}}
  .tile-k{{font-size:.82rem;font-weight:600;margin-top:2px}}
  .tile-s{{font-size:.72rem;color:var(--muted);margin-top:2px}}
  .phase-strip{{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:8px}}
  .phase{{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:11px 12px;
    border-left:3px solid var(--line)}}
  .phase.done{{border-left-color:var(--ok)}} .phase.active{{border-left-color:var(--accent)}}
  .ph-num{{font-size:.7rem;color:var(--muted)}} .ph-name{{font-weight:600;font-size:.9rem;margin:1px 0}}
  .ph-state{{font-size:.68rem;text-transform:uppercase;letter-spacing:.06em;color:var(--muted)}}
  .phase.done .ph-state{{color:var(--ok)}} .phase.active .ph-state{{color:var(--accent)}}
  .panel{{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:18px;min-width:0}}
  .cols{{display:grid;grid-template-columns:1fr 1fr;gap:16px}}
  @media (max-width:720px){{.cols{{grid-template-columns:1fr}}}}
  .bar-row{{display:grid;grid-template-columns:150px 1fr 42px;gap:10px;align-items:center;margin-top:10px}}
  .bar-label{{font-size:.82rem}} .bar-track{{height:8px;background:var(--line);border-radius:999px;overflow:hidden}}
  .bar-fill{{height:100%;background:var(--accent);border-radius:999px}}
  .bar-val{{font-family:var(--mono);font-size:.8rem;text-align:right}}
  .bar-basis{{font-size:.7rem;color:var(--muted);margin:1px 0 0 0;padding-left:2px}}
  .score-big{{font-family:var(--head);font-size:2.4rem;font-weight:700;color:var(--accent)}}
  .fw{{display:flex;justify-content:space-between;gap:10px;padding:7px 0;border-bottom:1px solid var(--line);font-size:.84rem}}
  .fw-rel{{color:var(--muted);font-size:.76rem;white-space:nowrap}}
  .fw.refuted .fw-name{{text-decoration:line-through;color:var(--muted)}}
  .fw.refuted .fw-rel{{color:var(--crit);font-weight:600}}
  table{{width:100%;border-collapse:collapse;font-size:.84rem}}
  th,td{{text-align:left;padding:7px 8px;border-bottom:1px solid var(--line)}}
  th{{font-size:.72rem;text-transform:uppercase;letter-spacing:.05em;color:var(--muted);font-weight:600}}
  .mono{{font-family:var(--mono);font-size:.8rem}}
  .pill{{display:inline-block;padding:1px 8px;border-radius:999px;font-size:.72rem;font-weight:600}}
  .pill.ok{{background:color-mix(in srgb,var(--ok) 18%,transparent);color:var(--ok)}}
  .pill.warn{{background:color-mix(in srgb,var(--warn) 20%,transparent);color:var(--warn)}}
  .pill.trace{{background:color-mix(in srgb,var(--accent) 16%,transparent);color:var(--accent)}}
  .pill.inc{{background:color-mix(in srgb,var(--crit) 16%,transparent);color:var(--crit)}}
  .axis{{font-size:.68rem;padding:1px 6px;border-radius:5px;margin-right:3px}}
  .axis.ok{{color:var(--ok)}} .axis.warn{{color:var(--warn);font-weight:600}}
  .foot{{color:var(--muted);font-size:.74rem;margin-top:28px;border-top:1px solid var(--line);padding-top:14px}}
  code{{font-family:var(--mono);font-size:.78rem;background:color-mix(in srgb,var(--fg) 7%,transparent);padding:1px 5px;border-radius:5px}}
  .scroll{{overflow-x:auto}}
  .bar-fill.amb{{background:var(--warn)}}
  .gap-move{{font-size:.8rem;background:color-mix(in srgb,var(--accent) 9%,transparent);
    border-left:3px solid var(--accent);padding:8px 11px;border-radius:0 7px 7px 0;margin-top:9px}}
  .arc{{display:grid;gap:12px}}
  .arc-step{{border-left:3px solid var(--accent);padding:2px 0 2px 13px}}
  .arc-head{{display:flex;gap:8px;align-items:center}}
  .arc-claim{{font-size:.86rem;margin-top:4px}}
  .arc-next{{font-size:.76rem;color:var(--muted);margin-top:3px}}
  .tier{{font-size:.64rem;text-transform:uppercase;letter-spacing:.05em;color:var(--accent);font-weight:700;margin-right:5px}}
  .narr .claim{{font-size:1rem;font-weight:600;font-family:var(--head);margin:0 0 8px}}
  .narr p{{margin:7px 0;font-size:.86rem;color:var(--muted)}} .narr p b{{color:var(--fg)}}
  ul.dec{{margin:8px 0 0;padding-left:18px;font-size:.84rem}} ul.dec li{{margin:6px 0}}
  .viz-note{{font-size:.78rem;color:var(--muted);margin-top:10px}}
  .amb-badge{{font-family:var(--head);font-weight:700;color:var(--warn)}}
</style>

<div class="wrap">
  <h1>Discovery Trial Monitor</h1>
  <div class="sub">Agent 3 · Discovery Systems Analyst — independent instrumentation &amp; evaluation of the paired trial</div>
  <div class="chips">
    <span class="chip">challenge <b>{_esc(t.get('challenge_id') or '—')}</b></span>
    <span class="chip">engine <b>{_esc(t.get('engine_commit') or '—')}</b> · pkg {_esc(t.get('engine_pkg_version') or '—')} · map {_esc(t.get('engine_map_version') or '—')}</span>
    <span class="chip">mode <b>{_esc(t.get('evaluation_mode') or '—')}</b></span>
    <span class="chip {prov_cls}">provenance <b>{prov_txt}</b></span>
    <span class="chip">pending gates <b>{_esc(pending)}</b></span>
  </div>

  <h2>At a glance</h2>
  <div class="grid">{tiles_html}</div>

  <h2>Trial phases</h2>
  <div class="phase-strip">{ph_html}</div>

  <div class="cols" style="margin-top:16px">
    <div class="panel">
      <h2 style="margin-top:0">Baseline evaluation</h2>
      <div class="score-big">{f"{base.get('total', 0):.3f}" if base else "—"}</div>
      <div class="sub">process / integrity · frozen contract <code>{contract_hash}…</code></div>
      {dim_rows or '<div class="sub">no baseline recorded yet</div>'}
    </div>
    <div class="panel">
      <h2 style="margin-top:0">Scientific state <span class="pill ok">{_esc(sci.get('lifecycle_stage') or '—')}</span></h2>
      <div class="sub">verdict {_esc(sci.get('verdict_status') or '—')} · {_esc(sci.get('counts',{}).get('decisions_needed','—'))} open decision(s)</div>
      <div style="margin-top:10px">{fw_rows or '<div class="sub">—</div>'}</div>
    </div>
  </div>

  <h2>Study-execution trajectory</h2>
  <div class="panel scroll">
    <table><thead><tr><th>Study</th><th>Runs</th><th>Tests</th><th>Verdict</th><th>Conclusion axes</th></tr></thead>
    <tbody>{study_rows or '<tr><td colspan="5">no studies yet</td></tr>'}</tbody></table>
  </div>

  <div class="cols" style="margin-top:16px">
    <div class="panel narr">
      <h2 style="margin-top:0">Explanation</h2>
      <p class="claim">{_esc(narr.get('main_claim') or '—')}</p>
      <p><b>Hypothesis.</b> {_esc(narr.get('hypothesis') or '—')}</p>
      <p><b>Verdict.</b> {_esc(narr.get('verdict_detail') or '—')}</p>
      {('<p><b>Open decisions.</b></p><ul class="dec">' + dec_html + '</ul>') if dec_html else ''}
    </div>
    <div class="panel">
      <h2 style="margin-top:0">Discovery arc</h2>
      <div class="arc">{arc_html or '<div class="sub">—</div>'}</div>
    </div>
  </div>

  <h2>Run-backed evidence</h2>
  <div class="cols">
    <div class="panel">
      <div class="sub" style="margin-bottom:8px">{_esc(chart_obs)} by run/condition — from executed runs</div>
      {chart_svg}
    </div>
    <div class="panel scroll">
      <table><thead><tr><th>Study</th><th>Finding</th><th>Δ / value</th><th>run</th></tr></thead>
      <tbody>{ev_rows or '<tr><td colspan="4">no run-backed findings yet</td></tr>'}</tbody></table>
      {f'<div class="viz-note">Investigator charts: {_esc(viz_names)}' + (' · report.html rendered' if science.get('report_html') else '') + '</div>' if viz_names else ''}
    </div>
  </div>

  <h2>Scientific ambition <span class="amb-badge">{amb_badge}</span> <span class="pill warn">{amb_ms}</span></h2>
  <div class="panel">
    <div class="sub" style="margin-bottom:6px">The raised bar: sophisticated explanation + true multiscale. Scored on model structure, not narrative. <b>Operator-DIRECTED (TRACE-005), not autonomous discovery</b> — the before/after measures a directed improvement, and makes no claim the engine chose multiscale unaided. Amber = current; target noted per dimension.</div>
    {ambition_html}
  </div>

  <h2>Findings routed to the developer / operator side</h2>
  <div class="panel scroll">
    <table><thead><tr><th>Kind</th><th>Record</th></tr></thead>
    <tbody>{findings_rows or '<tr><td colspan="2">none yet</td></tr>'}</tbody></table>
  </div>

  <div class="foot">
    Generated {_esc(data['generated_at'])} from live on-disk state. Reproducible:
    <code>analyze-discovery report &lt;trial_root&gt; --investigation &lt;inv_dir&gt; --html out.html</code>.
    Every number is derived from the trial tree, the investigator workspace, or the evaluator's
    recorded artifacts — none are hand-entered.
  </div>
</div>"""
