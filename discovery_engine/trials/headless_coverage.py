"""Headless read-path coverage — which read-only engine operations need the workbench server.

The trial surfaced a friction: the read-only module-catalog listing (`/catalog` + several
skills) has no headless path — it is hard-wired to the dashboard `/api/*`, so a headless
`discover`-CLI investigator must work around it. This module turns that one-off into a
systematic, standing signal: a map of the discovery read-surface classified as
**headless** (reachable via a `discover` CLI verb) vs **server_only** (requires the running
workbench), with the gaps called out as Phase-2 candidates.

It is observation-only and self-correcting: the headless verbs are parsed from the live CLI,
so when the engine adds a headless verb for a currently server_only op (e.g. a catalog verb),
coverage rises automatically and this becomes the regression guard. The server_only entries
are a curated list seeded from observed frictions — the engine does not self-declare which
ops need the server, so this map is extended as more are found (stated honestly, not
auto-discovered).
"""
from __future__ import annotations

import dataclasses
import re
from pathlib import Path


@dataclasses.dataclass
class ReadOp:
    op: str                 # the read-only operation (as an investigator would name it)
    kind: str               # "headless" | "server_only"
    path: str               # the discover verb (headless) or the endpoint (server_only)
    evidence: str           # why it is classified this way
    surfaced_by: str = ""   # who/what first surfaced a server_only gap


# Read-only ops that a headless investigator needs. The `path` of a "headless" entry is the
# discover verb that must EXIST in the CLI (verified against the live parser below); a missing
# verb demotes it to a gap. "server_only" entries are the known gaps, each with evidence.
KNOWN_READ_OPS: list[ReadOp] = [
    # headless read verbs (verified present → covered)
    ReadOp("investigation status", "headless", "status", "projects one cycle read-only"),
    ReadOp("stage view", "headless", "stage", "read-only public-stage umbrella view"),
    ReadOp("bottleneck diagnosis", "headless", "diagnose", "classifies productivity bottlenecks"),
    ReadOp("frontier opportunities", "headless", "opportunities", "ranks the frontier"),
    ReadOp("study suggestions", "headless", "suggest", "suggests next studies"),
    ReadOp("workspace profile", "headless", "profile", "profiles knowledge/claim structure"),
    ReadOp("generation requests", "headless", "requests", "emits the typed request list"),
    ReadOp("hypotheses contest", "headless", "hypotheses", "competing-hypotheses tally"),
    ReadOp("candidate plan", "headless", "plan", "classified CandidateAction portfolio"),
    ReadOp("cycle delta", "headless", "delta", "per-cycle DiscoveryDelta"),
    ReadOp("completion map", "headless", "complete", "gates + ordered next steps"),
    ReadOp("linkage graph", "headless", "linkage", "workspace linkage graph"),
    ReadOp("evidence reconciliation", "headless", "reconcile-evidence", "finding vs run status"),
    ReadOp("report lint", "headless", "lint", "report linter, no render"),
    # known server_only gaps (no headless verb — require the workbench /api)
    ReadOp("module catalog listing", "server_only", "/api/catalog",
           "the module catalog the /catalog skill lists is served only by the workbench; "
           "the discover CLI has no catalog/module-list verb (workspace_catalog.py REGISTRY "
           "is headless-capable, but the MODULE catalog surface is not)",
           surfaced_by="investigator + Agent 1 (Phase-1 baseline)"),
]


@dataclasses.dataclass
class HeadlessCoverage:
    headless_verbs_present: list        # discover verbs actually in the CLI
    covered: list                      # ReadOps reachable headlessly (verb present)
    gaps: list                         # ReadOps that are server_only OR whose verb is missing
    coverage_fraction: float

    def to_dict(self) -> dict:
        return {
            "headless_verbs_present": self.headless_verbs_present,
            "covered": [dataclasses.asdict(r) for r in self.covered],
            "gaps": [dataclasses.asdict(r) for r in self.gaps],
            "coverage_fraction": self.coverage_fraction,
        }

    def render(self) -> str:
        L = [f"HEADLESS READ-PATH COVERAGE — {len(self.covered)}/{len(self.covered)+len(self.gaps)} "
             f"read ops reachable headlessly ({self.coverage_fraction:.0%})",
             f"  CLI verbs present: {len(self.headless_verbs_present)}"]
        for g in self.gaps:
            why = "server_only" if g.kind == "server_only" else f"missing verb '{g.path}'"
            L.append(f"  GAP: {g.op} — {why}"
                     + (f"  (surfaced by {g.surfaced_by})" if g.surfaced_by else ""))
        return "\n".join(L)


def discover_verbs(cli_path: str | Path) -> set:
    """Parse the discover CLI's argparse subparser verb names from source (no import needed)."""
    p = Path(cli_path)
    if not p.exists():
        return set()
    text = p.read_text(encoding="utf-8")
    return set(re.findall(r'add_parser\(\s*["\']([a-z][a-z0-9_-]+)', text))


def headless_coverage(cli_path: str | Path,
                      ops: list[ReadOp] | None = None) -> HeadlessCoverage:
    """Classify the known read-only ops against the live CLI verb set.

    A "headless" op whose verb is actually present is covered; a "headless" op whose verb has
    gone missing, and every "server_only" op, is a gap.
    """
    ops = ops if ops is not None else KNOWN_READ_OPS
    verbs = discover_verbs(cli_path)
    covered, gaps = [], []
    for r in ops:
        if r.kind == "headless" and r.path in verbs:
            covered.append(r)
        else:
            gaps.append(r)
    total = len(covered) + len(gaps)
    frac = (len(covered) / total) if total else 1.0
    return HeadlessCoverage(headless_verbs_present=sorted(verbs),
                            covered=covered, gaps=gaps, coverage_fraction=frac)
