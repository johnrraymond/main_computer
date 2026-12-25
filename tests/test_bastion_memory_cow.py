"""BA07B2 qualification: memory COW block store, independent of QEMU."""
from __future__ import annotations

import hashlib
import random

import pytest

from tools.stable_hub_lab.bastion_memory_cow import (
    CheckpointRejected,
    MemoryCowError,
    MemoryCowStore,
)

BLOCK = 1024
BLOCKS = 128


def fixture_image(seed: int = 7) -> bytes:
    """128 unique blocks, deterministic."""
    rng = random.Random(seed)
    return b"".join(
        hashlib.sha256(f"block-{i}-{rng.random()}".encode()).digest() * (BLOCK // 32)
        for i in range(BLOCKS)
    )


def flip(image: bytes, offset: int) -> bytes:
    data = bytearray(image)
    data[offset] ^= 0xFF
    return bytes(data)


@pytest.fixture()
def store(tmp_path):
    return MemoryCowStore(tmp_path / "store", block_size=BLOCK)


def test_initial_image_writes_each_unique_block(store):
    manifest = store.create_checkpoint("C0", fixture_image())
    assert manifest.new_blocks_written == BLOCKS
    assert store.stored_block_count() == BLOCKS
    assert len(manifest.blocks) == BLOCKS
    assert len(set(manifest.blocks)) == BLOCKS


def test_identical_second_image_writes_zero_new_blocks(store):
    image = fixture_image()
    store.create_checkpoint("C0", image)
    manifest = store.create_checkpoint("C1", image, parent_checkpoint_id="C0")
    assert manifest.new_blocks_written == 0
    assert store.stored_block_count() == BLOCKS


def test_one_byte_modification_writes_one_new_block(store):
    image = fixture_image()
    store.create_checkpoint("C0", image)
    manifest = store.create_checkpoint("C1", flip(image, 17 * BLOCK + 5), "C0")
    assert manifest.new_blocks_written == 1
    assert store.stored_block_count() == BLOCKS + 1


def test_two_separate_blocks_write_two_new_blocks(store):
    image = fixture_image()
    store.create_checkpoint("C0", image)
    mutated = flip(flip(image, 17 * BLOCK), 83 * BLOCK)
    manifest = store.create_checkpoint("C1", mutated, "C0")
    assert manifest.new_blocks_written == 2


def test_restoring_previous_contents_writes_zero_new_blocks(store):
    image = fixture_image()
    store.create_checkpoint("C0", image)
    store.create_checkpoint("C1", flip(image, 17 * BLOCK), "C0")
    manifest = store.create_checkpoint("C2", image, "C1")
    assert manifest.new_blocks_written == 0


def test_arbitrary_checkpoint_restore_exact_byte_equality(store):
    image = fixture_image()
    images = {
        "C0": image,
        "C1": flip(image, 17 * BLOCK + 1),
        "C2": flip(flip(image, 17 * BLOCK + 1), 83 * BLOCK + 2),
        "C3": flip(image, 0),
    }
    parent = None
    for checkpoint_id, data in images.items():
        store.create_checkpoint(checkpoint_id, data, parent)
        parent = checkpoint_id
    # Restore out of order: no sequential delta replay.
    for checkpoint_id in ("C1", "C0", "C2", "C3"):
        assert store.restore(checkpoint_id) == images[checkpoint_id]


def test_corrupt_stored_block_rejects_restoration(store):
    image = fixture_image()
    manifest = store.create_checkpoint("C0", image)
    victim = store.blocks_dir / manifest.blocks[17]
    data = bytearray(victim.read_bytes())
    data[0] ^= 0xFF
    victim.write_bytes(bytes(data))
    with pytest.raises(CheckpointRejected, match="checksum mismatch"):
        store.restore("C0")


def test_missing_referenced_block_rejects_restoration(store):
    image = fixture_image()
    manifest = store.create_checkpoint("C0", image)
    (store.blocks_dir / manifest.blocks[83]).unlink()
    with pytest.raises(CheckpointRejected, match="missing block"):
        store.restore("C0")


def test_interrupted_creation_publishes_nothing_and_preserves_previous(store):
    image = fixture_image()
    store.create_checkpoint("C0", image)
    with pytest.raises(MemoryCowError, match="interrupted"):
        store.create_checkpoint(
            "C1", flip(image, 17 * BLOCK), "C0", _fail_after_blocks=40
        )
    assert store.checkpoint_ids() == ["C0"]
    assert store.restore("C0") == image
    with pytest.raises(CheckpointRejected, match="not found"):
        store.restore("C1")
    # The same id can be created cleanly afterwards. Blocks written
    # before the interruption are orphaned but content-addressed, so
    # the retry deduplicates against them instead of rewriting.
    manifest = store.create_checkpoint("C1", flip(image, 17 * BLOCK), "C0")
    assert manifest.new_blocks_written == 0
    assert store.restore("C1") == flip(image, 17 * BLOCK)


def test_manifest_carries_complete_ordered_references(store):
    image = fixture_image()
    store.create_checkpoint("C0", image)
    manifest = store.create_checkpoint("C1", flip(image, 5), "C0")
    loaded = store.load_manifest("C1")
    assert loaded.blocks == manifest.blocks
    assert len(loaded.blocks) == BLOCKS
    assert loaded.parent_checkpoint_id == "C0"
    assert loaded.total_bytes == len(image)
    assert loaded.manifest_sha256 == manifest.manifest_sha256


def test_tampered_manifest_rejects(store):
    import json

    store.create_checkpoint("C0", fixture_image())
    path = store.checkpoints_dir / "C0.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["blocks"][0], data["blocks"][1] = data["blocks"][1], data["blocks"][0]
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(CheckpointRejected, match="manifest checksum"):
        store.restore("C0")


def test_duplicate_checkpoint_id_refused(store):
    store.create_checkpoint("C0", fixture_image())
    with pytest.raises(MemoryCowError, match="already exists"):
        store.create_checkpoint("C0", fixture_image())


def test_partial_final_block_round_trips(store):
    image = fixture_image()[: BLOCK * 3 + 17]
    manifest = store.create_checkpoint("C0", image)
    assert len(manifest.blocks) == 4
    assert store.restore("C0") == image


def test_empty_image_round_trips(store):
    manifest = store.create_checkpoint("C0", b"")
    assert manifest.blocks == ()
    assert store.restore("C0") == b""


def test_compressed_store_round_trips_and_shrinks(tmp_path):
    store = MemoryCowStore(tmp_path / "store", block_size=BLOCK, compress=True)
    image = (b"A" * BLOCK) * 4 + fixture_image()[:BLOCK * 4]
    # Make first blocks unique but compressible.
    image = b"".join(bytes([i]) * BLOCK for i in range(4)) + image[4 * BLOCK:]
    manifest = store.create_checkpoint("C0", image)
    assert store.restore("C0") == image
    stored_bytes = sum(p.stat().st_size for p in store.blocks_dir.iterdir())
    assert stored_bytes < len(image)
    # Addressing is by uncompressed content: a raw store deduplicates
    # against the same digests.
    assert manifest.blocks[0] == __import__("hashlib").sha256(
        bytes([0]) * BLOCK).hexdigest()


def test_compressed_store_rejects_corruption(tmp_path):
    store = MemoryCowStore(tmp_path / "store", block_size=BLOCK, compress=True)
    manifest = store.create_checkpoint("C0", b"A" * BLOCK * 2)
    victim = store.blocks_dir / manifest.blocks[0]
    data = bytearray(victim.read_bytes())
    data[-1] ^= 0xFF
    victim.write_bytes(bytes(data))
    with pytest.raises(CheckpointRejected):
        store.restore("C0")


def test_prune_keeps_shared_baseline_blocks(tmp_path):
    store = MemoryCowStore(tmp_path / "store", block_size=BLOCK, compress=True)
    base = fixture_image()
    store.create_checkpoint("C0", base)
    mutated = bytearray(base)
    mutated[17 * BLOCK] ^= 0xFF
    store.create_checkpoint("C1", bytes(mutated), parent_checkpoint_id="C0")
    mutated2 = bytearray(base)
    mutated2[83 * BLOCK] ^= 0xFF
    store.create_checkpoint("C2", bytes(mutated2), parent_checkpoint_id="C1")
    before = store.stored_block_count()
    result = store.prune(keep_checkpoint_ids=["C0", "C2"])
    assert result["removed_checkpoints"] == ["C1"]
    # Only C1's unique mutated block is unreachable; everything C0
    # and C2 reference, including shared baseline blocks, survives.
    assert result["removed_blocks"] == 1
    assert result["remaining_blocks"] == before - 1
    assert store.restore("C0") == base
    assert store.restore("C2") == bytes(mutated2)
    with pytest.raises(MemoryCowError):
        store.restore("C1")


def test_prune_refuses_unknown_keep(tmp_path):
    store = MemoryCowStore(tmp_path / "store", block_size=BLOCK)
    store.create_checkpoint("C0", fixture_image())
    with pytest.raises(MemoryCowError, match="unknown"):
        store.prune(keep_checkpoint_ids=["C0", "nope"])
    assert store.restore("C0") == fixture_image()


def test_close_out_nukes_garbage_and_keeps_retained_exact(tmp_path):
    store = MemoryCowStore(tmp_path / "store", block_size=BLOCK, compress=True)
    base = fixture_image()
    store.create_checkpoint("C0", base)
    images = {}
    for i in range(1, 5):
        img = bytearray(base)
        for j in range(i):
            img[(j * 31 + i) * BLOCK] ^= 0xFF
        images[f"C{i}"] = bytes(img)
        store.create_checkpoint(f"C{i}", bytes(img),
                                parent_checkpoint_id=f"C{i-1}")
    result = store.close_out("C2")
    assert result["verified_before"] and result["verified_after"]
    assert sorted(result["removed_checkpoints"]) == ["C0", "C1", "C3", "C4"]
    assert result["bytes_after"] < result["bytes_before"]
    assert store.checkpoint_ids() == ["C2"]
    assert store.restore("C2") == images["C2"]
    # Every remaining block is referenced by the retained manifest.
    manifest = store.load_manifest("C2")
    assert store.stored_block_count() == len(set(manifest.blocks))


def test_close_out_unknown_checkpoint_deletes_nothing(tmp_path):
    store = MemoryCowStore(tmp_path / "store", block_size=BLOCK)
    store.create_checkpoint("C0", fixture_image())
    with pytest.raises((MemoryCowError, CheckpointRejected)):
        store.close_out("nope")
    assert store.checkpoint_ids() == ["C0"]
    assert store.restore("C0") == fixture_image()
