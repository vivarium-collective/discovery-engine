"""The common typed transition contract (ADR-0002 A3, review §6).

Every consequential engine action — applying a generated artifact, running a study,
building a model, promoting a seed, reopening on feedback — is the *same* shape of thing: a
**guarded transformation** of scientific state, Propose -> Guard -> Authorize -> Execute ->
Check -> Commit. Today each path (``execute_action``, the campaign controller, the
generation apply) records its own ad-hoc provenance; the campaign already has a durable
``action_id``-keyed ledger, but it lives only inside the campaign.

This module is the shared primitive those paths will dispatch through:

* :class:`TransitionRequest` — a typed, content-addressed proposal (``action_id``,
  operation, the input refs it reads, the state version it was planned against, its guard,
  policy context and budget estimate).
* :class:`TransitionResult` — what executing it produced (artifacts, **effect receipts**
  for any external sim/lab effect, validation findings, a proposed patch).
* :class:`CommitRecord` — the durable, append-only record of the committed transition
  (hashes, versions, actor, authorization, consumed budget, effect receipts).
* :class:`CommitLedger` — the idempotent, ``action_id``-keyed store, compatible with the
  existing ``campaign_ledger.jsonl`` row shape (keyed by ``id``).
* :func:`commit_transition` — the ONE dispatch pathway: replay a committed action instead
  of re-executing it, refuse a request planned against a stale state version, and — the
  review's hard rule — never perform a duplicate **external effect** on retry (an effect
  receipt, once recorded, guards re-execution even if the commit itself failed).

Pure except for the ledger's append-only file I/O. Behaviour is additive: nothing dispatches
through it yet — the live ``execute_action`` / campaign wiring is the next increment.
"""
from __future__ import annotations

import dataclasses
import hashlib
import json
from pathlib import Path

#: Commit statuses that count as settled — a retry replays them instead of re-executing.
TERMINAL_SUCCESS = ("committed", "completed", "applied", "refuted", "skipped")


def _hash(*parts) -> str:
    return hashlib.sha256("|".join(str(p) for p in parts).encode()).hexdigest()[:16]


@dataclasses.dataclass(frozen=True)
class TransitionRequest:
    """A typed, content-addressed proposal to transform scientific state."""
    operation: str                       # the canonical op (run / branch / seed / revise / …)
    input_refs: list                     # content refs the transition reads (study@ver, mv:, run:)
    expected_state_version: str          # the state version this was planned against
    guard: dict = dataclasses.field(default_factory=dict)            # {requires, consequence}
    policy_context: dict = dataclasses.field(default_factory=dict)   # {policy_version, actor, autonomous}
    budget_estimate: dict = dataclasses.field(default_factory=dict)  # {simulation_runs, …}
    rule_version: str = ""

    @property
    def action_id(self) -> str:
        """Content-addressed on (operation, input_refs, expected_state_version): the same
        proposal against the same state re-derives the same id, so a retry is recognisable."""
        return "tx:" + _hash(self.operation, tuple(self.input_refs or ()),
                             self.expected_state_version)


@dataclasses.dataclass
class TransitionResult:
    """What executing a transition produced. ``effect_receipts`` record any EXTERNAL effect
    (a simulation or lab run) that actually happened — the thing a YAML rollback cannot undo."""
    action_id: str
    status: str                          # executed | failed | skipped | blocked
    artifact_refs: list
    effect_receipts: list                # [{kind: simulation|lab, ref: run_id, …}]
    validation_findings: list
    proposed_patch: dict | None = None
    detail: str | None = None


@dataclasses.dataclass
class CommitRecord:
    """The durable record of a committed (or refused) transition. Serialises to the same
    ``id``-keyed row shape as ``campaign_ledger.jsonl`` so the two ledgers can later unify."""
    action_id: str
    operation: str
    status: str
    target: str | None = None
    input_hash: str = ""
    output_hash: str = ""
    expected_state_version: str = ""
    actor: str = ""
    authorization: str = ""              # autonomous | gated | human
    rationale: str = ""
    consumed_budget: dict = dataclasses.field(default_factory=dict)
    effect_receipts: list = dataclasses.field(default_factory=list)
    artifacts: list = dataclasses.field(default_factory=list)
    validation_findings: list = dataclasses.field(default_factory=list)
    detail: str | None = None

    def to_row(self) -> dict:
        row = dataclasses.asdict(self)
        row["id"] = self.action_id       # ledger key, campaign_ledger.jsonl-compatible
        return row

    @classmethod
    def from_row(cls, row: dict) -> "CommitRecord":
        fields = {f.name for f in dataclasses.fields(cls)}
        return cls(**{k: v for k, v in row.items() if k in fields})


