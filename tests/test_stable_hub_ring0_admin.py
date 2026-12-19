from __future__ import annotations

import time
from types import SimpleNamespace

import pytest

from main_computer.multisession_key_signing import (
    private_key_to_address, sign_personal_message,
)
from main_computer.stable_hub_msk import InMemoryStableMultiSessionKeyStore
from main_computer.stable_hub_ring0 import SCHEMA, Ring0PassError, Ring0Registry, pass_id
from main_computer.stable_hub_ring0_admin import SCHEMA as ADMIN_SCHEMA, canonical_intent, handle

CAPTAIN_KEY = "0x" + "00" * 31 + "01"
OTHER_KEY = "0x" + "00" * 31 + "02"
WALLET = "0x" + "ab" * 20
CLUSTER = "main-computer-mainnet-hubs"


@pytest.fixture
def registry():
    topology = SimpleNamespace(
        cluster_id=CLUSTER,
        network={"network_key": "mainnet", "network_kind": "mainnet",
                 "chain_id": "42424240"})
    return Ring0Registry(topology, InMemoryStableMultiSessionKeyStore())


@pytest.fixture
def chain():
    captain = private_key_to_address(CAPTAIN_KEY)
    return SimpleNamespace(chain_id=42424240, office=lambda _index: captain)


@pytest.fixture
def record():
    row = {"schema": SCHEMA, "ring": 0, "network": "mainnet", "chain_id": 42424240,
           "wallet_address": WALLET, "slug": "abc123", "credential": "cd" * 32}
    row["pass_id"] = pass_id(row)
    return row


def intent(action, **overrides):
    row = {"schema": ADMIN_SCHEMA, "action": action, "cluster_id": CLUSTER,
           "network": "mainnet", "chain_id": 42424240, "pass_id": "", "slug": "",
           "wallet_address": "", "price_credit_wei": "",
           "nonce": "11" * 16, "expires_at": int(time.time()) + 300}
    row.update(overrides)
    return row


def signed(row, key=CAPTAIN_KEY):
    return sign_personal_message(canonical_intent(row), key)


def register_intent(record, **overrides):
    fields = {"pass_id": record["pass_id"], "slug": record["slug"],
              "wallet_address": WALLET, **overrides}
    return intent("register", **fields)


def test_captain_register_then_redeem(registry, chain, record):
    row = register_intent(record)
    result = handle(row, signed(row), registry=registry, chain=chain, pass_record=record)
    assert result["status"] == "registered"
    assert record["credential"] not in str(result)
    assert registry.redeem(record, authenticated_wallet=WALLET) == 0
    assert registry.assigned_ring(WALLET) == 0


def test_replayed_intent_is_rejected(registry, chain, record):
    row = register_intent(record)
    handle(row, signed(row), registry=registry, chain=chain, pass_record=record)
    with pytest.raises(Ring0PassError, match="already used"):
        handle(row, signed(row), registry=registry, chain=chain, pass_record=record)


def test_non_captain_signer_is_rejected(registry, chain, record):
    row = register_intent(record)
    with pytest.raises(Ring0PassError, match="captain_signature_required"):
        handle(row, signed(row, OTHER_KEY), registry=registry, chain=chain,
               pass_record=record)
    with pytest.raises(Ring0PassError, match="not registered"):
        registry.redeem(record, authenticated_wallet=WALLET)


def test_expired_and_wrong_scope_intents_are_rejected(registry, chain, record):
    expired = register_intent(record, expires_at=int(time.time()) - 1)
    with pytest.raises(Ring0PassError, match="expired"):
        handle(expired, signed(expired), registry=registry, chain=chain,
               pass_record=record)
    wrong_cluster = register_intent(record, cluster_id="other-cluster")
    with pytest.raises(Ring0PassError, match="scope_mismatch"):
        handle(wrong_cluster, signed(wrong_cluster), registry=registry, chain=chain,
               pass_record=record)


def test_pass_must_match_signed_intent(registry, chain, record):
    row = register_intent(record, wallet_address="0x" + "ef" * 20)
    with pytest.raises(Ring0PassError, match="pass_mismatch"):
        handle(row, signed(row), registry=registry, chain=chain, pass_record=record)


