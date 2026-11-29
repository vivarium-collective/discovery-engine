"""The validator layer — RFC-0007.

One **validation-record** shape and a **(type, scope)-tagged registry**, a
generalization of the checks the framework already runs (``narrative.audit``,
``rigor``, ``band_provenance``, ``study_contract``, …). A validator is a pure,
derive-first projector ``V(T, C, E) -> [record]``; it never mutates the artifact
it evaluates (evaluation ⊥ intervention — ``set-verdict`` / ``resolve`` / ``relate``
are the only writers).

Two **independent** axes classify every validator:

* **type** — what kind of correctness/justification is tested (8).
* **scope** — which graph artifact is evaluated (7).

The record carries **two** result statuses, and the split is the layer's core
principle — "a successful computational check does not establish biological truth":

* ``execution_status`` — did the check run and pass? Every validator sets it.
* ``scientific_judgment`` — does the artifact's scientific claim hold? ``None`` =
  "this validator does not speak to scientific truth".

A validator *type* that can only establish execution correctness (``structural``,
``computational``, ``visual``) **must** leave ``scientific_judgment`` null; this is
enforced at record construction and re-checked each cycle by
:func:`epistemic_separation_violations` (wired into
``discovery_engine.invariants``).
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Callable

#: what kind of correctness/justification a validator tests.
VALIDATOR_TYPES = (
    "structural", "semantic", "computational", "empirical",
    "logical", "scientific", "narrative", "visual",
)
#: which graph artifact a validator evaluates.
VALIDATOR_SCOPES = (
    "component", "claim", "figure", "study",
    "relationship", "investigation", "narrative",
)
#: did the check run and pass? (orthogonal to the scientific judgment).
EXECUTION_STATUSES = ("passed", "failed", "inconclusive", "error")
#: does the artifact's scientific claim hold? (``None`` = validator asserts no truth).
#: This is the canonical verdict vocabulary; the spec's ``unresolved``/``contested``
#: map to ``unresolved`` / an open challenge (RFC-0007 §6).
JUDGMENT_VALUES = ("supported", "qualified", "refuted", "unresolved")

#: types that can only establish execution correctness — they must leave the
#: scientific judgment null (a rerun that conserves mass is not a supported claim).
_EXECUTION_ONLY_TYPES = frozenset({"structural", "computational", "visual"})


def establishes_judgment(vtype: str) -> bool:
    """True if a validator of this type may assert a ``scientific_judgment``."""
    return vtype not in _EXECUTION_ONLY_TYPES


def validation_record(*, type: str, scope: str, target: str,
                      execution_status: str, scientific_judgment: str | None = None,
                      criteria: list | None = None, findings: list | None = None,
                      recommendations: list | None = None, evidence: list | None = None,
                      validator_id: str | None = None, validator_version: str = "0.1",
                      evaluated_at: str | None = None) -> dict:
    """Build one validation record, validating both axes and the two-axis rule.

    ``evaluated_at`` is left ``None`` unless supplied: the record is produced inside
    the pure, deterministic cycle projection (same evidence → same record), so a
    wall-clock stamp belongs to the persist step, not here."""
    if type not in VALIDATOR_TYPES:
        raise ValueError(f"type must be one of {VALIDATOR_TYPES}, got {type!r}")
    if scope not in VALIDATOR_SCOPES:
        raise ValueError(f"scope must be one of {VALIDATOR_SCOPES}, got {scope!r}")
    if execution_status not in EXECUTION_STATUSES:
        raise ValueError(f"execution_status must be one of {EXECUTION_STATUSES}, got {execution_status!r}")
    if scientific_judgment is not None:
        if scientific_judgment not in JUDGMENT_VALUES:
            raise ValueError(f"scientific_judgment must be one of {JUDGMENT_VALUES} or None, "
                             f"got {scientific_judgment!r}")
        if not establishes_judgment(type):
            raise ValueError(f"a {type!r} validator establishes execution correctness only and "
                             f"must leave scientific_judgment null (got {scientific_judgment!r})")
    return {
        "type": type,
        "scope": scope,
        "target": target,
        "criteria": list(criteria or []),
        "result": {
            "execution_status": execution_status,
            "scientific_judgment": scientific_judgment,
        },
        "findings": list(findings or []),
        "recommendations": list(recommendations or []),
        "evidence": list(evidence or []),
        "provenance": {
            "validator_id": validator_id,
            "validator_version": validator_version,
            "evaluated_at": evaluated_at,
        },
    }


# ---------------------------------------------------------------------------
# Validator context + registry
# ---------------------------------------------------------------------------

@dataclass
class ValidationContext:
    """The already-derived inputs a validator reads (it computes nothing new)."""
    inv_spec: dict = field(default_factory=dict)
    studies: dict = field(default_factory=dict)
    argument: dict = field(default_factory=dict)
    narrative: dict = field(default_factory=dict)
    audit: list = field(default_factory=list)
    viz_state: dict = field(default_factory=dict)    # harvested viz_inventory (data)
    viz_catalog: list = field(default_factory=list)  # workbench catalog (data)
    evidence_state: dict = field(default_factory=dict)  # Phase-A evidence ledger (derived, passed in)
    workspace: dict = field(default_factory=dict)  # workspace-derived facts (impure caller fills;
    #   e.g. workspace["run_observables"] = {slug: set[str] | None}) — keeps validators pure


#: the default process-wide registry (adapters below register into it).
_REGISTRY: list[dict] = []


#: how a validator's records reach the user.
#:   "frontier"  — a real defect; failed/errored records become actionable crank items.
#:   "standing"  — informational feedback (a scorecard dimension); shown in the
#:                 coverage/census view but never floods the actionable frontier.
SURFACES = ("frontier", "standing")


def validator(*, type: str, scope: str, id: str, surfaces: str = "standing",
              registry: list | None = None):
    """Register ``fn(ctx) -> [record]`` under its ``(type, scope)``, id and surface.

    ``surfaces`` defaults to ``"standing"`` — a new validator is feedback until it
    explicitly opts into the frontier, so adding validators can never silently flood
    the actionable crank."""
    if type not in VALIDATOR_TYPES:
        raise ValueError(f"type must be one of {VALIDATOR_TYPES}, got {type!r}")
    if scope not in VALIDATOR_SCOPES:
        raise ValueError(f"scope must be one of {VALIDATOR_SCOPES}, got {scope!r}")
    if surfaces not in SURFACES:
        raise ValueError(f"surfaces must be one of {SURFACES}, got {surfaces!r}")
    reg = _REGISTRY if registry is None else registry

    def deco(fn: Callable):
        reg.append({"type": type, "scope": scope, "id": id, "surfaces": surfaces, "fn": fn})
        return fn

    return deco


def registry() -> list[dict]:
    """The registered validators (a copy of the default registry)."""
    return list(_REGISTRY)


def run_validators(ctx: ValidationContext | None, registry: list | None = None) -> list[dict]:
    """Dispatch every registered validator over ``ctx`` and collect the records.

    A validator that raises is **isolated**: it yields a single ``error``-status
    record (so the failure is visible and surfaces on the frontier) and the cycle
    continues — one buggy validator never takes down the whole projection."""
    reg = _REGISTRY if registry is None else registry
    out: list[dict] = []
    for v in reg:
        surfaces = v.get("surfaces", "standing")
        try:
            records = v["fn"](ctx) or []
        except Exception as exc:  # noqa: BLE001 — isolation is the whole point
            records = [validation_record(
                type=v["type"], scope=v["scope"], target=v["id"],
                execution_status="error",
                findings=[f"validator raised {type(exc).__name__}: {exc}"],
                recommendations=["fix the validator; its records are missing this cycle"],
                validator_id=v["id"])]
            surfaces = "frontier"  # a broken validator is itself actionable
        for r in records:
            r.setdefault("surfaces", surfaces)
        out.extend(records)
    return out


def coverage_matrix(registry: list | None = None) -> dict[str, dict[str, list[str]]]:
    """The type × scope grid of registered validator ids — empty cells included."""
    reg = _REGISTRY if registry is None else registry
    cells: dict[str, dict[str, list[str]]] = {
        t: {s: [] for s in VALIDATOR_SCOPES} for t in VALIDATOR_TYPES}
    for v in reg:
        cells[v["type"]][v["scope"]].append(v["id"])
    return cells


# ---------------------------------------------------------------------------
# Re-validation / staleness (RFC-0007 Phase 4)
# ---------------------------------------------------------------------------

def _record_key(record: dict) -> str:
    """Identity of what a record evaluated: its validator and target."""
    vid = (record.get("provenance") or {}).get("validator_id")
    return f"{vid}|{record.get('target')}"


def record_signature(record: dict) -> str:
    """A stable content hash of a record's *meaning* — type/scope/target, the two
    result statuses, and its findings. Provenance (validator_version, evaluated_at)
    is excluded, so the signature changes only when the evaluation's content does."""
    res = record.get("result") or {}
    payload = {
        "type": record.get("type"), "scope": record.get("scope"),
        "target": record.get("target"),
        "execution_status": res.get("execution_status"),
        "scientific_judgment": res.get("scientific_judgment"),
        "findings": sorted(str(f) for f in (record.get("findings") or [])),
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()[:16]


def snapshot_of(records: list[dict]) -> dict[str, str]:
    """``{validator|target: signature}`` — an accepted validation state to re-check
    later. Persist it on the investigation; drift from it is staleness."""
    return {_record_key(r): record_signature(r) for r in (records or [])}


def stale_records(fresh_records: list[dict], snapshot: dict | None) -> list[dict]:
    """Snapshotted evaluations a fresh re-derivation no longer matches — an accepted
    judgment the world moved past. A record whose signature drifted is ``changed``;
    one that is gone (its study/target removed) is ``removed``. A brand-new record
    not in the snapshot is not stale (it is just new)."""
    snapshot = snapshot or {}
    fresh_by_key = {_record_key(r): r for r in (fresh_records or [])}
    out: list[dict] = []
    for key, stored_sig in snapshot.items():
        vid, _, target = key.partition("|")
        r = fresh_by_key.get(key)
        if r is None:
            out.append({"key": key, "validator_id": vid, "target": target, "change": "removed"})
        elif record_signature(r) != stored_sig:
            out.append({"key": key, "validator_id": vid, "target": target, "change": "changed"})
    return out


def epistemic_separation_violations(records: list[dict]) -> list[dict]:
    """Records whose type can only establish execution correctness yet assert a
    scientific judgment — the executable form of "a passing computational check
    does not establish biological truth"."""
    out: list[dict] = []
    for r in records or []:
        if not isinstance(r, dict):
            continue
        judgment = (r.get("result") or {}).get("scientific_judgment")
        vtype = r.get("type")
        if judgment is not None and not establishes_judgment(vtype):
            out.append({"invariant": "epistemic_separation", "target": r.get("target"),
                        "detail": (f"{vtype} validator establishes execution correctness only "
                                   f"but set scientific_judgment {judgment!r}")})
    return out


# ---------------------------------------------------------------------------
# Shipped adapters (RFC-0007 Phase 1) — thin wrappers over existing checks
# ---------------------------------------------------------------------------

@validator(type="logical", scope="claim", id="logical.claim.provenance", surfaces="frontier")
def _provenance(ctx: ValidationContext) -> list[dict]:
    """An assessed claim (supported/qualified/refuted) that traces to no evidence.
    The same check ``discovery_engine.invariants`` ran inline, now a record."""
    recs: list[dict] = []
    claims = (getattr(ctx, "argument", None) or {}).get("claims") or {}
    for cid, c in claims.items():
        if not isinstance(c, dict):
            continue
        v = c.get("verdict")
        if v in ("supported", "qualified", "refuted") and not (c.get("evidence_refs") or []):
            recs.append(validation_record(
                type="logical", scope="claim", target=cid,
                execution_status="failed", scientific_judgment=None,
                criteria=["evidence_provenance"],
                findings=[f"claim is {v} but traces to no evidence"],
                recommendations=["attach evidence_refs, or downgrade the verdict to unresolved"],
                validator_id="logical.claim.provenance"))
    return recs


@validator(type="scientific", scope="study", id="scientific.study.rigor")
def _rigor(ctx: ValidationContext) -> list[dict]:
    """The rigor scorecard as a record per study: a GAP dimension fails the study's
    method rigor, a WARN leaves it inconclusive. Measures method quality, not the
    claim's truth — so it asserts no scientific_judgment."""
    from . import rigor  # lazy: rigor pulls a large module graph
    recs: list[dict] = []
    for slug, spec in (getattr(ctx, "studies", None) or {}).items():
        if not isinstance(spec, dict):
            continue
        dims = (rigor.study_rigor(spec) or {}).get("dimensions") or []
        gaps = [d for d in dims if d.get("severity") == "gap"]
        warns = [d for d in dims if d.get("severity") == "warn"]
        flagged = gaps or warns
        status = "failed" if gaps else ("inconclusive" if warns else "passed")
        recs.append(validation_record(
            type="scientific", scope="study", target=slug,
            execution_status=status, scientific_judgment=None,
            criteria=[d.get("id") for d in flagged],
            findings=[f"{d.get('label')}: {d.get('detail')}" for d in flagged],
            recommendations=[f"address rigor dimension '{d.get('id')}'" for d in flagged],
            validator_id="scientific.study.rigor"))
    return recs


@validator(type="empirical", scope="claim", id="empirical.claim.band_provenance")
def _band_provenance(ctx: ValidationContext) -> list[dict]:
    """Numeric acceptance bands with no cited provenance — the empirical grounding a
    claim leans on without a source (one record per study, findings per band)."""
    from discovery_engine.study import band_provenance as bp
    recs: list[dict] = []
    for slug, spec in (getattr(ctx, "studies", None) or {}).items():
        if not isinstance(spec, dict):
            continue
        missing = bp.bands_missing_provenance(spec)
        if not missing:
            continue
        recs.append(validation_record(
            type="empirical", scope="claim", target=f"claim:{slug}",
            execution_status="failed", scientific_judgment=None,
            criteria=["band_provenance"],
            findings=[f"band on '{m.get('name')}' ({m.get('field_path')}) has no cited provenance"
                      for m in missing],
            recommendations=["cite each acceptance band's source (/viva-tests cite-bands)"],
            validator_id="empirical.claim.band_provenance"))
    return recs


@validator(type="logical", scope="relationship", id="logical.relationship.edge_integrity",
           surfaces="frontier")
def _edge_integrity(ctx: ValidationContext) -> list[dict]:
    """Does the asserted relation hold? Checks each epistemic edge an investigation
    declares: a **dangling** edge (to a study not in the investigation) is a hard
    integrity defect (failed); a `builds-on` edge onto a **refuted** parent is a weak
    foundation (inconclusive — later work leans on a claim that did not hold). A
    `tests` edge onto a refuted parent is not flagged: confirming a refutation is
    normal science, not a broken relation."""
    from discovery_engine.projection.relations import epistemic_relations  # lazy
    studies = getattr(ctx, "studies", None) or {}
    members = set((getattr(ctx, "inv_spec", None) or {}).get("studies") or []) | set(studies)
    claims = (getattr(ctx, "argument", None) or {}).get("claims") or {}
    recs: list[dict] = []
    for slug, spec in studies.items():
        if not isinstance(spec, dict):
            continue
        for rel in epistemic_relations(spec):
            up, relation = rel.get("study"), rel.get("relation")
            if not up or not relation:
                continue
            target = f"{slug} -{relation}-> {up}"
            if up not in members:
                recs.append(validation_record(
                    type="logical", scope="relationship", target=target,
                    execution_status="failed", criteria=["edge_integrity"],
                    findings=[f"relation to unknown study '{up}' (not an investigation member)"],
                    recommendations=["fix the edge target, or add the study to the investigation"],
                    validator_id="logical.relationship.edge_integrity"))
                continue
            up_verdict = (claims.get(f"claim:{up}") or {}).get("verdict")
            if relation == "builds-on" and up_verdict == "refuted":
                recs.append(validation_record(
                    type="logical", scope="relationship", target=target,
                    execution_status="inconclusive", criteria=["edge_integrity"],
                    findings=[f"'{relation}' leans on '{up}', whose claim is refuted"],
                    recommendations=["re-examine whether the relation still holds"],
                    validator_id="logical.relationship.edge_integrity"))
    return recs


# Hygiene guards (RFC-0007) — keep retired bloat and deprecated fields from creeping back
# into the data model each cycle. Lists mirror docs/concepts/vivarium-workbench-model.md.
_DEPRECATED_STUDY_FIELDS = ("consolidation_note", "split_note", "program", "concept", "gate_reason")
_DEPRECATED_INV_FIELDS = ("plan_acts",)
_RETIRED_INV_CACHES = ("knowledge_cycle",)


@validator(type="structural", scope="study", id="structural.study.deprecated_fields",
           surfaces="standing")
def _deprecated_study_fields(ctx: ValidationContext) -> list[dict]:
    """Flag a study still carrying a deprecated, unread field (standing feedback)."""
    recs: list[dict] = []
    for slug, spec in (getattr(ctx, "studies", None) or {}).items():
        if not isinstance(spec, dict):
            continue
        present = [f for f in _DEPRECATED_STUDY_FIELDS if f in spec]
        if present:
            recs.append(validation_record(
                type="structural", scope="study", target=slug,
                execution_status="failed", criteria=["no_deprecated_fields"],
                findings=[f"deprecated field(s) present: {', '.join(present)}"],
                recommendations=["remove the deprecated field(s) — no renderer consumes them"],
                validator_id="structural.study.deprecated_fields"))
    return recs


@validator(type="structural", scope="study", id="structural.study.visualizations_rendered",
           surfaces="standing")
def _visualizations_rendered(ctx: ValidationContext) -> list[dict]:
    """Fail loudly when a RUN study declares ``visualizations[]`` but renders NONE to a real figure.

    An unrendered declaration — or only a render-error stub — ships an empty Visualizations tab
    while the study can still read Completed and the investigation CLOSED (#8: closure never
    checked viz-completeness, so figures went silently missing). A render-error stub counts as
    MISSING (``viz_inventory`` marks it unrendered). Fires only once the study has a run — an unrun
    study whose figures are not yet rendered is in progress, not a defect. Pure over
    ``ctx.viz_state`` (the harvested inventory); absent inventory yields nothing."""
    from discovery_engine.viz.freshness import normalize_entry
    vstate = getattr(ctx, "viz_state", None) or {}
    if not vstate:
        return []
    recs: list[dict] = []
    for slug, spec in (getattr(ctx, "studies", None) or {}).items():
        if not isinstance(spec, dict):
            continue
        declared = [normalize_entry(e).get("name") for e in (spec.get("visualizations") or [])
                    if isinstance(e, dict) and normalize_entry(e).get("name")]
        if not declared:
            continue
        rows = vstate.get(slug) or {}
        if not rows.get("_latest"):
            continue  # unrun study: not-yet-rendered viz is in progress, not a defect
        rendered = [n for n in declared if (rows.get(n) or {}).get("exists")]
        if not rendered:
            recs.append(validation_record(
                type="structural", scope="study", target=slug,
                execution_status="failed", criteria=["visualizations_rendered"],
                findings=[f"{len(declared)} visualization(s) declared, 0 rendered — the "
                          f"Visualizations tab is empty (no real figure; an unrendered declaration "
                          f"or a render-error stub)"],
                recommendations=["render the declared visualizations — a 'Failed to render' stub "
                                 "does not count as a figure"],
                validator_id="structural.study.visualizations_rendered"))
    return recs


@validator(type="structural", scope="investigation", id="structural.investigation.hygiene",
           surfaces="frontier")
def _investigation_hygiene(ctx: ValidationContext) -> list[dict]:
    """Flag a retired bloat cache (``knowledge_cycle``) or a deprecated investigation
    field creeping back — a real regression, so it surfaces on the frontier."""
    inv = getattr(ctx, "inv_spec", None) or {}
    problems = [f"retired bloat cache `{f}` present (re-run `discover cycle` → `cycle_state`)"
                for f in _RETIRED_INV_CACHES if f in inv]
    problems += [f"deprecated field `{f}` present" for f in _DEPRECATED_INV_FIELDS if f in inv]
    # decisions_needed that are already resolved — stale narrative drift the persist-time
    # renewal step clears (moves them to decisions_resolved). Surfaces here so the drift is
    # visible even before the next persist.
    ex = inv.get("executive") or {}
    resolved = {r.get("target") for r in (inv.get("resolutions") or []) if isinstance(r, dict)}
    stale_decisions = [(d.get("question") if isinstance(d, dict) else d)
                       for d in (ex.get("decisions_needed") or [])
                       if (d.get("question") if isinstance(d, dict) else d) in resolved]
    if stale_decisions:
        problems.append(
            f"{len(stale_decisions)} `decisions_needed` entr"
            f"{'y is' if len(stale_decisions) == 1 else 'ies are'} already resolved but still "
            f"listed as open (stale — re-run `discover cycle` to renew)")
    if not problems:
        return []
    return [validation_record(
        type="structural", scope="investigation", target="investigation",
        execution_status="failed", criteria=["data_model_hygiene"],
        findings=problems,
        recommendations=["re-run `discover cycle` to replace the cache; remove deprecated fields"],
        validator_id="structural.investigation.hygiene")]


@validator(type="structural", scope="investigation", id="structural.investigation.members",
           surfaces="frontier")
def _investigation_members(ctx: ValidationContext) -> list[dict]:
    """A member study listed in the investigation but absent from the loaded studies
    (no ``study.yaml`` on disk) -- one frontier finding each, so it never silently vanishes."""
    listed = (getattr(ctx, "inv_spec", None) or {}).get("studies") or []
    loaded = getattr(ctx, "studies", None) or {}
    return [validation_record(
        type="structural", scope="investigation", target=f"member:{s}",
        execution_status="failed", criteria=["members_present"],
        findings=[f"member study `{s}` is listed in the investigation but has no study.yaml on disk"],
        recommendations=[f"create `{s}/study.yaml` or remove `{s}` from the investigation's studies"],
        validator_id="structural.investigation.members")
        for s in listed if s not in loaded]


# Load-bearing secondary prose the derive-first cycle DEPENDS ON but does not generate
# (content-flow audit, 2026-10-27): the cycle copies these into propositions / the
# executive opening, or degrades to an explicit stub. Flag an absent one on the frontier
# so the gap is visible in the cycle instead of silently stubbing — the authoring stays a
# `/viva-*` skill's job, but its absence becomes a tracked, actionable item.
_STUDY_PROSE = ("claim",)            # the cycle's sole proposition source; absent → ⟨no claim⟩ stub
_INV_PROSE = ("what_is_this", "verdict_detail")  # the state-first opening + verdict support


@validator(type="structural", scope="study", id="structural.study.narrative_completeness",
           surfaces="frontier")
def _study_narrative_completeness(ctx: ValidationContext) -> list[dict]:
    """Flag a member study missing load-bearing authored prose the cycle leans on: the
    one-line ``claim`` (its proposition source), or an interpretive ``findings[].statement``
    when the study has recorded findings. A record per gapped study; the fix is to author
    it (``/viva-study`` / ``/viva-biology-forward``), not to fabricate it in the cycle."""
    recs: list[dict] = []
    for slug, spec in (getattr(ctx, "studies", None) or {}).items():
        if not isinstance(spec, dict):
            continue
        missing = [f"executive prose `{f}`" for f in _STUDY_PROSE if not str(spec.get(f) or "").strip()]
        findings = [f for f in (spec.get("findings") or []) if isinstance(f, dict)]
        if findings and not any(str(f.get("statement") or f.get("summary") or "").strip() for f in findings):
            missing.append("an interpretive `findings[].statement`")
        if missing:
            recs.append(validation_record(
                type="structural", scope="study", target=slug,
                execution_status="failed", scientific_judgment=None,
                criteria=["narrative_completeness"],
                findings=[f"missing authored prose: {m}" for m in missing],
                recommendations=["author via `/viva-study` (claim/conclusion) or "
                                 "`/viva-biology-forward` (findings) — the cycle will then surface it"],
                validator_id="structural.study.narrative_completeness"))
    return recs


@validator(type="structural", scope="investigation", id="structural.investigation.narrative_completeness",
           surfaces="frontier")
def _investigation_narrative_completeness(ctx: ValidationContext) -> list[dict]:
    """Flag the investigation opening missing load-bearing authored prose: the state-first
    ``executive.what_is_this`` and the ``executive.verdict_detail``. The cycle renders and
    reasons over these but never writes them; a gap surfaces here as an actionable item."""
    ex = (getattr(ctx, "inv_spec", None) or {}).get("executive") or {}
    missing = [f"executive.{f}" for f in _INV_PROSE if not str(ex.get(f) or "").strip()]
    if not missing:
        return []
    return [validation_record(
        type="structural", scope="investigation", target="investigation",
        execution_status="failed", scientific_judgment=None,
        criteria=["narrative_completeness"],
        findings=[f"missing authored prose: {m}" for m in missing],
        recommendations=["author via `/viva:investigate` (set-overview / verdict)"],
        validator_id="structural.investigation.narrative_completeness")]


@validator(type="narrative", scope="narrative", id="narrative.narrative.coherence")
def _narrative_coherence(ctx: ValidationContext) -> list[dict]:
    """Evidential coherence of the reading — one record summarizing ``audit`` gaps
    (the unsupported transitions the narrative asserts)."""
    gaps = getattr(ctx, "audit", None) or []
    if not gaps:
        return [validation_record(
            type="narrative", scope="narrative", target="narrative",
            execution_status="passed", criteria=["evidential_coherence"],
            validator_id="narrative.narrative.coherence")]
    return [validation_record(
        type="narrative", scope="narrative", target="narrative",
        execution_status="failed", criteria=["evidential_coherence"],
        findings=[g.get("reason", "unsupported transition") for g in gaps],
        recommendations=[(g.get("followup") or {}).get("title", "") for g in gaps],
        validator_id="narrative.narrative.coherence")]


@validator(type="visual", scope="figure", id="visual.figure.freshness", surfaces="frontier")
def _figure_freshness(ctx: ValidationContext) -> list[dict]:
    """One record per declared ``visualizations[]`` entry (RFC-0007 viz loop, §2B),
    plus a standing ``untracked`` record per undeclared ``viz/*.html``. Iterates the
    declarations (not the inventory rows) so a ``broken_stub`` — which has no output
    and so no row — still surfaces. Pure over ``ctx.viz_state``; absent state yields
    nothing (hermetic)."""
    from discovery_engine.viz.freshness import classify_viz, normalize_entry
    from discovery_engine.phases import model_architect as _ma
    vstate = getattr(ctx, "viz_state", None) or {}
    if not vstate:
        return []
    try:
        bound = _ma.bind_model_versions(ctx.studies or {})
    except Exception:  # noqa: BLE001 — mv is an optimisation for requires:[] figures
        bound = {}
    out: list[dict] = []
    for study, spec in (ctx.studies or {}).items():
        fixed: set = set()
        st = vstate.get(study)
        if st is None:
            continue
        latest = st.get("_latest")
        orphans = list(st.get("_orphans") or [])
        arms = bound.get(study) or {}
        mv = next(iter(arms.values()))["id"] if arms else None
        for entry in (spec or {}).get("visualizations") or []:
            if not isinstance(entry, dict):
                continue
            vs = normalize_entry(entry)
            name = vs["name"]
            if not name:
                continue
            row = st.get(name)
            status = classify_viz(vs, row, latest, mv=mv)
            row = row or {}
            ev = {"path": row.get("path") or vs["output"], "exists": bool(row.get("exists")),
                  "source_run_id": (row.get("meta") or {}).get("source_run_id"),
                  "latest_run_id": (latest or {}).get("run_id"),
                  "content_hash": row.get("content_hash")}
            if status == "fresh":
                finding, rec_ = f"{name} is fresh", ""
            elif status == "stale":
                finding = f"{name} was rendered before the study's latest run"
                rec_ = f"re-render {name}"
            elif status == "unrendered":
                finding = f"declared {vs['address'] or vs['render'] or name} has no rendered {vs['output']}"
                rec_ = f"render {name}"
            else:
                finding = ("declared with no address, chart or render — not renderable "
                           "by any path (`rendered:` is read by nothing)")
                rec_ = "set `address:` and a `render:` recipe so it can be refreshed"
                match = next((o for o in orphans
                              if o.rsplit("/", 1)[-1].rsplit(".", 1)[0] == name), None)
                if match:
                    scheme = match.rsplit(".", 1)[-1].lower()
                    fix = {"address": f"{scheme}:{match}"}
                    fixed.add(match); match_addr = fix["address"]
                    ev.update(path=match, exists=True, derivable_fix=fix)
                    rec_ = (f"set `address: {match_addr}` (a matching file exists) "
                            "and a `render:` recipe so it can be refreshed")
            out.append(validation_record(
                type="visual", scope="figure", target=f"fig:{study}/{name}",
                execution_status="passed" if status == "fresh" else "failed",
                criteria=[status], findings=[finding],
                recommendations=[rec_] if rec_ else [], evidence=[ev],
                validator_id="visual.figure.freshness"))
        for o in orphans:
            if o in fixed:  # already offered as a broken_stub's derivable_fix
                continue
            out.append(validation_record(
                type="visual", scope="figure", target=f"fig:{study}/{o}",
                execution_status="inconclusive", criteria=["untracked"],
                findings=[f"{o} is on disk but not declared in visualizations[]"],
                recommendations=["declare it or remove it"],
                evidence=[{"path": o, "exists": True}],
                validator_id="visual.figure.freshness"))
    for r in out:
        if (r["result"]["execution_status"] == "inconclusive"):
            r["surfaces"] = "standing"
    return out


# ---------------------------------------------------------------------------
# Process-side Finding -> validation_record bridge (contract/audit consolidation)
# ---------------------------------------------------------------------------
# The bigraph-schema contract-audit kernel (``bigraph_schema.contract_audit``) and
# the leveled study audits speak a ``Finding`` vocabulary
# (``severity``/``code``/``where``/``message``). This adapter folds a list of those
# Findings into ONE ``validation_record``, so the process-side audit composes with
# the validator layer instead of carrying a parallel result shape.

_FINDING_SEVERITY_RANK = {"error": 3, "warning": 2, "info": 1}


def _finding_field(f, key, default=""):
    """Read a Finding field, duck-typed (a dataclass instance OR a dict)."""
    if isinstance(f, dict):
        return f.get(key, default)
    return getattr(f, key, default)


def record_from_findings(*, type: str, scope: str, target: str, findings: list,
                         validator_id: str, recommendations: list | None = None,
                         evidence: list | None = None) -> dict:
    """Fold bigraph-schema-style ``Finding``s into one ``validation_record``.

    ``execution_status`` is the worst severity present: any ``error`` -> ``failed``,
    else any ``warning`` -> ``inconclusive``, else ``passed`` (empty list -> passed).
    These are structural/interface checks, so ``scientific_judgment`` stays null;
    the caller must pass an execution-only ``type`` (``structural``/``computational``/
    ``visual``)."""
    worst = max((_FINDING_SEVERITY_RANK.get(str(_finding_field(f, "severity", "info")), 1)
                 for f in findings), default=0)
    status = "failed" if worst >= 3 else ("inconclusive" if worst == 2 else "passed")
    return validation_record(
        type=type, scope=scope, target=target,
        execution_status=status, scientific_judgment=None,
        criteria=sorted({str(_finding_field(f, "code")) for f in findings
                         if _finding_field(f, "code")}),
        findings=[f"{_finding_field(f, 'where')}: {_finding_field(f, 'message')}".strip(": ")
                  for f in findings],
        recommendations=list(recommendations or []),
        evidence=list(evidence or []),
        validator_id=validator_id)


@validator(type="structural", scope="study", id="structural.study.contract_face")
def _study_contract_face(ctx: ValidationContext) -> list[dict]:
    """A study's declared ``contract.face`` audited through the shared bigraph-schema
    kernel (``study.contract.study_face_findings`` -> ``audit_face``): port
    types/units/bounds parseable, predicates reference declared ports. One record
    per study that declares a face (no face -> not applicable, no record). Interface
    correctness only, so it asserts no ``scientific_judgment``."""
    from discovery_engine.study.contract import study_face_findings
    recs: list[dict] = []
    for slug, spec in (getattr(ctx, "studies", None) or {}).items():
        if not isinstance(spec, dict):
            continue
        face = (spec.get("contract") or {}).get("face")
        if not isinstance(face, dict) or not face:
            continue  # no declared face -> nothing to audit
        findings = study_face_findings(spec)  # core=None: pure type-string checks
        recs.append(record_from_findings(
            type="structural", scope="study", target=slug,
            findings=findings, validator_id="structural.study.contract_face",
            recommendations=(["fix the declared contract.face (see findings)"]
                             if findings else [])))
    return recs


#: evidence-integrity status (Phase-A ledger) -> execution_status.
_EVIDENCE_STATUS_EXEC = {
    "verified": "passed", "provisional": "inconclusive",
    "contradicted": "failed", "unsupported": "failed",
}


@validator(type="empirical", scope="claim", id="empirical.claim.evidence_integrity",
           surfaces="frontier")
def _evidence_integrity(ctx: ValidationContext) -> list[dict]:
    """Each finding classified against its registered runs — the Phase-A evidence
    ledger (``ctx.evidence_state``, derived once and passed in): VERIFIED (value
    matches a graded run) / PROVISIONAL (no resolvable run) / CONTRADICTED (value
    violates the test) / UNSUPPORTED (prose-only). An *integrity* check — does the
    claim trace to a real, matching run — so it asserts no ``scientific_judgment``;
    ``set-verdict`` owns the scientific verdict. A resolvable finding is standing
    feedback; an unresolved/contradicted one is an actionable frontier defect."""
    ledger = (getattr(ctx, "evidence_state", None) or {}).get("ledger") or []
    recs: list[dict] = []
    for row in ledger:
        if not isinstance(row, dict):
            continue
        status = str(row.get("status") or "").lower()
        exec_status = _EVIDENCE_STATUS_EXEC.get(status, "inconclusive")
        fid = row.get("finding") or "<finding>"
        study = row.get("study") or "<study>"
        rec = validation_record(
            type="empirical", scope="claim", target=f"claim:{study}/{fid}",
            execution_status=exec_status, scientific_judgment=None,
            criteria=[status] if status else [],
            findings=[row.get("reason") or status],
            recommendations=(["wire the finding's evidence to a registered run "
                              "(`discover reconcile-evidence`)"] if exec_status == "failed" else []),
            evidence=[{k: row[k] for k in ("measure", "observed", "measured_value", "evaluated_by")
                       if k in row}],
            validator_id="empirical.claim.evidence_integrity")
        # a resolvable-but-unverified finding is informational, not an actionable defect
        if exec_status != "failed":
            rec["surfaces"] = "standing"
        recs.append(rec)
    return recs


@validator(type="structural", scope="study", id="structural.study.observable_coverage")
def _observable_coverage(ctx: ValidationContext) -> list[dict]:
    """A study whose declared ``contract.face`` names ports its latest run does not
    EMIT (``observable_lint.observable_gaps`` over the run's observables, supplied
    pre-derived in ``ctx.workspace['run_observables']``). Interface coverage only —
    structural, no ``scientific_judgment``. A study with no declared face, or no
    readable run (observables ``None``), abstains (no record). Gaps are a warning
    (standing feedback), not an actionable frontier defect."""
    from discovery_engine.study.observable_lint import observable_gaps
    run_obs = (getattr(ctx, "workspace", None) or {}).get("run_observables") or {}
    recs: list[dict] = []
    for slug, spec in (getattr(ctx, "studies", None) or {}).items():
        if not isinstance(spec, dict):
            continue
        face = (spec.get("contract") or {}).get("face")
        if not isinstance(face, dict) or not face:
            continue  # no declared face -> not applicable
        observables = run_obs.get(slug)
        if observables is None:
            continue  # no readable run -> abstain (matches observable_lint)
        gaps = observable_gaps(face, observables)
        rec = validation_record(
            type="structural", scope="study", target=slug,
            execution_status=("inconclusive" if gaps else "passed"),
            scientific_judgment=None,
            criteria=["contract-observable"] if gaps else [],
            findings=list(gaps),
            recommendations=(["emit the declared contract.face ports, or narrow the face"]
                             if gaps else []),
            validator_id="structural.study.observable_coverage")
        if gaps:
            rec["surfaces"] = "standing"
        recs.append(rec)
    return recs


# ---------------------------------------------------------------------------
# Wrap-as-validators: the report linter + L0-L5 audit, one record vocabulary
# ---------------------------------------------------------------------------
# These wrap the EXISTING check machinery (50 linter checks; the L0-L5 audit)
# rather than rewriting it: the impure caller runs the checks once and places
# their findings on ``ctx.workspace`` (``lint_findings`` / ``reproducibility``);
# these validators adapt those findings into the one record vocabulary and
# register the linter/L0-L5 in the coverage matrix. They ABSTAIN when the heavy
# findings are absent (the default per-cycle slice carries only cheap facts), so
# they add zero per-cycle cost — the report path opts into deriving them.

_LINT_LEVEL_RANK = {"error": 3, "warning": 2, "info": 1}


def records_from_lint_findings(findings: list) -> list[dict]:
    """Group report-linter ``LintFinding``s (``level``/``study_slug``/``field_path``/
    ``message``/``check``) into ``validation_record``s, one per (scope, target):
    ``study_slug == '<workspace>'`` -> investigation scope, else study scope. Worst
    level sets execution_status (error->failed, warning->inconclusive, else passed).
    Structural, so no ``scientific_judgment``; an error is a frontier defect, a
    warning/info is standing feedback."""
    buckets: dict[tuple, list] = {}
    for f in findings:
        slug = _finding_field(f, "study_slug", "<workspace>")
        if slug in ("<workspace>", "", None):
            key = ("investigation", "investigation")
        else:
            key = ("study", slug)
        buckets.setdefault(key, []).append(f)
    recs: list[dict] = []
    for (scope, target), fs in buckets.items():
        worst = max((_LINT_LEVEL_RANK.get(str(_finding_field(f, "level", "info")), 1) for f in fs),
                    default=0)
        status = "failed" if worst >= 3 else ("inconclusive" if worst == 2 else "passed")
        rec = validation_record(
            type="structural", scope=scope, target=target,
            execution_status=status, scientific_judgment=None,
            criteria=sorted({str(_finding_field(f, "check")) for f in fs if _finding_field(f, "check")}),
            findings=[f"{_finding_field(f, 'field_path')}: {_finding_field(f, 'message')}".strip(": ")
                      for f in fs],
            validator_id=f"structural.{scope}.report_lint")
        if status != "failed":
            rec["surfaces"] = "standing"
        recs.append(rec)
    return recs


@validator(type="structural", scope="study", id="structural.study.report_lint")
def _report_lint_study(ctx: ValidationContext) -> list[dict]:
    """Study-scope report-linter findings (``ctx.workspace['lint_findings']``) as
    records. Abstains when the heavy lint pass was not derived into the slice."""
    findings = (getattr(ctx, "workspace", None) or {}).get("lint_findings")
    if not findings:
        return []
    return [r for r in records_from_lint_findings(findings) if r["scope"] == "study"]


@validator(type="structural", scope="investigation", id="structural.investigation.report_lint")
def _report_lint_investigation(ctx: ValidationContext) -> list[dict]:
    """Workspace/investigation-scope report-linter findings as records (abstains
    when the lint pass was not derived)."""
    findings = (getattr(ctx, "workspace", None) or {}).get("lint_findings")
    if not findings:
        return []
    return [r for r in records_from_lint_findings(findings) if r["scope"] == "investigation"]


def records_from_l0l5(report) -> list[dict]:
    """Adapt an L0-L5 reproducibility ``AuditReport`` (``.findings`` of
    bigraph-schema ``Finding``s carrying ``level`` L0..L5) into records, one per
    study (grouped by the finding's ``where``). Reuses :func:`record_from_findings`
    per study. Structural: reproducibility obligations, not scientific truth."""
    findings = getattr(report, "findings", None)
    if findings is None and isinstance(report, dict):
        findings = report.get("findings")
    findings = findings or []
    by_study: dict[str, list] = {}
    for f in findings:
        where = str(_finding_field(f, "where", "") or "")
        study = where.split(".", 1)[0].split(":", 1)[0].strip() or "<workspace>"
        by_study.setdefault(study, []).append(f)
    recs: list[dict] = []
    for study, fs in by_study.items():
        rec = record_from_findings(
            type="structural", scope="study", target=study,
            findings=fs, validator_id="structural.study.reproducibility")
        if rec["result"]["execution_status"] != "failed":
            rec["surfaces"] = "standing"
        recs.append(rec)
    return recs


@validator(type="structural", scope="study", id="structural.study.reproducibility")
def _reproducibility(ctx: ValidationContext) -> list[dict]:
    """The L0-L5 reproducibility audit (``ctx.workspace['reproducibility']``) as
    records (abstains when the heavy audit was not derived into the slice)."""
    report = (getattr(ctx, "workspace", None) or {}).get("reproducibility")
    if not report:
        return []
    return records_from_l0l5(report)


@validator(type="structural", scope="component", id="structural.component.contract_completeness")
def _component_contract_completeness(ctx: ValidationContext) -> list[dict]:
    """A registered process/composite's declared contract audited through the
    bigraph-schema kernel (``contract_audit.audit_contract`` -> completeness: typed
    ports + predicate conditions). Reads the per-component audits a core-bearing
    caller derived into ``ctx.workspace['component_audits']`` (each
    ``{target, findings, grade?}``, ``findings`` being bigraph-schema ``Finding``s);
    abstains when absent — the pure cycle carries no core, so a core-bearing path
    (the workbench env-worker) feeds it. Interface completeness only, so no
    ``scientific_judgment``; an under-specified contract is standing feedback, a
    malformed one (an ``error`` finding) is an actionable defect."""
    audits = (getattr(ctx, "workspace", None) or {}).get("component_audits")
    if not audits:
        return []
    recs: list[dict] = []
    for entry in audits:
        if not isinstance(entry, dict):
            continue
        target = str(entry.get("target") or "<component>")
        grade = entry.get("grade")
        rec = record_from_findings(
            type="structural", scope="component", target=target,
            findings=entry.get("findings") or [],
            validator_id="structural.component.contract_completeness",
            evidence=([{"completeness": grade}] if grade is not None else None))
        if rec["result"]["execution_status"] != "failed":
            rec["surfaces"] = "standing"
        recs.append(rec)
    return recs
