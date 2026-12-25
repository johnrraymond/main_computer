"""BA07B5 external Byzantine ledger for bastion rollback.

Append-only, hash-chained, and outside every checkpoint: rollback
never rewrites it. Findings recorded after corruption survive
restoration of an earlier checkpoint. External operations carry
idempotency keys; a completed operation is never executed twice,
even if the bastion rolls back to before it was issued.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

SCHEMA = "ba07b.external-ledger.v1"
GENESIS = "0" * 64


class LedgerError(RuntimeError):
    pass


def _entry_hash(entry: dict) -> str:
    canonical = json.dumps(entry, sort_keys=True,
                           separators=(",", ":")).encode()
    return hashlib.sha256(canonical).hexdigest()


class ExternalLedger:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def entries(self) -> list[dict]:
        if not self.path.exists():
            return []
        return [json.loads(line) for line in
                self.path.read_text(encoding="utf-8").splitlines() if line]

    def verify_chain(self) -> bool:
        previous = GENESIS
        for index, entry in enumerate(self.entries()):
            if entry.get("sequence") != index:
                raise LedgerError(f"sequence gap at {index}")
            if entry.get("previous_hash") != previous:
                raise LedgerError(f"chain break at {index}")
            body = {k: v for k, v in entry.items() if k != "entry_hash"}
            if _entry_hash(body) != entry.get("entry_hash"):
                raise LedgerError(f"entry hash mismatch at {index}")
            previous = entry["entry_hash"]
        return True

    def append(self, kind: str, payload: dict) -> dict:
        entries = self.entries()
        entry = {
            "schema": SCHEMA,
            "sequence": len(entries),
            "kind": kind,
            "payload": payload,
            "previous_hash": entries[-1]["entry_hash"] if entries else GENESIS,
        }
        entry["entry_hash"] = _entry_hash(entry)
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, sort_keys=True) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        return entry

    def record_finding(self, *, checkpoint_id: str, finding: str,
                       evidence_sha256: str) -> dict:
        return self.append("finding", {
            "checkpoint_id": checkpoint_id, "finding": finding,
            "evidence_sha256": evidence_sha256})

    def execute_external(self, operation_key: str, operation) -> dict:
        """Run an external operation at most once per key, forever.

        The completion record is in the external ledger, so rolling
        the bastion back to before the operation was issued does
        not make it executable again.
        """
        for entry in self.entries():
            if entry["kind"] == "external_operation" and \
                    entry["payload"].get("operation_key") == operation_key:
                return {"executed": False, "duplicate_prevented": True,
                        "record": entry}
        result = operation()
        entry = self.append("external_operation", {
            "operation_key": operation_key, "result": result})
        return {"executed": True, "duplicate_prevented": False,
                "record": entry}

    def findings(self) -> list[dict]:
        return [e for e in self.entries() if e["kind"] == "finding"]
