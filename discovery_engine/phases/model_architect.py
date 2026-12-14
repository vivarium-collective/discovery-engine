"""Model architect — Discovery Engine 2.0, Wave 2 (Cycle N+1 Phase D).

Capability-driven model acquisition: given a ``ModelBuildRequest`` (required
mechanisms + observables), query a catalog built from the campaign's own study
composites by *capability signature* (not keyword matching alone), and choose a
route per mechanism — **reuse** a catalog component, **wrap** a partial match, or
**build** a missing one. Records an immutable, content-addressed ``ModelVersion``.

Derive-first: catalog + search + routing are pure projections over the loaded study
specs; nothing is executed and no component is written. "Coupling quality is a
scientific question: an individually validated module can still form an invalid
composite" — ``validate_coupling`` flags mixed formalisms with no coupling contract.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import re
from typing import Any

from discovery_engine.phases.hypotheses import _as_list

REUSE = "reuse"
WRAP = "wrap"
BUILD = "build"

# E2.1: install tiers. A curated module installs automatically; anything else is
# review-gated before the engine installs it.
CURATED = "curated"
ECOSYSTEM = "ecosystem"

# Mechanism -> capability synonyms. A component *provides* a mechanism if any synonym
# appears in its capability signature (composite name tokens + topic/concept + observables).
# The framework ships NO domain vocabulary: a workspace supplies its own via
# ``register_synonyms``. With nothing registered a mechanism matches only itself.
_SYNONYMS: dict[str, tuple[str, ...]] = {}


def register_synonyms(mapping: dict[str, "tuple[str, ...] | list[str]"], *, replace: bool = False) -> None:
    """Register mechanism -> synonym tuples. Merges (union) with existing entries
    unless ``replace`` is true, in which case the whole table is replaced."""
    if replace:
        _SYNONYMS.clear()
    for mech, syns in mapping.items():
        merged = list(_SYNONYMS.get(mech, ()))
        merged += [x for x in syns if x not in merged]
        _SYNONYMS[mech] = tuple(merged)


def clear_synonyms() -> None:
    """Reset to the neutral (empty) default."""
    _SYNONYMS.clear()


def ModelBuildRequest(*, question_id: str, required_mechanisms: list[str],
                      required_observables: list[str] | None = None,
                      candidate_formalisms: list[str] | None = None,
                      acquisition_policy: list[str] | None = None,
                      validation: list[str] | None = None,
                      alternatives_required: int = 2) -> dict:
    """Build a ModelBuildRequest record (the Phase-D capability specification)."""
    return {
        "question_id": question_id,
        "required_mechanisms": list(required_mechanisms),
        "required_observables": list(required_observables or []),
        "candidate_formalisms": list(candidate_formalisms or ["ODE", "FBA", "PDE", "ABM", "CPM"]),
        "acquisition_policy": list(acquisition_policy or [REUSE, WRAP, BUILD]),
        "validation": list(validation or ["units", "conservation", "convergence", "baseline", "controls"]),
        "alternatives_required": alternatives_required,
    }


def _tokens(s: Any) -> set[str]:
    return set(t for t in re.split(r"[^a-z0-9]+", str(s or "").lower()) if len(t) > 2)


def _top_importable(composite: str) -> bool:
    """True when the composite's top-level package can be located (find_spec only)."""
    try:
        return importlib.util.find_spec(composite.split(".")[0]) is not None
    except Exception:  # noqa: BLE001 — a broken intermediate package isn't resolvable
        return False


def resolve_composite(composite: str, ws_root) -> dict:
    """Does this composite's module exist? Pure: ``importlib.util.find_spec`` only, never
    imports composite code. ``composite`` is a dotted ``pkg.module.name`` path; the module is
    everything before the last dot. ``ws_root`` is accepted for API symmetry (resolution uses
    the current environment's import path)."""
    out = {"resolves": False, "module": None, "spec_path": None}
    if not composite or not isinstance(composite, str) or "." not in composite:
        return out
    module = composite.rsplit(".", 1)[0]
    if not _top_importable(composite):
        return out
    try:
        spec = importlib.util.find_spec(module)
    except Exception:  # noqa: BLE001 — module (or intermediate) not importable
        return out
    if spec is None:
        return out
    return {"resolves": True, "module": module, "spec_path": getattr(spec, "origin", None)}


