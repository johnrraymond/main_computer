"""Focused Worker proxy regression using real harness pass and Hub MSK service.

The route is invoked with an isolated handler and an in-memory Hub service;
this is not a live Worker or FoundationDB acceptance campaign.
"""
from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

from main_computer.multisession_key_signing import build_personal_sign_blob, private_key_to_address
from main_computer.stable_hub_msk import InMemoryStableMultiSessionKeyStore, StableHubMultiSessionKeyService
from tools.hub_control.ring0_passes import create_pass, read_pass
from main_computer.viewport_routes_energy import ViewportEnergyRoutesMixin

WALLET = private_key_to_address(1)
URL = "http://127.0.0.1:12345"


class _Handler(ViewportEnergyRoutesMixin):
    def __init__(self, hub, body, chain):
        self.hub, self.body, self.chain = hub, body, chain
        self.calls, self.cache, self.signals = [], [], []
        self.server = SimpleNamespace(config=SimpleNamespace(hub_url=URL),
                                      signal=lambda *args, **kw: self.signals.append((args, kw)))
        self.local, self.active = True, False
        self.selected_url = URL

    def _worker_ui_client_is_local(self):
        return self.local

    def _read_json(self):
        return self.body

    def _load_worker_settings(self):
        return {}

    def _worker_network_session_payload(self, settings, *, check_hub=False):
        return {"session": {"selected_network": "dev", "requested_ring": "0", "connection_status": "connected",
                            "hub_status": {"protocol": "stable-hub-identity-v1"},
                            "profile": {"network_key": "dev", "chain_id": self.chain,
                                        "hub_url": self.selected_url}}}

    def _select_worker_multisession_key_record(self, **kw):
        return {"id": "existing"} if self.active else None

    def _post_multisession_key_request_to_hub(self, *, hub_url, payload):
        self.calls.append(payload)
        return self.hub.request_key(payload)

    def _store_worker_multisession_key_from_hub_result(self, *, hub_url, result):
        self.cache.append(result)
        return None

    def _kick_worker_runtime_supervisor(self, reason):
        pass

    def _send_json(self, payload, status=None):
        self.response, self.status = payload, status


class WorkerRing0Registration(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        created = create_pass(network="dev", wallet=WALLET, directory=Path(self.temp.name))
        self.record = read_pass(Path(created["path"]), network="dev")
        self.chain = self.record["chain_id"]
        self.hub = StableHubMultiSessionKeyService(
            topology=SimpleNamespace(cluster_id="worker-ring0-test",
                                     network={"network_key": "dev", "chain_id": self.chain}),
            hub_id="test-hub", store=InMemoryStableMultiSessionKeyStore())

    def handler(self, *, include=True, bind=True, record=None):
        record = self.record if record is None else record
        now = datetime.now(timezone.utc)
        message = {"purpose": "request_multi_session_key", "wallet_address": WALLET,
                   "chain_id": str(self.chain), "request_id": "test-request",
                   "user_slug": "a" * 64, "origin": "local-test",
                   "issued_at": now.isoformat(), "expires_at": (now + timedelta(minutes=5)).isoformat()}
        if bind:
            message["ring0_pass_id"] = self.record["pass_id"]
        body = {"hub_url": URL, "signed_request": build_personal_sign_blob(message=message, private_key=1)}
        if include:
            body["ring0_pass"] = record
        return _Handler(self.hub, body, self.chain)

    def run_handler(self, handler):
        handler._handle_worker_multisession_key_request()
        self.assertNotIn(self.record["credential"], repr(handler.response))
        self.assertNotIn(self.record["credential"], repr(handler.signals))
        self.assertNotIn(self.record["credential"], repr(handler.cache))
        return handler.response

    def test_harness_pass_redeemed_via_worker_proxy(self):
        self.hub.ring0_registry.register(self.record)
        handler = self.handler()
        result = self.run_handler(handler)
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(result["assigned_ring"], 0)
        self.assertEqual(len(handler.cache), 1)
        self.assertEqual(self.hub.ring0_registry.assigned_ring(WALLET), 0)

    def test_ordinary_request_remains_ring3(self):
        handler = self.handler(include=False, bind=False)
        result = self.run_handler(handler)
        self.assertTrue(result["ok"], result.get("error"))
        self.assertEqual(result["assigned_ring"], 3)
        self.assertNotIn("ring0_pass", handler.calls[0])

    def test_unregistered_pass_refused(self):
        handler = self.handler()
        self.assertFalse(self.run_handler(handler)["ok"])
        self.assertEqual(self.hub.ring0_registry.assigned_ring(WALLET), 3)
        self.assertFalse(handler.cache)

    def test_unbound_missing_tampered_pass_refused_before_forwarding(self):
        for handler in (self.handler(bind=False), self.handler(include=False),
                        self.handler(record={**self.record, "credential": "0" * 64})):
            self.assertFalse(self.run_handler(handler)["ok"])
            self.assertFalse(handler.calls)
            self.assertFalse(handler.cache)

    def test_wrong_destination_remote_client_and_active_key_refused(self):
        for field, value in (("selected_url", "http://127.0.0.1:9999"),
                             ("local", False), ("active", True)):
            handler = self.handler()
            setattr(handler, field, value)
            self.assertFalse(self.run_handler(handler)["ok"])
            self.assertFalse(handler.calls)
            self.assertFalse(handler.cache)


if __name__ == "__main__":
    unittest.main()
