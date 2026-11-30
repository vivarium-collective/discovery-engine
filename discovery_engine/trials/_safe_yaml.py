"""Resilient study/investigation YAML loader for the trials (analyst) layer.

A single malformed ``study.yaml`` — e.g. an unquoted colon in a prose value authored by the
investigator — must NOT crash a trial-wide view (tracker / report / status). This loader returns the
parsed mapping, a visible ``{_parse_error, name}`` marker on a parse failure, or ``None`` when the file
is absent — it never raises. The marker is truthy so existing ``... or {}`` call sites keep working, and
a field-tree render shows the study as parse-errored rather than silently dropping it.
"""
from __future__ import annotations

from pathlib import Path

try:  # prefer the engine's own loader (handles its conventions)
    from discovery_engine.study.io import load_yaml as _raw  # type: ignore
except Exception:  # pragma: no cover
    import yaml as _yaml

    def _raw(path):
        p = Path(path)
        return _yaml.safe_load(p.read_text(encoding="utf-8")) if p.exists() else None


def load_yaml(path):
    """Parse a YAML file; on a parse error return a ``{_parse_error, name}`` marker, never raise."""
    try:
        return _raw(path)
    except Exception as e:  # malformed YAML — flag it, don't crash the whole trial view
        msg = str(e).splitlines()[0][:200] if str(e) else e.__class__.__name__
        return {"_parse_error": msg, "name": Path(path).parent.name}