def _resolve_ecosystem_index(explicit=None):
    """Locate the viva- ecosystem-index.json (the registry of reusable ecosystem modules):
    an explicit path, then $VIVA_ECOSYSTEM_INDEX, then the user cache
    (~/.viva/ecosystem-index.json, populated by ``discover ecosystem-refresh`` — machine-wide
    and independent of what each workspace venv has installed), then the installed
    viva_marketplace / viva_catalog package data. Returns a Path or None (None → the cycle
    behaves as before)."""
    import os
    from pathlib import Path
    cands = []
    if explicit:
        cands.append(Path(explicit))
    env = os.environ.get("VIVA_ECOSYSTEM_INDEX")
    if env:
        cands.append(Path(env))
    cands.append(_ecosystem_cache_path())  # user cache: machine-wide, venv-independent
    for pkg in ("viva_marketplace", "viva_catalog"):
        try:
            import importlib.resources as _ir
            p = _ir.files(pkg) / "ecosystem-index.json"
            if p.is_file():
                cands.append(Path(str(p)))
        except Exception:  # noqa: BLE001 — package absent / no such resource
            pass
    for c in cands:
        try:
            if c and c.is_file():
                return c
        except Exception:  # noqa: BLE001
            continue
    return None


def _ecosystem_cache_path():
    from pathlib import Path
    return Path.home() / ".viva" / "ecosystem-index.json"


def refresh_ecosystem_index(source=None, dest=None):
    """Populate the user ecosystem-index cache so EVERY workspace on this machine resolves it,
    independent of what each venv has installed (this is the provisioning step that makes the
    reuse-preference gate fire in practice). Copies the index from ``source`` (an explicit path)
    or, failing that, the installed viva_catalog / viva_marketplace package data, into ``dest``
    (default ~/.viva/ecosystem-index.json). Keeping the SOURCE current — re-scanning the
    ecosystem — is viva-catalog's job; this pulls the latest available snapshot into the cache.
    Returns the written path (str) or None when no readable source was found."""
    import json
    import shutil
    from pathlib import Path
    src = None
    if source and Path(source).is_file():
        src = Path(source)
    if src is None:
        for pkg in ("viva_catalog", "viva_marketplace"):
            try:
                import importlib.resources as _ir
                p = _ir.files(pkg) / "ecosystem-index.json"
                if p.is_file():
                    src = Path(str(p))
                    break
            except Exception:  # noqa: BLE001
                continue
    if src is None:
        return None
    try:
        json.loads(src.read_text())  # refuse to cache a non-JSON source
    except Exception:  # noqa: BLE001
        return None
    out = Path(dest) if dest else _ecosystem_cache_path()
    out.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, out)
    return str(out)


def ecosystem_catalog(index_path=None) -> list[dict]:
    """Reusable components from the viva- ECOSYSTEM, in the same shape as the campaign
    catalog so ``search_components`` / ``choose_acquisition_route`` treat an ecosystem module
    as a first-class reuse/wrap candidate (not just the campaign's own composites). Each
    exported process / step / composite becomes one component whose capability tokens come
    from its own + its package's name and description. Returns ``[]`` when no index resolves
    (graceful — sourcing then considers only local components, as before)."""
    path = _resolve_ecosystem_index(index_path)
    if path is None:
        return []
    try:
        data = json.loads(path.read_text())
    except Exception:  # noqa: BLE001 — unreadable/not JSON → behave as if absent
        return []
    repos = data.get("repos") if isinstance(data, dict) else (data if isinstance(data, list) else [])
    out: list[dict] = []
    for repo in repos or []:
        if not isinstance(repo, dict):
            continue
        pkg = str(repo.get("name") or repo.get("repo") or "")
        if not pkg:
            continue
        pkg_tokens = _tokens(pkg) | _tokens(repo.get("description"))
        for kind in ("processes", "steps", "composites"):
            for comp in _as_list(repo.get(kind)):
                name = comp.get("name") if isinstance(comp, dict) else str(comp)
                if not name:
                    continue
                desc = comp.get("description") if isinstance(comp, dict) else ""
                tags = {str(t).lower() for t in _as_list(repo.get("tags"))}
                tier = CURATED if (repo.get("tier") == CURATED or "curated" in tags) else ECOSYSTEM
                out.append({
                    "id": name, "composite": f"{pkg}::{name}", "source": "ecosystem",
                    "package": pkg, "kind": kind[:-1],
                    "capability": sorted(pkg_tokens | _tokens(name) | _tokens(desc)),
                    "observables": [], "fidelity": None, "fidelities": [],
                    "builds": [], "studies": [], "study": None, "resolves": False,
                    # E2.1: the installable identity — dist is the distribution to install,
                    # version pins it (None = unpinned/latest), tier gates auto-vs-review install.
                    "install_hint": pkg, "dist": str(repo.get("dist") or pkg),
                    "version": repo.get("version"), "tier": tier,
                })
    return out


