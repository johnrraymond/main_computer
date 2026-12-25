"""BA07B2 — checksum-addressed memory block COW store.

Independently testable component of the BA07B Bastion unified COW
checkpoint plan. Stores fixed-size memory blocks addressed by SHA-256.
A checkpoint manifest carries the complete ordered list of block
references for its image, never merely deltas against a parent, so any
checkpoint restores without sequential delta replay. Publication is
atomic: blocks are written first, then the manifest is renamed into
place, so an interrupted checkpoint never becomes eligible for
rollback and previous checkpoints remain valid. Restoration verifies
every block checksum and rejects on mismatch or a missing block.
"""
from __future__ import annotations

import hashlib
import json
import lzma
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

SCHEMA_VERSION = 1
DEFAULT_BLOCK_SIZE = 1024 * 1024


class MemoryCowError(RuntimeError):
    pass


class CheckpointRejected(MemoryCowError):
    pass


def block_digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@dataclass(frozen=True)
class CheckpointManifest:
    checkpoint_id: str
    parent_checkpoint_id: str | None
    block_size: int
    total_bytes: int
    blocks: tuple[str, ...]
    new_blocks_written: int
    schema_version: int = SCHEMA_VERSION

    @property
    def manifest_sha256(self) -> str:
        payload = json.dumps(
            {
                "schema_version": self.schema_version,
                "checkpoint_id": self.checkpoint_id,
                "parent_checkpoint_id": self.parent_checkpoint_id,
                "block_size": self.block_size,
                "total_bytes": self.total_bytes,
                "blocks": list(self.blocks),
            },
            sort_keys=True,
        ).encode("utf-8")
        return hashlib.sha256(payload).hexdigest()

    def to_dict(self) -> dict:
        return {
            "schema_version": self.schema_version,
            "checkpoint_id": self.checkpoint_id,
            "parent_checkpoint_id": self.parent_checkpoint_id,
            "block_size": self.block_size,
            "total_bytes": self.total_bytes,
            "blocks": list(self.blocks),
            "new_blocks_written": self.new_blocks_written,
            "manifest_sha256": self.manifest_sha256,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "CheckpointManifest":
        manifest = cls(
            checkpoint_id=str(data["checkpoint_id"]),
            parent_checkpoint_id=data.get("parent_checkpoint_id"),
            block_size=int(data["block_size"]),
            total_bytes=int(data["total_bytes"]),
            blocks=tuple(str(b) for b in data["blocks"]),
            new_blocks_written=int(data.get("new_blocks_written", 0)),
            schema_version=int(data.get("schema_version", SCHEMA_VERSION)),
        )
        recorded = data.get("manifest_sha256")
        if recorded is not None and recorded != manifest.manifest_sha256:
            raise CheckpointRejected(
                f"manifest checksum mismatch for {manifest.checkpoint_id}"
            )
        expected_blocks = (
            (manifest.total_bytes + manifest.block_size - 1) // manifest.block_size
            if manifest.total_bytes
            else 0
        )
        if len(manifest.blocks) != expected_blocks:
            raise CheckpointRejected(
                f"manifest block count {len(manifest.blocks)} does not match "
                f"total_bytes {manifest.total_bytes} at block_size {manifest.block_size}"
            )
        return manifest


class MemoryCowStore:
    """Content-addressed block store rooted at a directory.

    Layout: blocks/<sha256> immutable block files;
    checkpoints/<checkpoint_id>.json published manifests.
    """

    def __init__(self, root: Path | str, block_size: int = DEFAULT_BLOCK_SIZE,
                 compress: bool = False):
        if block_size <= 0:
            raise MemoryCowError("block_size must be positive")
        self.root = Path(root)
        self.block_size = int(block_size)
        # Blocks stay addressed by the SHA-256 of their uncompressed
        # contents; compression is a storage encoding only, verified
        # by the same checksum after decompression on restore.
        self.compress = bool(compress)
        self.blocks_dir = self.root / "blocks"
        self.checkpoints_dir = self.root / "checkpoints"
        self.blocks_dir.mkdir(parents=True, exist_ok=True)
        self.checkpoints_dir.mkdir(parents=True, exist_ok=True)

    def _block_path(self, digest: str) -> Path:
        return self.blocks_dir / digest

    def _manifest_path(self, checkpoint_id: str) -> Path:
        if not checkpoint_id or "/" in checkpoint_id or "\\" in checkpoint_id:
            raise MemoryCowError(f"invalid checkpoint_id {checkpoint_id!r}")
        return self.checkpoints_dir / f"{checkpoint_id}.json"

    def checkpoint_ids(self) -> list[str]:
        if not self.checkpoints_dir.exists():
            return []
        return sorted(p.stem for p in self.checkpoints_dir.glob("*.json"))

    def prune(self, keep_checkpoint_ids) -> dict:
        """Delete checkpoints not in keep set, then garbage-collect
        blocks no retained manifest references.

        Reachability is computed from retained manifests only, so a
        block shared with the baseline or any kept checkpoint is
        never deleted. Returns counts and reclaimed bytes.
        """
        keep = set(keep_checkpoint_ids)
        existing = set(self.checkpoint_ids())
        missing = keep - existing
        if missing:
            raise MemoryCowError(
                f"cannot keep unknown checkpoints: {sorted(missing)}")
        reachable: set[str] = set()
        for checkpoint_id in keep:
            reachable.update(self.load_manifest(checkpoint_id).blocks)
        removed_checkpoints = []
        for checkpoint_id in sorted(existing - keep):
            (self.checkpoints_dir / f"{checkpoint_id}.json").unlink()
            removed_checkpoints.append(checkpoint_id)
        removed_blocks = 0
        reclaimed_bytes = 0
        if self.blocks_dir.exists():
            for path in self.blocks_dir.iterdir():
                if path.name not in reachable:
                    reclaimed_bytes += path.stat().st_size
                    path.unlink()
                    removed_blocks += 1
        return {
            "kept_checkpoints": sorted(keep),
            "removed_checkpoints": removed_checkpoints,
            "removed_blocks": removed_blocks,
            "reclaimed_bytes": reclaimed_bytes,
            "remaining_blocks": self.stored_block_count(),
        }

    def close_out(self, keep_checkpoint_id: str) -> dict:
        """Close-out: retain exactly one checkpoint, nuke the rest.

        Verifies the retained checkpoint restores byte-exact BEFORE
        deleting anything, prunes every other checkpoint and every
        unreachable block, then verifies restoration again after.
        If either verification fails, nothing is deleted / the error
        propagates with the store state named in the result.
        """
        before_image = self.restore(keep_checkpoint_id)
        before_blocks = self.stored_block_count()
        before_bytes = sum(p.stat().st_size
                           for p in self.blocks_dir.iterdir()) \
            if self.blocks_dir.exists() else 0
        result = self.prune(keep_checkpoint_ids=[keep_checkpoint_id])
        after_image = self.restore(keep_checkpoint_id)
        if after_image != before_image:
            raise CheckpointRejected(
                "close-out verification failed: retained checkpoint "
                "changed across prune")
        after_bytes = sum(p.stat().st_size
                          for p in self.blocks_dir.iterdir()) \
            if self.blocks_dir.exists() else 0
        result.update({
            "close_out_checkpoint": keep_checkpoint_id,
            "verified_before": True,
            "verified_after": True,
            "blocks_before": before_blocks,
            "bytes_before": before_bytes,
            "bytes_after": after_bytes,
        })
        return result

    def stored_block_count(self) -> int:
        return sum(1 for p in self.blocks_dir.iterdir() if p.is_file())

    def checkpoint_ids(self) -> list[str]:
        return sorted(p.stem for p in self.checkpoints_dir.glob("*.json"))

    def _write_block(self, digest: str, data: bytes) -> bool:
        """Write block if absent. Returns True when a new block was written."""
        path = self._block_path(digest)
        if path.exists():
            return False
        fd, tmp = tempfile.mkstemp(dir=self.blocks_dir, prefix=".tmp-block-")
        try:
            payload = lzma.compress(data, preset=6) if self.compress else data
            if self.compress and len(payload) >= len(data):
                payload = data  # incompressible block stored raw
            with os.fdopen(fd, "wb") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            try:
                os.link(tmp, path)
            except FileExistsError:
                return False
            return True
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)

    def create_checkpoint(
        self,
        checkpoint_id: str,
        image: bytes,
        parent_checkpoint_id: str | None = None,
        *,
        _fail_after_blocks: int | None = None,
    ) -> CheckpointManifest:
        """Checkpoint a complete memory image.

        Blocks are stored first; the manifest is published by atomic
        rename only after every block is durable. Interruption before
        publication leaves no eligible checkpoint under this id and does
        not disturb previous checkpoints. ``_fail_after_blocks`` is a
        failure-injection hook for qualification tests.
        """
        manifest_path = self._manifest_path(checkpoint_id)
        if manifest_path.exists():
            raise MemoryCowError(f"checkpoint {checkpoint_id} already exists")
        digests: list[str] = []
        new_blocks = 0
        for offset in range(0, len(image), self.block_size):
            chunk = image[offset : offset + self.block_size]
            digest = block_digest(chunk)
            digests.append(digest)
            if self._write_block(digest, chunk):
                new_blocks += 1
            if _fail_after_blocks is not None and len(digests) >= _fail_after_blocks:
                raise MemoryCowError("checkpoint creation interrupted (injected)")
        manifest = CheckpointManifest(
            checkpoint_id=checkpoint_id,
            parent_checkpoint_id=parent_checkpoint_id,
            block_size=self.block_size,
            total_bytes=len(image),
            blocks=tuple(digests),
            new_blocks_written=new_blocks,
        )
        fd, tmp = tempfile.mkstemp(dir=self.checkpoints_dir, prefix=".tmp-manifest-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(manifest.to_dict(), handle, indent=2, sort_keys=True)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp, manifest_path)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)
        return manifest

    def load_manifest(self, checkpoint_id: str) -> CheckpointManifest:
        path = self._manifest_path(checkpoint_id)
        if not path.exists():
            raise CheckpointRejected(f"checkpoint {checkpoint_id} not found")
        return CheckpointManifest.from_dict(
            json.loads(path.read_text(encoding="utf-8"))
        )

    def restore(self, checkpoint_id: str) -> bytes:
        """Restore the exact image, verifying every block checksum."""
        manifest = self.load_manifest(checkpoint_id)
        if manifest.block_size != self.block_size:
            raise CheckpointRejected(
                f"block_size mismatch: manifest {manifest.block_size} "
                f"store {self.block_size}"
            )
        parts: list[bytes] = []
        for index, digest in enumerate(manifest.blocks):
            path = self._block_path(digest)
            if not path.exists():
                raise CheckpointRejected(
                    f"missing block {index} ({digest}) for {checkpoint_id}"
                )
            stored = path.read_bytes()
            if block_digest(stored) == digest:
                data = stored
            else:
                try:
                    data = lzma.decompress(stored)
                except lzma.LZMAError:
                    data = stored
            if block_digest(data) != digest:
                raise CheckpointRejected(
                    f"block checksum mismatch at {index} ({digest}) "
                    f"for {checkpoint_id}"
                )
            expected = min(
                manifest.block_size,
                manifest.total_bytes - index * manifest.block_size,
            )
            if len(data) != expected:
                raise CheckpointRejected(
                    f"block length mismatch at {index} for {checkpoint_id}"
                )
            parts.append(data)
        image = b"".join(parts)
        if len(image) != manifest.total_bytes:
            raise CheckpointRejected(
                f"restored length {len(image)} != {manifest.total_bytes}"
            )
        return image
