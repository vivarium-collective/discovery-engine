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
    from discovery_engine.trials._safe_yaml import load_yaml as _load_yaml  # type: ignore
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


def _b(x) -> str:
    return f"<b>{_esc(x)}</b>"


def _lead_prose(inv: dict, sci: dict, sdata: dict, roll: dict, amb: dict, base: dict) -> str:
    """A derived abstract paragraph — entirely from the recorded fields, no hand-written content."""
    q = inv.get("question")
    claim = (sdata.get("narrative") or {}).get("main_claim") or inv.get("hypothesis")
    verdict = sci.get("verdict_status") or inv.get("status")
    ns, nr = roll.get("n_studies"), roll.get("n_runs")
    tp, tt = roll.get("tests_passed"), roll.get("n_tests")
    nf = roll.get("findings_run_linked")
    fw = sci.get("competing_frameworks") or []
    refuted = sci.get("refuted_frameworks") or []
    at, ast_, bt = amb.get("total"), amb.get("status"), base.get("total")
    bits = []
    if ns and nr:
        graded = f" — every one of {_b(f'{tp}/{tt}')} pre-registered tests graded by code, not by hand —" if tt else ""
        lead = f"Across {_b(str(ns))} discriminating studies and {_b(str(nr))} executed runs{graded}"
        if claim:
            lead += f" it makes the case that {_esc(claim)}"
        bits.append(lead + ".")
    if fw:
        rstr = (f" — {', '.join(_esc(r) for r in refuted)} refuted outright by the measured data"
                if refuted else "")
        bits.append(f"Of {_b(str(len(fw)))} competing explanations weighed, "
                    f"{_b(str(len(refuted)))} fell to the evidence{rstr}.")
    tail = []
    if verdict:
        tail.append(f"the verdict stands at {_b(verdict)}")
    if nf:
        tail.append(f"resting on {_b(str(nf))} run-linked findings")
    if tail:
        bits.append(f"Today {', '.join(tail)}.")
    if at is not None:
        amb_sentence = f"The model matured from a single-scale sketch toward a {_esc(ast_)} system, lifting scientific ambition to {_b(f'{at:.2f}')}"
        if bt is not None:
            amb_sentence += f", while process integrity held at {_b(f'{bt:.3f}')}"
        bits.append(amb_sentence + ".")
    return " ".join(bits)


def _chapters(sdata: dict, visualizations: list) -> str:
    """The studies as a narrative sequence, each with its visualization set inline as a figure."""
    viz_by = {}
    for v in visualizations or []:
        viz_by.setdefault(v["study"], v)
    out = ""
    for i, a in enumerate(sdata.get("arc") or [], 1):
        slug = a.get("slug")
        verdict = a.get("verdict")
        vcls = "pass" if verdict == "passed" else "hold"
        claim = a.get("claim") or a.get("question") or ""
        remaining = a.get("remaining")
        v = viz_by.get(slug)
        if v and v.get("html"):
            fig = (f'<figure class="chap-fig"><iframe class="vizframe" loading="lazy" '
                   f'srcdoc="{html.escape(v["html"], quote=True)}"></iframe>'
                   f'<figcaption><a href="file://{_esc(v["path"])}" target="_blank">{_esc(v["name"])} ↗</a></figcaption></figure>')
        elif v:
            fig = f'<figure class="chap-fig"><a class="vizlink" href="file://{_esc(v["path"])}" target="_blank">open {_esc(v["name"])} ↗</a></figure>'
        else:
            fig = ""
        openq = f'<p class="chap-open"><span>opened</span> {_esc(remaining)}</p>' if remaining else ""
        out += (f'<section class="chapter"><div class="chap-mark"><span class="chap-n">{i:02d}</span>'
                f'<span class="chap-rule"></span></div>'
                f'<div class="chap-body"><div class="chap-head"><span class="chap-slug">{_esc(slug)}</span>'
                f'<span class="verd {vcls}">{_esc(verdict or "—")}</span></div>'
                f'<p class="chap-claim">{_esc(claim)}</p>{openq}</div>{fig}</section>')
    return out