def reuse_candidates(mechanism: str, catalog: list[dict]) -> list[dict]:
    """Ecosystem components that could provide ``mechanism`` — ANY capability-token overlap,
    ranked by overlap size. Weaker than ``_provides`` (whose threshold routes strong matches
    to reuse/wrap first); this catches the near-misses so a BUILD route can surface "reuse X
    before building new" (the reuse-preference gate)."""
    mt = _tokens(mechanism)
    if not mt:
        return []
    scored = []
    for c in catalog:
        if c.get("source") != "ecosystem":
            continue
        overlap = mt & set(c.get("capability", []))
        if overlap:
            scored.append((len(overlap), c))
    scored.sort(key=lambda x: (-x[0], x[1].get("id", "")))
    return [c for _, c in scored]


def build_catalog(studies: dict, ws_root=None, *, include_ecosystem: bool = True,
                  ecosystem_index=None) -> list[dict]:
    """Derive a capability catalog from the campaign's study arms. One component per
    (study, composite): its capability signature is the composite-name tokens plus
    the study's topic/concept/title tokens plus its declared observables."""
    by_comp: dict[str, dict] = {}
    for slug, spec in (studies or {}).items():
        if not isinstance(spec, dict):
            continue
        ctx = _tokens(spec.get("topic")) | _tokens(spec.get("concept")) | _tokens(spec.get("title"))
        obs = [o for o in _as_list(spec.get("observables")) if isinstance(o, str)]
        obs += [str(spec.get("model_observable"))] if spec.get("model_observable") else []
        for arm in _as_list(spec.get("baseline")) + _as_list(spec.get("variants")):
            if not isinstance(arm, dict):
                continue
            comp = arm.get("composite")  # a real composite path, not a `base:` reference to another arm
            if not comp or "." not in str(comp):
                continue
            # The same composite serves several studies (e.g. metabolite exchange backs both the
            # metabolic and the reaction-diffusion study) — UNION their capability contexts.
            entry = by_comp.setdefault(comp, {
                "id": comp.split(".")[-1], "composite": comp, "study": slug,
                "studies": [], "fidelities": set(), "_cap": set(_tokens(comp)), "_obs": set(),
                "_builds": set()})
            # `builds`: mechanisms a generator/template composite can derive (author-declared on
            # the study or arm) -- the signal that makes a capability gap `derivable`.
            entry["_builds"] |= {str(b) for b in _as_list(spec.get("builds")) + _as_list(arm.get("builds"))}
            entry["studies"].append(slug)
            if spec.get("fidelity") or arm.get("fidelity"):
                entry["fidelities"].add(spec.get("fidelity") or arm.get("fidelity"))
            entry["_cap"] |= ctx | set(t for o in obs for t in _tokens(o))
            entry["_obs"] |= set(obs)
    catalog: list[dict] = []
    for comp, e in by_comp.items():
        fids = sorted(f for f in e["fidelities"] if f)
        catalog.append({
            "id": e["id"], "composite": comp, "study": e["study"], "studies": e["studies"],
            "fidelity": fids[0] if fids else None, "fidelities": fids,
            "capability": sorted(e["_cap"]), "observables": sorted(e["_obs"]),
            "builds": sorted(e["_builds"]),
        })
        if ws_root is not None:
            catalog[-1].update(resolve_composite(comp, ws_root))
    if include_ecosystem:
        # Make reuse of EXISTING ecosystem modules first-class in sourcing: the router then
        # routes a strong ecosystem match to reuse/wrap instead of defaulting to build.
        catalog += ecosystem_catalog(ecosystem_index)
    return catalog


