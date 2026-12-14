"""E2.4: deterministic rendering of TEMPLATE figures from run stores.

The engine never authors scientific content — but a ``band_overlay`` or an
``arm_comparison`` is *fully specified* by a behavior test's acceptance band plus
the runs' measured values: no prose, no judgement, nothing to generate. So the
engine renders those two template forms itself (headless matplotlib), writes the
PNG **and a numbers-only spec** under the study, and attaches a
``visualizations[]`` entry — exactly the derive-first work the engine already does
for grading and readiness. A figure that is **not** one of these templates (a
custom plot) is left for ``/viva:viz`` (the subagent seam).

Data comes from the study spec's own ``runs[].computed_outcomes[test].measured_value``
(the windowed scalar the grader already computed) + the test's ``pass_if`` band —
so no run-store trajectory read is needed (that is E2.5's array-aware reader). A
proposal whose band is opaque (a custom reduction op) or whose runs carry no
measured value is declined (``None``), not rendered empty.
"""
from __future__ import annotations

from io import StringIO
from pathlib import Path
from typing import Any

# The two template forms the engine renders natively. ``per_arm_comparison`` is the
# roadmap's name; ``arm_comparison`` is what viz/proposals.py emits — same renderer.
_BAND_OVERLAY = "band_overlay"
_ARM_FORMS = ("arm_comparison", "per_arm_comparison")
TEMPLATE_FORMS = frozenset((_BAND_OVERLAY, *_ARM_FORMS))

_RANGE_OPS = ("range", "in_range", "in_range_every_generation", "generation_average_in_range")
_UPPER_OPS = ("<=", "<", "max_le", "max_lt")
_LOWER_OPS = (">=", ">", "min_ge", "min_gt")
_TARGET_OPS = ("==", "eq", "equals")


def is_template_form(form: Any) -> bool:
    """True when ``form`` is a template the engine renders natively (vs ``/viva:viz``)."""
    return isinstance(form, str) and form in TEMPLATE_FORMS


# --------------------------------------------------------------------------- #
# Pure extraction: band + series (numbers only, from declared study fields)
# --------------------------------------------------------------------------- #

def _num(d: dict, *keys: str):
    for k in keys:
        if k in d:
            try:
                return float(d[k])
            except (TypeError, ValueError):
                return None
    return None


def band_from_pass_if(pass_if: Any) -> dict | None:
    """The plottable acceptance band for a test's ``pass_if``, or ``None``.

    ``{kind: range, low, high}`` / ``{kind: upper|lower|target, value}``. An opaque
    reduction op (``in_set``, ``cv_below``, a custom ``op`` string) → ``None``: there
    is no numeric band to shade, so the figure is not a template render."""
    if not isinstance(pass_if, dict):
        return None
    op = pass_if.get("op")
    if op in _RANGE_OPS:
        lo, hi = _num(pass_if, "low"), _num(pass_if, "high")
        return {"kind": "range", "low": lo, "high": hi} if lo is not None and hi is not None else None
    if op in _UPPER_OPS:
        v = _num(pass_if, "value", "threshold")
        return {"kind": "upper", "value": v} if v is not None else None
    if op in _LOWER_OPS:
        v = _num(pass_if, "value", "threshold")
        return {"kind": "lower", "value": v} if v is not None else None
    if op in _TARGET_OPS:
        v = _num(pass_if, "value", "threshold", "target")
        return {"kind": "target", "value": v} if v is not None else None
    return None


def _behavior_tests(study_spec: dict) -> list[dict]:
    return [t for t in (study_spec.get("behavior_tests") or []) if isinstance(t, dict)]


def _measure_path(test: dict) -> str | None:
    m = test.get("measure")
    if isinstance(m, dict):
        p = m.get("path") or m.get("field")
        return p if isinstance(p, str) else None
    return None


def resolve_test(study_spec: dict, test_name: str | None, observable: str | None) -> dict | None:
    """The behavior test to band against: by name when given, else the one whose
    measure path matches ``observable``. ``None`` when neither resolves."""
    tests = _behavior_tests(study_spec)
    if test_name:
        hit = next((t for t in tests if t.get("name") == test_name), None)
        if hit is not None:
            return hit
    if observable:
        return next((t for t in tests if _measure_path(t) == observable), None)
    return None


