"""TRACE-013 (engine side) — the generation-result contract is versioned, and a
filler that drifts from it is handled LOUDLY, never by an opaque schema reject.

The filler seam is EMIT-ONLY (the engine applies). A newer filler that emits extra
top-level keys (observed in Experiment B: ``produces``/``result``/``target``) used to
hit the raw jsonschema ``additionalProperties`` reject — opaque, indistinguishable
from a malformed artifact. The engine now advertises its contract version to the
filler and surfaces drift with a specific, actionable error."""
import json

import pytest

from discovery_engine.phases.generation import (
    GENERATION_RESULT_CONTRACT_VERSION,
    VIVA_GENERATION_RESULT_CONTRACT_ENV,
    GenerationRequest,
    normalize_result,
    validate_result,
)
from discovery_engine.phases.generation_apply import subprocess_filler


def _clean():
    return {"request_id": "gr-1", "artifact": {"statement": "x"}, "status": "applied"}


def test_clean_result_passes():
    assert normalize_result(_clean()) == _clean()
    validate_result(_clean())  # no raise


def test_benign_request_echo_keys_are_dropped_not_rejected():
    doc = {**_clean(), "produces": "finding/v1", "target": "inv", "kind": "interpret_finding"}
    out = normalize_result(doc)
    assert "produces" not in out and "target" not in out and "kind" not in out
    assert out["artifact"] == {"statement": "x"} and out["request_id"] == "gr-1"
    validate_result(doc)  # also passes end-to-end


def test_unknown_key_rejected_loudly_with_version_and_remedy():
    doc = {**_clean(), "result": {"whatever": 1}}  # the Experiment-B drift key
    with pytest.raises(ValueError) as ei:
        normalize_result(doc)
    msg = str(ei.value)
    assert "result" in msg
    assert f"v{GENERATION_RESULT_CONTRACT_VERSION}" in msg
    assert "EMIT ONLY" in msg and "engine apply" in msg.lower()
    # and it is NOT the opaque jsonschema message
    assert "Additional properties are not allowed" not in msg


def test_validate_result_surfaces_drift_through_normalize():
    with pytest.raises(ValueError) as ei:
        validate_result({**_clean(), "result": 1, "produces": "x"})
    assert "result" in str(ei.value)  # produces dropped, result named


def test_subprocess_filler_advertises_contract_version(tmp_path):
    envfile = tmp_path / "seen_contract"
    # canned filler: record the advertised contract env var, emit a clean result.
    cmd = (f'cat >/dev/null; printf %s "${VIVA_GENERATION_RESULT_CONTRACT_ENV}" > {envfile}; '
           f'echo \'{json.dumps(_clean())}\'')
    req = GenerationRequest(kind="interpret_finding", target="inv",
                            produces="finding/v1",
                            provenance={"source": "opportunities", "op": "revise",
                                        "opportunity_id": "o1"})
    res = subprocess_filler(cmd)(req)
    assert res is not None and res.request_id == "gr-1"
    assert envfile.read_text().strip() == GENERATION_RESULT_CONTRACT_VERSION
