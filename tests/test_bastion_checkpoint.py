import hashlib
import json

import pytest

from tools.stable_hub_lab.bastion_checkpoint import (
    UnifiedCheckpointError, UnifiedCheckpointStore, UnifiedManifest)


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def manifest(**overrides):
    fields = dict(
        checkpoint_id="U1", parent_checkpoint_id=None,
        machine_configuration_sha256=digest("machine"),
        filesystem_checkpoint_id="fs-1",
        filesystem_state_sha256=digest("fs"),
        memory_checkpoint_id="C0",
        memory_manifest_sha256=digest("memory"),
        execution_state_sha256=digest("exec"),
        includes_cpu=True, includes_devices=True,
        ledger_observed_sequence=42)
    fields.update(overrides)
    return UnifiedManifest(**fields)


def test_publish_load_round_trip(tmp_path):
    store = UnifiedCheckpointStore(tmp_path)
    store.publish(manifest())
    loaded = store.load("U1")
    assert loaded == manifest()
    assert loaded.ledger_rollback is False
    assert store.ids() == ["U1"]


def test_duplicate_publish_refused(tmp_path):
    store = UnifiedCheckpointStore(tmp_path)
    store.publish(manifest())
    with pytest.raises(UnifiedCheckpointError, match="already"):
        store.publish(manifest())


def test_incomplete_execution_state_refused(tmp_path):
    store = UnifiedCheckpointStore(tmp_path)
    with pytest.raises(UnifiedCheckpointError, match="CPU"):
        store.publish(manifest(includes_devices=False))
    assert store.ids() == []


def test_ledger_rollback_refused(tmp_path):
    store = UnifiedCheckpointStore(tmp_path)
    with pytest.raises(UnifiedCheckpointError, match="ledger"):
        store.publish(manifest(ledger_rollback=True))


def test_tampered_manifest_rejected(tmp_path):
    store = UnifiedCheckpointStore(tmp_path)
    store.publish(manifest())
    path = store.dir / "U1.json"
    payload = json.loads(path.read_text())
    payload["manifest"]["memory_checkpoint_id"] = "C9"
    path.write_text(json.dumps(payload))
    with pytest.raises(UnifiedCheckpointError, match="checksum"):
        store.load("U1")


def test_component_mismatch_rejects_rollback(tmp_path):
    store = UnifiedCheckpointStore(tmp_path)
    store.publish(manifest())
    good = dict(machine_configuration_sha256=digest("machine"),
                filesystem_state_sha256=digest("fs"),
                memory_manifest_sha256=digest("memory"),
                execution_state_sha256=digest("exec"))
    assert store.verify_components("U1", **good).checkpoint_id == "U1"
    for key in good:
        bad = dict(good, **{key: digest("wrong")})
        with pytest.raises(UnifiedCheckpointError, match="mismatch"):
            store.verify_components("U1", **bad)