def _timeline_viz(events: list, sources: list) -> tuple[str, str]:
    """A horizontal swimlane timeline: time left→right, events as clickable markers per source.
    Returns (viz_html, detail_store_html) — clicking a marker reveals that event's detail."""
    def ep(ts):
        try:
            return datetime.datetime.fromisoformat(str(ts).replace("Z", "+00:00")).timestamp()
        except Exception:
            return None
    pts = [(i, e, ep(e["ts"])) for i, e in enumerate(events)]
    eps = [x for _, _, x in pts if x is not None]
    if not eps:
        return ('<p class="empty">no timed events</p>', "")
    t0, t1 = min(eps), max(eps)
    span = (t1 - t0) or 1
    src = sources or sorted({e["source"] for e in events})
    lanes: dict = {s: [] for s in src}
    store = []
    for i, e, x in pts:
        if x is None:
            continue
        left = 1 + (x - t0) / span * 98   # inset so the first/last markers aren't clipped at the edges
        files = "".join(
            f"<span class='file'>{_esc(f['path'])} <i>+{_esc(f.get('add','?'))}/-{_esc(f.get('del','?'))}</i></span>"
            for f in (e.get("files") or []))
        body = f"<pre class='body'>{_esc(e['body'])}</pre>" if e.get("body") else ""
        det = ((f"<div class='ed'>{_esc(e.get('detail'))}</div>" if e.get("detail") else "")
               + (f"<div class='files'>{files}</div>" if files else "") + body)
        lanes.setdefault(e["source"], []).append(
            f"<button class='mk' data-ev='{i}' data-source='{_esc(e['source'])}' data-kind='{_esc(e['kind'])}' "
            f"style='left:{left:.2f}%;top:{5 + (i % 3) * 6}px' "
            f"title='{_esc(e['ts'][:16].replace('T',' '))} · {_esc(e['op'])} · {_esc(e['summary'][:90])}'></button>")
        store.append(
            f"<div data-det='{i}'><div class='dethead'><span class='src {_esc(e['source'])}'>{_esc(e['source'])}</span>"
            f"<span class='tag {_esc(e['kind'])}'>{_esc(e['op'])}</span>"
            f"<span class='etime'>{_esc(e['ts'][:19].replace('T',' '))}</span>"
            + (f"<span class='sha'>{_esc(e.get('sha'))}</span>" if e.get("sha") else "")
            + f"</div><div class='detsum'>{_esc(e['summary'])}</div>"
            f"<div class='exp'>{det or '<span class=\"empty\">(no further detail recorded)</span>'}</div></div>")

    # cumulative metrics over time, sharing the swimlanes' x-axis (each line scaled to its own total
    # so every metric's step pattern is visible against the events that drove it)
    order_pts = sorted(((x, e) for _, e, x in pts if x is not None), key=lambda z: z[0])
    cc = {"events": 0, "runs": 0, "grades": 0, "engine": 0}
    ser: dict = {k: [] for k in cc}
    for x, e in order_pts:
        px = 1 + (x - t0) / span * 98
        cc["events"] += 1
        if e.get("kind") == "run":
            cc["runs"] += 1
        if e.get("kind") == "grade":
            cc["grades"] += 1
        if e.get("kind") == "engine":
            cc["engine"] += 1
        for k in cc:
            ser[k].append((px, cc[k]))
    H = 42
    # metric colours chosen distinct from the source-marker colours above, so the lines aren't confused
    # with the swimlane dots. order = draw order (events first / underneath).
    _mc = {"events": "var(--fg)", "runs": "#1f9e6b", "grades": "#e0912b", "engine": "#2f6fe0"}
    _mlabel = {"events": "events", "runs": "runs", "grades": "gradings", "engine": "engine commits"}

    def _poly(pp, color, mx):
        d = " ".join(f"{px:.2f},{H - (v / max(mx, 1)) * H:.2f}" for px, v in pp)
        return (f"<polyline points='{d}' fill='none' stroke='{color}' stroke-width='1.6' "
                f"vector-effect='non-scaling-stroke'/>")
    msvg = (f"<svg class='mchart' viewBox='0 0 100 {H}' preserveAspectRatio='none'>"
            + "".join(_poly(ser[k], _mc[k], cc[k]) for k in ("events", "runs", "grades", "engine")) + "</svg>")
    mleg = "".join(f"<span class='mi'><i style='background:{_mc[k]}'></i>{_mlabel[k]} ({cc[k]})</span>"
                   for k in ("events", "runs", "grades", "engine"))
    metric_row = (f"<div class='lane metricrow'><div class='lanelab'>metrics</div>"
                  f"<div class='lanetrack mtrack'>{msvg}</div></div>"
                  f"<div class='lane mlegrow'><div class='lanelab'></div>"
                  f"<div class='mleg'><b>Metrics over time</b> — cumulative, each line scaled to its own "
                  f"total: {mleg}</div></div>")

    def lab(t):
        return datetime.datetime.fromtimestamp(t, datetime.timezone.utc).strftime("%b %d %H:%M")
    ticks = "".join(f"<span class='tick' style='left:{1 + (tt - t0) / span * 98:.1f}%'>{lab(tt)}</span>"
                    for tt in (t0, t0 + span * 0.25, t0 + span * 0.5, t0 + span * 0.75, t1))
    lane_html = "".join(
        f"<div class='lane'><div class='lanelab src {s}'>{_esc(s)}</div>"
        f"<div class='lanetrack'>{''.join(lanes.get(s, []))}</div></div>" for s in src)
    viz = (f"<div class='tlviz'>{lane_html}{metric_row}<div class='lane axis'><div class='lanelab'></div>"
           f"<div class='axistrack'>{ticks}</div></div></div>")
    return viz, "".join(store)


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
            f"<span class='esum'>{_esc(e['summary'])}{sha}</span>"
            f"<span class='caret'>▸</span></summary>"
            f"<div class='exp'>{exp or '<span class=\"empty\">(no further detail)</span>'}</div>"
            f"</details>")
    src_btns = "".join(f'<button data-g="source" data-v="{_esc(s)}">{_esc(s)}</button>'
                       for s in data.get("sources", []))
    tl_viz, tl_store = _timeline_viz(data["events"], data.get("sources", []))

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

    lead_prose = _lead_prose(data.get("investigation") or {}, sci, sdata, roll, amb, base)
    chapters = _chapters(sdata, data.get("visualizations") or [])
    inv = data.get("investigation") or {}
    inv_title = inv.get("title") or inv.get("name") or "Investigation"
    inv_question = inv.get("question") or ""
    stage = sci.get("lifecycle_stage") or inv.get("status") or ""
    decisions = (sdata.get("narrative") or {}).get("decisions") or []
    dec_html = "".join(f'<li>{_esc(x.get("question"))}'
                       + (f' <span class="dec-ctx">{_esc(x.get("context"))}</span>' if x.get("context") else "")
                       + '</li>' for x in decisions)
    prov_word = "verified" if prov_ok else "see record"

    c = data["counts"]
    refresh = f'<meta http-equiv="refresh" content="{refresh_seconds}">' if refresh_seconds else ""
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">{refresh}
<title>{_esc(inv_title)}</title>
<script>try{{var _t=localStorage.getItem('trk-theme');if(_t)document.documentElement.setAttribute('data-theme',_t);}}catch(e){{}}</script>
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter:wght@400;450;500;600;700&display=swap">
<style>
  /* full-width interactive dashboard — white light theme, toggleable dark */
  :root {{ --bg:#f4f6f8; --surf:#ffffff; --surf2:#f8fafc; --fg:#0f172a; --muted:#64748b;
    --faint:#94a3b8; --line:#e5e9ef; --accent:#0d9488; --accent2:#d97706;
    --c-write:#2563eb; --c-eng:#0891b2; --c-run:#16a34a; --c-grade:#d97706;
    --c-dec:#be185d; --c-inc:#dc2626; --c-trace:#7c3aed;
    --sans:"Inter",system-ui,-apple-system,sans-serif;
    --mono:ui-monospace,"SF Mono",Menlo,Consolas,monospace; color-scheme:light; }}
  :root[data-theme=dark]{{ --bg:#0b0f14; --surf:#141a21; --surf2:#1a222c; --fg:#e6edf3;
    --muted:#8b98a9; --faint:#5a6675; --line:#232c37; --accent:#2dd4bf; --accent2:#f0b24a;
    --c-write:#60a5fa; --c-eng:#22d3ee; --c-run:#4ade80; --c-grade:#fbbf24;
    --c-dec:#f472b6; --c-inc:#f87171; --c-trace:#a78bfa; color-scheme:dark; }}
  *{{box-sizing:border-box}}
  html,body{{margin:0;height:100%}}
  body{{background:var(--bg);color:var(--fg);font-family:var(--sans);font-size:14px;line-height:1.5;
    font-variant-numeric:tabular-nums;-webkit-font-smoothing:antialiased}}
  .hd{{position:sticky;top:0;z-index:30;background:var(--surf);border-bottom:1px solid var(--line)}}
  .bar{{display:flex;align-items:center;gap:16px;padding:10px clamp(14px,2.4vw,26px)}}
  .brand{{display:flex;flex-direction:column;min-width:0}}
  .brand .eb{{font-size:.6rem;text-transform:uppercase;letter-spacing:.14em;color:var(--accent);font-weight:700}}
  .brand .ti{{font-weight:600;font-size:.98rem;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:42vw}}
  .chips{{display:flex;flex-wrap:wrap;gap:8px;flex:1 1 auto}}
  .chip{{display:flex;align-items:baseline;gap:5px;background:var(--surf2);border:1px solid var(--line);
    border-radius:8px;padding:4px 10px;font-size:.74rem;color:var(--muted);white-space:nowrap}}
  .chip b{{color:var(--fg);font-size:.86rem;font-weight:600}} .chip b.ac{{color:var(--accent)}} .chip b.am{{color:var(--accent2)}}
  .tools{{display:flex;align-items:center;gap:10px;flex:0 0 auto}}
  .live{{font-size:.68rem;color:var(--c-run)}} .live::before{{content:"● "}}
  .iconbtn{{background:var(--surf2);border:1px solid var(--line);color:var(--fg);border-radius:8px;
    width:32px;height:32px;cursor:pointer;font-size:.9rem}}
  .dlbtn{{background:var(--accent);border:1px solid var(--accent);color:#fff;border-radius:8px;
    height:32px;padding:0 13px;cursor:pointer;font-size:.78rem;font-weight:600;font-family:var(--sans)}}
  .dlbtn:hover{{filter:brightness(1.07)}}
  .tabs{{display:flex;gap:2px;padding:0 clamp(14px,2.4vw,26px);overflow-x:auto}}
  .tab{{background:none;border:0;border-bottom:2px solid transparent;color:var(--muted);
    padding:9px 13px;font-size:.84rem;font-weight:500;cursor:pointer;font-family:var(--sans);white-space:nowrap}}
  .tab:hover{{color:var(--fg)}} .tab.on{{color:var(--accent);border-bottom-color:var(--accent)}}
  main{{padding:clamp(14px,2vw,22px) clamp(14px,2.4vw,26px) 60px;width:100%}}
  .tabpane[hidden]{{display:none}}
  h3{{font-size:.76rem;text-transform:uppercase;letter-spacing:.07em;color:var(--muted);margin:0 0 12px;font-weight:600}}
  .grid{{display:grid;gap:14px}}
  .kpis{{grid-template-columns:repeat(auto-fit,minmax(140px,1fr));margin-bottom:14px}}
  .tile{{background:var(--surf);border:1px solid var(--line);border-radius:12px;padding:13px 15px}}
  .tile b{{font-size:1.5rem;font-weight:600;display:block;line-height:1.1}}
  .tile b.ac{{color:var(--accent)}} .tile b.am{{color:var(--accent2)}}
  .tile span{{font-size:.72rem;color:var(--muted)}}
  .cols{{grid-template-columns:repeat(auto-fit,minmax(330px,1fr))}}
  .panel{{background:var(--surf);border:1px solid var(--line);border-radius:12px;padding:16px;min-width:0;overflow:hidden}}
  .panel.wide{{grid-column:1/-1}}
  /* measures */
  .m-head{{display:flex;align-items:baseline;gap:9px;margin:0 0 6px}}
  .m-score{{font-size:1.35rem;font-weight:600;color:var(--accent)}} .m-score.am{{color:var(--accent2)}}
  .m-sub{{font-size:.74rem;color:var(--muted)}}
  .ovrow{{display:grid;grid-template-columns:minmax(110px,160px) 1fr 42px;gap:11px;align-items:center;margin-top:9px}}
  .ovlab{{font-size:.82rem;color:var(--muted)}}
  .ovtrack{{height:7px;background:var(--line);border-radius:999px;overflow:hidden}}
  .ovfill{{height:100%;background:var(--accent);border-radius:999px}} .ovfill.amber{{background:var(--accent2)}}
  .ovval{{font-family:var(--mono);font-size:.78rem;text-align:right}}
  .ovbasis{{grid-column:2/4;font-size:.69rem;color:var(--faint);margin-top:-3px}}
  .gapmv{{font-size:.8rem;color:var(--muted);border-left:2px solid var(--accent);padding:5px 0 5px 11px;margin:10px 0 0}}
  /* frameworks + arc */
  .fw{{display:flex;justify-content:space-between;align-items:flex-start;gap:16px;padding:8px 0;border-bottom:1px solid var(--line);font-size:.86rem}}
  .fwn{{flex:1 1 58%;min-width:0;overflow-wrap:break-word}}
  .fwr{{flex:0 1 42%;min-width:0;text-align:right;color:var(--muted);font-size:.74rem;overflow-wrap:break-word}}
  .fw.ref .fwn{{text-decoration:line-through;text-decoration-color:var(--c-inc);color:var(--muted)}}
  .fw.ref .fwr{{color:var(--c-inc);font-weight:600}}
  .arcs{{border-left:2px solid var(--accent);padding:3px 0 3px 11px;margin-bottom:10px}}
  .arch{{display:flex;gap:8px;align-items:baseline}} .arcc{{font-size:.86rem;margin-top:2px}}
  .arcx{{font-size:.74rem;color:var(--muted);margin-top:2px}}
  .pill{{display:inline-block;padding:1px 8px;border-radius:999px;font-size:.66rem;font-weight:600;text-transform:uppercase;letter-spacing:.03em}}
  .pill.ok{{background:color-mix(in srgb,var(--c-run) 16%,transparent);color:var(--c-run)}}
  .pill.warn{{background:color-mix(in srgb,var(--c-grade) 20%,transparent);color:var(--c-grade)}}
  ul.dec{{margin:0;padding-left:16px;font-size:.84rem}} ul.dec li{{margin:7px 0}}
  .dec-ctx{{display:block;color:var(--muted);font-size:.78rem}}
  .lead{{font-size:.95rem;line-height:1.62;color:var(--muted)}} .lead b{{color:var(--fg);font-weight:600}}
  /* studies grid */
  .vizcard{{background:var(--surf);border:1px solid var(--line);border-radius:12px;overflow:hidden}}
  .vizhead{{display:flex;gap:9px;align-items:center;padding:9px 13px;border-bottom:1px solid var(--line)}}
  .vizhead .mono{{flex:1 1 auto;min-width:0;overflow:hidden;text-overflow:ellipsis;font-family:var(--mono);font-size:.8rem}}
  .vizframe{{width:100%;height:340px;border:0;background:#fff}}
  .vizlink{{color:var(--accent);text-decoration:none;font-size:.74rem;white-space:nowrap}} .vizlink:hover{{text-decoration:underline}}
  figure.fig{{margin:0}} figcaption{{font-size:.74rem;color:var(--muted);margin-top:10px}}
  figcaption a{{color:var(--accent);text-decoration:none}}
  /* timeline */
  .filters{{display:flex;flex-wrap:wrap;gap:5px;margin:0 0 12px;align-items:center}}
  .flabel{{font-size:.64rem;text-transform:uppercase;letter-spacing:.09em;color:var(--faint);margin:0 3px}}
  .filters button{{background:var(--surf2);color:var(--muted);border:1px solid var(--line);
    border-radius:999px;padding:3px 11px;font-size:.73rem;cursor:pointer;font-family:var(--sans)}}
  .filters button.on{{color:var(--surf);background:var(--fg);border-color:var(--fg)}}
  .timeline{{border-left:1px solid var(--line);margin-left:5px}}
  details.ev{{margin:0}}
  details.ev>summary{{display:flex;gap:10px;align-items:baseline;cursor:pointer;padding:7px 0 7px 16px;
    list-style:none;position:relative}}
  details.ev>summary::-webkit-details-marker{{display:none}}
  details.ev>summary::before{{content:"";position:absolute;left:-4px;top:12px;width:6px;height:6px;
    border-radius:50%;background:var(--muted);box-shadow:0 0 0 3px var(--surf)}}
  details.ev[data-source=investigator]>summary::before{{background:var(--c-write)}}
  details.ev[data-source=engine]>summary::before{{background:var(--c-eng)}}
  details.ev[data-source=analyst]>summary::before{{background:var(--c-trace)}}
  details.ev[data-source=developer]>summary::before{{background:var(--c-inc)}}
  details.ev[data-source=operator]>summary::before{{background:var(--c-dec)}}
  details.ev[open]{{background:var(--surf2)}}
  details.ev>summary:hover{{background:var(--surf2)}}
  .caret{{flex:0 0 auto;color:var(--faint);font-size:.7rem;transition:transform .12s}}
  details.ev[open] .caret{{transform:rotate(90deg);color:var(--accent)}}
  .etime{{font-family:var(--mono);font-size:.72rem;color:var(--faint);white-space:nowrap;flex:0 0 auto}}
  .src{{font-size:.58rem;text-transform:uppercase;letter-spacing:.05em;font-weight:700;color:var(--muted);flex:0 0 auto}}
  .tag{{font-size:.62rem;font-weight:600;color:var(--muted);flex:0 0 auto;font-family:var(--mono)}}
  .esum{{flex:1 1 auto;min-width:0;font-size:.86rem;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}}
  details.ev[open] .esum{{white-space:normal}}
  .sha{{font-family:var(--mono);font-size:.66rem;color:var(--faint)}}
  .exp{{padding:3px 14px 14px 16px}} .ed{{color:var(--muted);font-size:.8rem;margin-bottom:6px}}
  .files{{display:flex;flex-wrap:wrap;gap:4px;margin-bottom:6px}}
  .file{{font-family:var(--mono);font-size:.68rem;background:var(--surf2);padding:1px 7px;border-radius:4px;color:var(--muted)}}
  .file i{{color:var(--c-run);font-style:normal}}
  .body{{font-family:var(--mono);font-size:.72rem;white-space:pre-wrap;word-break:break-word;
    background:var(--bg);border:1px solid var(--line);border-radius:7px;padding:11px;margin:0;max-height:320px;overflow:auto}}
  /* phases */
  .pstrip{{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:8px}}
  .pcell{{background:var(--surf2);border:1px solid var(--line);border-left:3px solid var(--line);border-radius:9px;padding:9px 11px}}
  .pcell.done{{border-left-color:var(--c-run)}} .pcell.active{{border-left-color:var(--accent)}}
  .pnum{{font-size:.63rem;color:var(--faint)}} .pname{{font-weight:600;font-size:.84rem}}
  .pstate{{font-size:.61rem;text-transform:uppercase;letter-spacing:.05em;color:var(--muted)}}
  .pcell.done .pstate{{color:var(--c-run)}} .pcell.active .pstate{{color:var(--accent)}}
  /* record */
  .kv{{display:flex;gap:12px;padding:3px 0;border-bottom:1px dotted var(--line);font-size:.84rem}}
  details.study,details.node{{border-left:1px solid var(--line);margin:3px 0 3px 2px;padding-left:12px}}
  details.study>summary,details.node>summary{{cursor:pointer;padding:3px 0;list-style:none}}
  .tree,.child{{font-size:.8rem}}
  .k{{color:var(--accent);font-family:var(--mono);font-size:.74rem;min-width:160px;flex:0 0 auto}}
  .v{{white-space:pre-wrap;word-break:break-word;min-width:0}}
  .idx{{font-weight:600}} .meta{{color:var(--muted);font-size:.76rem}} .meta.amber{{color:var(--accent2)}}
  .empty{{color:var(--faint);font-style:italic}}
  .reads .kv{{padding:5px 0}} .reads .k{{min-width:110px}}
  .reads .v{{overflow-wrap:anywhere;word-break:normal}}
  .colophon{{color:var(--faint);font-size:.74rem;margin-top:16px}}
  code{{font-family:var(--mono);font-size:.82em;background:var(--surf2);padding:1px 5px;border-radius:4px}}
  a{{color:var(--accent)}}
  /* print / download-report: paginated, all sections, light, no interactive chrome */
  @media print {{
    @page {{ margin: 13mm; }}
    .tools, #tabs, .filters, .live {{ display:none !important; }}
    .tabpane, .tabpane[hidden] {{ display:block !important; }}
    .tabpane {{ break-before: page; }}
    #pane-overview {{ break-before: avoid; }}
    .tlviz, #tldetail, #evstore {{ display:none !important; }}   /* interactive timeline → use the event list */
    .listwrap > summary {{ display:none; }}
    .panel, .card, .arcs, .fw, details.ev {{ break-inside: avoid; }}
    .hd {{ position:static; }}
    body {{ font-size: 11px; }}
  }}
  /* horizontal swimlane timeline */
  .tlviz{{overflow:visible;padding:2px 0 0}}
  .lane{{display:grid;grid-template-columns:96px 1fr;align-items:center;border-top:1px solid var(--line)}}
  .metricrow{{min-height:48px}} .mtrack{{position:relative;height:44px}}
  .mchart{{width:100%;height:42px;display:block}}
  .mlegrow{{min-height:22px;border-top:0}}
  .mleg{{display:flex;flex-wrap:wrap;align-items:center;gap:14px;font-size:.72rem;color:var(--fg);padding:3px 0}}
  .mleg>b{{font-weight:600;color:var(--muted);text-transform:uppercase;letter-spacing:.03em;font-size:.62rem}}
  .mleg .mi{{display:flex;align-items:center;gap:5px}}
  .mleg i{{width:16px;height:3px;display:inline-block;border-radius:2px}}
  .lanelab{{font-size:.62rem;text-transform:uppercase;letter-spacing:.04em;padding-right:10px;text-align:right;white-space:nowrap;color:var(--muted)}}
  .lanelab.src{{background:none}}
  .lanetrack{{position:relative;height:30px}}
  .mk{{position:absolute;width:11px;height:11px;border-radius:50%;border:2px solid var(--surf);padding:0;cursor:pointer;transform:translate(-50%,0);transition:transform .1s;box-shadow:0 0 0 1px var(--line)}}
  .mk:hover{{transform:translate(-50%,0) scale(1.55);z-index:3}}
  .mk.on{{outline:2px solid var(--fg);outline-offset:1px;z-index:4}}
  .mk[data-source=investigator]{{background:var(--c-write)}} .mk[data-source=engine]{{background:var(--c-eng)}}
  .mk[data-source=analyst]{{background:var(--c-trace)}} .mk[data-source=developer]{{background:var(--c-inc)}}
  .mk[data-source=operator]{{background:var(--c-dec)}}
  .axis{{min-height:20px}} .axistrack{{position:relative;height:16px}}
  .tick{{position:absolute;top:2px;font-size:.61rem;color:var(--faint);transform:translateX(-50%);white-space:nowrap}}
  .tick::before{{content:"";position:absolute;top:-6px;left:50%;width:1px;height:5px;background:var(--line)}}
  .tldetail{{margin-top:16px;border-top:1px solid var(--line);padding-top:13px;min-height:50px}}
  .dethead{{display:flex;gap:8px;align-items:center;margin-bottom:5px}}
  .detsum{{font-size:.92rem;font-weight:500;margin-bottom:8px}}
  .listwrap{{margin-top:14px}} .listwrap>summary{{cursor:pointer;color:var(--muted);font-size:.8rem;padding:6px 0;list-style:none}}
  .listwrap>summary::-webkit-details-marker{{display:none}} .listwrap>summary::before{{content:"▸ "}}
  .listwrap[open]>summary::before{{content:"▾ "}}
</style></head><body>
<header class="hd">
  <div class="bar">
    <div class="brand"><span class="eb">Discovery Trial</span><span class="ti">{_esc(inv_title)}</span></div>
    <div class="chips">
      <span class="chip">verdict <b class="ac">{_esc(stage or '—')}</b></span>
      <span class="chip">integrity <b>{base_total}</b></span>
      <span class="chip">ambition <b class="am">{amb_total}</b></span>
      <span class="chip"><b>{c['studies']}</b> studies</span>
      <span class="chip"><b>{c['runs']}</b> runs</span>
      <span class="chip"><b>{c['grades']}</b> graded</span>
      <span class="chip"><b>{c['events']}</b> events</span>
    </div>
    <div class="tools"><span class="live" title="auto-refreshes">live</span>
      <button class="dlbtn" id="dlreport" title="Save the full status as a PDF report">Download report</button>
      <button class="iconbtn" id="theme" aria-label="toggle light/dark" title="toggle light/dark">◐</button></div>
  </div>
  <nav class="tabs" id="tabs">
    <button class="tab on" data-tab="pane-overview">Overview</button>
    <button class="tab" data-tab="pane-timeline">Timeline</button>
    <button class="tab" data-tab="pane-studies">Studies</button>
    <button class="tab" data-tab="pane-evidence">Evidence</button>
    <button class="tab" data-tab="pane-record">Record</button>
  </nav>
</header>
<main>

  <section class="tabpane" id="pane-overview">
    <div class="grid kpis">
      <div class="tile"><b class="ac">{base_total}</b><span>process integrity · pi-1.0</span></div>
      <div class="tile"><b class="am">{amb_total}</b><span>ambition · {amb_status[:26]}</span></div>
      <div class="tile"><b>{c['studies']}</b><span>studies</span></div>
      <div class="tile"><b>{c['runs']}</b><span>runs</span></div>
      <div class="tile"><b>{c['grades']}</b><span>test gradings</span></div>
      <div class="tile"><b>{c['engine']}</b><span>engine commits</span></div>
      <div class="tile"><b>{c['events']}</b><span>total events</span></div>
    </div>
    <div class="grid cols">
      <div class="panel"><h3>Process integrity · {base_total}</h3>
        {base_bars or '<p class="empty">no baseline recorded yet</p>'}</div>
      <div class="panel"><h3>Scientific ambition · {amb_total}</h3>
        <div class="m-sub" style="margin:-6px 0 2px">{amb_status}</div>{amb_bars}{amb_gap}</div>
      <div class="panel"><h3>Competing explanations</h3>{fw_html or '<p class="empty">—</p>'}
        {('<h3 style="margin-top:16px">Open decisions</h3><ul class="dec">' + dec_html + '</ul>') if dec_html else ''}</div>
      <div class="panel wide"><h3>In brief</h3><p class="lead">{lead_prose}</p></div>
      <div class="panel wide"><h3>Discovery arc</h3>{arc_html or '<p class="empty">no studies yet</p>'}</div>
    </div>
  </section>

  <section class="tabpane" id="pane-studies" hidden>
    <div class="grid cols">{viz_cards or '<p class="empty">no studies with visualizations yet</p>'}</div>
  </section>

  <section class="tabpane" id="pane-timeline" hidden>
    <div class="panel">
      <div class="filters">
        <span class="flabel">source</span><button data-g="source" data-v="all" class="on">all</button>{src_btns}
        <span class="flabel">kind</span>
        <button data-g="kind" data-v="all" class="on">all</button>
        <button data-g="kind" data-v="write">writes</button><button data-g="kind" data-v="engine">engine</button>
        <button data-g="kind" data-v="run">runs</button><button data-g="kind" data-v="grade">gradings</button>
        <button data-g="kind" data-v="decision">decisions</button><button data-g="kind" data-v="incident">incidents</button>
        <button data-g="kind" data-v="trace">traces</button>
      </div>
      <h3 style="margin:4px 0 8px">Event timeline <span class="meta">time →, by source · click a marker</span></h3>
      {tl_viz}
      <div class="tldetail" id="tldetail"><p class="empty">Click any event marker above to see its full detail here.</p></div>
      <div id="evstore" hidden>{tl_store}</div>
    </div>
    <div class="panel listwrap"><h3>Full event list ({c['events']})</h3>
      <div class="timeline" id="events">{ev_cards}</div></div>
  </section>

  <section class="tabpane" id="pane-evidence" hidden>
    <div class="grid cols">
      <div class="panel wide"><h3>Run-backed evidence — {_esc(chart_obs)} by run/condition</h3>
        <figure class="fig">{chart_svg}<figcaption>From executed runs. {report_link}</figcaption></figure></div>
      <div class="panel wide"><h3>Accumulation over time</h3><figure class="fig">{_accum_svg(data['accumulation'], data['event_kinds'])}</figure></div>
      <div class="panel"><h3>Trial phases</h3><div class="pstrip">{phase_html or '<span class="empty">—</span>'}</div></div>
      <div class="panel"><h3>Inputs read in</h3><div class="reads">{reads_html or '<span class="empty">none declared</span>'}</div></div>
    </div>
  </section>

  <section class="tabpane" id="pane-record" hidden>
    <div class="grid cols">
      <div class="panel wide"><h3>Investigation — all fields</h3><div class="tree">{_field_tree(data['investigation'])}</div></div>
      <div class="panel wide"><h3>Studies — all fields</h3>{studies_html or '<span class="empty">none yet</span>'}</div>
    </div>
    <div class="colophon">Generated {_esc(data['generated_at'])} from live on-disk state — every value is derived from
      git history, study.yaml / runs.db, or the trial's traces and incidents; none are hand-entered.
      Regenerate: <code>analyze-discovery tracker &lt;trial_root&gt; --investigation &lt;inv_dir&gt; --out tracker.html</code>.</div>
  </section>

</main>
<script>
  const root = document.documentElement, tb = document.getElementById('theme');
  function syncIcon(){{ tb.textContent = root.getAttribute('data-theme') === 'dark' ? '☀' : '☾'; }}
  syncIcon();
  tb.onclick = () => {{
    const d = root.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
    root.setAttribute('data-theme', d);
    try {{ localStorage.setItem('trk-theme', d); }} catch(e) {{}}
    syncIcon();
  }};
  // Download report → native print-to-PDF, as a clean light paginated report with every section.
  let _ptheme;
  window.addEventListener('beforeprint', () => {{
    _ptheme = root.getAttribute('data-theme');
    root.setAttribute('data-theme', 'light');
    document.querySelectorAll('details.listwrap, #pane-record details, details.ev').forEach(d => d.open = true);
  }});
  window.addEventListener('afterprint', () => {{
    if (_ptheme) root.setAttribute('data-theme', _ptheme); else root.removeAttribute('data-theme');
  }});
  var _dl = document.getElementById('dlreport');
  if (_dl) _dl.onclick = () => {{
    // one-click download: a frozen, self-contained HTML report snapshot (no print prompt).
    var clone = document.documentElement.cloneNode(true);
    clone.querySelectorAll('meta[http-equiv=refresh], #dlreport, #theme, .live').forEach(e => e.remove());
    var blob = new Blob(['<!doctype html>\\n' + clone.outerHTML], {{type: 'text/html'}});
    var url = URL.createObjectURL(blob);
    var a = document.createElement('a');
    a.href = url;
    a.download = 'discovery-report-' + new Date().toISOString().slice(0, 10) + '.html';
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1500);
  }};
  function showTab(id){{
    document.querySelectorAll('.tab').forEach(t => t.classList.toggle('on', t.dataset.tab === id));
    document.querySelectorAll('.tabpane').forEach(p => p.hidden = (p.id !== id));
    try {{ localStorage.setItem('trk-tab', id); }} catch(e) {{}}
  }}
  document.querySelectorAll('.tab').forEach(t => t.onclick = () => showTab(t.dataset.tab));
  // restore the active tab across auto-refreshes: localStorage first (survives meta-refresh), then #hash
  try {{
    const saved = localStorage.getItem('trk-tab');
    const h = (location.hash || '').replace('#', '');
    const want = (saved && document.getElementById(saved)) ? saved
               : (h && document.getElementById(h)) ? h : null;
    if (want) showTab(want);
  }} catch(e) {{}}
  const active = {{source: 'all', kind: 'all'}};
  function match(el){{
    const okS = active.source === 'all' || el.dataset.source === active.source;
    const okK = active.kind === 'all' || el.dataset.kind === active.kind;
    return okS && okK;
  }}
  document.querySelectorAll('.filters button').forEach(b => b.onclick = () => {{
    const g = b.dataset.g; active[g] = b.dataset.v;
    document.querySelectorAll('.filters button[data-g="' + g + '"]').forEach(x => x.classList.remove('on'));
    b.classList.add('on');
    document.querySelectorAll('#events .ev').forEach(ev => {{ ev.style.display = match(ev) ? '' : 'none'; }});
    document.querySelectorAll('.mk').forEach(mk => {{ mk.style.display = match(mk) ? '' : 'none'; }});
  }});
  const _store = document.getElementById('evstore'), _detail = document.getElementById('tldetail');
  document.querySelectorAll('.mk').forEach(m => m.onclick = () => {{
    document.querySelectorAll('.mk.on').forEach(x => x.classList.remove('on'));
    m.classList.add('on');
    const d = _store && _store.querySelector('[data-det="' + m.dataset.ev + '"]');
    if (d && _detail) _detail.innerHTML = d.innerHTML;
  }});
</script></body></html>"""
