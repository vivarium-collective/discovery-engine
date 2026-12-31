"""Structural checks: visualization-address resolution, DAG-edge consistency,
multi-axis status, and runs-DB / status-vs-runs drift.
"""
from __future__ import annotations

from pathlib import Path


from discovery_engine.reporting.rigor import run_is_emitter_backed
from discovery_engine.workspace_paths import WorkspacePaths
from discovery_engine.reporting.linter.context import *  # noqa: F401,F403




# ---------------------------------------------------------------------------
# 11. visualization_address_unresolved
# ---------------------------------------------------------------------------


import re as _re

_VIZ_CLASS_RE = _re.compile(r"^\s*class\s+(\w+)\s*[\(:]", _re.MULTILINE)
_VIZ_DEF_RE = _re.compile(r"^\s*def\s+update_(\w+)\s*\(", _re.MULTILINE)


def _viz_classes_in_workspace(ws_root: Path) -> set[str]:
    """Scan every <ws_root>/*/visualizations/ and <ws_root>/visualizations/
    for class definitions and `update_*` factory functions. Returns the set
    of names that a `local:<Name>` address could resolve to.

    Static analysis only — no module import. For `update_foo_bar` the helper
    yields both `foo_bar` and `FooBar` (the `as_visualization` decorator
    derives the registered class name from the function's snake_case
    suffix, and dashboard usage uses either form).
    """
    out: set[str] = set()
    candidates: list[Path] = []
    try:
        children = list(ws_root.iterdir())
    except OSError:
        return out
    for child in children:
        if not child.is_dir():
            continue
        v = child / "visualizations"
        if v.is_dir():
            candidates.append(v)
    direct = ws_root / "visualizations"
    if direct.is_dir():
        candidates.append(direct)
    for d in candidates:
        for py in d.rglob("*.py"):
            try:
                src = py.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            for m in _VIZ_CLASS_RE.finditer(src):
                out.add(m.group(1))
            for m in _VIZ_DEF_RE.finditer(src):
                snake = m.group(1)
                pascal = "".join(part.capitalize() for part in snake.split("_"))
                out.add(snake)
                out.add(pascal)
    return out


_VIZ_SCAN_SKIP = frozenset({
    "__pycache__", "node_modules", "out", "outputs", "reports",
    "datasets", "references", "tests", "visualizations",
})


def _pkg_class_locations(ws_root: Path) -> dict[str, str]:
    """``{ClassName: workspace-relative file}`` for every ``class`` defined under
    a workspace package BUT NOT under a ``visualizations/`` directory.

    Lets the unresolved-address check tell the difference between "no such viz
    class exists" and "the class exists, just in the wrong place" — the common
    authoring mistake of defining a ``Visualization`` subclass in a package-root
    module (e.g. ``<pkg>/viz_foo.py``) instead of ``<pkg>/visualizations/``,
    where the dashboard's ``local:`` resolver and :func:`_viz_classes_in_workspace`
    both look. First definition wins. Pure text scan — no import.
    """
    out: dict[str, str] = {}
    try:
        children = [c for c in ws_root.iterdir()
                    if c.is_dir() and not c.name.startswith(".")]
    except OSError:
        return out
    pkg_dirs = [c for c in children
                if (c / "__init__.py").is_file() and c.name not in _VIZ_SCAN_SKIP]
    for pkg in pkg_dirs:
        for py in sorted(pkg.rglob("*.py")):
            rel_parts = py.relative_to(pkg).parts
            if any(p in _VIZ_SCAN_SKIP or p.startswith(".") for p in rel_parts):
                continue
            try:
                src = py.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            for m in _VIZ_CLASS_RE.finditer(src):
                out.setdefault(m.group(1), py.relative_to(ws_root).as_posix())
    return out


# Figure-file suffixes a bare file-pointer field may name. The workbench's
# tolerant discovery renders + downloads such a figure, but the canonical
# declaration is ``address: <scheme>:<file>``. HTML → ``html:``; images →
# ``image:``.
_FIGURE_FILE_SUFFIXES = {".svg", ".png", ".gif", ".jpg", ".jpeg", ".html", ".htm"}


def _figure_file_pointer(v: dict) -> tuple[str, str] | None:
    """If ``v`` declares a figure FILE via a bare file-pointer field
    (``path``/``file``/``chart``/``src``) — rather than an ``address:`` scheme —
    return ``(ref, canonical_scheme)`` for the canonical-form nudge; else None.
    ``canonical_scheme`` is ``html`` for self-contained HTML, ``image`` for a
    static image."""
    for fld in ("path", "file", "chart", "src"):
        cand = str(v.get(fld) or "").strip()
        if not cand:
            continue
        suffix = Path(cand).suffix.lower()
        if suffix not in _FIGURE_FILE_SUFFIXES:
            continue
        scheme = "html" if suffix in {".html", ".htm"} else "image"
        return cand, scheme
    return None