def _provides(component: dict, mechanism: str) -> int:
    """How strongly a component provides a mechanism (0 = not, higher = stronger).

    Two regimes:
    - A mechanism with REGISTERED synonyms (author-declared domain vocabulary) uses the
      fuzzy synonym match — the workspace opted into that vocabulary, so its loose matching
      is intentional.
    - A mechanism with NO registered synonym is matched by honest token COVERAGE: every
      one of the mechanism's tokens must be a capability token (the same bar gap-closing
      uses in ``capability_gaps.process_present``). This removes the "lexical catalog"
      false positive where a novel COMPOUND mechanism (e.g. ``adhesion_and_membrane_mechanics``)
      matched any component that merely shared a single incidental word (``membrane``) via
      the old ``c in s`` substring test, routing it to WRAP so no capability gap ever fired.
      A genuinely-provided slug whose words ARE the component's capability
      (``rate-law-fitter`` ↔ ``[rate, law, fitter]``) is still covered.
    """
    cap = set(component.get("capability", []))
    syns = _SYNONYMS.get(mechanism)
    if syns:
        return sum(1 for s in set(syns) if any(s in c or c in s for c in cap))
    mt = _tokens(mechanism)
    cap_tokens = {t for c in cap for t in _tokens(c)}
    return 1 if (mt and mt <= cap_tokens) else 0


def provides(component: dict, mechanism: str) -> bool:
    """Public routing predicate: does ``component`` provide ``mechanism`` at all (fuzzy,
    synonym-aware; the same signal ``choose_acquisition_route`` ranks on)? NOT an exact
    presence check - gap closing uses ``capability_gaps.process_present``."""
    return _provides(component, mechanism) > 0


def search_components(request: dict, catalog: list[dict]) -> dict:
    """For each required mechanism, the catalog components that provide it, ranked
    by capability match then fidelity presence. Returns ``{mechanism: [components]}``."""
    out: dict[str, list[dict]] = {}
    for mech in request.get("required_mechanisms", []):
        ranked = sorted(
            ({**c, "_match": _provides(c, mech)} for c in catalog if _provides(c, mech) > 0),
            key=lambda c: (-c["_match"], 0 if c.get("fidelity") else 1, c["id"]))
        out[mech] = ranked
    return out


def _dist_installed(dist: str) -> bool:
    """Best-effort: is the distribution importable in this venv? Dist names hyphenate
    (``viva-cobra``) while import names underscore (``viva_cobra``) — try both."""
    if not dist:
        return False
    for name in (dist, dist.replace("-", "_")):
        try:
            if importlib.util.find_spec(name) is not None:
                return True
        except (ImportError, ValueError, ModuleNotFoundError):
            continue
    return False


def acquire_descriptor(component: dict | None) -> dict | None:
    """The installable ``{dist, component, version, tier}`` for a reusable catalog
    component, or ``None`` for a LOCAL campaign composite (already in the workspace —
    nothing to install). E2.1: makes a reuse/wrap route *applicable*, not just named."""
    if not isinstance(component, dict) or component.get("source") != "ecosystem":
        return None
    dist = component.get("dist") or component.get("install_hint") or component.get("package")
    if not dist:
        return None
    return {"dist": str(dist), "component": component.get("id"),
            "version": component.get("version"),          # None = unpinned / latest
            "tier": component.get("tier") or ECOSYSTEM}


def acquisition_plan(routes: dict, *, installed=None) -> list[dict]:
    """The DISTINCT distributions to install so the reuse/wrap ``routes`` apply.

    One entry per dist: ``{dist, component, version, tier, installed, gate, mechanisms,
    routes}``. ``gate`` is ``auto`` for a ``curated`` tier, ``review`` otherwise (the
    engine installs a curated module itself; anything else waits for an operator OK).
    ``installed`` flags a dist already importable (install is then a no-op). ``installed``
    (the arg) overrides the importability probe — inject it in tests."""
    probe = installed or _dist_installed
    seen: dict[str, dict] = {}
    for mech in sorted(routes):
        acq = (routes[mech] or {}).get("acquire")
        if not isinstance(acq, dict) or not acq.get("dist"):
            continue
        dist = acq["dist"]
        entry = seen.get(dist)
        if entry is None:
            entry = {**acq, "installed": bool(probe(dist)),
                     "gate": "auto" if acq.get("tier") == CURATED else "review",
                     "mechanisms": [], "routes": []}
            seen[dist] = entry
        entry["mechanisms"].append(mech)
        if routes[mech].get("route") not in entry["routes"]:
            entry["routes"].append(routes[mech].get("route"))
    return [seen[d] for d in sorted(seen)]