def test_revoke_and_price(registry, chain, record):
    row = register_intent(record)
    handle(row, signed(row), registry=registry, chain=chain, pass_record=record)
    registry.redeem(record, authenticated_wallet=WALLET)
    revoke = intent("revoke", slug="abc123", nonce="22" * 16)
    result = handle(revoke, signed(revoke), registry=registry, chain=chain)
    assert result["status"] == "revoked"
    assert registry.assigned_ring(WALLET) == 3
    price = intent("set-price", price_credit_wei="5000000000000000000",
                   nonce="33" * 16)
    assert handle(price, signed(price), registry=registry, chain=chain)["price_credits"] == "5"
    read = intent("get-price", nonce="44" * 16)
    assert handle(read, signed(read), registry=registry, chain=chain)["price_credits"] == "5"


def test_admin_route_on_real_hub_server(monkeypatch, chain, record):
    import json
    import threading
    from urllib.request import Request, urlopen

    from main_computer import worker_earnings_settlement as settlement
    from main_computer.stable_hub import create_stable_hub_server
    from main_computer.stable_hub_msk import InMemoryStableMultiSessionKeyStore
    from main_computer.stable_hub_topology import normalize_stable_hub_topology
    from main_computer.stable_hub_worker_sessions import InMemoryStableWorkerSessionStore

    monkeypatch.setattr(settlement.ReserveChain, "from_directory",
                        classmethod(lambda cls, directory: chain))
    topology = normalize_stable_hub_topology({
        "kind": "main_computer.stable_hub_topology.v1", "cluster_id": CLUSTER,
        "network": {"network_key": "mainnet", "network_kind": "mainnet",
                    "chain_id": "42424240",
                    "chain_rpc_url": "https://mainnet-rpc.greatlibrary.io"},
        "storage": {"backend": "foundationdb", "cluster_file": "fdb.cluster",
                    "namespace": "test"},
        "entry_urls": ["http://127.0.0.1:8790"],
        "hubs": [{"hub_id": "mainnetc-hub1", "hub_url": "http://127.0.0.1:8790",
                  "public_url": "https://mainnetc-hub1.greatlibrary.io",
                  "roles": ["entry", "execution"]}],
    })
    hub = create_stable_hub_server(
        topology=topology, hub_id="mainnetc-hub1", bind_host="127.0.0.1", bind_port=0,
        multisession_key_store=InMemoryStableMultiSessionKeyStore(),
        worker_session_store=InMemoryStableWorkerSessionStore())
    thread = threading.Thread(target=hub.serve_forever, daemon=True)
    thread.start()
    try:
        row = register_intent(record)
        body = json.dumps({"intent": row, "signature": signed(row),
                           "ring0_pass": record}).encode()
        request = Request(f"http://127.0.0.1:{hub.server_port}/api/hub/v1/ring0/admin",
                          data=body, method="POST",
                          headers={"Content-Type": "application/json"})
        with urlopen(request, timeout=5) as response:
            payload = json.loads(response.read())
        assert payload["ok"] is True
        assert payload["result"]["status"] == "registered"
        assert payload["cluster_id"] == CLUSTER
        assert record["credential"] not in json.dumps(payload)
        registry = hub.multisession_key_service.ring0_registry
        assert registry.redeem(record, authenticated_wallet=WALLET) == 0
    finally:
        hub.shutdown()
        hub.server_close()
        thread.join(timeout=2)


def test_registered_pass_is_entitlement_without_redeem(registry, chain, record):
    # No apply/redeem ritual: registration alone entitles the wallet.
    assert registry.entitlement(WALLET)["entitled_ring"] == 3
    assert registry.entitlement(WALLET)["available_rings"] == [3]
    row = register_intent(record)
    handle(row, signed(row), registry=registry, chain=chain, pass_record=record)
    entitlement = registry.entitlement(WALLET)
    assert entitlement["entitled_ring"] == 0
    assert entitlement["available_rings"] == [0, 3]
    assert entitlement["blackballed"] is False
    assert registry.assigned_ring(WALLET) == 0
    revoke = intent("revoke", slug="abc123", nonce="55" * 16)
    handle(revoke, signed(revoke), registry=registry, chain=chain)
    assert registry.entitlement(WALLET)["available_rings"] == [3]
    assert registry.assigned_ring(WALLET) == 3
