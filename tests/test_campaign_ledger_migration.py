"""Increment 5 / Transition authority, Step 4 (Master Blueprint): migrate the campaign ledger.

The campaign's bespoke `campaign_ledger.jsonl` writer (`_record`) is the legacy mutator. Step 4 routes
each action through the ONE common transition ledger behind a feature gate + parity wrapper, keeping
the legacy writer unchanged until the mirror is verified. Unit coverage of the wrapper + gate here;
the live parity run is in test_run_discovery_campaign.py (reuses that heavy harness).
"""
from discovery_engine.discover.campaign import (
    ActionRecord,
    _action_to_commit,
    _unified_ledger_enabled,
)


def _rec(**kw) -> ActionRecord:
    base = dict(id="a1", kind="run", target="s1", cycle_index=1, policy_decision="autonomous",
                execution_status="completed", input_hash="h", artifacts=["run:r1"], depends_on=[])
    base.update(kw)
    return ActionRecord(**base)


def test_gate_is_off_by_default(monkeypatch):
    monkeypatch.delenv("DISCOVERY_ENGINE_UNIFIED_LEDGER", raising=False)
    assert _unified_ledger_enabled() is False
    monkeypatch.setenv("DISCOVERY_ENGINE_UNIFIED_LEDGER", "1")
    assert _unified_ledger_enabled() is True
    monkeypatch.setenv("DISCOVERY_ENGINE_UNIFIED_LEDGER", "off")
    assert _unified_ledger_enabled() is False


def test_parity_map_preserves_id_and_operation_trace():
    c = _action_to_commit(_rec())
    assert c.action_id == "a1" and c.intent_id == "a1"   # the id is the parity anchor
    assert c.operation == "run" and c.status == "completed"
    assert c.target == "s1" and c.authorization == "autonomous"
    assert c.to_row()["id"] == "a1"                       # id-keyed, campaign_ledger-compatible row


def test_settled_run_carries_an_effect_receipt_and_key():
    c = _action_to_commit(_rec(execution_status="completed", artifacts=["run:r1"]))
    assert c.effect_receipts == [{"kind": "simulation", "ref": "run:r1"}]
    assert c.effect_key == "a1"                           # dedup-able as an external effect


def test_non_run_and_unsettled_run_carry_no_effect_receipt():
    assert _action_to_commit(_rec(kind="revision_apply", execution_status="applied")).effect_receipts == []
    assert _action_to_commit(_rec(kind="run", execution_status="blocked")).effect_receipts == []
    assert _action_to_commit(_rec(kind="run", execution_status="blocked")).effect_key == ""