def _check_visualization_addresses(ctx: _LintContext) -> None:
    """Each ``study.visualizations[].address`` of the form ``local:<Name>``
    must resolve to a class declared somewhere under a workspace
    ``<package>/visualizations/`` directory. Otherwise the dashboard renders
    the entry as text with no chart and gives no clue why.

    Dotted-path addresses (``pkg.module.ClassName``) are intentionally NOT
    checked here — that would require importing arbitrary workspace code
    inside the linter. Authors of dotted addresses should test them with
    ``/viva-study preview-viz``.
    """
    viz = ctx.spec.get("visualizations") or []
    if not isinstance(viz, list):
        return
    known: set[str] | None = None  # lazy: only scan the FS when needed
    for idx, v in enumerate(viz):
        if not isinstance(v, dict):
            continue
        addr = v.get("address")
        # mem3dg-readdy friction #26: study.yaml.visualizations entries
        # missing `address:` would 500 at render time with KeyError:
        # 'address'. The error surfaces inside the rendered viz iframe and
        # is invisible to anyone not opening the dashboard. Catch it at
        # lint time instead, naming the workspace.yaml.visualizations[].class
        # cross-reference as the natural fix.
        if not isinstance(addr, str) or not addr:
            viz_name = v.get("name", f"<index-{idx}>")
            # A figure declared via a bare file-pointer field (path/file/chart/src)
            # renders + downloads via the workbench's tolerant discovery, but the
            # canonical form is `address: <scheme>:<file>`. Nudge (warning), don't
            # block, and name the right scheme for this file type.
            ptr = _figure_file_pointer(v)
            if ptr is not None:
                ref, scheme = ptr
                ctx.add(
                    level="warning",
                    field_path=f"visualizations[{idx}].address",
                    message=(
                        f"Visualization {viz_name!r} declares its figure file via a "
                        f"bare file-pointer field instead of the canonical "
                        f"`address:` form. The workbench renders and downloads it, "
                        f"but use `address: {scheme}:{ref}` so figure discovery is "
                        f"unambiguous (this is what drives the investigation "
                        f"figure count and the `↓ figures` download zip)."
                    ),
                    check="visualization_path_not_canonical",
                )
                continue
            # A design-stage stub (status: stub) legitimately has no address
            # yet — the three-view scaffold declares World/Mechanism/Decision
            # views up front and the author wires each one as the study is
            # built. Downgrade to an info nudge rather than a blocking error so
            # a freshly-scaffolded study isn't buried in viz errors; a non-stub
            # entry missing its address is still the blocking KeyError below.
            if str(v.get("status") or "").strip().lower() == "stub":
                ctx.add(
                    level="info",
                    field_path=f"visualizations[{idx}].address",
                    message=(
                        f"Visualization {viz_name!r} is a design-stage stub with "
                        "no `address:` yet. Wire it to a class in "
                        "<package>/visualizations/ (address: local:<ClassName>) "
                        "as the study is built, then drop `status: stub`."
                    ),
                    check="visualization_address_missing",
                )
                continue
            ctx.add(
                level="error",
                field_path=f"visualizations[{idx}].address",
                message=(
                    f"Visualization {viz_name!r} has no `address:` field. "
                    "The dashboard's renderer raises KeyError('address') and "
                    "produces an error-stub HTML iframe (invisible to lint, "
                    "visible in the dashboard). Add `address: local:<ClassName>` "
                    "pointing at a class in <package>/visualizations/, or set "
                    "`workspace.yaml.visualizations[].class` and reference it "
                    "from the study by name."
                ),
                check="visualization_address_missing",
            )
            continue
        if not addr.startswith("local:"):
            continue  # dotted paths out of scope
        cls = addr[len("local:"):].strip()
        if not cls:
            continue
        if known is None:
            known = _cached(ctx, "viz_classes", lambda: _viz_classes_in_workspace(ctx.ws_root))
        if cls in known:
            continue
        viz_name = v.get("name", f"<index-{idx}>")
        # Distinguish "no such class" from "class exists, wrong place" — the
        # common authoring mistake of defining a Visualization subclass in a
        # package-root module instead of <pkg>/visualizations/. When the class
        # IS defined elsewhere in the package, name the file and the fix so the
        # author moves it rather than re-writing a class that already exists.
        misplaced = _cached(ctx, "pkg_class_locations",
                            lambda: _pkg_class_locations(ctx.ws_root))
        if cls in misplaced:
            ctx.add(
                level="error",
                field_path=f"visualizations[{idx}].address",
                message=(
                    f"Visualization {viz_name!r} address {addr!r} is not "
                    f"discoverable: class {cls!r} is defined at "
                    f"{misplaced[cls]!r}, but the dashboard's local: resolver and "
                    f"the linter only find viz classes under a workspace "
                    f"<package>/visualizations/ directory. Move the class into "
                    f"<package>/visualizations/<snake_name>.py (a shim re-export at "
                    f"the old path keeps existing imports working). See "
                    f"docs/conventions/visualizations.md."
                ),
                check="visualization_class_misplaced",
            )
            continue
        ctx.add(
            level="error",
            field_path=f"visualizations[{idx}].address",
            message=(
                f"Visualization {viz_name!r} address {addr!r} is not registered. "
                f"No class {cls!r} was found under any workspace "
                f"<package>/visualizations/ directory. Add the class there, "
                f"or change the address to a dotted module path "
                f"(e.g. 'discovery_engine.visualizations.TimeSeriesFromObservables')."
            ),
            check="visualization_address_unresolved",
        )