def _arm_label(run: dict) -> str:
    v = run.get("variant")
    if isinstance(v, str) and v.strip():
        return v
    params = run.get("params")
    if isinstance(params, dict) and params:
        return ", ".join(f"{k}={params[k]}" for k in sorted(params))
    return "baseline"


def _run_key(run: dict) -> str:
    return str(run.get("run_id") or run.get("name") or "")


def measured_series(study_spec: dict, test_name: str, run_ids: list | None) -> list[dict]:
    """One point per run that graded ``test_name``: ``{label, value, arm, result, run_id}``.

    Numbers only, straight off ``computed_outcomes``. Restricted to ``run_ids`` when
    given (the proposal's ``data_source.run_ids``). A non-scalar ``measured_value``
    (e.g. a per-generation dict) is skipped — those are not a band_overlay point."""
    wanted = {str(r) for r in (run_ids or [])}
    out: list[dict] = []
    for run in (study_spec.get("runs") or []):
        if not isinstance(run, dict):
            continue
        key = _run_key(run)
        if wanted and key not in wanted and run.get("name") not in wanted:
            continue
        co = run.get("computed_outcomes")
        outcome = co.get(test_name) if isinstance(co, dict) else None
        if not isinstance(outcome, dict):
            continue
        mv = outcome.get("measured_value")
        if not isinstance(mv, (int, float)) or isinstance(mv, bool):
            continue
        out.append({"label": run.get("name") or key or _arm_label(run),
                    "value": float(mv), "arm": _arm_label(run),
                    "result": outcome.get("result"), "run_id": key or None})
    return out


# --------------------------------------------------------------------------- #
# Rendering (headless matplotlib) + write PNG / spec / attach
# --------------------------------------------------------------------------- #

def _shade_band(ax, band: dict) -> str:
    """Draw the acceptance band onto ``ax``; return a one-line band caption."""
    lo = ax.get_ylim()
    if band["kind"] == "range":
        ax.axhspan(band["low"], band["high"], alpha=0.15, color="tab:green", label="band")
        return f"band [{band['low']:g}, {band['high']:g}]"
    if band["kind"] in ("upper", "lower", "target"):
        v = band["value"]
        ax.axhline(v, color="tab:green", linestyle="--", linewidth=1.3, label="band")
        if band["kind"] == "upper":
            ax.axhspan(min(lo[0], v), v, alpha=0.1, color="tab:green")
            return f"band ≤ {v:g}"
        if band["kind"] == "lower":
            ax.axhspan(v, max(lo[1], v), alpha=0.1, color="tab:green")
            return f"band ≥ {v:g}"
        return f"target {v:g}"
    return ""


def _point_color(result: Any) -> str:
    return {"PASS": "tab:green", "FAIL": "tab:red"}.get(str(result).upper(), "tab:blue")


def _figure(form: str, observable: str, title: str, band: dict, points: list[dict]):
    try:
        import matplotlib
    except ModuleNotFoundError as e:   # optional [viz] extra — lazy, never at import time
        raise ModuleNotFoundError(
            "native figure rendering needs matplotlib — install viva-discovery-engine[viz] "
            "(pip install 'viva-discovery-engine[viz]')") from e
    matplotlib.use("Agg")           # headless — never touch a display
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(7.0, 4.2))
    labels = [p["label"] for p in points]
    values = [p["value"] for p in points]
    colors = [_point_color(p["result"]) for p in points]
    x = list(range(len(points)))

    if form in _ARM_FORMS:
        ax.bar(x, values, color=colors, width=0.6, zorder=3)
    else:  # band_overlay
        ax.plot(x, values, color="0.5", linewidth=1.0, zorder=2)
        ax.scatter(x, values, c=colors, s=70, zorder=3)
    ax.set_xticks(x)
    ax.set_xticklabels(labels, rotation=30, ha="right", fontsize=8)

    caption = _shade_band(ax, band)
    ax.set_ylabel(observable, fontsize=9)
    ax.set_title(title, fontsize=11)
    ax.grid(axis="y", alpha=0.3)
    handles, labs = ax.get_legend_handles_labels()
    if caption:
        ax.text(0.01, 0.99, caption, transform=ax.transAxes, va="top", fontsize=8,
                color="tab:green")
    fig.tight_layout()
    return fig, plt


def _slug(text: str) -> str:
    out = "".join(c if c.isalnum() else "-" for c in str(text).lower())
    while "--" in out:
        out = out.replace("--", "-")
    return out.strip("-") or "figure"