def components_without_composite(routes: dict) -> list[dict]:
    """E2.1 (c): the reused/wrapped components the routes pin that still need wiring into a
    composite. Returns one descriptor per DISTINCT reused component
    (``{dist, component, version, tier, mechanism, composite}``); EMPTY when fewer than two
    are reused (a single component is already its own model — nothing to compose, nothing to
    author). This is the trigger for an ``acquire_model`` request that authors the composite."""
    comps: list[dict] = []
    seen: set = set()
    for mech in sorted(routes):
        r = routes[mech] or {}
        if r.get("route") not in (REUSE, WRAP):
            continue
        acq = r.get("acquire")
        if not isinstance(acq, dict) or not acq.get("component"):
            continue
        key = (acq.get("dist"), acq.get("component"))
        if key in seen:
            continue
        seen.add(key)
        comps.append({**acq, "mechanism": mech, "composite": r.get("component")})
    return comps if len(comps) >= 2 else []


def acquire_model_components_context(components: list[dict], ws_root=None) -> dict:
    """The context an ``acquire_model`` request carries so a subagent can author the composite:
    each component's installable identity PLUS its port + config schemas (read read-only via
    :func:`model_inspect.inspect_component` when the component is importable; just the names
    when it is not yet installed). ``{components: [{id, dist, path, input_ports, output_ports,
    config_params, importable}]}``."""
    from discovery_engine.phases import model_inspect as _mi
    out: list[dict] = []
    for c in components or []:
        path = str(c.get("composite") or "").replace("::", ".")
        entry = {"id": c.get("component"), "dist": c.get("dist"), "path": path,
                 "importable": False, "input_ports": None, "output_ports": None,
                 "parameters": None}
        if path:
            try:
                contract = _mi.inspect_component(path, ws_root)
                entry.update(importable=contract.importable,
                             input_ports=contract.input_ports, output_ports=contract.output_ports,
                             parameters=contract.parameters)
            except Exception:  # noqa: BLE001 — not importable yet (pre-install) → carry the names
                pass
        out.append(entry)
    return {"components": out}


def _install_gate(entry: dict, curated) -> str:
    """auto vs review for a plan entry. ``curated`` (a set/predicate of curated dists,
    injected from the workbench's curated set) is authoritative when given — in it →
    auto, else review; absent, the entry's own tier-derived ``gate`` is used."""
    dist = entry.get("dist")
    if curated is not None:
        is_cur = (dist in curated) if not callable(curated) else bool(curated(dist))
        return "auto" if is_cur else "review"
    return entry.get("gate", "review")


def apply_acquisition_plan(plan: list[dict], *, install, refresh=None, curated=None) -> dict:
    """Apply an :func:`acquisition_plan` — install the auto-gated, not-yet-installed
    distributions, queue the rest for review, and refresh the catalog once if anything
    installed. E2.1 (b): the engine orchestrates; the impure work lives in injected seams,
    exactly like the filler and the CLI-verb applier, so the engine imports no installer.

    - ``install(dist, version) -> {ok: bool, ...}`` — the installer seam (the workbench's
      ``tool_install_module`` in the real path; a stub in tests). ``ok`` false → recorded
      as a failure with its error, never silently skipped.
    - ``refresh() -> Any`` — refresh the local catalog from installed distributions; called
      ONCE after ≥1 successful install (a refresh fault is caught → ``refreshed: False``).
    - ``curated`` — optional authoritative curated set/predicate; see :func:`_install_gate`.

    Returns ``{installed, queued_for_review, already, failed, refreshed}``. Pure control
    flow over the seams; deterministic for a given plan + seam behavior."""
    report: dict = {"installed": [], "queued_for_review": [], "already": [],
                    "failed": [], "refreshed": False}
    did_install = False
    for entry in plan or []:
        dist = entry.get("dist")
        if not dist:
            continue
        if entry.get("installed"):
            report["already"].append(dist)
            continue
        if _install_gate(entry, curated) != "auto":
            report["queued_for_review"].append(
                {"dist": dist, "tier": entry.get("tier"), "mechanisms": entry.get("mechanisms", [])})
            continue
        try:
            res = install(dist, entry.get("version")) or {}
        except Exception as e:  # noqa: BLE001 — an installer fault is a failure, not a crash
            res = {"ok": False, "error": f"installer raised: {e}"}
        if res.get("ok"):
            report["installed"].append({"dist": dist, "version": entry.get("version")})
            did_install = True
        else:
            report["failed"].append({"dist": dist,
                                      "error": res.get("error") or res.get("detail") or "install failed"})
    if did_install and refresh is not None:
        try:
            refresh()
            report["refreshed"] = True
        except Exception:  # noqa: BLE001 — a refresh fault doesn't undo the installs
            report["refreshed"] = False
    return report