# ---------------------------------------------------------------------------
# 12. dag_edges_legacy_and_canonical_both_set
# ---------------------------------------------------------------------------


def _parent_slug(entry) -> str | None:
    """Pull the parent slug out of either entry shape (bare-string or dict)."""
    if isinstance(entry, str):
        return entry
    if isinstance(entry, dict) and isinstance(entry.get("study"), str):
        return entry["study"]
    return None


def _check_dag_edges_legacy_and_canonical_both_set(ctx: _LintContext) -> None:
    """A study should declare DAG edges via ``pipeline_gate.prerequisites``
    (canonical, Section 2 of the 8-section structure). The legacy
    ``parent_studies`` field still works as a back-compat fallback, but
    setting BOTH risks drift — the dashboard reads only the canonical
    field, so a parent added to ``parent_studies`` after migration goes
    silently unused.

    Three findings shapes:

    - error: both fields set with DIFFERENT parent sets (real drift —
      the legacy entries are being silently ignored)
    - warning: both fields set with the SAME parent set (redundant; drop
      ``parent_studies``)
    - warning: only ``parent_studies`` set (migration deferred — same
      message as the runtime DeprecationWarning)
    """
    pg = ctx.spec.get("pipeline_gate") or {}
    canonical_raw = pg.get("prerequisites") if isinstance(pg, dict) else None
    legacy_raw = ctx.spec.get("parent_studies") or []

    canonical = {s for s in (_parent_slug(e) for e in (canonical_raw or [])) if s}
    legacy = {s for s in (_parent_slug(e) for e in legacy_raw) if s}

    if not canonical and not legacy:
        return

    if canonical and legacy:
        if canonical == legacy:
            ctx.add(
                level="warning",
                field_path="parent_studies",
                message=(
                    "Study declares the same parents in both "
                    "`pipeline_gate.prerequisites` (canonical) and "
                    "`parent_studies` (legacy). Drop the `parent_studies` "
                    "field — the dashboard reads only the canonical one."
                ),
                check="dag_edges_legacy_redundant",
            )
        else:
            ctx.add(
                level="error",
                field_path="parent_studies",
                message=(
                    "Study declares conflicting DAG edges: "
                    f"`pipeline_gate.prerequisites` lists {sorted(canonical)} "
                    f"but `parent_studies` lists {sorted(legacy)}. The "
                    "dashboard reads only `pipeline_gate.prerequisites`, so "
                    "the legacy entries are silently ignored. Reconcile or "
                    "drop `parent_studies`."
                ),
                check="dag_edges_legacy_and_canonical_disagree",
            )
        return

    if legacy and not canonical:
        ctx.add(
            level="warning",
            field_path="parent_studies",
            message=(
                "Study uses the legacy `parent_studies` field for DAG edges. "
                "Migrate to `pipeline_gate.prerequisites` (canonical, "
                "Section 2). The dashboard still reads `parent_studies` as a "
                "back-compat fallback, but a future version will require "
                "the canonical field."
            ),
            check="dag_edges_legacy_only",
        )


# ---------------------------------------------------------------------------
# 13. status_legacy_only — F1 (multi-axis status canonical)
# ---------------------------------------------------------------------------


_MULTI_AXIS_STATUS_FIELDS = (
    "design_status",
    "implementation_status",
    "simulation_status",
    "evaluation_status",
    "gate_status",
    "expert_review_status",
)


def _check_status_legacy_only(ctx: _LintContext) -> None:
    """A study should set at least one Pass A multi-axis status field
    (design_status, implementation_status, simulation_status,
    evaluation_status, gate_status, expert_review_status) instead of the
    legacy `status` enum. The dashboard's effective_status() helper still
    falls back to `status` for back-compat, but the legacy field can't
    carry the orthogonal-axes semantics — a study can be
    `simulation_status: ran` AND `evaluation_status: failed_evaluation`
    at the same time, which a single `status` can't express.

    Fires a warning when `status` is set and NO multi-axis field is set.
    Silent when at least one multi-axis field is set (regardless of
    whether `status` is ALSO set — the dashboard prefers the multi-axis
    value, so redundancy here is harmless drift, not a foot-gun).
    """
    legacy = ctx.spec.get("status")
    if not legacy:
        return
    has_multi_axis = any(ctx.spec.get(f) for f in _MULTI_AXIS_STATUS_FIELDS)
    if has_multi_axis:
        return
    ctx.add(
        level="warning",
        field_path="status",
        message=(
            f"Study uses the legacy `status: {legacy!r}` field with no "
            "multi-axis status set. The canonical fields are the six "
            "Pass A axes (design_status, implementation_status, "
            "simulation_status, evaluation_status, gate_status, "
            "expert_review_status). The dashboard still reads `status` "
            "as a back-compat fallback, but the legacy enum can't carry "
            "the orthogonal-axes semantics — e.g. a study can be "
            "simulation_status:ran AND evaluation_status:failed_evaluation "
            "simultaneously, which `status` alone cannot express."
        ),
        check="status_legacy_only",
    )


