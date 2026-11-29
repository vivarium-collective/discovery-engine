"""Investigation tracker — a detailed, local, live analysis platform (not a Claude artifact).

Reconstructs the investigation's full state AND its history over time, read-only, into one
self-contained local HTML file you regenerate to track progress live:

- EVENT STREAM (temporal): every write/skill-trigger (git commit, with the files it wrote and
  the operation inferred from the conventional-commit type), every run (from study.yaml / runs.db),
  every test grading (computed_outcomes._grader.graded_at), and every trial-side event (traces,
  incidents) — merged and ordered in time. This is "when things happened, who did them, what they
  wrote."
- ACCUMULATION: cumulative events by kind over time (how the investigation built up).
- FULL FIELDS: the complete investigation.yaml and every study.yaml, rendered as collapsible trees
  (nothing summarized away).

Filesystem reads are not logged by the OS, so "reads" are shown as the investigation's declared
inputs (datasets / references / expert docs) — what was read IN — stated honestly as such.
"""
from __future__ import annotations

import datetime
import html
import json
import re
import sqlite3
import subprocess
from pathlib import Path

from discovery_engine.trials.report import build_report_data, _svg_bars

try:
    from discovery_engine.study.io import load_yaml as _load_yaml  # type: ignore
except Exception:  # pragma: no cover
    import yaml as _yaml

    def _load_yaml(path):
        p = Path(path)
        return _yaml.safe_load(p.read_text(encoding="utf-8")) if p.exists() else None


# conventional-commit type → the discovery operation / skill it stands for
_OP = {
    "feat(investigation)": ("seed-investigation", "question + frameworks + evidence authored"),
    "feat(model)": ("model-build", "executable model / composite written"),
    "feat(studies)": ("study + run", "studies designed, runs executed, findings graded"),
    "feat(study)": ("study + run", "study designed / run"),
    "docs(report)": ("report", "investigation report + manifest rendered"),
    "docs(incident)": ("incident", "engine-friction incident filed"),
    "chore(stage-0)": ("bootstrap", "workspace scaffold + pinned engine"),
}


def _op_for(subject: str) -> tuple[str, str]:
    for key, val in _OP.items():
        if subject.startswith(key):
            return val
    m = re.match(r"^(\w+)\(([^)]+)\)", subject)
    if m:
        return (f"{m.group(1)}:{m.group(2)}", "")
    return (subject.split(":")[0][:24], "")


_US, _RS = "\x1f", "\x1e"   # field / record separators for robust git parsing


