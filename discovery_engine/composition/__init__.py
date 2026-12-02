"""Compositional discovery (Round-4 track C): acquire, adapt, compose and validate
heterogeneous components. Engine-local staging home during the trial — adapters
register INTO and are queried OVER process-bigraph's real Translator registry
(``core.translator_registry``); nothing here keeps a parallel registry. Validated
seed adapters are promoted to a shared ecosystem package only by a later,
operator-gated step.
"""
from discovery_engine.composition.adapter_catalog import (  # noqa: F401
    AdapterContract, find_adapters, get_adapter, list_adapters, register_adapter)
