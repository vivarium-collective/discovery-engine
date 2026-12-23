"""Drift gate for the architecture inventory (docs/operation-crosswalk.json).

Response to the Dec-2026 Architecture & Roadmap review (work packages N1/N2): every
registered `discover` CLI verb must declare which of the six canonical scientific
operations, cross-cutting service, projection, or non-scientific diagnostic/maintenance
action it realizes. This test fails when a new verb is added without a crosswalk entry
(so proliferation can't slip in unmapped) and when a crosswalk entry names a verb that no
longer exists (so the inventory can't silently rot). It is pure static analysis — it reads
the CLI source and the JSON; it runs nothing.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
_CLI = _ROOT / "discovery_engine" / "discover" / "cli.py"
_CROSSWALK = _ROOT / "docs" / "operation-crosswalk.json"

_ADD_PARSER = re.compile(r'add_parser\(\s*["\']([a-z0-9-]+)["\']')


def _cli_verbs() -> set[str]:
    return set(_ADD_PARSER.findall(_CLI.read_text(encoding="utf-8")))


def _crosswalk() -> dict:
    return json.loads(_CROSSWALK.read_text(encoding="utf-8"))


def test_every_cli_verb_is_mapped() -> None:
    verbs = _cli_verbs()
    mapped = set(_crosswalk()["verbs"])
    unmapped = sorted(verbs - mapped)
    assert not unmapped, (
        f"these `discover` verbs have no entry in docs/operation-crosswalk.json: {unmapped}. "
        "Add each to the crosswalk (which operation/service does it realize?) before merging."
    )


def test_no_stale_crosswalk_entries() -> None:
    verbs = _cli_verbs()
    mapped = set(_crosswalk()["verbs"])
    stale = sorted(mapped - verbs)
    assert not stale, (
        f"docs/operation-crosswalk.json names verbs that no longer exist in the CLI: {stale}."
    )


def test_crosswalk_values_are_valid() -> None:
    cw = _crosswalk()
    ops = set(cw["operations"])
    services = set(cw["services"])
    classes = set(cw["classes"])
    for verb, entry in cw["verbs"].items():
        cls = entry.get("class")
        assert cls in classes, f"{verb}: invalid class {cls!r}"
        assert entry.get("status") in {"implemented", "partial", "unverified"}, \
            f"{verb}: invalid status {entry.get('status')!r}"
        if cls == "operation":
            assert entry.get("operation") in ops, \
                f"{verb}: class 'operation' needs a valid operation, got {entry.get('operation')!r}"
        elif cls == "service":
            assert entry.get("service") in services, \
                f"{verb}: class 'service' needs a valid service, got {entry.get('service')!r}"