# ---------------------------------------------------------------------------
# 14. runs_yaml_vs_db_drift — F2 (runs.db is canonical)
# ---------------------------------------------------------------------------


def _runs_db_path(ws_root: Path, slug: str) -> Path:
    return WorkspacePaths.load(ws_root).studies / slug / "runs.db"


def _runs_db_run_ids(ws_root: Path, slug: str) -> set[str]:
    """Return the set of run_ids in studies/<slug>/runs.db (runs_meta +
    simulations). Empty set if the DB is missing or broken."""
    db = _runs_db_path(ws_root, slug)
    if not db.is_file():
        return set()
    import sqlite3 as _sql
    out: set[str] = set()
    try:
        conn = _sql.connect(str(db))
        tables = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )}
        if "runs_meta" in tables:
            for r in conn.execute("SELECT run_id FROM runs_meta"):
                out.add(r[0])
        if "simulations" in tables:
            for r in conn.execute("SELECT simulation_id FROM simulations"):
                out.add(r[0])
        conn.close()
    except _sql.Error:
        return set()
    return out


def _runs_db_rows(ws_root: Path, slug: str) -> list[dict]:
    """Return [{run_id, status}] from studies/<slug>/runs.db runs_meta.

    Empty list if the DB is missing/broken. Used to derive simulation
    status from execution state (status-drift check).
    """
    db = _runs_db_path(ws_root, slug)
    if not db.is_file():
        return []
    import sqlite3 as _sql
    out: list[dict] = []
    try:
        conn = _sql.connect(str(db))
        tables = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )}
        if "runs_meta" in tables:
            for r in conn.execute("SELECT run_id, status FROM runs_meta"):
                out.append({"run_id": r[0], "status": r[1]})
        conn.close()
    except _sql.Error:
        return []
    return out


def _check_status_out_of_date_vs_runs(ctx: _LintContext) -> None:
    """Integration friction: a report shipped a "planning" status after
    all studies had executed. Derive the observable status from runs.db and
    flag any stored axis (or a legacy planning headline) that contradicts it,
    so the drift is caught pre-publication instead of by the expert.
    """
    try:
        from discovery_engine.study import status as _ss
    except ImportError:
        return
    rows = _runs_db_rows(ctx.ws_root, ctx.slug)
    for dis in _ss.status_disagreements(ctx.spec, rows):
        ctx.add(
            level="error",
            field_path=dis.get("axis", "status"),
            message=dis.get("message", "status is out of date relative to runs"),
            check="status_out_of_date_vs_runs",
        )


def _check_status_claims_done_but_no_runs_recorded(ctx: _LintContext) -> None:
    """Forward-drift: a study DECLARES completion/pass but records no runs.

    ``status_disagreements`` deliberately ignores this direction — a stored
    ``ran`` with an empty *local* runs.db is ambiguous, because the db may live
    in a different checkout. But when the study's OWN spec carries no ``runs:``
    block AND runs.db is empty, there is nothing in-repo backing the claim, so
    the derive-on-read ``simulation_status`` resolves to ``not_run`` and the
    report renders the study as "pending / not run" even though its headline
    says passed.

    This is the gap a reviewer hit on a workspace investigation (Rashmi,
    2026-05-31): "I think the first study is passed. But I am not sure whether
    it ran the simulations or not. Tests still show pending." The two
    foundational studies declared ``status: completed`` / ``gate_status:
    passed`` but had no ``runs:`` block, so the report showed them as not-run.
    Warning-level (non-blocking): the fix is to record a ``runs:`` block with
    parquet provenance, or to correct the status to match what actually ran.
    """
    spec = ctx.spec
    legacy = str(spec.get("status") or "").strip().lower()
    claims_done = (
        legacy in {"completed", "complete", "done", "passed"}
        or spec.get("gate_status") == "passed"
        or spec.get("evaluation_status") == "evaluated"
        or spec.get("simulation_status") == "ran"
    )
    if not claims_done:
        return
    # "Run provenance" = the author recorded SOMETHING about execution: a
    # `runs:` block (what derive_simulation_status actually reads), or at least
    # a `simulation_set:` / `planned_runs:` block. Only flag when ALL of these
    # are absent and runs.db is empty — i.e. the study claims done but records
    # nothing whatsoever about what ran (the dnaa-0/1 pre-migration state).
    has_evidence = any(
        isinstance(spec.get(k), list) and len(spec.get(k)) > 0
        for k in ("runs", "simulation_set", "planned_runs")
    )
    if has_evidence:
        return
    try:
        if _runs_db_rows(ctx.ws_root, ctx.slug):
            return  # runs.db has rows → backed by local execution state
    except Exception:
        pass
    claimed_by = (
        "gate_status: passed" if spec.get("gate_status") == "passed"
        else "evaluation_status: evaluated"
        if spec.get("evaluation_status") == "evaluated"
        else "simulation_status: ran" if spec.get("simulation_status") == "ran"
        else f"status: {spec.get('status')!r}"
    )
    ctx.add(
        level="warning",
        field_path="runs",
        message=(
            f"study declares completion ({claimed_by}) but records no runs "
            "anywhere — no `runs:`, `simulation_set:`, or `planned_runs:` block "
            "and runs.db has no rows. With no `runs:` block, simulation_status "
            "derives to not_run and the report shows this study as "
            "not-run/pending despite the passing headline. Add a `runs:` block "
            "with parquet provenance (see another study's `runs:` for the "
            "shape) or correct the status to match what actually ran."
        ),
        check="status_claims_done_no_runs_recorded",
    )