def choose_acquisition_route(request: dict, catalog: list[dict]) -> dict:
    """Per mechanism, choose reuse / wrap / build.

    - **reuse**: a strong catalog match (match >= 2) — pin and reuse it.
    - **wrap**: a weak/partial match (match == 1) — an adapter around an existing
      component is needed (ports, units, step semantics).
    - **build**: no catalog component provides it — draft + implement a new module.

    A reuse/wrap route whose component is an ecosystem module also carries a structured,
    installable ``acquire`` descriptor (E2.1); a local-composite reuse has ``acquire: None``.
    """
    found = search_components(request, catalog)
    routes: dict[str, dict] = {}
    for mech in request.get("required_mechanisms", []):
        hits = found.get(mech, [])
        if hits and hits[0]["_match"] >= 2:
            c = hits[0]
            routes[mech] = {"route": REUSE, "component": c["composite"],
                            "acquire": acquire_descriptor(c),
                            "rationale": f"strong catalog match ({c['id']}); pin and reuse"}
        elif hits:
            c = hits[0]
            routes[mech] = {"route": WRAP, "component": c["composite"],
                            "acquire": acquire_descriptor(c),
                            "rationale": f"partial match ({c['id']}); wrap behind a shared "
                                         "observables/ports contract"}
        else:
            # Reuse-preference GATE: before sanctioning a build-new, surface ecosystem modules
            # whose capability overlaps the mechanism (near-misses the reuse/wrap threshold
            # didn't catch). Building new past an available module requires explicit justification.
            cands = reuse_candidates(mech, catalog)
            if cands:
                routes[mech] = {
                    "route": BUILD, "component": None, "gate": "reuse_preference",
                    "reuse_candidates": [
                        {"id": c["id"], "package": c["package"], "kind": c["kind"]}
                        for c in cands[:5]],
                    "rationale": (
                        "no LOCAL component provides this, but ecosystem modules may — "
                        + ", ".join(f"{c['package']}:{c['id']}" for c in cands[:3])
                        + ". REUSE or WRAP one, or record an explicit justification before "
                          "building new."),
                }
            else:
                routes[mech] = {"route": BUILD, "component": None,
                                "rationale": "no catalog component provides this mechanism; "
                                             "draft a mathematical spec + implement + validate"}
    return routes


def validate_coupling(routes: dict, catalog: list[dict]) -> list[str]:
    """Hybrid-coupling contract checks over the chosen components. Flags issues when
    reused/wrapped components span different fidelities/formalisms with no declared
    coupling contract — an individually valid module can still form an invalid composite."""
    issues: list[str] = []
    by_comp = {c["composite"]: c for c in catalog}
    chosen = [by_comp[r["component"]] for r in routes.values()
              if r.get("component") and r["component"] in by_comp]
    fidelities = {c.get("fidelity") for c in chosen if c.get("fidelity")}
    if len(fidelities) > 1:
        issues.append(f"coupling spans mixed fidelities {sorted(fidelities)} — declare state-port "
                      "map, units and synchronization (validate_coupling: units/conservation/sync)")
    if any(r["route"] == BUILD for r in routes.values()):
        built = [m for m, r in routes.items() if r["route"] == BUILD]
        issues.append(f"mechanisms to build ({', '.join(built)}) have no validated component yet — "
                      "run unit/dimensional/conservation/numerical tests before coupling")
    return issues


_MV_DENYLIST = {"seed", "seeds", "emitter", "out_dir", "n_steps"}


def _canonical_params(params: dict | None) -> dict:
    """Drop non-semantic run knobs (a seed is a replicate of the SAME model) and sort."""
    return {k: params[k] for k in sorted(params or {}) if k not in _MV_DENYLIST}


def routes_composite(routes: dict) -> str:
    """A stable composite identifier for a routed set of components."""
    return "+".join(sorted(str(r.get("component") or f"build:{m}") for m, r in routes.items()))