def _commits(repo: Path, *, source: str, kind: str, rev_range: str | None = None,
             pr_in_subject: bool = False, max_count: int | None = None) -> list[dict]:
    """One event per commit, with body + all files. Reused for workspace + engine history."""
    git_dir = repo / ".git"
    if not git_dir.exists():
        return []
    base = ["git", "-C", str(repo), "log", "--no-merges"]
    rng = ([rev_range] if rev_range else []) + (["-n", str(max_count)] if max_count else [])
    try:
        meta = subprocess.run(base + rng + ["--date=iso-strict",
                              f"--pretty=format:%H{_US}%aI{_US}%an{_US}%s{_US}%b{_RS}"],
                              capture_output=True, text=True, timeout=30)
        fstat = subprocess.run(base + rng + ["--numstat", f"--pretty=format:{_RS}%H"],
                               capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return []
    if meta.returncode != 0:
        return []
    # files per hash
    files: dict = {}
    for chunk in fstat.stdout.split(_RS):
        lines = [l for l in chunk.splitlines() if l.strip()]
        if not lines:
            continue
        h = lines[0].strip()
        files[h] = [dict(zip(("add", "del", "path"), p.split("\t")))
                    for p in lines[1:] if len(p.split("\t")) == 3]
    events = []
    for rec in meta.stdout.split(_RS):
        if _US not in rec:
            continue
        parts = rec.strip("\n").split(_US)
        if len(parts) < 4:
            continue
        h, ts, author, subj = parts[0], parts[1], parts[2], parts[3]
        body = parts[4].strip() if len(parts) > 4 else ""
        op, opdesc = _op_for(subj)
        pr = ""
        if pr_in_subject:
            m = re.search(r"#(\d+)", subj)
            pr = f"PR #{m.group(1)}" if m else ""
        events.append({"ts": ts, "kind": kind, "source": source, "actor": author, "op": op,
                       "summary": subj, "detail": opdesc or pr, "body": body,
                       "sha": h[:9], "pr": pr, "files": files.get(h, [])})
    return events


def _git_events(ws: Path) -> list[dict]:
    return _commits(ws, source="investigator", kind="write")


def _engine_events(engine_repo: Path, since: str | None) -> list[dict]:
    """Engine-side commits over a range. ``since`` → ``<since>..origin/main``; else the most
    recent commits on origin/main (capped), so this works on any engine repo without a baseline."""
    rng = f"{since}..origin/main" if since else "origin/main"
    return _commits(engine_repo, source="engine", kind="engine", rev_range=rng,
                    pr_in_subject=True, max_count=None if since else 60)


def _decision_events(inv: dict) -> list[dict]:
    """Campaign decision_log[] + agent_captures[] — present on campaign-driven runs."""
    events = []
    for drec in (inv.get("decision_log") or []):
        d = drec or {}
        events.append({"ts": str(d.get("at") or ""), "kind": "decision", "source": "operator",
                       "actor": d.get("actor") or "engine", "op": d.get("consequence") or "decide",
                       "summary": f"{d.get('consequence','decide')} {d.get('target') or ''}".strip(),
                       "detail": d.get("rationale") or "", "body": json.dumps(d, default=str, indent=2),
                       "files": []})
    for cap in (inv.get("agent_captures") or []):
        c = cap or {}
        events.append({"ts": str(c.get("at") or ""), "kind": "capture", "source": "investigator",
                       "actor": "agent", "op": "capture",
                       "summary": f"proposal {c.get('id','')}: {c.get('outcome','')}",
                       "detail": "", "body": json.dumps(c, default=str, indent=2), "files": []})
    return events


def _run_and_grade_events(inv_dir: Path) -> list[dict]:
    """Run + grading events from each study.yaml (and runs.db timestamps when present)."""
    events = []
    sdir = inv_dir / "studies"
    if not sdir.is_dir():
        return events
    for study in sorted(sdir.glob("*")):
        doc = _load_yaml(study / "study.yaml")
        if not doc:
            continue
        slug = doc.get("name", study.name)
        # run timestamps from runs.db if available
        db = study / "runs.db"
        run_ts = {}
        if db.exists():
            try:
                con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
                for rid, started, completed, status in con.execute(
                        "select run_id, started_at, completed_at, status from runs_meta"):
                    run_ts[rid] = (started, completed, status)
                con.close()
            except sqlite3.Error:
                pass
        # fallback when a run carries no runs.db/own timestamp: the study's grading time, else mtime
        fallback = ""
        for r in (doc.get("runs") or []):
            for co in ((r or {}).get("computed_outcomes") or {}).values():
                if isinstance(co, dict) and co.get("graded_at"):
                    fallback = fallback or co["graded_at"]
        if not fallback and (study / "study.yaml").exists():
            import datetime as _dt
            fallback = _dt.datetime.fromtimestamp(
                (study / "study.yaml").stat().st_mtime, _dt.timezone.utc).isoformat()
        for r in (doc.get("runs") or []):
            r = r or {}
            rid = r.get("run_id") or r.get("name")
            started, completed, status = run_ts.get(rid, (None, None, r.get("status")))
            outs = r.get("outcomes") or {}
            events.append({"ts": completed or started or fallback, "kind": "run",
                           "source": "investigator", "actor": slug, "op": "run",
                           "summary": f"{slug}/{rid} → {status or 'run'}",
                           "detail": ", ".join(f"{k}={v}" for k, v in outs.items()),
                           "body": json.dumps({"spec_id": r.get("spec_id"), "n_steps": r.get("n_steps"),
                                               "variant": r.get("variant"), "outcomes": outs,
                                               "store": r.get("store")}, default=str, indent=2),
                           "files": []})
            # grading events
            for tname, co in (r.get("computed_outcomes") or {}).items():
                if isinstance(co, dict) and "_grader" in co:
                    continue
                if isinstance(co, dict) and "result" in co:
                    g = (r.get("computed_outcomes") or {}).get("_grader") or {}
                    events.append({"ts": g.get("graded_at", ""), "kind": "grade",
                                   "source": "investigator", "actor": slug, "op": "grade",
                                   "summary": f"{slug}: {tname} = {co.get('result')}",
                                   "detail": f"measured {co.get('measured_value')} · by {co.get('evaluated_by')}",
                                   "body": json.dumps(co, default=str, indent=2), "files": []})
    return events


def _trial_events(trial_root: Path) -> list[dict]:
    """Analyst traces + developer incidents (timestamp parsed from content, else mtime)."""
    events = []
    for kind, source, folder in (("trace", "analyst", trial_root / "exchange" / "traces"),
                                 ("incident", "developer", trial_root / "developer" / "issues")):
        if not folder.is_dir():
            continue
        for f in sorted(folder.glob("*.md")):
            txt = f.read_text(encoding="utf-8", errors="ignore")
            head = txt[:2500]
            m = re.search(r"(?:observed_at|date|decided_at|at):\**\s*\"?(\d{4}-\d{2}-\d{2}[T0-9:+-]*)", head)
            ts = m.group(1) if m else datetime.datetime.fromtimestamp(
                f.stat().st_mtime, datetime.timezone.utc).isoformat()
            title = next((ln.lstrip("# ").strip() for ln in head.splitlines() if ln.startswith("#")), f.name)
            events.append({"ts": ts, "kind": kind, "source": source,
                           "actor": "analyst" if kind == "trace" else "developer",
                           "op": kind, "summary": title[:120], "detail": f.name,
                           "body": txt[:4000], "files": []})
    return events


def build_tracker_data(trial_root, investigation_dir, workspace_root=None, *,
                       engine_repo=None, engine_since=None) -> dict:
    """Assemble the full tracker snapshot (events + accumulation + full fields) from live state.

    Folds in BOTH timelines: the investigator workspace (writes/runs/grades/decisions) AND the
    engine side (``engine_repo`` commits over ``engine_since``..origin/main = Agent 1's merged PRs),
    plus the trial's analyst traces + developer incidents — one browsable, source-tagged timeline.
    """
    trial_root = Path(trial_root)
    inv_dir = Path(investigation_dir)
    ws = Path(workspace_root) if workspace_root else _find_ws(inv_dir)
    inv = _load_yaml(inv_dir / "investigation.yaml") or {}

    events = []
    events += _git_events(ws) if ws else []
    events += _run_and_grade_events(inv_dir)
    events += _decision_events(inv)
    events += _trial_events(trial_root)
    if engine_repo:
        events += _engine_events(Path(engine_repo), engine_since)
    for e in events:                       # normalise every ts to a comparable ISO string
        e["ts"] = _norm_ts(e.get("ts"))
        e.setdefault("source", "investigator")
        e.setdefault("body", "")
    events = [e for e in events if e["ts"]]
    events.sort(key=lambda e: e["ts"])

    # accumulation: cumulative count by kind over the ordered events
    kinds = ["write", "engine", "run", "grade", "decision", "incident", "trace"]
    accum, running = [], {k: 0 for k in kinds}
    for e in events:
        running[e["kind"]] = running.get(e["kind"], 0) + 1
        accum.append({"ts": e["ts"], **{k: running.get(k, 0) for k in kinds},
                      "total": sum(running.values())})
    sources = sorted({e["source"] for e in events})
    studies = {}
    visualizations = []
    if (inv_dir / "studies").is_dir():
        for s in sorted((inv_dir / "studies").glob("*")):
            doc = _load_yaml(s / "study.yaml")
            if doc:
                studies[s.name] = doc
            vdir = s / "viz"
            for vf in (sorted(vdir.glob("*.html")) if vdir.is_dir() else []):
                try:
                    content = vf.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    continue
                visualizations.append({
                    "study": s.name, "name": vf.stem, "path": str(vf.resolve()),
                    "verdict": (doc.get("report") or {}).get("verdict") if doc else None,
                    # inline small self-contained viz; link-only if large (e.g. a plotly bundle)
                    "html": content if len(content) <= 400_000 else None})
    report_html = inv_dir / "reports" / "report.html"
    report_html_path = str(report_html.resolve()) if report_html.exists() else None

    # declared inputs = what was read IN (reads aren't OS-logged)
    inputs = (inv.get("inputs") or {})
    reads = {"datasets": inputs.get("datasets") or [], "references": inputs.get("references") or [],
             "expert_docs": inputs.get("expert_docs") or []}

    # overview (migrated dashboard features) — reuse the dashboard's data layer, no duplication
    try:
        overview = build_report_data(trial_root, inv_dir, engine_repo=engine_repo)
    except Exception:  # pragma: no cover - defensive
        overview = {}

    return {
        "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        "trial_root": str(trial_root), "investigation_dir": str(inv_dir),
        "workspace": str(ws) if ws else None, "overview": overview,
        "events": events, "accumulation": accum, "event_kinds": kinds, "sources": sources,
        "investigation": inv, "studies": studies, "reads": reads,
        "visualizations": visualizations, "report_html_path": report_html_path,
        "counts": {"events": len(events), "studies": len(studies),
                   "writes": running.get("write", 0), "engine": running.get("engine", 0),
                   "runs": running.get("run", 0), "grades": running.get("grade", 0),
                   "decisions": running.get("decision", 0)},
    }


def _norm_ts(ts) -> str:
    """Normalise a timestamp to a comparable ISO string. Unix-epoch numbers (runs.db stores
    these) become ISO so they sort correctly against git/trace ISO timestamps."""
    if ts is None:
        return ""
    if isinstance(ts, (int, float)):
        try:
            return datetime.datetime.fromtimestamp(float(ts), datetime.timezone.utc).isoformat()
        except (OverflowError, OSError, ValueError):
            return ""
    s = str(ts).strip()
    if re.fullmatch(r"\d+(\.\d+)?", s):                 # numeric string = epoch seconds
        try:
            return datetime.datetime.fromtimestamp(float(s), datetime.timezone.utc).isoformat()
        except (OverflowError, OSError, ValueError):
            return s
    return s


def _find_ws(inv_dir: Path):
    p = inv_dir.resolve()
    for anc in [p, *p.parents]:
        if (anc / "workspace.yaml").exists():
            return anc
        if (anc.parent / "workspace.yaml").exists():
            return anc.parent
    return None


# ------------------------------------------------------------------ render

def _esc(x):
    return html.escape(str(x), quote=True)


def _field_tree(obj, depth=0) -> str:
    """Recursively render any YAML value as collapsible HTML (nothing summarized away)."""
    if isinstance(obj, dict):
        if not obj:
            return '<span class="empty">{}</span>'
        rows = ""
        for k, v in obj.items():
            leaf = not isinstance(v, (dict, list)) or (isinstance(v, (dict, list)) and not v)
            if leaf:
                rows += f'<div class="kv"><span class="k">{_esc(k)}</span><span class="v">{_esc(v)}</span></div>'
            else:
                rows += (f'<details class="node"{" open" if depth < 1 else ""}>'
                         f'<summary><span class="k">{_esc(k)}</span> '
                         f'<span class="meta">{_kind(v)}</span></summary>'
                         f'<div class="child">{_field_tree(v, depth+1)}</div></details>')
        return rows
    if isinstance(obj, list):
        if not obj:
            return '<span class="empty">[]</span>'
        out = ""
        for i, v in enumerate(obj):
            if isinstance(v, (dict, list)) and v:
                label = (v.get("id") or v.get("name") or v.get("summary") or f"[{i}]") if isinstance(v, dict) else f"[{i}]"
                out += (f'<details class="node"{" open" if depth < 1 else ""}><summary>'
                        f'<span class="idx">{_esc(str(label)[:80])}</span> <span class="meta">{_kind(v)}</span>'
                        f'</summary><div class="child">{_field_tree(v, depth+1)}</div></details>')
            else:
                out += f'<div class="kv"><span class="k">[{i}]</span><span class="v">{_esc(v)}</span></div>'
        return out
    return f'<span class="v">{_esc(obj)}</span>'


def _kind(v) -> str:
    if isinstance(v, dict):
        return f"{{{len(v)}}}"
    if isinstance(v, list):
        return f"[{len(v)}]"
    return ""


def _accum_svg(accum: list, kinds: list) -> str:
    if len(accum) < 2:
        return '<div class="empty">not enough events yet</div>'
    colors = {"write": "var(--c-write)", "engine": "var(--c-eng)", "run": "var(--c-run)",
              "grade": "var(--c-grade)", "decision": "var(--c-dec)", "incident": "var(--c-inc)",
              "trace": "var(--c-trace)"}
    w, h, pad = 820, 220, 30
    n = len(accum)
    maxv = max(a["total"] for a in accum) or 1
    def x(i): return pad + (w - 2 * pad) * (i / (n - 1))
    def y(v): return h - pad - (h - 2 * pad) * (v / maxv)
    parts = [f'<svg viewBox="0 0 {w} {h}" width="100%" style="max-width:100%">']
    # total line (stepped)
    pts = " ".join(f"{x(i):.1f},{y(a['total']):.1f}" for i, a in enumerate(accum))
    parts.append(f'<polyline points="{pts}" fill="none" stroke="var(--fg)" stroke-width="2"/>')
    for k in kinds:
        kpts = " ".join(f"{x(i):.1f},{y(a.get(k,0)):.1f}" for i, a in enumerate(accum))
        col = colors.get(k, "var(--muted)")
        parts.append(f'<polyline points="{kpts}" fill="none" stroke="{col}" '
                     f'stroke-width="1.5" opacity="0.85"/>')
    parts.append(f'<text x="{pad}" y="{h-8}" font-size="10" fill="var(--muted)">{_esc(accum[0]["ts"][:16])}</text>')
    parts.append(f'<text x="{w-pad}" y="{h-8}" font-size="10" text-anchor="end" fill="var(--muted)">{_esc(accum[-1]["ts"][:16])}</text>')
    parts.append(f'<text x="{pad}" y="{pad-10}" font-size="11" fill="var(--fg)">cumulative events: {maxv}</text>')
    parts.append("</svg>")
    legend = " ".join(f'<span class="lg" style="color:{colors.get(k)}">● {k}</span>' for k in kinds)
    return "".join(parts) + f'<div class="legend">{legend} <span class="lg" style="color:var(--fg)">● total</span></div>'


def _ov_bars(dims: dict, *, target: bool = False, amber: bool = False) -> str:
    out = ""
    for name, dv in (dims or {}).items():
        val = dv.get("value", 0) if isinstance(dv, dict) else dv
        basis = dv.get("basis", "") if isinstance(dv, dict) else ""
        tgt = f" · target {dv['target']:.2f}" if target and isinstance(dv, dict) and dv.get("target") else ""
        cls = "ovfill amber" if amber else "ovfill"
        try:
            pct = f"{float(val) * 100:.0f}%"
        except (TypeError, ValueError):
            pct = "0%"
        out += (f'<div class="ovrow"><div class="ovlab">{_esc(name)}</div>'
                f'<div class="ovtrack"><div class="{cls}" style="width:{pct}"></div></div>'
                f'<div class="ovval">{_esc(f"{float(val):.2f}" if isinstance(val,(int,float)) else val)}</div></div>'
                f'<div class="ovbasis">{_esc(basis)}{_esc(tgt)}</div>')
    return out


def _phase_strip(phases: list) -> str:
    out = ""
    for p in phases or []:
        out += (f'<div class="pcell {_esc(p.get("state",""))}"><div class="pnum">{_esc(p.get("num"))}</div>'
                f'<div class="pname">{_esc(p.get("name"))}</div>'
                f'<div class="pstate">{_esc(p.get("state"))}</div></div>')
    return out


def _frameworks(sci: dict) -> str:
    out = ""
    refuted = set(sci.get("refuted_frameworks") or [])
    for f in (sci.get("competing_frameworks") or []):
        ref = f.get("name") in refuted
        tag = "refuted by data" if ref else _esc(f.get("relation") or "")
        out += (f'<div class="fw{" ref" if ref else ""}"><span class="fwn">{_esc(f.get("name"))}</span>'
                f'<span class="fwr">{tag}</span></div>')
    return out


def _arc(science: dict) -> str:
    out = ""
    for a in (science.get("arc") or []):
        vcls = "ok" if a.get("verdict") == "passed" else "warn"
        nxt = f'<div class="arcx">↳ {_esc(a.get("remaining"))}</div>' if a.get("remaining") else ""
        out += (f'<div class="arcs"><div class="arch"><span class="mono">{_esc(a.get("slug"))}</span>'
                f'<span class="pill {vcls}">{_esc(a.get("verdict") or "—")}</span></div>'
                f'<div class="arcc">{_esc(a.get("claim") or a.get("question") or "")}</div>{nxt}</div>')
    return out


def render_tracker_html(data: dict, *, refresh_seconds: int = 0) -> str:
    ev_cards = ""
    for e in reversed(data["events"]):   # newest first
        files_html = ("<div class='files'>" + "".join(
            f"<span class='file'>{_esc(f['path'])} <i>+{_esc(f.get('add','?'))}/-{_esc(f.get('del','?'))}</i></span>"
            for f in (e.get("files") or [])) + "</div>") if e.get("files") else ""
        body_html = f"<pre class='body'>{_esc(e['body'])}</pre>" if e.get("body") else ""
        detail_html = f"<div class='ed'>{_esc(e['detail'])}</div>" if e.get("detail") else ""
        sha = f" <span class='sha'>{_esc(e.get('sha',''))}</span>" if e.get("sha") else ""
        exp = detail_html + files_html + body_html
        ev_cards += (
            f"<details class='ev' data-source='{_esc(e['source'])}' data-kind='{_esc(e['kind'])}'>"
            f"<summary><span class='dot {_esc(e['source'])}'></span>"
            f"<span class='etime'>{_esc(e['ts'][:19].replace('T',' '))}</span>"
            f"<span class='src {_esc(e['source'])}'>{_esc(e['source'])}</span>"
            f"<span class='tag {_esc(e['kind'])}'>{_esc(e['op'])}</span>"
            f"<span class='esum'>{_esc(e['summary'])}{sha}</span></summary>"
            f"<div class='exp'>{exp or '<span class=\"empty\">(no further detail)</span>'}</div>"
            f"</details>")
    src_btns = "".join(f'<button data-g="source" data-v="{_esc(s)}">{_esc(s)}</button>'
                       for s in data.get("sources", []))

    # --- overview (migrated dashboard features) ---
    ov = data.get("overview") or {}
    ovt = ov.get("trial") or {}
    base = ov.get("baseline_evaluation") or {}
    amb = ov.get("ambition") or {}
    sci = ov.get("scientific_state") or {}
    sdata = ov.get("science") or {}
    roll = ((ov.get("study_trajectory") or {}).get("rollup")) or {}
    base_total = f"{base.get('total'):.3f}" if base.get("total") is not None else "—"
    amb_total = f"{amb.get('total'):.2f}" if amb.get("total") is not None else "—"
    amb_status = _esc(amb.get("status") or "—")
    phase_html = _phase_strip(ov.get("phases") or [])
    base_bars = _ov_bars(base.get("dimensions") or {})
    amb_bars = _ov_bars(amb.get("dimensions") or {}, target=True, amber=True)
    amb_gap = "".join(f'<div class="gapmv">→ {_esc(g)}</div>' for g in (amb.get("gap") or []))
    fw_html = _frameworks(sci)
    arc_html = _arc(sdata)
    chart_svg = _svg_bars(sdata.get("chart") or [])
    chart_obs = sdata.get("chart_observable") or "observable"
    prov_ok = ovt.get("provenance_ok")

    # --- study visualizations (embedded inline) ---
    viz_cards = ""
    for v in (data.get("visualizations") or []):
        vcls = "ok" if v.get("verdict") == "passed" else "warn"
        verdict = f'<span class="pill {vcls}">{_esc(v.get("verdict"))}</span>' if v.get("verdict") else ""
        link = f'<a class="vizlink" href="file://{_esc(v["path"])}" target="_blank">open ↗</a>'
        if v.get("html"):
            frame = f'<iframe class="vizframe" loading="lazy" srcdoc="{html.escape(v["html"], quote=True)}"></iframe>'
        else:
            frame = '<div class="sub" style="padding:16px">large visualization — use “open ↗”</div>'
        viz_cards += (f'<div class="vizcard"><div class="vizhead">'
                      f'<span class="mono">{_esc(v["study"])}</span>{verdict}{link}</div>{frame}</div>')
    report_link = (f'<a class="vizlink" href="file://{_esc(data["report_html_path"])}" '
                   f'target="_blank">open full investigation report ↗</a>'
                   if data.get("report_html_path") else "")

    reads = data["reads"]
    reads_html = ""
    for cat, items in reads.items():
        if items:
            names = ", ".join(_esc((it.get("name") or it.get("path")) if isinstance(it, dict) else it)
                              for it in items)
            reads_html += f"<div class='kv'><span class='k'>{_esc(cat)}</span><span class='v'>{names}</span></div>"

    studies_html = ""
    for slug, doc in data["studies"].items():
        studies_html += (f"<details class='study'><summary><b>{_esc(slug)}</b> "
                         f"<span class='meta'>{_esc((doc.get('report') or {}).get('verdict') or doc.get('status') or '')}</span>"
                         f"</summary><div class='tree'>{_field_tree(doc)}</div></details>")

    c = data["counts"]
    refresh = f'<meta http-equiv="refresh" content="{refresh_seconds}">' if refresh_seconds else ""
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">{refresh}
<title>Investigation Tracker — {_esc((data['investigation'].get('name') or 'investigation'))}</title>
<style>
  :root {{ --bg:#0e1216; --panel:#161c23; --panel2:#1b222b; --fg:#e8eef4; --muted:#8c9bab;
    --line:#2a333d; --accent:#5bb5ac; --c-write:#6ba9ff; --c-eng:#4fc4d6; --c-run:#59c08a;
    --c-grade:#d6a84a; --c-dec:#d57fb8; --c-inc:#e2795f; --c-trace:#9a86e8;
    --mono:ui-monospace,Menlo,Consolas,monospace; --sans:Inter,system-ui,sans-serif; }}
  @media (prefers-color-scheme:light){{ :root{{ --bg:#f5f7f9; --panel:#fff; --panel2:#eef2f6;
    --fg:#17202a; --muted:#5a6775; --line:#dde3ea; }} }}
  *{{box-sizing:border-box}} body{{margin:0;background:var(--bg);color:var(--fg);font-family:var(--sans);
    font-size:14px;line-height:1.5;font-variant-numeric:tabular-nums}}
  .wrap{{max-width:1180px;margin:0 auto;padding:22px 18px 60px}}
  h1{{font-size:1.4rem;margin:0}} h2{{font-size:1rem;margin:26px 0 10px;color:var(--accent)}}
  .sub{{color:var(--muted);font-size:.85rem;margin-top:3px}}
  .kpis{{display:flex;flex-wrap:wrap;gap:10px;margin:14px 0}}
  .kpi{{background:var(--panel);border:1px solid var(--line);border-radius:9px;padding:9px 14px}}
  .kpi b{{font-size:1.4rem;display:block}} .kpi span{{font-size:.72rem;color:var(--muted)}}
  .panel{{background:var(--panel);border:1px solid var(--line);border-radius:11px;padding:14px;overflow-x:auto}}
  .legend{{font-size:.72rem;margin-top:6px}} .lg{{margin-right:12px}}
  table{{width:100%;border-collapse:collapse;font-size:.82rem}}
  td{{padding:7px 9px;border-bottom:1px solid var(--line);vertical-align:top}}
  .ts{{font-family:var(--mono);font-size:.74rem;color:var(--muted);white-space:nowrap}}
  .actor{{color:var(--muted);white-space:nowrap;font-size:.78rem}}
  .tag{{font-size:.68rem;font-weight:700;padding:2px 8px;border-radius:5px;white-space:nowrap;text-transform:uppercase;letter-spacing:.03em}}
  .tag.write{{background:color-mix(in srgb,var(--c-write) 22%,transparent);color:var(--c-write)}}
  .tag.run{{background:color-mix(in srgb,var(--c-run) 22%,transparent);color:var(--c-run)}}
  .tag.grade{{background:color-mix(in srgb,var(--c-grade) 22%,transparent);color:var(--c-grade)}}
  .tag.incident{{background:color-mix(in srgb,var(--c-inc) 22%,transparent);color:var(--c-inc)}}
  .tag.trace{{background:color-mix(in srgb,var(--c-trace) 22%,transparent);color:var(--c-trace)}}
  .summ{{min-width:0}} .ed{{color:var(--muted);font-size:.76rem;margin-top:2px}}
  .files{{margin-top:4px;display:flex;flex-wrap:wrap;gap:4px}}
  .file{{font-family:var(--mono);font-size:.68rem;background:var(--panel2);padding:1px 6px;border-radius:4px;color:var(--muted)}}
  .file i{{color:var(--c-run);font-style:normal}}
  .filter{{margin:8px 0}} .filter button{{background:var(--panel);color:var(--muted);border:1px solid var(--line);
    border-radius:6px;padding:4px 10px;font-size:.74rem;cursor:pointer;margin-right:5px}}
  .filter button.on{{color:var(--fg);border-color:var(--accent)}}
  details.study,details.node{{border-left:2px solid var(--line);margin:4px 0 4px 2px;padding-left:10px}}
  details.study>summary,details.node>summary{{cursor:pointer;padding:3px 0}}
  summary::-webkit-details-marker{{color:var(--muted)}}
  .tree,.child{{font-size:.8rem}} .kv{{display:flex;gap:10px;padding:2px 0;border-bottom:1px dotted var(--line)}}
  .k{{color:var(--accent);font-family:var(--mono);font-size:.76rem;min-width:150px;flex:0 0 auto}}
  .v{{color:var(--fg);white-space:pre-wrap;word-break:break-word;min-width:0}}
  .idx{{color:var(--fg);font-weight:600}} .meta{{color:var(--muted);font-size:.72rem}}
  .empty{{color:var(--muted);font-style:italic}}
  .foot{{color:var(--muted);font-size:.72rem;margin-top:30px;border-top:1px solid var(--line);padding-top:12px}}
  code{{font-family:var(--mono);background:var(--panel2);padding:1px 5px;border-radius:4px}}
  /* timeline */
  .filters{{display:flex;flex-wrap:wrap;gap:16px;margin:10px 0}}
  .fgroup{{display:flex;flex-wrap:wrap;gap:5px;align-items:center}}
  .flabel{{font-size:.68rem;text-transform:uppercase;letter-spacing:.06em;color:var(--muted);margin-right:3px}}
  .filters button{{background:var(--panel);color:var(--muted);border:1px solid var(--line);
    border-radius:6px;padding:3px 10px;font-size:.73rem;cursor:pointer}}
  .filters button.on{{color:var(--fg);border-color:var(--accent);background:var(--panel2)}}
  .timeline{{padding:4px 0}}
  details.ev{{border-left:2px solid var(--line);margin:0 0 1px;padding:0}}
  details.ev>summary{{display:flex;gap:9px;align-items:center;cursor:pointer;padding:7px 12px;
    list-style:none;border-bottom:1px solid var(--line)}}
  details.ev>summary::-webkit-details-marker{{display:none}}
  details.ev[open]{{background:var(--panel2);border-left-color:var(--accent)}}
  .dot{{width:8px;height:8px;border-radius:50%;flex:0 0 auto;background:var(--muted)}}
  .dot.investigator{{background:var(--c-write)}} .dot.engine{{background:var(--c-eng)}}
  .dot.analyst{{background:var(--c-trace)}} .dot.developer{{background:var(--c-inc)}}
  .dot.operator{{background:var(--c-dec)}}
  .etime{{font-family:var(--mono);font-size:.72rem;color:var(--muted);white-space:nowrap;flex:0 0 auto}}
  .src{{font-size:.62rem;text-transform:uppercase;letter-spacing:.04em;font-weight:700;
    padding:1px 6px;border-radius:4px;flex:0 0 auto}}
  .src.investigator{{color:var(--c-write);background:color-mix(in srgb,var(--c-write) 16%,transparent)}}
  .src.engine{{color:var(--c-eng);background:color-mix(in srgb,var(--c-eng) 16%,transparent)}}
  .src.analyst{{color:var(--c-trace);background:color-mix(in srgb,var(--c-trace) 16%,transparent)}}
  .src.developer{{color:var(--c-inc);background:color-mix(in srgb,var(--c-inc) 16%,transparent)}}
  .src.operator{{color:var(--c-dec);background:color-mix(in srgb,var(--c-dec) 16%,transparent)}}
  .esum{{flex:1 1 auto;min-width:0;font-size:.84rem;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}}
  details.ev[open] .esum{{white-space:normal}}
  .sha{{font-family:var(--mono);font-size:.68rem;color:var(--muted)}}
  .exp{{padding:10px 14px 14px 29px}}
  .body{{font-family:var(--mono);font-size:.72rem;white-space:pre-wrap;word-break:break-word;
    background:var(--bg);border:1px solid var(--line);border-radius:6px;padding:10px;margin:6px 0 0;max-height:360px;overflow:auto}}
  /* overview (migrated dashboard) */
  .kpi.hl b{{color:var(--accent)}} .kpi.hl{{border-color:var(--accent)}}
  h3{{font-size:.9rem;margin:0 0 10px}} h3 .meta{{font-weight:400}} .meta.amber{{color:var(--c-grade)}}
  .cols2{{display:grid;grid-template-columns:1fr 1fr;gap:14px;margin:0 0 14px}}
  @media (max-width:760px){{.cols2{{grid-template-columns:1fr}}}}
  .pstrip{{display:grid;grid-template-columns:repeat(auto-fit,minmax(120px,1fr));gap:8px;margin-bottom:18px}}
  .pcell{{background:var(--panel);border:1px solid var(--line);border-left:3px solid var(--line);
    border-radius:9px;padding:9px 11px}}
  .pcell.done{{border-left-color:var(--c-run)}} .pcell.active{{border-left-color:var(--accent)}}
  .pnum{{font-size:.66rem;color:var(--muted)}} .pname{{font-weight:600;font-size:.84rem;margin:1px 0}}
  .pstate{{font-size:.64rem;text-transform:uppercase;letter-spacing:.05em;color:var(--muted)}}
  .pcell.done .pstate{{color:var(--c-run)}} .pcell.active .pstate{{color:var(--accent)}}
  .ovrow{{display:grid;grid-template-columns:150px 1fr 42px;gap:9px;align-items:center;margin-top:9px}}
  .ovlab{{font-size:.8rem}} .ovtrack{{height:7px;background:var(--line);border-radius:999px;overflow:hidden}}
  .ovfill{{height:100%;background:var(--accent);border-radius:999px}} .ovfill.amber{{background:var(--c-grade)}}
  .ovval{{font-family:var(--mono);font-size:.78rem;text-align:right}}
  .ovbasis{{font-size:.68rem;color:var(--muted);margin-top:1px}}
  .gapmv{{font-size:.76rem;background:color-mix(in srgb,var(--accent) 9%,transparent);
    border-left:3px solid var(--accent);padding:7px 10px;border-radius:0 7px 7px 0;margin-top:9px}}
  .claim{{font-size:.92rem;font-weight:600;margin-bottom:8px}}
  .fw{{display:flex;justify-content:space-between;gap:10px;padding:6px 0;border-bottom:1px solid var(--line);font-size:.82rem}}
  .fwr{{color:var(--muted);font-size:.74rem;white-space:nowrap}}
  .fw.ref .fwn{{text-decoration:line-through;color:var(--muted)}} .fw.ref .fwr{{color:var(--c-inc);font-weight:600}}
  .arc2{{display:grid;gap:10px}} .arcs{{border-left:3px solid var(--accent);padding:2px 0 2px 11px}}
  .arch{{display:flex;gap:8px;align-items:center}} .arcc{{font-size:.84rem;margin-top:3px}}
  .arcx{{font-size:.74rem;color:var(--muted);margin-top:2px}}
  .pill{{display:inline-block;padding:1px 8px;border-radius:999px;font-size:.7rem;font-weight:600}}
  .pill.ok{{background:color-mix(in srgb,var(--c-run) 20%,transparent);color:var(--c-run)}}
  .pill.warn{{background:color-mix(in srgb,var(--c-grade) 22%,transparent);color:var(--c-grade)}}
  .vizgrid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:12px;margin-bottom:18px}}
  .vizcard{{background:var(--panel);border:1px solid var(--line);border-radius:11px;overflow:hidden}}
  .vizhead{{display:flex;gap:9px;align-items:center;padding:8px 12px;border-bottom:1px solid var(--line)}}
  .vizhead .mono{{flex:1 1 auto;min-width:0;overflow:hidden;text-overflow:ellipsis}}
  .vizframe{{width:100%;height:300px;border:0;background:#fff}}
  .vizlink{{color:var(--accent);text-decoration:none;font-size:.76rem;white-space:nowrap}}
  .vizlink:hover{{text-decoration:underline}}
</style></head><body><div class="wrap">
  <h1>Investigation Tracker — {_esc(data['investigation'].get('title') or data['investigation'].get('name') or '')}</h1>
  <div class="sub">{_esc(data['investigation'].get('question') or '')}</div>
  <div class="sub">live local analysis · {_esc(data['workspace'] or '')}</div>
  <div class="kpis">
    <div class="kpi hl"><b>{base_total}</b><span>baseline integrity (pi-1.0)</span></div>
    <div class="kpi hl"><b>{amb_total}</b><span>ambition ({amb_status[:22]})</span></div>
    <div class="kpi"><b>{c['studies']}</b><span>studies</span></div>
    <div class="kpi"><b>{c['runs']}</b><span>runs</span></div>
    <div class="kpi"><b>{c['grades']}</b><span>gradings</span></div>
    <div class="kpi"><b>{c['engine']}</b><span>engine commits</span></div>
    <div class="kpi"><b>{c['events']}</b><span>total events</span></div>
  </div>

  <h2>Trial phases</h2>
  <div class="pstrip">{phase_html or '<span class="empty">—</span>'}</div>

  <div class="cols2">
    <div class="panel"><h3>Baseline integrity <span class="meta">pi-1.0 · {base_total}</span></h3>
      {base_bars or '<span class="empty">no baseline recorded</span>'}</div>
    <div class="panel"><h3>Scientific ambition <span class="meta amber">{amb_total} · {amb_status}</span></h3>
      {amb_bars}{amb_gap}</div>
  </div>

  <div class="cols2">
    <div class="panel"><h3>Explanation / frameworks <span class="meta">{_esc(sci.get('lifecycle_stage') or '')}</span></h3>
      <div class="claim">{_esc((sdata.get('narrative') or {}).get('main_claim') or '')}</div>{fw_html}</div>
    <div class="panel"><h3>Discovery arc</h3><div class="arc2">{arc_html or '<span class="empty">—</span>'}</div></div>
  </div>

  <h2>Run-backed evidence <span class="meta">{_esc(chart_obs)} by run/condition</span></h2>
  <div class="panel">{chart_svg}</div>

  <h2>Study visualizations <span class="meta">{report_link}</span></h2>
  <div class="vizgrid">{viz_cards or '<span class="empty">no study visualizations found</span>'}</div>

  <h2>Accumulation over time</h2>
  <div class="panel">{_accum_svg(data['accumulation'], data['event_kinds'])}</div>

  <h2>Event timeline — click any event to dig into its full detail</h2>
  <div class="filters">
    <div class="fgroup"><span class="flabel">source</span>
      <button data-g="source" data-v="all" class="on">all</button>{src_btns}</div>
    <div class="fgroup"><span class="flabel">kind</span>
      <button data-g="kind" data-v="all" class="on">all</button>
      <button data-g="kind" data-v="write">writes</button>
      <button data-g="kind" data-v="engine">engine</button>
      <button data-g="kind" data-v="run">runs</button>
      <button data-g="kind" data-v="grade">gradings</button>
      <button data-g="kind" data-v="decision">decisions</button>
      <button data-g="kind" data-v="incident">incidents</button>
      <button data-g="kind" data-v="trace">traces</button></div>
  </div>
  <div class="panel timeline" id="events">{ev_cards}</div>

  <h2>Inputs read in <span class="meta">(declared provenance — OS does not log file reads)</span></h2>
  <div class="panel">{reads_html or '<span class="empty">none declared</span>'}</div>

  <h2>Investigation — all fields</h2>
  <div class="panel tree">{_field_tree(data['investigation'])}</div>

  <h2>Studies — all fields ({c['studies']})</h2>
  <div class="panel">{studies_html or '<span class="empty">none yet</span>'}</div>

  <div class="foot">Generated {_esc(data['generated_at'])} from live on-disk state.
    Regenerate: <code>analyze-discovery tracker &lt;trial_root&gt; --investigation &lt;inv_dir&gt; --out tracker.html</code>.
    Every row derives from git history, study.yaml / runs.db, or the trial's traces/incidents.</div>
</div>
<script>
  const active = {{source: 'all', kind: 'all'}};
  document.querySelectorAll('.filters button').forEach(b => b.onclick = () => {{
    const g = b.dataset.g;
    active[g] = b.dataset.v;
    document.querySelectorAll('.filters button[data-g="' + g + '"]').forEach(x => x.classList.remove('on'));
    b.classList.add('on');
    document.querySelectorAll('#events .ev').forEach(ev => {{
      const okS = active.source === 'all' || ev.dataset.source === active.source;
      const okK = active.kind === 'all' || ev.dataset.kind === active.kind;
      ev.style.display = (okS && okK) ? '' : 'none';
    }});
  }});
</script></body></html>"""