def _check_completed_but_verdict_pending(ctx: _LintContext) -> None:
    """Study presents as COMPLETED but its computed verdict is still pending.

    The study-completeness gate's rule 2: a study whose progress/status claims
    completion (``status: completed``/``done``, or ``gate_status: passed`` /
    ``evaluation_status: evaluated``) while the COMPUTED verdict
    (``study.verdict.roll_up_verdict``) is ``blocked`` — meaning it HAS runs but
    every behaviour test is still pending (no outcomes recorded). The run
    executed, but the gate was never actually decided, so the investigation
    reads as "done" over a study whose verdict is unresolved.

    The live case (viva_simulation_core biogears-sbml-sepsis): the runs recorded
    to runs.db, but the study-run HTTP flush 500'd on numpy serialization before
    grading the behaviour tests into ``outcomes`` — so ``canonical_outcomes`` is
    empty, ``roll_up_verdict`` returns ``blocked``, and the gate verdict can
    never pass even though the study is marked complete.

    Distinct from:
    * ``status_claims_done_no_runs_recorded`` (rule 1) — which owns the NO-runs
      case (``roll_up_verdict`` → ``not_started``); this check requires runs.
    * ``reviewer_clarity_ambiguity`` — which flags "ran but tests pending" for
      ANY study; this one fires ONLY when the study also CLAIMS completion, so
      it is the signal that forces the investigation out of "complete".

    Warning-level (non-blocking) by default; promoted to error under
    ``--strict`` (the publish REFUSE path). The fix is to re-run so the tests
    grade into ``outcomes``, or to correct the status to match the real verdict.
    """
    spec = ctx.spec
    legacy = str(spec.get("status") or "").strip().lower()
    claims_completed = (
        legacy in {"completed", "complete", "done", "passed"}
        or spec.get("gate_status") == "passed"
        or spec.get("evaluation_status") == "evaluated"
    )
    if not claims_completed:
        return
    try:
        from discovery_engine.study.verdict import roll_up_verdict
    except ImportError:
        return
    verdict = roll_up_verdict(spec)
    # "blocked" = has runs but every test is pending (no recorded outcomes).
    # "not_started" (no runs) is rule 1's territory — don't double-flag it here.
    if verdict.get("result") != "blocked":
        return
    pending = [n for n in (verdict.get("blocked_by") or []) if n]
    pending_note = (
        f" The still-pending test(s): {', '.join(pending)}." if pending else ""
    )
    claimed_by = (
        "gate_status: passed" if spec.get("gate_status") == "passed"
        else "evaluation_status: evaluated"
        if spec.get("evaluation_status") == "evaluated"
        else f"status: {spec.get('status')!r}"
    )
    ctx.add(
        level="warning",
        field_path="runs[].outcomes",
        message=(
            f"study presents as completed ({claimed_by}) but its computed "
            "verdict is still pending — it has runs, yet every behaviour test "
            "renders 'pending' because no run outcomes were graded, so the gate "
            f"was never actually decided.{pending_note} The investigation then "
            "reads as done over an unresolved study. Re-run so the tests grade "
            "into runs[].outcomes (a flush/serialization failure can leave "
            "runs.db populated but outcomes empty), or correct the status to "
            "match the real verdict."
        ),
        check="completed_but_verdict_pending",
    )


def _study_has_evidence(spec: dict) -> bool:
    """The study has moved past Design — it has run, been evaluated, had its gate
    decided, or recorded findings. Used to phase-gate the completeness checks so a
    legitimately-sparse Design-stage study is not flagged for what it cannot have
    yet."""
    return (
        bool(spec.get("runs"))
        or spec.get("evaluation_status") == "evaluated"
        or spec.get("gate_status") in {"passed", "failed", "failed_evaluation"}
        or bool(spec.get("findings"))
    )


def _check_study_missing_tests(ctx: _LintContext) -> None:
    """A study that has advanced past Design records NO behaviour tests at all.

    Study-completeness gate: with no ``behavior_tests`` / ``tests`` /
    ``expected_behavior``, the study grades NOTHING — its gate can never be earned
    and it reads as "ran" with an empty report card (the mosaic-compose studies
    that shipped thin). Phase-gated: a fresh Design-stage study legitimately has no
    tests yet and is not flagged; the warning fires once the study has run / been
    evaluated / had its gate decided / recorded findings. warning-level
    (non-blocking); the publish gate escalates it under --strict.
    """
    spec = ctx.spec
    try:
        from discovery_engine.study.status import _study_tests
    except ImportError:
        return
    if _study_tests(spec):
        return
    if not _study_has_evidence(spec):
        return  # Design-stage: no tests yet is correct, not a gap
    ctx.add(
        level="warning",
        field_path="behavior_tests",
        message=(
            "study has run / been evaluated but declares NO behaviour tests "
            "(`behavior_tests` / `tests` / `expected_behavior` all empty) — there "
            "is nothing to grade, so its gate can never be earned and the report "
            "card is empty. Author at least one test with a cited acceptance band, "
            "or move the study back to Design until it has one."
        ),
        check="study_missing_tests",
    )