class CommitLedger:
    """An append-only, ``action_id``-keyed commit ledger. A torn final line from a crash
    mid-append is skipped; the file is only ever appended to."""

    def __init__(self, path: Path | str):
        self.path = Path(path)
        self._cache: dict | None = None

    def _rows(self) -> dict:
        if self._cache is not None:
            return self._cache
        rows: dict = {}
        if self.path.exists():
            for line in self.path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    r = json.loads(line)
                    rows[r["id"]] = r
                except (ValueError, KeyError):
                    continue             # torn last line — ignore
        self._cache = rows
        return rows

    def get(self, action_id: str) -> dict | None:
        return self._rows().get(action_id)

    def effect_already_performed(self, action_id: str) -> bool:
        """True once an external effect receipt is on record for the action — the hard guard
        against a duplicate simulation/lab effect on retry, even if the commit failed."""
        row = self.get(action_id)
        return bool(row and row.get("effect_receipts"))

    def already_committed(self, action_id: str) -> bool:
        """True when the action is settled: a terminal-success commit, OR any record carrying
        an external effect receipt. Either way a retry replays rather than re-executes."""
        row = self.get(action_id)
        if not row:
            return False
        return row.get("status") in TERMINAL_SUCCESS or bool(row.get("effect_receipts"))

    def record(self, commit: CommitRecord) -> CommitRecord:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(commit.to_row(), default=str) + "\n")
        self._rows()[commit.action_id] = commit.to_row()
        return commit


def commit_transition(ledger: CommitLedger, request: TransitionRequest, execute_fn,
                      *, current_state_version: str) -> CommitRecord:
    """The one idempotent dispatch/commit pathway.

    1. **Replay** — if the action is already committed (or its external effect already
       happened), return the prior record without calling ``execute_fn`` again.
    2. **Stale guard** — if the request was planned against a state version that is no longer
       current, refuse it (``status="stale"``) and record nothing, so the caller replans
       rather than silently applying a stale proposal.
    3. Otherwise execute, build a :class:`CommitRecord` from the result, append it, return it.

    ``execute_fn(request) -> TransitionResult`` is injected, so the live ``execute_action`` /
    campaign dispatch can be wrapped without this module importing them.
    """
    prior = ledger.get(request.action_id)
    if prior is not None and ledger.already_committed(request.action_id):
        return CommitRecord.from_row(prior)

    if request.expected_state_version and request.expected_state_version != current_state_version:
        return CommitRecord(
            action_id=request.action_id, operation=request.operation, status="stale",
            expected_state_version=request.expected_state_version,
            rationale=f"planned against {request.expected_state_version}, "
                      f"state is now {current_state_version}")

    result = execute_fn(request)
    pol = request.policy_context or {}
    commit = CommitRecord(
        action_id=request.action_id,
        operation=request.operation,
        status="committed" if result.status == "executed" else result.status,
        target=(request.input_refs or [None])[0],
        input_hash=_hash(request.operation, tuple(request.input_refs or ()),
                         request.expected_state_version),
        output_hash=_hash(tuple(result.artifact_refs or ()), result.proposed_patch),
        expected_state_version=request.expected_state_version,
        actor=str(pol.get("actor") or ""),
        authorization="autonomous" if pol.get("autonomous") else "gated",
        rationale=str((request.guard or {}).get("consequence") or ""),
        consumed_budget=dict(request.budget_estimate or {}),
        effect_receipts=list(result.effect_receipts or []),
        artifacts=list(result.artifact_refs or []),
        validation_findings=list(result.validation_findings or []),
        detail=result.detail,
    )
    return ledger.record(commit)


# --- the sim-run effect-receipt contract on the live campaign path (A3.2) ----------
#
# A simulation run is the one external effect a YAML rollback cannot undo. The campaign
# records each run it performs here, keyed version-sensitively on (target, model_version),
# so a resume can skip a study whose current model version's effect is already on record —
# while a study at a NEW model version (a revision) is never skipped.

def run_action_id(target: str, model_version: str | None) -> str:
    """The effect-receipt key for running ``target`` at ``model_version``. Keyed on those two
    ALONE — not the state version — so the receipt is findable across cycles and resumes
    (an effect is "did this sim at this model version run?", independent of when). The model
    version IS in the key, so a revised study (new version) is a distinct, un-skipped action."""
    return "tx:" + _hash("run", target, model_version or "")


def record_run_effect(ledger: CommitLedger, target: str, model_version: str | None,
                      run_ids, *, state_version: str = "", actor: str = "engine",
                      status: str = "completed") -> CommitRecord:
    """Record one sim run's external effect as a durable, keyed CommitRecord. Idempotent: if
    the effect is already on record for this (target, model_version), the prior record stands."""
    aid = run_action_id(target, model_version)
    if ledger.effect_already_performed(aid):
        return CommitRecord.from_row(ledger.get(aid))
    ids = [r for r in (run_ids or []) if r]
    return ledger.record(CommitRecord(
        action_id=aid, operation="run", status=status, target=target,
        input_hash=_hash("run", target, model_version or ""),
        expected_state_version=state_version, actor=actor, authorization="autonomous",
        rationale="simulation",
        effect_receipts=[{"kind": "simulation", "ref": rid} for rid in ids],
        artifacts=list(ids)))


def already_run_targets(ledger: CommitLedger,
                        study_model_versions: dict) -> set:
    """Targets safe to skip on a resume: those whose EVERY currently-bound model version has an
    effect receipt on record. A study with any bound version lacking a receipt — or none bound
    — is never skipped, so no un-run work is ever dropped (the A3.2 safety invariant)."""
    skip = set()
    for target, mvs in (study_model_versions or {}).items():
        mvs = [m for m in (mvs or []) if m]
        if mvs and all(ledger.effect_already_performed(run_action_id(target, mv)) for mv in mvs):
            skip.add(target)
    return skip
