"""Shared leaf helpers and vocab for the discover package.

Low-level, dependency-free utilities used by more than one of the discover
submodules (``actions``, ``cycle``, ``cli``). Importing this module must never
pull in a sibling submodule — it sits at the bottom of the package's import
graph so the others can depend on it without a cycle.
"""
from __future__ import annotations

from pathlib import Path

from ruamel.yaml import YAML

from discovery_engine.investigation.import_ import investigations_dir, studies_dir


def _ruamel() -> YAML:
    """Comment-preserving round-trip YAML — the single config shared by every spec
    writer (:func:`discovery_engine.study.io._roundtrip_yaml`). Its indent matches
    ``dump_yaml``'s ``safe_dump`` output so round-tripping an on-disk spec is a
    one-field diff, not a whole-file reflow. Kept as a re-export here so the canonicalize
    / reconcile writers and ``record_decision`` cannot drift to a different indent."""
    from discovery_engine.study.io import _roundtrip_yaml
    return _roundtrip_yaml()

#: the canonical scientific verdict vocabulary a human may author
VERDICT_VOCAB = ("supported", "qualified", "inconclusive", "refuted", "unassessed")

#: the epistemic relation vocabulary a prerequisite edge may carry (RFC-0005 §4).
#: These are the facet ``argument_store`` reads to build claim->claim edges; a bare
#: ``condition: tests-passed`` prerequisite is organizational only and yields no
#: argument edge until its epistemic relation is authored.
EPISTEMIC_RELATIONS = ("builds-on", "tests", "refutes", "alternative-to", "motivates")

# The frontier-item kinds a resolution can discharge (mirror discovery_engine priorities).
RESOLUTION_KINDS = ("unaddressed_criterion", "open_challenge", "narrative_gap",
                    "open_decision", "divergence", "open_question",
                    "validation_finding", "stale_validation", "pending_gate",
                    "revision_proposed", "model_disagreement", "anomaly", "verdict_overreach",
                    "reproducibility_gap", "study_edge_proposed",
                    "viz_broken", "viz_missing", "viz_proposed", "viz_stale",
                    "viz_misplaced", "viz_duplicated", "viz_untied")

def _viz_target(source) -> tuple[str, str] | None:
    """``fig:<study>/<name>`` -> ``(study, name)`` else None."""
    src = str(source)
    if not src.startswith("fig:") or "/" not in src:
        return None
    study, _, name = src[4:].partition("/")
    return (study, name) if study and name else None

def _study_dir_on_disk(ws_root, inv_slug: str, slug: str) -> Path | None:
    for base in (studies_dir(Path(ws_root)), investigations_dir(Path(ws_root)) / inv_slug / "studies"):
        if (base / slug / "study.yaml").exists():
            return base / slug
    return None
