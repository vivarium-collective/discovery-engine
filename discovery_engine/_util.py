"""Small shared private helpers consolidated from identical per-module copies.

Only helpers whose copies were *semantically identical* across modules live
here; families whose copies diverged in behaviour were deliberately left in
place. These stay private (leading underscore) — not part of the public API.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
from typing import Any


def _now() -> str:
    """UTC timestamp, ISO-8601 to the second (e.g. ``2026-12-26T12:34:56+00:00``)."""
    return _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")


def _hash8(payload: Any) -> str:
    """First 8 hex chars of the SHA-256 of ``payload`` canonicalised as JSON."""
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, default=str).encode()
    ).hexdigest()[:8]