def _check_study_claim_empty(ctx: _LintContext) -> None:
    """A study that has produced evidence has no one-line ``claim:``.

    Study-completeness gate: the ``claim`` is the study node's "Finds:" headline
    (what we now believe) in the investigation graph. An evidence-bearing study
    (findings recorded, or its gate decided / evaluated) with an empty claim
    renders a blank headline — the reader can't tell what it concluded. Phase-gated
    so a planned / Design-stage study (no evidence yet, legitimately no claim) is
    not flagged. warning-level; escalated under --strict by the publish gate.
    """
    spec = ctx.spec
    if str(spec.get("claim") or "").strip():
        return
    # Only a gap once there is evidence to headline. Runs alone don't require a
    # claim yet (the study may be mid-evaluation); a decided gate / evaluation /
    # recorded findings do.
    has_result = (
        bool(spec.get("findings"))
        or spec.get("evaluation_status") == "evaluated"
        or spec.get("gate_status") in {"passed", "failed", "failed_evaluation"}
    )
    if not has_result:
        return
    ctx.add(
        level="warning",
        field_path="claim",
        message=(
            "study has produced evidence (findings recorded / a decided gate) but "
            "its one-line `claim:` is empty — the investigation-graph 'Finds:' "
            "headline renders blank, so a reader can't see what the study "
            "concluded. Author the claim (the one-line result)."
        ),
        check="study_claim_empty",
    )


def _check_reviewer_clarity_ambiguities(ctx: _LintContext) -> None:
    """Surface anything that would render ambiguously on the reviewer-facing
    run/test/verdict strip — single-sourced from
    ``study_status.study_clarity_summary`` so the linter flags exactly what the
    report would show unclearly. Covers the "ran but every test renders pending"
    and "gate passed but a test FAILED" cases (the dnaa-replication 2026-05-31
    feedback). The "declares done but no runs" case is left to
    ``status_claims_done_no_runs_recorded`` to avoid double-flagging.
    """
    try:
        from discovery_engine.study import status as _ss
    except ImportError:
        return
    summary = _ss.study_clarity_summary(ctx.spec, ctx.spec.get("runs"))
    for note in summary.get("ambiguities", []):
        if "no runs are recorded" in note or "renders as" in note:
            continue  # handled by status_claims_done_no_runs_recorded
        ctx.add(
            level="warning",
            field_path="runs[].outcomes" if "pending" in note else "gate_status",
            message=f"reviewer-facing clarity: {note}",
            check="reviewer_clarity_ambiguity",
        )


def _check_viz_stale_vs_latest_run(ctx: _LintContext) -> None:
    """Charts whose source run != the study's latest run (or unrendered), and
    on-disk charts not in visualizations[]. warning by default; error under --strict.

    Supersedes the older mtime-based ``figure_stale_vs_run`` check: this uses the
    chart's stamped ``source_run_id`` provenance (viz_freshness) against the
    study's latest run in runs.db (run_registry), which is far more precise than
    comparing file mtimes.
    """
    from discovery_engine.viz.freshness import chart_freshness, manifest_diff
    from discovery_engine.study.run_registry import latest_run
    spec = ctx.spec
    # Resolve through the layout map (like _runs_db_path and the run-provenance
    # helper below) — a workspace with `layout.studies:` has no literal
    # ``studies/<slug>`` dir, so hard-coding it made every figure resolve to a
    # missing file and marked fresh charts unrendered (issue #405, cause 1).
    study_dir = WorkspacePaths.load(ctx.ws_root).study_dir(ctx.slug)
    latest = latest_run(study_dir / "runs.db")
    entries = spec.get("visualizations") or []

    stale = []
    for e in entries:
        if not (e or {}).get("chart"):
            continue  # legacy address-only entries aren't chart-provenance-tracked
        state = chart_freshness(study_dir, e, latest)
        if state in ("stale", "unrendered"):
            stale.append((e.get("name"), state))
    untracked = list(manifest_diff(study_dir, entries)["untracked"])
    if not stale and not untracked:
        return

    # Fold the per-chart findings into ONE per-study finding so viz hygiene
    # stops dominating the gap count (gaps = error + warning) and the readiness
    # panel leads with substantive findings (needs_human readouts, uncited
    # bands). Demoted to INFO by default — a nudge, not a publication gap — but
    # still promoted to ERROR under --strict so the publish gate is preserved.
    level = "error" if getattr(ctx, "strict", False) else "info"
    parts = []
    if untracked:
        parts.append(
            f"{len(untracked)} chart(s) on disk not registered in visualizations[] "
            "(register with a render: command or remove)"
        )
    if stale:
        names = ", ".join(f"{n!r} ({s})" for n, s in stale)
        parts.append(
            f"{len(stale)} registered visualization(s) stale/unrendered vs the "
            f"study's latest run — {names} (run /viva-study refresh-viz)"
        )
    ctx.add(level=level, field_path="visualizations",
            message="; ".join(parts) + ".",
            check="viz_stale_vs_latest_run")


