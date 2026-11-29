"""discovery-engine — a derive-first scientific-investigation cycle engine.

Pure projection + reasoning over an investigation (``investigation.yaml``) and
its member studies (``study.yaml``):

    run_cycle        -> knowledge / argument / narrative / gates / validators / suggestions
    frontier/closure -> the prioritized unresolved work + the machine-checkable closure test
    opportunities    -> value-ranked frontier (info / impact / enable / closure - cost)
    run_readiness    -> is a study materially ready to produce an evaluable, rendered result?
    execute_action   -> carry out the next move, consequence-gated
    advance_cycle    -> build-if-needed and run the open questions
    persist_cycle    -> the slim regenerable cycle_state + narrative renewal

The projection is pure (no disk I/O) and derive-first: every view is computed
from the studies, then merged over any authored override (authored wins, empty
never clobbers). Standalone; consumed by viva-superpowers (the AI agent skills
that drive it) and vivarium-workbench (the UI/server).
"""
from __future__ import annotations

# The package is organized, per docs/architecture.md, into subpackages:
#   projection/ phases/ growth/ study/ investigation/ reporting/ viz/
#   feedback/ integration/ migrations/
# Only the headline API is re-exported here; import a subpackage by path for the
# rest (e.g. `from discovery_engine.study.verdict import ...`). The workspace/
# server plumbing (integration/) is deliberately NOT imported eagerly, so
# `import discovery_engine` stays light (see tests/test_core_import_isolation.py).
from .projection.argument import derive_argument, merge_argument  # noqa: F401
from .projection.resolution import (  # noqa: F401
    RESOLUTION_MODES,
    RESOLUTION_ROUTES,
    ResolutionRouteError,
    normalize_resolution_route,
    resolution_route_of,
    resolution_satisfied,
)
from .feedback.compiler import (  # noqa: F401
    FeedbackValidationError,
    compile_feedback,
    ingest_feedback,
    reconcile_and_reopen,
)
from .discover import (  # noqa: F401
    advance_cycle,
    build_completion_map,
    build_cycle_state,
    execute_action,
    load_cycle_inputs,
    persist_cycle,
    run_cycle,
    run_readiness,
    set_verdict,
)
from .projection.engine import (  # noqa: F401
    closure,
    crank,
    diagnose,
    execute_plan,
    frontier,
    invariants,
    next_action,
    opportunities,
)
from .projection.knowledge import (  # noqa: F401
    canonical_verdict,
    derive_knowledge,
    merge_knowledge,
)

# Derive the version from the installed distribution metadata rather than a
# hand-maintained literal, so dist / __version__ can never drift (INC-001).
from importlib.metadata import PackageNotFoundError, version as _dist_version  # noqa: E402

try:
    __version__ = _dist_version("viva-discovery-engine")
except PackageNotFoundError:  # running from a source tree with no installed dist
    __version__ = "0.0.0+unknown"
