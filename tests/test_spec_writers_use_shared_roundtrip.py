"""Guard: every ruamel round-trip spec writer goes through the one shared config.

The canonical round-trip YAML (``study.io._roundtrip_yaml`` / ``update_yaml_atomic``)
carries two things a bare ``ruamel.yaml.YAML()`` does NOT:

- ``indent(mapping=2, sequence=2, offset=0)`` — matches ``safe_dump``'s on-disk shape, so a
  one-field edit is a minimal diff instead of a whole-file reflow (ruamel's default is
  ``sequence=4, offset=2``, which reindents every block sequence); and
- a ``str`` representer that single-quotes an inserted plain string ``safe_load`` would
  otherwise re-read as a bool/null/number (``rationale: no`` -> ``False`` corruption).

Several spec writers once hand-rolled their own ``YAML()`` and so silently re-introduced both
bugs on the very files the central helper protects. This test fails if any module under
``discovery_engine/`` constructs a ruamel ``YAML()`` directly again — the only allowed
construction site is the factory in ``study/io.py``. Route new writers through
``study.io._roundtrip_yaml()`` / ``update_yaml_atomic`` (or the re-export ``_common._ruamel``).
"""
from __future__ import annotations

import ast
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent / "discovery_engine"

# The sole legitimate construction site — the factory every other writer delegates to.
ALLOWED = {PKG / "study" / "io.py"}


def _constructs_ruamel_yaml(node: ast.AST) -> bool:
    """True if ``node`` is a call ``YAML(...)`` or ``*.YAML(...)`` (the ruamel constructor)."""
    if not isinstance(node, ast.Call):
        return False
    fn = node.func
    if isinstance(fn, ast.Name):
        return fn.id == "YAML"
    if isinstance(fn, ast.Attribute):
        return fn.attr == "YAML"
    return False


def test_no_bare_ruamel_yaml_construction_outside_io():
    offenders: list[str] = []
    for py in PKG.rglob("*.py"):
        if py in ALLOWED:
            continue
        tree = ast.parse(py.read_text(encoding="utf-8"), filename=str(py))
        for node in ast.walk(tree):
            if _constructs_ruamel_yaml(node):
                offenders.append(f"{py.relative_to(PKG.parent)}:{node.lineno}")
    assert not offenders, (
        "ruamel YAML() constructed outside study/io.py — route the writer through "
        "study.io._roundtrip_yaml()/update_yaml_atomic so it keeps the shared indent + "
        "bool-string quote guard:\n  " + "\n  ".join(offenders)
    )
