"""Deployment manifest provisioning: receipt by default, explicit override."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tools.release_candidate_lifecycle import provision_deployment_manifests


def _manifests(base: Path, marker: str = "a") -> Path:
    for network in ("mainnet", "testnet"):
        path = base / network / "latest.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"network": network, "marker": marker}), encoding="utf-8")
    return base


def _artifacts(source: Path) -> None:
    for rel in (
        "contracts/out/XLagBridgeReserve.sol/XLagBridgeReserve.json",
        "contracts/out/HubCreditBridgeEscrow.sol/HubCreditBridgeEscrow.json",
    ):
        path = source / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{}", encoding="utf-8")


def test_provision_from_source_writes_receipt(tmp_path):
    source = tmp_path / "dev"
    _manifests(source / "runtime" / "deployments")
    _artifacts(source)
    root = tmp_path / "candidate"
    receipt = provision_deployment_manifests(source, root)
    assert receipt["explicit_source"] is False
    for network in ("mainnet", "testnet"):
        assert (root / "runtime" / "deployments" / network / "latest.json").is_file()
        assert receipt["manifests"][network]["action"] == "provisioned"
    on_disk = json.loads(
        (root / "runtime" / "deployments" / "provisioning-receipt.json").read_text())
    assert on_disk == receipt


def test_provision_idempotent(tmp_path):
    source = tmp_path / "dev"
    _manifests(source / "runtime" / "deployments")
    _artifacts(source)
    root = tmp_path / "candidate"
    provision_deployment_manifests(source, root)
    receipt = provision_deployment_manifests(source, root)
    assert all(e["action"] == "already-provisioned" for e in receipt["manifests"].values())


def test_provision_explicit_root_override(tmp_path):
    explicit = _manifests(tmp_path / "elsewhere")
    root = tmp_path / "candidate"
    _artifacts(tmp_path / "dev")
    receipt = provision_deployment_manifests(tmp_path / "dev", root, explicit)
    assert receipt["explicit_source"] is True


def test_provision_missing_source_fails_named(tmp_path):
    with pytest.raises(Exception, match="DEPLOYMENT_MANIFEST_SOURCE_MISSING"):
        provision_deployment_manifests(tmp_path / "dev", tmp_path / "candidate")


def test_provision_divergence_refused(tmp_path):
    source = tmp_path / "dev"
    _manifests(source / "runtime" / "deployments", marker="a")
    _artifacts(source)
    root = tmp_path / "candidate"
    provision_deployment_manifests(source, root)
    _manifests(source / "runtime" / "deployments", marker="b")
    with pytest.raises(Exception, match="DEPLOYMENT_MANIFEST_DIVERGES"):
        provision_deployment_manifests(source, root)
