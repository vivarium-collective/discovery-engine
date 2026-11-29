"""Test helpers: reconstruct the legacy-shaped proposal / ledger / feedback arrays from the
authoritative containers, for assertions written before the Phase-F legacy-array drop. The
engine no longer writes the legacy arrays; these rebuild them from the container so a test can
keep asserting the familiar shape."""
from __future__ import annotations

from discovery_engine.discover.cycle_proposals import cycle_proposals_view, by_kind
from discovery_engine.discover.discovery_ledger import _split_legacy


def _strip(rows):
    return [{k: v for k, v in r.items() if k != "kind"} for r in rows]


def viz_proposals(disk):
    return _strip(by_kind(cycle_proposals_view(disk), "viz"))


def capability_gaps(disk):
    return _strip(by_kind(cycle_proposals_view(disk), "capability"))


def revision_proposals(disk):
    return _strip(by_kind(cycle_proposals_view(disk), "revision"))


def model_acquisition_proposals(disk):
    return _strip(by_kind(cycle_proposals_view(disk), "model_acquisition"))


def finding_candidates(disk):
    return _split_legacy(disk.get("discovery_ledger") or [])[0]


def discoveries(disk):
    return _split_legacy(disk.get("discovery_ledger") or [])[1]


def review_decisions(disk):
    return _split_legacy(disk.get("discovery_ledger") or [])[2]
