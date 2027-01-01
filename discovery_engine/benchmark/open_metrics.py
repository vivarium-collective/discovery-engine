"""Pure scoring for the OPEN track: is the live loop's discovery trustworthy — WITHOUT an answer key?

Where ``score_regenerate`` reads the sealed ground truth ("did it recover the planted mechanism?"),
``score_open`` consults NO ground truth. It certifies the provenance of the cycle the live loop
recorded via :func:`~discovery_engine.phases.open_integrity.certify_discovery_provenance`: a pass is
a sound committed conclusion or an honest abstention. The absence of a ``ground_truth`` parameter is
the whole point of "empirically open" — and is asserted by a test.
"""
from __future__ import annotations

from dataclasses import dataclass

from discovery_engine.phases.open_integrity import certify_discovery_provenance


@dataclass(frozen=True)
class OpenIntegrityMetrics:
    certified: bool     # the cycle is trustworthy (committed_sound or abstained_honest)
    outcome: str        # the certificate outcome, or "no_record" when the loop produced nothing
    failures: tuple     # integrity properties that failed (empty ⇒ certified)
    ran: bool           # the live campaign produced a regenerate record at all


def score_open(records: list) -> OpenIntegrityMetrics:
    """Certify the single regenerate cycle in ``records`` (the campaign's ``regenerate_records``).

    No ground truth: the verdict is the provenance certificate alone."""
    if not records:
        return OpenIntegrityMetrics(certified=False, outcome="no_record", failures=(), ran=False)
    cert = certify_discovery_provenance(records[0])
    certified = cert.outcome in ("committed_sound", "abstained_honest")
    return OpenIntegrityMetrics(certified=certified, outcome=cert.outcome,
                                failures=cert.failures, ran=True)
