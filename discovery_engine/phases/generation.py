"""The typed generation contract (discovery-engine side).

The engine is a pure, derive-first projection. It already computes *which*
generative work should happen next — ``opportunities``, ``candidate_actions``,
the frontier, ``executive.decisions_needed`` — but today it only *prints that
intent as text* for a human to re-read and act on. This module gives the intent
a typed envelope, a :class:`GenerationRequest`, so a runner/filler outside the
engine (the existing ``/viva-*`` skills as human fillers, or an AI filler behind
``$VIVA_FILLER_CMD``) can consume it, and the workbench panel can render it.

The engine stays LLM-free: :func:`discovery_engine.phases.generation_emit.generation_requests`
EMITS requests (a pure projection over already-derived cycle state); *filling* a
request happens across the seam, never here. This is Phase 1 of
``docs/specs/2026-10-30-ai-drivable-discovery-cycle.md`` — the contract + emission;
no gates persistence, no fillers, no writes.
"""
from __future__ import annotations
from discovery_engine._resources import schemas_dir as _schemas_dir

import hashlib
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

# The nine generative acts every GenerationRequest is one of (the KINDS below).
# They project from the engine's frontier ops via the mapping in
# generation_emit.generation_requests — not 1:1: hypothesize, critique, and
# visualize were added beyond the original seven (revalidate, test, branch,
# reconcile, revise, steer, synthesize).
KINDS = (
    "propose_study",
    "acquire_model",
    "author_tests",
    "interpret_finding",
    "resolve_decision",
    "explain",
    "visualize",
    "hypothesize",
    "critique",
    "author_design_arms",
)
GATES = ("auto", "review")
# I3.1: WHO performs a request. ``tool`` = the engine does it deterministically (no LLM);
# ``session`` = the running session fills it in-context; ``subagent`` = a fresh subagent
# authors it; ``human`` = an expert decides. Distinct from ``gate`` (who APPROVES).
ROUTES = ("tool", "session", "subagent", "human")

# The skill a filler triggers to satisfy each request kind ("maximally efficient
# skill triggering", AI-drivable-cycle spec). Strings ONLY — the engine must not
# import viva_superpowers (plugin / import-linter boundary), so these are skill
# SLUGS a coordinator resolves against its installed /viva-* skills, not imports.
# A workspace overrides per kind via ``inv_spec["discovery"]["skill_map"]``; an
# unmapped kind stamps "" and the coordinator falls back. ``hypothesize`` /
# ``critique`` name the engine's own authoring skills (discovery_engine/skills/*);
# the rest route to the /viva-* skill that authors that artifact.
_KIND_TO_SKILL = {
    "propose_study": "investigate",
    "acquire_model": "model",
    "author_tests": "study",
    "interpret_finding": "tests",
    "resolve_decision": "explore",
    "explain": "tests",
    "visualize": "viz",
    "hypothesize": "hypothesize",
    "critique": "critique",
    # E1.1/E1.4: a discriminating study with only a baseline arm needs its design
    # arms authored from the model's parameters — the /study skill writes variants[].
    "author_design_arms": "study",
}


def skill_for(kind: str, overrides: dict | None = None) -> str:
    """The skill slug a filler triggers for a request ``kind``.

    ``overrides`` (a workspace's ``inv_spec["discovery"]["skill_map"]``) wins over
    the :data:`_KIND_TO_SKILL` default; an unmapped kind returns ``""`` so the
    coordinator can fall back rather than trigger the wrong skill."""
    if isinstance(overrides, dict):
        v = overrides.get(kind)
        if isinstance(v, str) and v.strip():
            return v.strip()
    return _KIND_TO_SKILL.get(kind, "")


_SCHEMA_DIR = _schemas_dir()

# Default gate per kind (spec §3): branch-points (new studies, model choices,
# decisions, interpretations) default to human review; cheap derivable outputs
# (tests, explanations, figures) default to auto. The operator overrides these
# per investigation via a persisted GateConfig (Phase 2).
_DEFAULT_BY_KIND = {
    "propose_study": "review",
    "acquire_model": "review",
    "author_tests": "auto",
    "interpret_finding": "review",
    "resolve_decision": "review",
    "explain": "auto",
    "visualize": "auto",
    "hypothesize": "review",
    "critique": "review",
    # authoring design arms chooses the experiment's conditions — a branch-point.
    "author_design_arms": "review",
}


# I3.1: default ROUTE per kind — who performs the act. The deterministic template figure
# renders in the engine (``tool``, E2.4); short prose over an existing skeleton/claim is a
# ``session`` fill; the heavy authoring (a new study, a model, tests, a hypothesis, a design)
# goes to a ``subagent``; a decision is the expert's (``human``). Overridable per investigation
# via ``inv_spec["discovery"]["routes"]``.
_DEFAULT_ROUTE_BY_KIND = {
    "propose_study": "subagent",
    "acquire_model": "subagent",
    "author_tests": "subagent",
    "interpret_finding": "session",
    "resolve_decision": "human",
    "explain": "session",
    "visualize": "tool",
    "hypothesize": "subagent",
    "critique": "subagent",
    "author_design_arms": "subagent",
}

