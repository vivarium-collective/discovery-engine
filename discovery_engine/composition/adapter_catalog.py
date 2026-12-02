"""C1 — headless adapter catalog over process-bigraph's Translator registry.

An **adapter** is a declared, typed crossing between two schema types — exactly
process-bigraph's ``Translator`` kernel (``bigraph_schema.translator.Translator`` +
``Core.register_translator`` / ``Core.translator_registry`` / ``Core.cross``). This
module does NOT introduce a new registry: it registers adapters as Translators INTO
``core.translator_registry`` and queries OVER it. The adapter CONTRACT (the mandate's
field set) rides on the registered Translator, so there is exactly one registry — the
core's own — and no shadow dict (the hard reuse guardrail).

Three adapter classes (declared on the contract; enforced in C2):
  - ``interface`` — translate equivalent quantities (same quantity, different
    representation); Translator ``mode`` total/widening.
  - ``scale``     — aggregate/interpolate/resample; Translator ``mode`` lossy, so the
    kernel natively requires ``loss`` (C2 adds ``uncertainty`` on top).
  - ``coupling``  — relate DISTINCT scientific quantities; requires evidence /
    calibration / alternatives (C2's "not a disguised unit conversion" guard).

C1 is the catalog + a minimal contract keyed on the Translator's own fields; C2 adds
the full field set and the per-class validation guards; C3 seeds ~5-8 families.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from bigraph_schema.translator import Translator

#: the mandate's three adapter classes (I / II / III).
ADAPTER_CLASSES = ("interface", "scale", "coupling")

#: attribute under which the AdapterContract rides on a registered Translator — this
#: is how contract metadata travels WITHOUT a second registry.
_CONTRACT_ATTR = "adapter_contract"


@dataclass
class AdapterContract:
    """The C1 (minimal) adapter contract — identity + the typed crossing it declares.

    Keyed on the Translator's own fields (``id``/``source``/``target``/``mode``/
    ``loss``/``cross_fn``) plus the classification and quantity metadata the catalog
    queries on. C2 extends this with the full mandate field set
    (identity/version, update semantics, preconditions, invariants, assumptions,
    validity scope, provenance, tests; scale: uncertainty; coupling: evidence/
    calibration/alternatives) and enforces completeness per class.
    """
    id: str
    source: Any
    target: Any
    adapter_class: str
    cross_fn: Callable | None = None
    quantity_kind: str | None = None
    units: str | None = None
    mode: str | None = None
    loss: str | None = None

    def translator_mode(self) -> str:
        """The Translator mode this adapter crosses in. Explicit ``mode`` wins; else a
        scale adapter is ``lossy`` (kernel then requires ``loss``), others ``total``."""
        if self.mode:
            return self.mode
        return "lossy" if self.adapter_class == "scale" else "total"


def register_adapter(core: Any, contract: AdapterContract) -> Translator:
    """Register ``contract`` as a Translator in ``core.translator_registry`` (the REAL
    registry) and carry the contract on the registered Translator. Returns the Translator.

    Reuses ``core.register_translator`` so the kernel's validation applies (source/target
    must resolve to compiled schemas; a ``lossy`` crossing must declare ``loss``). No
    shadow registry: the contract rides on the stored Translator via ``_CONTRACT_ATTR``.
    """
    t = Translator(
        id=contract.id, source=contract.source, target=contract.target,
        mode=contract.translator_mode(), cross_fn=contract.cross_fn, loss=contract.loss)
    # attach the contract to the Translator object BEFORE registering (object.__setattr__
    # works whether or not Translator is frozen) — travels with it in the one registry.
    object.__setattr__(t, _CONTRACT_ATTR, contract)
    core.register_translator(t)
    return t


def _contract_of(translator: Any) -> AdapterContract | None:
    c = getattr(translator, _CONTRACT_ATTR, None)
    return c if isinstance(c, AdapterContract) else None


def list_adapters(core: Any) -> list[AdapterContract]:
    """Every contract-bearing adapter in ``core.translator_registry`` (sorted by id).
    Raw Translators without an adapter contract are not surfaced as adapters."""
    out = [c for c in (_contract_of(t) for t in core.translator_registry.values())
           if c is not None]
    return sorted(out, key=lambda c: c.id)


def find_adapters(core: Any, *, adapter_class: str | None = None,
                  quantity_kind: str | None = None, source: Any = None,
                  target: Any = None) -> list[AdapterContract]:
    """Headless query over the registry: adapters matching every provided criterion."""
    res = []
    for c in list_adapters(core):
        if adapter_class is not None and c.adapter_class != adapter_class:
            continue
        if quantity_kind is not None and c.quantity_kind != quantity_kind:
            continue
        if source is not None and c.source != source:
            continue
        if target is not None and c.target != target:
            continue
        res.append(c)
    return res


def get_adapter(core: Any, adapter_id: str) -> AdapterContract | None:
    """The adapter contract registered under ``adapter_id``, or ``None``."""
    t = core.translator_registry.get(adapter_id)
    return _contract_of(t) if t is not None else None