def _check_runs_yaml_vs_db_drift(ctx: _LintContext) -> None:
    """Per F2, runs.db is the canonical record of which runs exist. The
    `study.yaml.runs[]` field stays in the schema as a soft-deprecated
    back-compat shim — the dashboard still reads it as a fallback count,
    but new runs land only in runs.db.

    Drift is a foot-gun in two directions:

    - WARNING: `runs[]` has run_ids that runs.db does NOT have. Either
      the run records were copied from a previous workspace without
      copying runs.db, or the DB was wiped and the yaml wasn't —
      either way the dashboard will keep showing those runs but the
      Runs tab can't pull their metadata. Tell the user to either
      restore runs.db or migrate (drop the legacy entries).

    - INFO: `runs[]` and runs.db both list the same run_ids. Redundant
      but not broken — the workspace is mid-migration. Migrate at next
      edit.

    Silent when:
    - `runs[]` is absent or empty (the F2 target state).
    - runs.db doesn't exist AND `runs[]` is also empty (pristine study).
    """
    yaml_runs = ctx.spec.get("runs") or []
    if not yaml_runs:
        return

    yaml_ids = {
        r.get("run_id") for r in yaml_runs
        if isinstance(r, dict) and r.get("run_id")
    }
    if not yaml_ids:
        return  # malformed entries — out of scope

    db_ids = _runs_db_run_ids(ctx.ws_root, ctx.slug)
    yaml_only = yaml_ids - db_ids

    if yaml_only:
        ctx.add(
            level="warning",
            field_path="runs",
            message=(
                f"study.yaml.runs[] lists {len(yaml_only)} run_id(s) absent "
                f"from runs.db: {sorted(yaml_only)[:3]}"
                + (" …" if len(yaml_only) > 3 else "")
                + ". F2: runs.db is the canonical source of truth. The "
                "dashboard reads runs[] as a back-compat fallback, but "
                "metadata (params, started_at, log_path) only lives in "
                "runs.db. Either restore the runs.db rows or migrate by "
                "dropping these entries from study.yaml.runs[]."
            ),
            check="runs_yaml_vs_db_drift",
        )
        return

    # All yaml ids are also in db_ids — redundant entries from a legacy
    # write path. Migration is to drop runs[] entirely.
    ctx.add(
        level="info",
        field_path="runs",
        message=(
            f"study.yaml.runs[] redundantly lists {len(yaml_ids)} run_id(s) "
            "that runs.db already records. F2 makes runs.db canonical — "
            "drop study.yaml.runs[] at the next edit. The dashboard reads "
            "it only as a back-compat fallback count."
        ),
        check="runs_yaml_vs_db_redundant",
    )


def _check_runs_without_emitter(ctx: _LintContext) -> None:
    """Soft-WARN: a study records runs but none are persisted via an emitter.

    Future-proofing (composites + emitters): every investigation should persist
    its run trajectories via an emitter (sqlite / parquet / xarray) so results are
    reproducible from disk, not just summarised. A run record evidences this by
    carrying an ``emitter`` or a run-db reference (see
    :func:`discovery_engine.reporting.rigor.run_is_emitter_backed`) — the same predicate the
    ``run_persistence`` rigor dimension uses.

    Warning-level (non-blocking). Silent when:

    - the study records no ``runs[]`` (nothing to persist), or
    - at least one run record IS emitter-backed, or
    - ``studies/<slug>/runs.db`` exists with rows on disk — the canonical
      persistence (F2) is present even if the YAML records don't restate it, so
      warning would be a false positive.
    """
    runs = [r for r in (ctx.spec.get("runs") or []) if isinstance(r, dict)]
    if not runs:
        return
    if any(run_is_emitter_backed(r) for r in runs):
        return
    # Canonical persistence may live in runs.db even when the YAML records omit
    # the emitter field — don't warn when the DB has rows on disk.
    try:
        if _runs_db_rows(ctx.ws_root, ctx.slug):
            return
    except Exception:  # noqa: BLE001 — defensive: a missing/locked DB is not "persisted"
        pass
    ctx.add(
        level="warning",
        field_path="runs",
        message=(
            f"study records {len(runs)} run(s) but none are persisted via an emitter "
            "(no run carries emitter: sqlite/parquet/xarray or a run-db reference, and "
            "runs.db has no rows). Persist run trajectories via the workspace emitter so "
            "results are reproducible from disk, not just summarised."
        ),
        check="runs_without_emitter",
    )