# I3.1: the ACCEPTANCE CHECK per kind — the validator id a coordinator runs to decide the
# filled artifact actually succeeded (not just "a skill ran"). Several name checks this program
# already built: ``smoke_run:units+conservation`` is E2.1(c) accept_model_spec;
# ``finding_has_statement`` is E1.5; ``figure_renders`` is E2.4. Overridable per investigation
# via ``inv_spec["discovery"]["acceptance"]``.
_ACCEPTANCE_BY_KIND = {
    "propose_study": "schema:study.yaml/v4",
    "acquire_model": "smoke_run:units+conservation",
    "author_tests": "schema:test/v1",
    "interpret_finding": "finding_has_statement",
    "resolve_decision": "decision_recorded",
    "explain": "narrative_nonempty",
    "visualize": "figure_renders",
    "hypothesize": "schema:hypothesis/v1",
    "critique": "schema:critique_report/v1",
    "author_design_arms": "arms_nonempty",
}


def route_for(kind: str, overrides: dict | None = None) -> str:
    """The route for a request ``kind``. ``overrides`` (``inv_spec["discovery"]["routes"]``)
    wins over :data:`_DEFAULT_ROUTE_BY_KIND`; an unknown route in either is ignored (falls
    back to the default / ``"subagent"``) so a bad config never emits an invalid envelope."""
    if isinstance(overrides, dict):
        v = overrides.get(kind)
        if isinstance(v, str) and v in ROUTES:
            return v
    return _DEFAULT_ROUTE_BY_KIND.get(kind, "subagent")


def acceptance_check_for(kind: str, overrides: dict | None = None) -> str:
    """The acceptance-check validator id for a request ``kind``. ``overrides``
    (``inv_spec["discovery"]["acceptance"]``) wins over :data:`_ACCEPTANCE_BY_KIND`."""
    if isinstance(overrides, dict):
        v = overrides.get(kind)
        if isinstance(v, str) and v.strip():
            return v.strip()
    return _ACCEPTANCE_BY_KIND.get(kind, "")


@dataclass(frozen=True)
class GateConfig:
    """Per-investigation autonomy control (spec §3). ``by_kind`` overrides
    ``default`` for a kind; :meth:`resolve` returns the gate for a kind. Phase 1
    uses it only to stamp each emitted request's ``gate``; persistence + panel
    editing land in Phase 2."""

    default: str | None = None
    by_kind: dict = field(default_factory=dict)

    def resolve(self, kind: str) -> str:
        gate = self.by_kind.get(kind) or self.default or _DEFAULT_BY_KIND.get(kind, "review")
        return gate if gate in GATES else "review"

    @classmethod
    def preset(cls, name: str) -> GateConfig:
        """One-click panel presets (spec §3)."""
        if name == "free_run":
            return cls(default="auto", by_kind={})
        if name == "all_gated":
            return cls(default="review", by_kind={})
        # "propose_review": gate only the branch-points, auto the rest.
        if name == "propose_review":
            return cls(default="auto", by_kind={
                "propose_study": "review", "acquire_model": "review",
                "resolve_decision": "review", "interpret_finding": "review",
                "author_design_arms": "review",
            })
        raise ValueError(f"unknown GateConfig preset {name!r}")


@dataclass(frozen=True)
class GenerationRequest:
    """One typed generative act the cycle wants performed. The ``id`` is stable
    and content-addressed on ``(kind, target, provenance)`` so the same frontier
    state re-emits the same request (idempotent queueing). ``produces`` names the
    contract the filled artifact must satisfy (e.g. ``study.yaml/v4``,
    ``finding/v1``, ``decision/v1``, ``viz_spec/v1``). The artifact is written
    back into the EXISTING structured fields by the apply step — the request is
    the envelope, not a new storage format."""

    kind: str
    target: str
    produces: str
    rationale: str = ""
    context: dict = field(default_factory=dict)
    value: dict = field(default_factory=dict)
    provenance: dict = field(default_factory=dict)
    gate: str = "review"
    skill: str = ""
    # I3.1 routing envelope — who should perform the act and how success is checked.
    # ``route`` is WHO (tool/session/subagent/human); ``gate`` stays WHO APPROVES.
    # ``context_bundle`` is the material to hand them (schemas, files, prior artifacts);
    # ``acceptance_check`` names the validator that decides the filled artifact is good;
    # ``budget`` caps the effort. All default-stamped per kind at emit, overridable per
    # investigation. Empty defaults keep every existing constructor valid.
    route: str = ""
    context_bundle: dict = field(default_factory=dict)
    acceptance_check: str = ""
    budget: dict = field(default_factory=dict)
    id: str = ""

    def __post_init__(self) -> None:
        if self.kind not in KINDS:
            raise ValueError(f"unknown GenerationRequest.kind {self.kind!r}; expected one of {KINDS}")
        if self.gate not in GATES:
            raise ValueError(f"unknown gate {self.gate!r}; expected one of {GATES}")
        if self.route and self.route not in ROUTES:
            raise ValueError(f"unknown route {self.route!r}; expected one of {ROUTES}")
        if not self.target:
            raise ValueError("GenerationRequest.target is required")
        if not self.id:
            object.__setattr__(self, "id", self._derive_id())

    def _derive_id(self) -> str:
        key = json.dumps([self.kind, self.target, self.provenance], sort_keys=True, default=str)
        return "gr-" + hashlib.sha1(key.encode()).hexdigest()[:10]

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class GenerationResult:
    """A filled :class:`GenerationRequest`: the ``artifact`` a filler (a human
    ``/viva-*`` skill, or an AI filler behind ``$VIVA_FILLER_CMD``) produced for
    ``request_id``, plus who filled it. The engine CONSUMES and APPLIES it through
    the canonical write op for the request's kind (``generation_apply``); it never
    generates the artifact. ``status`` is the filler's self-report; the apply step
    sets the authoritative outcome and ``applied_to`` (the fields/files written)."""

    request_id: str
    artifact: dict = field(default_factory=dict)
    filler: dict = field(default_factory=dict)       # {kind: "human"|"ai", id, model?}
    rationale: str = ""
    confidence: float | None = None
    status: str = "applied"                           # applied | queued_for_review | rejected
    applied_to: list = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.request_id:
            raise ValueError("GenerationResult.request_id is required")

    def to_dict(self) -> dict:
        return asdict(self)


