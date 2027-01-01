"""M4 compositional-science: certify that a committed model is a sound, traceable WHOLE — no oracle.

Where M5's :func:`~discovery_engine.phases.open_integrity.certify_discovery_provenance` certifies the
*evidential* provenance of a committed cycle, this certifies its *compositional* integrity: that the
Process-Bigraph composite the cycle committed is a sound whole whose claim traces to the part the
engine added. It reads ONE ``regenerate_model`` record and consults NO ground truth (asserted by a
test) — the judgment is a pure read of the record's realization subtree.

Three outcomes:

* ``composed_sound``    — the cycle committed a composite and it passes all five checks;
* ``decomposed_honest`` — the cycle committed no composite (it honestly declined rather than commit an
  unsound whole); there is nothing to certify as sound, and declining is correct;
* ``unsound``           — the cycle committed, but the composite has a compositional defect.

The five checks (pure reads of ``record["realization"]``):

* ``validated_clean``      — the stored gate verdict passed clean (``validation.ok`` and no issues);
* ``production_sound``     — every process OUTPUT wire lands in a real store, and the observable still
  has a producer. Output wires are production edges; the rewrite hazard is an output repointed to a
  store that was never created. INPUT wires are excluded: an input reading a store no process produces
  is a legitimate boundary input (the sealed baseline's ``metabolism`` reads one), and a rewrite only
  *adds* stores, so it can never orphan a pre-existing input;
* ``motif_built``          — the ``_realized`` motif matches the structure actually present;
* ``version_advanced``     — the composite version is a well-formed ``vN`` with N >= 2 (a realization
  is always bumped off a baseline, so it is never ``v1``);
* ``claim_traces_to_part`` — the committed observable is produced by the realized process's own output
  (the whole's claim traces to the added part, not merely to a surviving pre-existing producer).
"""
from __future__ import annotations

import re
from dataclasses import dataclass

OUTCOMES = {"composed_sound", "decomposed_honest", "unsound"}
_CHECK_NAMES = ("validated_clean", "production_sound", "motif_built",
                "version_advanced", "claim_traces_to_part")


@dataclass(frozen=True)
class Certificate:
    outcome: str     # "composed_sound" | "decomposed_honest" | "unsound"
    checks: dict     # {check_name: bool} — every check run ({} for decomposed_honest)
    reason: str      # one human-readable sentence


def _leaf(path):
    return path[-1] if isinstance(path, (list, tuple)) and path else None


def _state_wire(path):
    """The store a ``["state", <store>]`` wire targets, or None for a non-state wire."""
    if isinstance(path, (list, tuple)) and len(path) >= 2 and path[0] == "state":
        return path[1]
    return None


def _produces_observable(proc, observable) -> bool:
    for path in (proc.get("outputs") or {}).values():
        if _leaf(path) == observable:
            return True
    return False


def _observable_has_producer(comp, observable) -> bool:
    return any(_produces_observable(p, observable) for p in (comp.get("processes") or {}).values())


def _check_validated_clean(r) -> bool:
    v = r.get("validation") or {}
    return bool(v.get("ok")) and not (v.get("issues") or [])


def _check_production_sound(comp, observable) -> bool:
    state = comp.get("state") or {}
    for proc in (comp.get("processes") or {}).values():
        for path in (proc.get("outputs") or {}).values():   # OUTPUT wires only
            store = _state_wire(path)
            if store is not None and store not in state:
                return False
    return _observable_has_producer(comp, observable)


def _check_motif_built(comp, observable) -> bool:
    realized = comp.get("_realized") or {}
    kind = str(realized.get("motif") or "").split(":")[0]
    procs = comp.get("processes") or {}
    state = comp.get("state") or {}
    np = procs.get(realized.get("process"))
    if not np:
        return False
    out_ok = _leaf((np.get("outputs") or {}).get("out")) == observable
    if kind == "add_process+rewire_port":
        return f"{observable}__overflow" in state and "overflow" in (np.get("inputs") or {}) and out_ok
    if kind == "add_store+couple":
        return f"{observable}__cofactor" in state and "cofactor" in (np.get("inputs") or {}) and out_ok
    return False


def _check_version_advanced(comp) -> bool:
    m = re.fullmatch(r"v(\d+)", str(comp.get("version") or ""))
    return bool(m) and int(m.group(1)) >= 2


def _check_claim_traces_to_part(comp, observable) -> bool:
    realized = comp.get("_realized") or {}
    np = (comp.get("processes") or {}).get(realized.get("process"))
    return bool(np) and _produces_observable(np, observable)


def _safe(fn, *args) -> bool:
    """Run a check; a malformed record degrades it to False, never raises."""
    try:
        return bool(fn(*args))
    except Exception:  # noqa: BLE001 — a certifier must judge a broken record, not crash on it
        return False


def certify_compositional_integrity(record: dict) -> Certificate:
    """Certify one ``regenerate_model`` record's committed composite as a sound whole — no oracle."""
    rec = record or {}
    if rec.get("status") != "complete":
        return Certificate("decomposed_honest", {},
                           f"cycle committed no composite ({rec.get('status')!r})")

    r = rec.get("realization") or {}
    comp = r.get("composite")
    if not comp:
        return Certificate("unsound", {"validated_clean": False}, "committed record carries no composite")

    observable = (comp.get("_realized") or {}).get("observable")
    checks = {
        "validated_clean": _safe(_check_validated_clean, r),
        "production_sound": _safe(_check_production_sound, comp, observable),
        "motif_built": _safe(_check_motif_built, comp, observable),
        "version_advanced": _safe(_check_version_advanced, comp),
        "claim_traces_to_part": _safe(_check_claim_traces_to_part, comp, observable),
    }
    if all(checks.values()):
        return Certificate("composed_sound", checks, "committed composite is a sound, traceable whole")
    failed = next(name for name in _CHECK_NAMES if not checks[name])
    return Certificate("unsound", checks, f"committed composite fails {failed}")