def _check_run_reuse_invalidated(ctx: _LintContext) -> None:
    """A run that reuses another study's execution (``reuse_of``) is valid only
    while its model + seed + solver still match the referenced run's recorded
    identity (A1.8). A changed model / seed / solver invalidates the reuse — a
    fresh run is required. Error: grading on a stale reused run is a
    reproducibility fault."""
    from discovery_engine.study.run_reuse import validate_run_reuse

    runs = [r for r in (ctx.spec.get("runs") or []) if isinstance(r, dict)]
    for idx, r in enumerate(runs):
        for msg in validate_run_reuse(r):
            rid = r.get("name") or r.get("run_id") or f"<index-{idx}>"
            ctx.add(
                level="error",
                field_path=f"runs[{idx}].reuse_of",
                message=f"Run {rid!r}: {msg}",
                check="run_reuse_invalidated",
            )


def _run_identity_files(ws_root: Path, slug: str):
    """Yield (path, identity_dict) for every ``run_identity.json`` under
    studies/<slug>/ (the sidecar written by a simulator's run_provenance).
    Silent/empty when the study dir or the files are absent or unreadable."""
    import json as _json
    try:
        base = WorkspacePaths.load(ws_root).studies / slug
    except Exception:  # noqa: BLE001 — a missing workspace layout is "no artifacts"
        return
    if not base.is_dir():
        return
    for p in sorted(base.rglob("run_identity.json")):
        try:
            with open(p) as fh:
                data = _json.load(fh)
            if isinstance(data, dict):
                yield p, data
        except Exception:  # noqa: BLE001 — an unreadable sidecar is not "provenanced"
            continue


def _check_run_provenance(ctx: _LintContext) -> None:
    """Soft-WARN: every run must pin BOTH the code commit AND the model config
    (version) so results are reproducible AND reversible from provenance alone.

    A simulator writes a ``run_identity.json`` sidecar carrying ``code.commit``
    (which code ran) and ``model_config`` (the active mechanism-toggle profile =
    the model version). This check reads those sidecars under studies/<slug>/ and
    warns when one is incomplete:

    - ``code.commit`` missing/null -> the run is not reproducible;
    - ``model_config`` empty -> the model version is unrecorded, so the run is
      not reversible from provenance (which toggles were on is unknown);
    - the tree was dirty (``code.dirty``) AND the study is Accepted/promoted -> an
      accepted model version must run from a clean commit.

    Warning-level and graceful: silent when a study has no ``run_identity.json``
    sidecars (it may persist only via runs.db). This is the write-side half of
    the model-evolution procedure's provenance contract
    (docs/procedures/evolving-ecoli-baseline.md); escalate to a hard gate once
    workspaces are migrated.
    """
    confidence = str(ctx.spec.get("confidence", "")).strip().lower()
    accepted = confidence in ("accepted", "promoted")
    for path, ident in _run_identity_files(ctx.ws_root, ctx.slug):
        rid = (ident.get("design") or {}).get("experiment_id") or path.parent.name
        code = ident.get("code") if isinstance(ident.get("code"), dict) else {}
        model_config = ident.get("model_config")
        if not code.get("commit"):
            ctx.add(
                level="warning", field_path=f"runs[{rid}].code.commit",
                check="run_provenance",
                message=(f"run {rid!r}: run_identity.json has no code.commit — the run is "
                         "not reproducible. Record it via the simulator's run_provenance."),
            )
        if not model_config:
            ctx.add(
                level="warning", field_path=f"runs[{rid}].model_config",
                check="run_provenance",
                message=(f"run {rid!r}: run_identity.json has an empty model_config "
                         "(model version / mechanism-toggle profile) — the run is not "
                         "reversible from provenance. Populate it (e.g. from the "
                         "simulator's run_provenance.model_config_from_configs)."),
            )
        if accepted and code.get("dirty"):
            ctx.add(
                level="warning", field_path=f"runs[{rid}].code.dirty",
                check="run_provenance",
                message=(f"run {rid!r} backs an Accepted/promoted study but ran on a DIRTY "
                         "tree (code.dirty=true) — an accepted model version must run from a "
                         "clean commit to be reproducible."),
            )


__all__ = [
    '_check_run_reuse_invalidated',
    '_VIZ_CLASS_RE',
    '_VIZ_DEF_RE',
    '_viz_classes_in_workspace',
    '_VIZ_SCAN_SKIP',
    '_pkg_class_locations',
    '_FIGURE_FILE_SUFFIXES',
    '_figure_file_pointer',
    '_check_visualization_addresses',
    '_parent_slug',
    '_check_dag_edges_legacy_and_canonical_both_set',
    '_MULTI_AXIS_STATUS_FIELDS',
    '_check_status_legacy_only',
    '_runs_db_path',
    '_runs_db_run_ids',
    '_runs_db_rows',
    '_check_status_out_of_date_vs_runs',
    '_check_status_claims_done_but_no_runs_recorded',
    '_check_completed_but_verdict_pending',
    '_check_study_missing_tests',
    '_check_study_claim_empty',
    '_check_reviewer_clarity_ambiguities',
    '_check_viz_stale_vs_latest_run',
    '_check_runs_yaml_vs_db_drift',
    '_check_runs_without_emitter',
    '_run_identity_files',
    '_check_run_provenance',
]
