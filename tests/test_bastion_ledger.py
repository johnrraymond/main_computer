import json

import pytest

from tools.stable_hub_lab.bastion_ledger import ExternalLedger, LedgerError
from tools.stable_hub_lab.bastion_memory_cow import MemoryCowStore

BLOCK = 64


def test_finding_survives_rollback_and_close_out(tmp_path):
    store = MemoryCowStore(tmp_path / "cow", block_size=BLOCK, compress=True)
    ledger = ExternalLedger(tmp_path / "external" / "ledger.jsonl")
    clean = b"A" * BLOCK * 4
    store.create_checkpoint("C1", clean)
    corrupt = bytearray(clean)
    corrupt[0] ^= 0xFF
    store.create_checkpoint("C3", bytes(corrupt),
                            parent_checkpoint_id="C1")
    ledger.record_finding(checkpoint_id="C3", finding="memory corrupted",
                          evidence_sha256="ab" * 32)
    # Rollback to C1, then close out nuking the abandoned branch.
    assert store.restore("C1") == clean
    result = store.close_out("C1")
    assert result["removed_checkpoints"] == ["C3"]
    # The finding is external: untouched by rollback and close-out.
    findings = ledger.findings()
    assert len(findings) == 1
    assert findings[0]["payload"]["checkpoint_id"] == "C3"
    assert ledger.verify_chain() is True


def test_external_operation_never_executes_twice(tmp_path):
    ledger = ExternalLedger(tmp_path / "ledger.jsonl")
    calls = []
    first = ledger.execute_external("pay-1", lambda: calls.append(1) or "paid")
    second = ledger.execute_external("pay-1", lambda: calls.append(2) or "paid")
    assert first["executed"] is True
    assert second["executed"] is False
    assert second["duplicate_prevented"] is True
    assert calls == [1]
    # A fresh ledger object over the same file (post-rollback host)
    # still prevents re-execution.
    reopened = ExternalLedger(tmp_path / "ledger.jsonl")
    third = reopened.execute_external("pay-1", lambda: calls.append(3))
    assert third["duplicate_prevented"] is True
    assert calls == [1]


def test_tampered_ledger_detected(tmp_path):
    path = tmp_path / "ledger.jsonl"
    ledger = ExternalLedger(path)
    ledger.record_finding(checkpoint_id="C3", finding="x",
                          evidence_sha256="cd" * 32)
    lines = path.read_text().splitlines()
    entry = json.loads(lines[0])
    entry["payload"]["finding"] = "rewritten history"
    path.write_text(json.dumps(entry) + "\n")
    with pytest.raises(LedgerError, match="hash"):
        ledger.verify_chain()
