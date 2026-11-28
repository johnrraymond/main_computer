"""The production Hub entry point must not serve a stale mounted topology."""
from __future__ import annotations

import base64
import copy
import json
import threading
from urllib.request import urlopen

import pytest

from main_computer import stable_hub as hub
from main_computer.stable_hub_msk import InMemoryStableMultiSessionKeyStore
from main_computer.stable_hub_worker_sessions import InMemoryStableWorkerSessionStore
from main_computer.stable_hub_topology import load_stable_hub_topology

PREFIX = "MAIN_COMPUTER_HUB_CONTROL_"
HUB_A = "mainneta-hub1"
HUB_C = "mainnetc-hub1"


def _encoded(document):
    return base64.b64encode(json.dumps(document, sort_keys=True).encode()).decode()


@pytest.fixture
def projection(tmp_path, monkeypatch):
    path = tmp_path / "hub-topology.json"
    cluster = tmp_path / "fdb.cluster"
    cluster.write_bytes(b"untouched FDB cluster file\n")
    current = {
        "kind": "main_computer.stable_hub_topology.v1",
        "cluster_id": "main-computer-mainnet-hubs",
        "network": {
            "network_key": "mainnet", "network_kind": "mainnet",
            "chain_id": "42424240", "chain_rpc_url": "https://mainnet-rpc.greatlibrary.io",
        },
        "storage": {"backend": "foundationdb", "cluster_file": str(cluster),
                    "namespace": "main-computer-mainnet-hubs", "api_version": 740},
        "entry_urls": ["https://mainnet-hub.greatlibrary.io"],
        "hubs": [{"hub_id": name, "hub_url": f"https://{name}.greatlibrary.io",
                  "public_url": f"https://{name}.greatlibrary.io", "roles": ["entry", "execution"]}
                 for name in (HUB_A, HUB_C)],
    }
    old = copy.deepcopy(current)
    old["hubs"].pop()
    path.write_text(json.dumps(old), encoding="utf-8")
    for key, value in {
        "TOPOLOGY_PATH": str(path), "HUB_ID": HUB_A, "NETWORK": "mainnet",
        "CHAIN_ID": "42424240", "NETWORK_KIND": "mainnet",
        "PUBLIC_URL": current["hubs"][0]["public_url"],
        "CHAIN_RPC_URL": current["network"]["chain_rpc_url"],
        "CLUSTER_FILE": str(cluster), "FDB_NAMESPACE": current["storage"]["namespace"],
        "TOPOLOGY_B64": _encoded(current),
    }.items():
        monkeypatch.setenv(PREFIX + key, value)
    monkeypatch.setenv("MCT", _encoded(current))
    return path, cluster, current


def _args(path):
    return ["--topology", str(path), "--hub-id", HUB_A,
            "--bind-host", "127.0.0.1", "--bind-port", "0"]


def test_startup_materializes_topology_before_real_http_server(projection, monkeypatch):
    path, cluster, current = projection
    original_create = hub.create_stable_hub_server
    observed = []

    def create(**kwargs):
        server = original_create(**kwargs,
            multisession_key_store=InMemoryStableMultiSessionKeyStore(),
            worker_session_store=InMemoryStableWorkerSessionStore())
        serve = server.serve_forever

        def check(**options):
            thread = threading.Thread(target=serve, kwargs=options, daemon=True)
            thread.start()
            try:
                with urlopen(f"http://127.0.0.1:{server.server_port}/api/hub/v1/topology", timeout=5) as response:
                    observed.extend(row["hub_id"] for row in json.load(response)["topology"]["hubs"])
            finally:
                server.shutdown()
                thread.join(timeout=5)
        server.serve_forever = check
        return server

    monkeypatch.setattr(hub, "create_stable_hub_server", create)
    assert hub.main(_args(path)) == 0
    assert observed == [HUB_A, HUB_C]
    assert json.loads(path.read_text()) == current
    assert cluster.read_bytes() == b"untouched FDB cluster file\n"


def test_current_projection_is_not_rewritten(projection, monkeypatch):
    path, _, _ = projection
    monkeypatch.setattr(hub, "serve_stable_hub", lambda **kwargs: None)
    assert hub.main(_args(path)) == 0
    previous = path.stat().st_mtime_ns
    assert hub.main(_args(path)) == 0
    assert path.stat().st_mtime_ns == previous


@pytest.mark.parametrize("defect", ["invalid", "disagreement", "missing-canonical", "wrong-network",
    "wrong-chain", "wrong-hub", "wrong-path", "missing-member", "wrong-storage", "bad-schema"])
def test_invalid_projection_blocks_startup_without_changing_file(projection, monkeypatch, defect):
    path, cluster, document = projection
    original = path.read_bytes()
    if defect == "invalid":
        monkeypatch.setenv(PREFIX + "TOPOLOGY_B64", "!not base64!")
    elif defect == "disagreement":
        monkeypatch.setenv("MCT", _encoded({"not": "same"}))
    elif defect == "missing-canonical":
        monkeypatch.delenv(PREFIX + "TOPOLOGY_B64")
    elif defect == "wrong-hub":
        monkeypatch.setenv(PREFIX + "HUB_ID", HUB_C)
    elif defect == "wrong-path":
        monkeypatch.setenv(PREFIX + "TOPOLOGY_PATH", str(path.with_suffix(".wrong")))
    else:
        if defect == "wrong-network":
            document["network"]["network_key"] = "testnet"
        elif defect == "wrong-chain":
            document["network"]["chain_id"] = "42424241"
        elif defect == "missing-member":
            document["hubs"].pop(0)
        elif defect == "wrong-storage":
            document["storage"]["namespace"] = "wrong"
        elif defect == "bad-schema":
            document["kind"] = "incorrect"
        monkeypatch.setenv(PREFIX + "TOPOLOGY_B64", _encoded(document))
        monkeypatch.setenv("MCT", _encoded(document))
    monkeypatch.setattr(hub, "serve_stable_hub", lambda **_: pytest.fail("must not start"))
    assert hub.main(_args(path)) == 2
    assert path.read_bytes() == original
    assert cluster.read_bytes() == b"untouched FDB cluster file\n"
    assert not list(path.parent.glob(f".{path.name}.*"))


def test_failed_atomic_replace_blocks_startup(projection, monkeypatch):
    path, _, _ = projection
    old = path.read_bytes()
    def refuse(*args):
        raise PermissionError("injected replacement failure")
    monkeypatch.setattr(hub.os, "replace", refuse)
    monkeypatch.setattr(hub, "serve_stable_hub", lambda **_: pytest.fail("must not start"))
    assert hub.main(_args(path)) == 3
    assert path.read_bytes() == old
    assert not list(path.parent.glob(f".{path.name}.*"))


def test_file_only_launch_does_not_refresh(projection, monkeypatch):
    path, _, _ = projection
    monkeypatch.delenv(PREFIX + "TOPOLOGY_B64")
    monkeypatch.delenv("MCT")
    seen = []
    monkeypatch.setattr(hub, "serve_stable_hub", lambda **kwargs: seen.extend(load_stable_hub_topology(kwargs["topology_path"]).hub_ids()))
    assert hub.main(_args(path)) == 0
    assert seen == [HUB_A]


def test_print_identity_does_not_write(projection):
    path, _, _ = projection
    original = path.read_bytes()
    assert hub.main(_args(path) + ["--print-identity"]) == 0
    assert path.read_bytes() == original
