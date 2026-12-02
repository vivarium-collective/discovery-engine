"""C1 — engine-local adapter catalog over process-bigraph's Translator registry.

The catalog re-exposes process-bigraph's REAL registry (``core.translator_registry``):
adapters register as Translators INTO it and are queried OVER it. There is NO
parallel/shadow registry dict — the hard guardrail. (C2 adds the full contract
field-set + the coupling guard; C3 the seed battery.)
"""
from __future__ import annotations

import process_bigraph as pb

from discovery_engine.composition.adapter_catalog import (
    AdapterContract, find_adapters, get_adapter, list_adapters, register_adapter)


def _core():
    return pb.allocate_core()


def _iface(id="amount_to_conc", qk="amount->concentration"):
    # an interface-class adapter (same quantity, different representation)
    return AdapterContract(
        id=id, source="float", target="float", adapter_class="interface",
        quantity_kind=qk, units="mM", cross_fn=lambda value, **kw: value)


# --------------------------------------------------------------------------- #
# register INTO process-bigraph's real registry (same registry, no shadow)
# --------------------------------------------------------------------------- #

def test_register_adapter_lands_in_process_bigraph_translator_registry():
    core = _core()
    register_adapter(core, _iface())
    # discoverable through process-bigraph's OWN registry — same registry
    assert "amount_to_conc" in core.translator_registry
    assert "amount_to_conc" in core.list_processes.__self__.translator_registry  # same object


def test_registered_adapter_is_a_real_translator_applicable_via_core():
    core = _core()
    register_adapter(core, _iface())
    t = core.translator_registry["amount_to_conc"]
    assert t.source == "float" and t.target == "float"  # typed crossing is the real Translator


# --------------------------------------------------------------------------- #
# query OVER the real registry — no module-global shadow dict
# --------------------------------------------------------------------------- #

def test_catalog_reads_the_core_registry_not_a_shadow():
    core = _core()
    register_adapter(core, _iface())
    assert [c.id for c in list_adapters(core)] == ["amount_to_conc"]
    # a SECOND fresh core shares no state with the first → the catalog keeps no
    # module-global registry (the guardrail: one registry, the core's own).
    core2 = _core()
    assert list_adapters(core2) == []
    assert get_adapter(core2, "amount_to_conc") is None


def test_find_adapters_by_contract_metadata():
    core = _core()
    register_adapter(core, _iface(id="a1", qk="amount->concentration"))
    register_adapter(core, _iface(id="a2", qk="flux->rate"))
    assert [c.id for c in find_adapters(core, quantity_kind="flux->rate")] == ["a2"]
    assert [c.id for c in find_adapters(core, adapter_class="interface")] == ["a1", "a2"]


def test_get_adapter_returns_the_contract():
    core = _core()
    register_adapter(core, _iface())
    c = get_adapter(core, "amount_to_conc")
    assert c is not None and c.id == "amount_to_conc" and c.adapter_class == "interface"
    assert get_adapter(core, "nope") is None


def test_a_raw_non_adapter_translator_is_not_listed_as_an_adapter():
    # a translator registered directly (no adapter contract) must not masquerade as
    # an adapter in the catalog — the catalog surfaces contract-bearing adapters only.
    from bigraph_schema.translator import Translator
    core = _core()
    core.register_translator(Translator(id="raw", source="float", target="float",
                                        mode="total", cross_fn=lambda v, **k: v))
    register_adapter(core, _iface())
    ids = [c.id for c in list_adapters(core)]
    assert "amount_to_conc" in ids and "raw" not in ids
