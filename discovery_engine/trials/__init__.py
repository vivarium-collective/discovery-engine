"""discovery_engine.trials — Agent-3 (Discovery Systems Analyst) instrumentation layer.

A thin, observation-only layer that makes a discovery *trial* measurable, trackable,
and optimizable WITHOUT duplicating engine capability. It sits on top of what the engine
already emits:

- campaign_ledger.jsonl  (ActionRecord trail — discover.campaign)
- investigation.yaml     (decision_log[], agent_captures[], discovery_ledger[], cycle_state)
- runs.db                (per-run replay manifest + content-addressed env — study.run_registry)
- benchmark/*            (holdout, rubric, framework metrics, matrix CI, ablation/baselines)
- fill_isolation.py      (the generation seam / transcript)

Design rules (from the Agent-3 brief):
- Reconstruct, don't re-derive: trajectories come from recorded artifacts, not agent prose.
- Causal order (cycle_index + append order + depends_on), never wall-clock, is the ordering key.
- Observation-only: this package READS trial artifacts and emits to the operator/developer
  side; it never writes into an investigator workspace and never feeds content back to it.
- Nothing in engine *core* imports this package; it only imports downward.
"""
from __future__ import annotations

__all__ = ["manifest", "trajectory"]