def model_version(composite: str, params: dict, *, parent_ids=(), origin=None) -> dict:
    """Content-addressed model identity: composite + canonical params. Pure.
    Validation is a property of evidence under a model (recorded on findings), not of the mv."""
    canon = _canonical_params(params)
    digest = hashlib.sha256(json.dumps({"composite": composite, "params": canon},
                                       sort_keys=True).encode()).hexdigest()[:16]
    return {"id": f"mv:{digest}", "composite": composite, "params": dict(params or {}),
            "parent_ids": list(parent_ids), "origin": origin}


_ORIGIN_KINDS = ("authored", "seeded", "refined", "revision")


def _study_origin(spec: dict) -> tuple[dict, str | None]:
    """(origin, parent study slug) for a study's baseline arm."""
    sf, rf, mc = spec.get("seeded_from"), spec.get("refined_from"), spec.get("model_change")
    if isinstance(mc, dict) and str(mc.get("ref") or "").startswith("rp:"):
        # Lineage parent stays derivable: seeded_from.study is the parent (set by build_seeded_study).
        # Caveat: _bind uses the parent's FIRST baseline arm mv, which equals the proposal's
        # affected_model_version in the normal case but not if that mv is a non-baseline arm.
        return {"kind": "revision", "ref": mc["ref"]}, ((sf if isinstance(sf, dict) else None)
                                                         or (rf if isinstance(rf, dict) else None) or {}).get("study")
    if isinstance(sf, dict) and sf.get("study"):
        return {"kind": "seeded", "ref": sf["study"]}, sf["study"]
    if isinstance(rf, dict) and rf.get("study"):
        return {"kind": "refined", "ref": rf["study"]}, rf["study"]
    return {"kind": "authored"}, None


def bind_model_versions(studies: dict) -> dict:
    """Bind every baseline + variant arm to a content-addressed model version.
    Pure. Returns ``{slug: {arm: model_version_dict}}`` (baseline arms first).
    A variant ``base:`` arm inherits that arm's composite and overlays its own params;
    a variant's parent is its study's baseline mv; a seeded/refined study's baseline
    takes the parent study's baseline mv as its parent."""
    studies = studies or {}
    memo: dict[str, dict] = {}

    def _arms(spec, key):
        return [a for a in _as_list(spec.get(key)) if isinstance(a, dict)]

    def _bind(slug: str, stack: tuple = ()) -> dict:
        if slug in memo:
            return memo[slug]
        spec = studies.get(slug)
        if not isinstance(spec, dict) or slug in stack:
            return {}
        origin, parent_slug = _study_origin(spec)
        parent_ids: list[str] = []
        if parent_slug and parent_slug in studies:
            pb = _bind(parent_slug, stack + (slug,))
            if pb:
                parent_ids = [next(iter(pb.values()))["id"]]
        raw: dict[str, tuple[str, dict]] = {}  # arm -> (composite, params)
        base_names = []
        for i, arm in enumerate(_arms(spec, "baseline")):
            name = str(arm.get("name") or ("baseline" if i == 0 else f"baseline{i}"))
            raw[name] = (arm.get("composite"), dict(arm.get("params") or {}))
            base_names.append(name)
        first_base = base_names[0] if base_names else None
        out: dict[str, dict] = {}
        for name in base_names:
            comp, params = raw[name]
            if comp:
                mv = model_version(comp, params, parent_ids=(), origin=origin)
                # never a self-referencing lineage edge (child identical to parent)
                out[name] = {**mv, "parent_ids": [p for p in parent_ids if p != mv["id"]]}
        for i, arm in enumerate(_arms(spec, "variants")):
            name = str(arm.get("name") or f"variant{i}")
            ref = arm.get("base")
            src = raw.get(ref) if ref in raw else (raw.get(first_base) if ref else None)
            comp = arm.get("composite") or (src[0] if src else None)
            if not comp or "." not in str(comp):
                continue
            params = {**(src[1] if src else {}), **(arm.get("params") or {})}
            raw[name] = (comp, params)
            anchor = out.get(ref) or (out.get(first_base) if first_base else None)
            mv = model_version(comp, params, parent_ids=[], origin={"kind": "authored"})
            pids = [anchor["id"]] if anchor and anchor["id"] != mv["id"] else []
            out[name] = {**mv, "parent_ids": pids}
        memo[slug] = out
        return out

    return {slug: _bind(slug) for slug in studies if isinstance(studies[slug], dict)}
