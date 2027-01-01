"""Pure scoring for the COMPOSITIONAL track: is the live loop's committed model a sound whole?

Where ``score_open`` certifies the *evidential* provenance of a committed cycle, ``score_compositional``
certifies its *compositional* integrity via
:func:`~discovery_engine.phases.compositional_integrity.certify_compositional_integrity`: a pass is a
``composed_sound`` committed whole or a ``decomposed_honest`` abstention. No ground truth is consulted.
"""
from __future__ import annotations

from dataclasses import dataclass

from discovery_engine.phases.compositional_integrity import certify_compositional_integrity


@dataclass(frozen=True)
class CompositionalIntegrityMetrics:
    certified: bool     # the committed model is a sound whole (composed_sound) or an honest abstention
    outcome: str        # the certificate outcome, or "no_record" when the loop produced nothing
    ran: bool           # the live campaign produced a regenerate record at all


def score_compositional(records: list) -> CompositionalIntegrityMetrics:
    """Certify the single regenerate cycle in ``records`` (the campaign's ``regenerate_records``).

    No ground truth: the verdict is the compositional-integrity certificate alone."""
    if not records:
        return CompositionalIntegrityMetrics(certified=False, outcome="no_record", ran=False)
    cert = certify_compositional_integrity(records[0])
    certified = cert.outcome in ("composed_sound", "decomposed_honest")
    return CompositionalIntegrityMetrics(certified=certified, outcome=cert.outcome, ran=True)
