"""BA07B4 unified bastion checkpoint manifest.

Binds filesystem snapshot, memory COW checkpoint, and CPU/device
execution state at one consistent boundary. The manifest is
published atomically only after every component is durable; a
partially captured checkpoint never becomes eligible for rollback.
The external Byzantine ledger is referenced by observed sequence
and is never rolled back.
"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path

SCHEMA = "ba07b.unified-checkpoint.v1"


class UnifiedCheckpointError(RuntimeError):
    pass


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@dataclass(frozen=True)
class UnifiedManifest:
    checkpoint_id: str
    parent_checkpoint_id: str | None
    machine_configuration_sha256: str
    filesystem_checkpoint_id: str
    filesystem_state_sha256: str
    memory_checkpoint_id: str
    memory_manifest_sha256: str
    execution_state_sha256: str
    includes_cpu: bool
    includes_devices: bool
    ledger_observed_sequence: int
    schema: str = SCHEMA
    ledger_rollback: bool = False

    def canonical(self) -> bytes:
        return json.dumps(asdict(self), sort_keys=True,
                          separators=(",", ":")).encode()

    @property
    def manifest_sha256(self) -> str:
        return _sha256(self.canonical())


class UnifiedCheckpointStore:
    def __init__(self, root):
        self.root = Path(root)
        self.dir = self.root / "unified"

    def publish(self, manifest: UnifiedManifest) -> UnifiedManifest:
        if not manifest.includes_cpu or not manifest.includes_devices:
            raise UnifiedCheckpointError(
                "execution state must include CPU and devices")
        if manifest.ledger_rollback:
            raise UnifiedCheckpointError("external ledger never rolls back")
        self.dir.mkdir(parents=True, exist_ok=True)
        target = self.dir / f"{manifest.checkpoint_id}.json"
        if target.exists():
            raise UnifiedCheckpointError(
                f"checkpoint {manifest.checkpoint_id} already published")
        payload = {"manifest": asdict(manifest),
                   "manifest_sha256": manifest.manifest_sha256}
        fd, tmp = tempfile.mkstemp(dir=self.dir, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(payload, handle, sort_keys=True)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp, target)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise
        return manifest

    def load(self, checkpoint_id: str) -> UnifiedManifest:
        path = self.dir / f"{checkpoint_id}.json"
        if not path.exists():
            raise UnifiedCheckpointError(f"unknown checkpoint {checkpoint_id}")
        payload = json.loads(path.read_text(encoding="utf-8"))
        manifest = UnifiedManifest(**payload["manifest"])
        if manifest.manifest_sha256 != payload["manifest_sha256"]:
            raise UnifiedCheckpointError("unified manifest checksum mismatch")
        if manifest.schema != SCHEMA:
            raise UnifiedCheckpointError("unified manifest schema mismatch")
        return manifest

    def ids(self) -> list[str]:
        if not self.dir.exists():
            return []
        return sorted(p.stem for p in self.dir.glob("*.json"))

    def verify_components(self, checkpoint_id: str, *,
                          machine_configuration_sha256: str,
                          filesystem_state_sha256: str,
                          memory_manifest_sha256: str,
                          execution_state_sha256: str) -> UnifiedManifest:
        """Reject rollback unless every component matches the manifest."""
        manifest = self.load(checkpoint_id)
        expected = {
            "machine_configuration": (
                manifest.machine_configuration_sha256,
                machine_configuration_sha256),
            "filesystem_state": (manifest.filesystem_state_sha256,
                                 filesystem_state_sha256),
            "memory_manifest": (manifest.memory_manifest_sha256,
                                memory_manifest_sha256),
            "execution_state": (manifest.execution_state_sha256,
                                execution_state_sha256),
        }
        mismatched = [name for name, (want, got) in expected.items()
                      if want != got]
        if mismatched:
            raise UnifiedCheckpointError(
                f"component mismatch, rollback rejected: {mismatched}")
        return manifest