def _attach_entry(study_dir: Path, entry: dict, *, store) -> bool:
    """Append ``entry`` to study.yaml ``visualizations[]`` (comment-preserving, atomic),
    idempotent by ``chart``. Returns True when it wrote (False = already present)."""
    from discovery_engine.study import io as study_io
    sp = study_dir / "study.yaml"
    y = study_io._roundtrip_yaml()
    doc = y.load(store.read_text(sp))
    viz = doc.setdefault("visualizations", [])
    if any(isinstance(e, dict) and e.get("chart") == entry["chart"] for e in viz):
        return False
    viz.append(entry)
    buf = StringIO()
    y.dump(doc, buf)
    store.atomic_write(sp, buf.getvalue())
    return True


def render_template_figure(study_spec: dict, proposal: dict, study_dir: Path | str, *,
                           store=None) -> dict | None:
    """Render one template viz proposal to ``<study_dir>/charts/`` and attach it.

    Returns ``{form, chart, spec, name, points, attached}`` on success, or ``None``
    when the proposal is **not** a template, its band is opaque, or no run carries a
    measured value for its test (a non-template / needs-run figure — left for
    ``/viva:viz``). Writes a PNG and a numbers-only JSON spec, and adds a
    ``visualizations[]`` entry to study.yaml. All three go through ``store``."""
    import json
    from discovery_engine.store import default_store
    store = store or default_store()
    study_dir = Path(study_dir)

    suggested = proposal.get("suggested") or {}
    form = suggested.get("form")
    if not is_template_form(form):
        return None
    ds = suggested.get("data_source") or {}
    source = proposal.get("source") or {}
    observable = ds.get("observable") or source.get("observable")
    if not observable:
        return None
    test = resolve_test(study_spec, source.get("behavior_test"), observable)
    band = band_from_pass_if(test.get("pass_if")) if isinstance(test, dict) else None
    if band is None:
        return None            # opaque / missing band → not a template render
    test_name = test.get("name")
    points = measured_series(study_spec, test_name, ds.get("run_ids"))
    if not points:
        return None            # nothing measured yet → needs-run, not an empty figure

    title = suggested.get("title") or f"{observable} ({str(form).replace('_', ' ')})"
    name = _slug(f"{test_name or observable}-{form}")
    charts = study_dir / "charts"

    fig, plt = _figure(form, observable, title, band, points)
    try:
        charts.mkdir(parents=True, exist_ok=True)
        fig.savefig(charts / f"{name}.png", dpi=120)
    finally:
        plt.close(fig)

    chart_rel = f"charts/{name}.png"
    spec_rel = f"charts/{name}.json"
    spec = {"form": form, "observable": observable, "test": test_name, "band": band,
            "points": points, "run_ids": ds.get("run_ids") or [p["run_id"] for p in points],
            "title": title, "generated_by": "engine"}
    store.atomic_write(charts / f"{name}.json", json.dumps(spec, indent=2, sort_keys=True) + "\n")

    entry = {"name": name, "chart": chart_rel, "spec": spec_rel, "form": form,
             "title": title, "source": {"observable": observable, "test": test_name},
             "generated_by": "engine"}
    # origin.ref ties the materialized entry back to its viz proposal so the cycle's
    # _close_built_viz_proposals flips that proposal to `built` once the figure is on disk.
    if proposal.get("id"):
        entry["origin"] = {"ref": proposal["id"], "by": "engine"}
    attached = _attach_entry(study_dir, entry, store=store)
    return {"form": form, "chart": chart_rel, "spec": spec_rel, "name": name,
            "points": len(points), "attached": attached}


def render_study_figures(study_spec: dict, study_dir: Path | str, proposals: list, *,
                         store=None) -> dict:
    """Render every TEMPLATE proposal for one study; report what rendered vs routed.

    ``{rendered: [...], routed: [proposal-id...]}`` — ``routed`` are the non-template
    / unrenderable proposals left for ``/viva:viz``."""
    rendered: list[dict] = []
    routed: list[str] = []
    for p in proposals or []:
        if not isinstance(p, dict):
            continue
        res = render_template_figure(study_spec, p, study_dir, store=store)
        if res is not None:
            rendered.append({"id": p.get("id"), **res})
        else:
            routed.append(p.get("id"))
    return {"rendered": rendered, "routed": routed}