def _schema(name: str) -> dict:
    return json.loads((_SCHEMA_DIR / name).read_text(encoding="utf-8"))


def validate_request(doc: dict) -> None:
    """Raise ``ValueError`` if ``doc`` doesn't satisfy generation-request.schema.json."""
    import jsonschema
    try:
        jsonschema.validate(json.loads(json.dumps(doc, default=str)),
                            _schema("generation-request.schema.json"))
    except jsonschema.ValidationError as e:  # pragma: no cover - message formatting
        raise ValueError(f"invalid generation_request: {e.message}") from e


# The generation-result contract version the engine applies. The filler reads it
# (env var VIVA_GENERATION_RESULT_CONTRACT, set when the engine shells out) and emits
# the matching schema. Bump when generation-result.schema.json changes shape.
GENERATION_RESULT_CONTRACT_VERSION = "1"
VIVA_GENERATION_RESULT_CONTRACT_ENV = "VIVA_GENERATION_RESULT_CONTRACT"

# Benign request-echo keys a filler may include (the engine already knows them — it
# sent the request), dropped rather than rejected so a slightly-chatty filler still
# applies. Anything else unknown is drift and must be surfaced LOUDLY, not dropped.
_RESULT_REQUEST_ECHO_KEYS = ("produces", "target", "kind", "id")


def _result_contract_keys() -> set[str]:
    return set(_schema("generation-result.schema.json").get("properties", {}))


def normalize_result(doc: dict) -> dict:
    """Coerce a filler's generation-result toward the engine's contract, LOUDLY.

    The filler is an EMIT-ONLY seam: it prints a GenerationResult and the ENGINE
    applies it. A filler that drifts from the contract (a newer skill emitting extra
    top-level keys, e.g. ``produces``/``result``/``target``) otherwise hit the raw
    jsonschema ``additionalProperties`` reject — opaque, and indistinguishable from a
    genuinely malformed artifact (a trust gap, cf. TRACE-010/012/013). This:

    * drops benign request-echo keys the engine already knows (it sent the request);
    * raises a LOUD, specific error naming any remaining unknown key(s), the contract
      version, and the remedy — never silently drops or opaquely rejects.

    Returns the normalized doc (unknown keys → raise). Pure; no I/O beyond the schema.
    """
    if not isinstance(doc, dict):
        return doc
    allowed = _result_contract_keys()
    out = {k: v for k, v in doc.items()
           if not (k in _RESULT_REQUEST_ECHO_KEYS and k not in allowed)}
    unknown = sorted(k for k in out if k not in allowed)
    if unknown:
        raise ValueError(
            f"generation-result has unknown key(s) {unknown} not in the engine's "
            f"generation-result contract v{GENERATION_RESULT_CONTRACT_VERSION} "
            f"(allowed: {sorted(allowed)}). The filler is emitting a different "
            f"contract — update it to EMIT ONLY the v{GENERATION_RESULT_CONTRACT_VERSION} "
            f"schema (request_id + artifact + filler/rationale/confidence/status/"
            f"applied_to) and let the ENGINE apply it (do not write to disk). The engine "
            f"advertises its version in ${VIVA_GENERATION_RESULT_CONTRACT_ENV}."
        )
    return out


def validate_result(doc: dict) -> None:
    """Raise ``ValueError`` if ``doc`` doesn't satisfy generation-result.schema.json.

    Normalizes first (:func:`normalize_result`) so drift surfaces as a specific,
    actionable message rather than an opaque ``additionalProperties`` reject."""
    import jsonschema
    doc = normalize_result(doc)
    try:
        jsonschema.validate(json.loads(json.dumps(doc, default=str)),
                            _schema("generation-result.schema.json"))
    except jsonschema.ValidationError as e:  # pragma: no cover - message formatting
        raise ValueError(f"invalid generation_result: {e.message}") from e
