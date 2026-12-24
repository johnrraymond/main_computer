from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import secrets
import sys
import tempfile
import threading
import time
from dataclasses import replace
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import Any, Sequence
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlparse
from urllib.request import Request, urlopen

from main_computer.config import MainComputerConfig
from main_computer import stable_hub_blackball as blackball
from main_computer.hub_resource_limits import (
    HubHTTPResourceError, HubWebSocketResourceError, DEFAULT_RESOURCE_POLICY,
    load_hub_resource_policy, validate_http_headers, http_content_length,
    read_bounded_json, exact_read_with_deadline, close_ws_for_error, BoundedHubHTTPServer,
)
from main_computer.credit_units import credit_decimal_text_to_wei, credit_wei_to_decimal_text, credit_wei_to_whole_credits_floor
from main_computer.hub_credit_bridge_completion import (
    HubCreditBridgeCompletionService,
    load_bridge_deployment,
    normalize_evm_address,
)
from main_computer.hub_credit_indexer import wallet_account_id
from main_computer.hub_private_https import open_internal_https
from main_computer.stable_hub_msk import (
    StableHubMultiSessionKeyError,
    StableHubMultiSessionKeyService,
    StableHubMultiSessionKeyStore,
    stable_multisession_store_from_topology,
)
from main_computer.stable_hub_temporal import StableHubTemporalRuntime, TemporalLifecycleUnavailable, temporal_address
from main_computer.stable_hub_topology import (
    StableHubNode,
    StableHubTopology,
    StableHubTopologyError,
    load_stable_hub_topology,
    normalize_stable_hub_topology,
    stable_hub_node_to_dict,
    stable_hub_topology_to_dict,
    RUNTIME_ATTESTATION_ENV, RUNTIME_ATTESTATION_SCHEMA,
    stable_hub_runtime_attestation,
)
from main_computer.stable_hub_recovery import recover_expired_worker_leases
from main_computer.stable_hub_worker_sessions import (
    normalize_request_market_constraints,
    StableHubAcceptedWorkSessionDirectory,
    StableHubPayoutLedgerDirectory,
    StableHubWorkerMarketDirectory,
    StableHubWorkerSessionDirectory,
    StableHubWorkerSessionError,
    StableHubWorkerSessionStore,
    new_connection_id,
    new_run_id,
    new_session_id,
    normalize_request_id,
    normalize_session_id,
    normalize_worker_id,
    normalize_worker_market_profile,
    stable_partition_key_for_work,
    stable_task_queue_for_partition,
    stable_worker_session_store_from_topology,
    worker_market_identity,
)



def _emit_worker_terminal_fdb_diagnostic(log_event, *, phase: str,
                                         request_id: str, session_id: str,
                                         message_type: str, hub_id: str,
                                         elapsed_ms: float = 0.0,
                                         error_type: str | None = None,
                                         fdb_code: int | None = None) -> None:
    """Disposable-lab-only terminal outcome trace. Never log result or keys."""
    if os.environ.get("MAIN_COMPUTER_STABLE_HUB_FDB_DIAGNOSTICS") != "1":
        return
    log_event("worker_terminal_fdb_diagnostic " + json.dumps({
        "phase": phase, "request_id": request_id, "session_id": session_id,
        "message_type": message_type, "hub_id": hub_id,
        "duration_ms": elapsed_ms, "error_type": error_type,
        "fdb_code": fdb_code, "thread_id": threading.get_ident(),
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
    }, sort_keys=True))


# Explicit public contracts. These records must never be serialized with
# dict(internal_record): internal session, account and Worker IDs are secret.
def _public_payout(raw: Any) -> dict[str, Any]:
    payout = raw if isinstance(raw, dict) else {}
    fields = ("unit", "pricing_mode", "charged_credits", "reserved_credits",
              "released_credits", "payment_status", "settlement_status",
              "hold_status", "direct_spend", "charge_id")
    public = {key: payout[key] for key in fields if key in payout}
    for name in ("selected_price", "requester_max_price"):
        price = payout.get(name)
        if isinstance(price, dict):
            public[name] = {k: price[k] for k in ("amount", "unit", "credit_wei") if k in price}
    return public


def _public_worker_result(raw: Any) -> dict[str, Any]:
    outer = raw if isinstance(raw, dict) else {}
    result = outer.get("result")
    if not isinstance(result, dict):
        return {}
    # The semantic answer is requester-owned content. Never copy Worker
    # protocol frames, routing details, metadata or account receipts.
    content: dict[str, Any] = {}
    if result.get("status") is not None:
        content["status"] = str(result["status"])
    response = result.get("response")
    if isinstance(response, dict):
        content["response"] = {k: response[k] for k in (
            "role", "content", "model", "provider", "choices", "usage") if k in response}
    solution = result.get("solution")
    if isinstance(solution, dict):
        content["solution"] = {k: solution[k] for k in (
            "schema", "provider", "capability", "model", "result") if k in solution}
    # Provenance is a Hub-owned classification, never copied from Worker JSON.
    return {"result": content,
            "execution_assurance": "worker_asserted_not_independently_attested"}


def _public_work_session(record: dict[str, Any]) -> dict[str, Any]:
    public = {key: record[key] for key in ("session_id", "request_id", "run_id", "status")
              if key in record}
    if record.get("worker_result") is not None:
        public["worker_result"] = _public_worker_result(record.get("worker_result"))
    if record.get("worker_failure") is not None:
        failure = record.get("worker_failure")
        error = failure.get("error") if isinstance(failure, dict) else None
        reason = error.get("reason_code") if isinstance(error, dict) else "worker_failed"
        reason = str(reason or "worker_failed")
        if not re.fullmatch(r"[a-z0-9_]{1,64}", reason):
            reason = "worker_failed"
        public["worker_failure"] = {"reason_code": reason}
    public["payout"] = _public_payout(record.get("payout"))
    outcome = (record.get("payout") or {}).get("verification_outcome")
    if outcome in {"match", "blackballed", "already_blackballed", "unqualified"}:
        public["verification_outcome"] = outcome
    return public


def settle_disconnected_worker_sessions(
    server: Any, *, worker_id: str, connection_id: str,
) -> int:
    """Fail still-open sessions tied to an irrevocably CLOSED Worker socket.

    A WebSocket-connection-scoped worker cannot deliver a terminal result
    after the connection is closed. Release each unearned payout hold in the
    same FDB atomic transaction as the corresponding terminal session state.
    Never release a successful/charged session or one on a replacement socket.
    This function is called only after the durable owner record was closed.
    """
    sessions = server.accepted_work_session_directory
    payouts = server.payout_ledger_directory
    owner_dir = server.worker_session_directory
    store = payouts.store
    closed_count = 0
    for old in sessions.list_open_sessions_for_worker_connection(
        worker_id=worker_id, connection_id=connection_id,
    ):
        session_id = str(old.get("session_id") or "")

        def _fail_unreachable_session() -> bool:
            owner = owner_dir.get_owner(worker_id)
            if (not isinstance(owner, dict)
                    or str(owner.get("connection_id") or "") != connection_id
                    or str(owner.get("status") or "") != "closed"):
                # A reconnect/replacement must never be mutated by an old
                # socket's close handler.
                return False
            current = sessions.get_session(session_id)
            if (not isinstance(current, dict)
                    or str(current.get("worker_id") or "") != worker_id
                    or str(current.get("worker_connection_id") or "") != connection_id
                    or str(current.get("status") or "") not in {"accepted", "running"}):
                return False
            payout = dict(current.get("payout") or {})
            hold_id = str(payout.get("hold_id") or "")
            if hold_id:
                hold = payouts.store.load().get("payout_holds", {}).get(hold_id)
                if (not isinstance(hold, dict) or hold.get("status") != "held"
                        or str(hold.get("session_id") or "") != session_id):
                    # Missing/charged/ambiguous credit evidence is NOT a
                    # license to synthesize a refund or terminal status.
                    raise StableHubWorkerSessionError("disconnected_session_hold_not_proven_held")
                released = payouts.release_hold(hold_id=hold_id, session_id=session_id)
                payout.update({
                    "hold_status": "released", "payment_status": "released",
                    "released_credits": str(released.get("amount") or "0"),
                    "settlement_status": "not_earned", "direct_spend": False,
                    "charge_id": "", "worker_earning_id": "",
                    "charged_credits": "0",
                })
            sessions.record_failed(
                session_id=session_id, worker_connection_id=connection_id,
                worker_failure={
                    "type": "worker.work.failed",
                    "error": {"reason_code": "worker_connection_closed_before_result"},
                },
                payout=payout,
            )
            return True

        atomic = getattr(store, "atomic", None)
        settled = atomic(_fail_unreachable_session) if callable(atomic) else _fail_unreachable_session()
        if settled:
            closed_count += 1
    return closed_count



def close_worker_connection_and_settle(
    server: Any, *, worker_id: str, connection_id: str,
) -> tuple[dict[str, Any], int]:
    """Close an owner and its unearned sessions in ONE durable transaction.

    A separate owner-close commit followed by a settlement commit permits a
    process crash to strand credit indefinitely. Nested Stable Hub directory
    operations join the outer FoundationDB transaction. A failure aborts all
    changes rather than committing a closed owner with an outstanding hold.
    """
    store = server.worker_session_directory.store
    if (store is not server.worker_market_directory.store
            or store is not server.accepted_work_session_directory.store
            or store is not server.payout_ledger_directory.store):
        raise StableHubWorkerSessionError("worker_disconnect_directories_do_not_share_store")

    def _close_and_settle() -> tuple[dict[str, Any], int]:
        owner = server.worker_session_directory.record_closed(
            worker_id=worker_id, connection_id=connection_id, reason="socket_closed",
        ) or {}
        server.worker_market_directory.record_worker_closed(
            worker_id=worker_id, connection_id=connection_id, reason="socket_closed",
        )
        if (str(owner.get("status") or "") == "closed"
                and str(owner.get("connection_id") or "") == connection_id):
            return owner, settle_disconnected_worker_sessions(
                server, worker_id=worker_id, connection_id=connection_id,
            )
        return owner, 0

    atomic = getattr(store, "atomic", None)
    return atomic(_close_and_settle) if callable(atomic) else _close_and_settle()



def read_stable_hub_bridge_deposit_provenance(
    payout_ledger: StableHubPayoutLedgerDirectory,
    *, chain_id: str, contract_address: str, deposit_id: str, wallet_address: str,
) -> dict[str, Any]:
    """Read exact historical FDB credit evidence; never touch the live chain.

    The Hub ledger persists both verified completion intents and finalized
    credit records in the same atomic store. The key is chain + escrow + deposit;
    a wallet constraint prevents revealing a different account's record. A
    historical FDB record is NOT proof that the deposit exists on today's chain.
    """
    if not re.fullmatch(r"[0-9]{1,19}", str(chain_id or "")) or int(chain_id) <= 0:
        raise ValueError("chain_id must be a positive decimal integer")
    chain = int(chain_id)
    contract = normalize_evm_address(contract_address, field_name="contract_address")
    wallet = normalize_evm_address(wallet_address, field_name="wallet_address")
    deposit = str(deposit_id or "").strip().lower()
    if not re.fullmatch(r"0x[0-9a-f]{64}", deposit):
        raise ValueError("deposit_id must be a 32-byte hex identifier")
    key = f"{chain}:{contract}:{deposit}"
    data = payout_ledger.store.load()
    completed = (data.get("payout_deposits") or {}).get(key)
    intent = (data.get("payout_deposit_intents") or {}).get(key)
    expected_account = wallet_account_id(wallet)
    def owned(record: Any) -> bool:
        return (isinstance(record, dict)
                and str(record.get("account_id") or "") == expected_account
                and str(record.get("wallet_address") or "").lower() == wallet
                and str(record.get("deposit_id") or "").lower() == deposit
                and str(record.get("contract_address") or "").lower() == contract
                and str(record.get("chain_id") or "") == str(chain))
    if not owned(completed):
        completed = None
    if not owned(intent):
        intent = None
    response: dict[str, Any] = {
        "ok": True, "readOnly": True,
        "scope": "historical-hub-fdb-not-current-chain-proof",
        "found": completed is not None or intent is not None,
        "completed": completed is not None,
        "deposit_id": deposit, "chain_id": chain,
        "contract_address": contract, "wallet_address": wallet,
    }
    if completed is not None:
        response["credit"] = {
            "status": str(completed.get("status") or ""),
            "account_id": expected_account,
            "amount_credit_wei": str(completed.get("deposit_amount_units") or ""),
            "credits_granted_wei": str(completed.get("credits_granted_wei") or ""),
            "funding_tx_hash": str(completed.get("funding_tx_hash") or ""),
            "completion_tx_hash": str(completed.get("completion_tx_hash") or ""),
            "created_at": str(completed.get("created_at") or ""),
        }
    if intent is not None:
        response["intent"] = {
            "status": str(intent.get("status") or ""),
            "created_at": str(intent.get("created_at") or ""),
        }
    return response


def stable_hub_contract() -> dict[str, str]:
    """Return the stable Hub contract advertised by this low-entropy runtime."""

    return {
        "auth": "multisession-wallet",
        "worker_identity": "validated-wallet-account-address",
        "worker_slot": "hub-generated-connection-id",
        "worker_connection": "long-lived-msk-session",
        "execution_authorization": "durable-authorization-v1",
        "heartbeat": "connection-ping-pong",
        "availability_source": "live-worker-session-owner",
        "routing": "entry-hub-reserves-with-worker-home-hub-then-returns-concrete-execution-hub-url",
        "worker_live_session_transport": "websocket",
        "worker_heartbeat": "live-connection-ping-pong",
        "rest_worker_heartbeat": "forbidden",
        "wallet_funding": "verified-bridge-completion-to-shared-fdb",
        "refund_reconciliation": "disabled_pending_accounting_proof",
    }


def _url_host_port(url: str) -> tuple[str, int]:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise StableHubTopologyError(f"Hub URL must be an http(s) URL with a host: {url!r}")
    if parsed.scheme == "https":
        default_port = 443
    else:
        default_port = 80
    return parsed.hostname, parsed.port or default_port


def build_hub_identity(topology: StableHubTopology, hub_id: str) -> dict[str, Any]:
    """Build the stable identity document for one concrete Hub in a topology."""

    current = topology.hub_by_id(hub_id)
    peers = [hub for hub in topology.hubs if hub.hub_id != hub_id]
    return {
        "ok": True,
        "service": "main_computer.stable_hub",
        "hub": stable_hub_node_to_dict(current),
        "hub_id": current.hub_id,
        "hub_url": current.hub_url,
        "cluster_id": topology.cluster_id,
        "network": dict(topology.network),
        "storage": dict(topology.storage),
        "entry_urls": list(topology.entry_urls),
        "peer_hubs": [stable_hub_node_to_dict(hub) for hub in peers],
        "contract": stable_hub_contract(),
    }


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def stable_work_session_stream_path(session_id: str) -> str:
    """Return the stable requester continuation route for an accepted work session."""

    return f"/api/hub/v1/work/sessions/{normalize_session_id(session_id)}/stream"


def stable_work_session_continuation_url(owner_hub_url: str, session_id: str) -> str:
    """Build the direct requester continuation URL on the worker/owner Hub."""

    base_url = str(owner_hub_url or "").strip().rstrip("/")
    if not base_url:
        raise StableHubWorkerSessionError("owner_hub_url is required to build continuation_url.")
    return f"{base_url}{stable_work_session_stream_path(session_id)}"



class LiveWorkerSession:
    """Local owner-Hub state for one authenticated worker live connection.

    Shared storage records that a worker is live and which Hub owns it. This
    object is intentionally local-only: it owns the actual WebSocket writer so a
    later requester/owner-Hub thread can push stable Hub messages over the
    already-open worker connection without introducing REST polling or FDB-carried
    live messages.
    """

    def __init__(
        self,
        *,
        worker_id: str,
        connection_id: str,
        handler: "StableHubRequestHandler",
        opened_at: str | None = None,
        multisession_key_id: str = "",
        market_profile: dict[str, Any] | None = None,
    ) -> None:
        self.worker_id = worker_id
        self.connection_id = connection_id
        self.multisession_key_id = multisession_key_id
        self.market_profile = dict(market_profile or {})
        self.opened_at = opened_at or _utc_now()
        self.last_pong_at: str | None = None
        self.closed_at: str | None = None
        self.close_reason: str | None = None
        self._handler = handler
        self._send_lock = threading.RLock()
        self._state_condition = threading.Condition(threading.RLock())
        self._pending_acceptances: dict[str, dict[str, Any] | None] = {}
        self._authorized_executions: dict[str, tuple[str, str]] = {}

    @property
    def is_live(self) -> bool:
        return self.closed_at is None

    def send_json(self, payload: dict[str, Any]) -> None:
        """Send one JSON message over the worker WebSocket.

        All server-originated writes for this worker connection must pass through
        this method after authentication, so concurrent requester/owner-Hub work
        can safely share the same socket writer with the worker read loop.
        """

        with self._send_lock:
            if self.closed_at is not None:
                raise ConnectionError("worker live session is closed")
            self._handler._ws_send_json(payload)

    def send_close_response(self, payload: dict[str, Any]) -> None:
        """Send the final close ACK/error after fencing this socket locally.

        mark_closed() must reject new offers before slow durable cleanup, but
        the Worker still needs its authenticated response after that cleanup.
        Serialize that final write with any already-started send.
        """
        with self._send_lock:
            self._handler._ws_send_json(payload)

    def record_pong(self, owner: dict[str, Any]) -> None:
        last_pong_at = str(owner.get("last_pong_at") or _utc_now())
        with self._state_condition:
            self.last_pong_at = last_pong_at
            self._state_condition.notify_all()

    def offer_work_and_wait_for_acceptance(
        self,
        offer: dict[str, Any],
        *,
        timeout_seconds: float = 10.0,
    ) -> dict[str, Any]:
        session_id = str(offer.get("session_id") or "").strip()
        request_id = str(offer.get("request_id") or "").strip()
        if not session_id:
            raise StableHubWorkerSessionError("hub.work.offer session_id is required.")
        if not request_id:
            raise StableHubWorkerSessionError("hub.work.offer request_id is required.")
        with self._state_condition:
            if session_id in self._pending_acceptances:
                raise StableHubWorkerSessionError("hub.work.offer session_id is already pending.")
            self._pending_acceptances[session_id] = None
        try:
            self.send_json(offer)
            return self.wait_for_work_accepted(
                session_id=session_id,
                request_id=request_id,
                timeout_seconds=timeout_seconds,
            )
        except Exception:
            with self._state_condition:
                if self._pending_acceptances.get(session_id) is None:
                    self._pending_acceptances.pop(session_id, None)
            raise

    def record_work_accepted(self, message: dict[str, Any]) -> None:
        session_id = str(message.get("session_id") or "").strip()
        request_id = str(message.get("request_id") or "").strip()
        if not session_id:
            raise StableHubWorkerSessionError("worker.work.accepted session_id is required.")
        if not request_id:
            raise StableHubWorkerSessionError("worker.work.accepted request_id is required.")
        with self._state_condition:
            if session_id not in self._pending_acceptances:
                raise StableHubWorkerSessionError("worker.work.accepted does not match a pending offer.")
            self._pending_acceptances[session_id] = dict(message)
            self._state_condition.notify_all()

    def wait_for_work_accepted(
        self,
        *,
        session_id: str,
        request_id: str,
        timeout_seconds: float = 10.0,
    ) -> dict[str, Any]:
        deadline = time.monotonic() + max(0.0, timeout_seconds)
        with self._state_condition:
            while self.closed_at is None:
                accepted = self._pending_acceptances.get(session_id)
                if accepted is not None:
                    self._pending_acceptances.pop(session_id, None)
                    if str(accepted.get("request_id") or "") != str(request_id):
                        raise StableHubWorkerSessionError("worker.work.accepted request_id mismatch.")
                    return dict(accepted)
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    self._pending_acceptances.pop(session_id, None)
                    raise TimeoutError("worker did not accept hub.work.offer before timeout.")
                self._state_condition.wait(timeout=remaining)
            self._pending_acceptances.pop(session_id, None)
            raise ConnectionError("worker live session closed before accepting work.")

    def authorize_durable_execution(self, payload: dict[str, Any]) -> None:
        """Send authorization and publish its identity as one socket-local step.

        The receiving thread cannot validate a terminal message until this
        send finishes; the FDB hold and accepted-session transaction MUST have
        committed before this method is called.
        """
        session_id = str(payload.get("session_id") or "")
        request_id = str(payload.get("request_id") or "")
        run_id = str(payload.get("run_id") or "")
        if not all((session_id, request_id, run_id)) or payload.get("type") != "hub.work.authorized":
            raise StableHubWorkerSessionError("invalid durable execution authorization")
        with self._state_condition:
            if session_id in self._authorized_executions:
                raise StableHubWorkerSessionError("duplicate durable execution authorization")
            self.send_json(payload)
            self._authorized_executions[session_id] = (request_id, run_id)
            self._state_condition.notify_all()

    def verify_durable_execution_authorization(self, *, session_id: str, request_id: str, run_id: str) -> bool:
        with self._state_condition:
            return self._authorized_executions.get(session_id) == (request_id, run_id)

    def mark_closed(self, *, reason: str = "socket_closed", closed_at: str | None = None) -> None:
        with self._state_condition:
            if self.closed_at is None:
                self.closed_at = closed_at or _utc_now()
                self.close_reason = reason
            self._state_condition.notify_all()

    def snapshot(self) -> dict[str, Any]:
        with self._state_condition:
            return {
                "worker_id": self.worker_id,
                "connection_id": self.connection_id,
                "multisession_key_id": self.multisession_key_id,
                "market_profile": dict(self.market_profile),
                "opened_at": self.opened_at,
                "last_pong_at": self.last_pong_at,
                "closed_at": self.closed_at,
                "close_reason": self.close_reason,
                "pending_offer_count": sum(1 for value in self._pending_acceptances.values() if value is None),
                "status": "live" if self.closed_at is None else "closed",
            }


class _StableHubBridgeLedgerAdapter:
    """Narrow interface from existing escrow verification to Stable's atomic ledger.

    The completion service reads escrow state and signs only authorized deposit
    completion. This adapter has no chain-signing authority and cannot create
    credits without the service's verified cumulative escrow result.
    """

    def __init__(self, ledger: StableHubPayoutLedgerDirectory) -> None:
        self.ledger = ledger

    def prepare_bridge_deposit_completion(
        self,
        *,
        account_id: str,
        owner_address: str,
        deposit_id: str,
        chain_id: int,
        contract_address: str,
        deposit_amount_units: int,
        chain_completed_credit_wei: int,
        already_completed: bool,
    ) -> dict[str, Any]:
        if wallet_account_id(owner_address) != account_id:
            raise ValueError("bridge account does not match deposit wallet")
        return self.ledger.prepare_bridge_deposit_completion(
            account_id=account_id,
            wallet_address=owner_address,
            deposit_id=deposit_id,
            chain_id=chain_id,
            contract_address=contract_address,
            deposit_amount_units=deposit_amount_units,
            chain_completed_credit_wei=chain_completed_credit_wei,
            already_completed=already_completed,
        )

    def record_completed_bridge_deposit(
        self,
        *,
        account_id: str,
        owner_address: str,
        chain_completed_credit_wei: int,
        deposit_id: str,
        completion_tx_hash: str = "",
        chain_id: int = 0,
        contract_address: str = "",
        completed_units: int = 0,
        deposit_amount_units: int = 0,
        memo: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        del memo
        if int(completed_units) != int(chain_completed_credit_wei):
            raise ValueError("bridge completed units disagree with completed credit wei")
        if wallet_account_id(owner_address) != account_id:
            raise ValueError("bridge account does not match deposit wallet")
        result = self.ledger.record_completed_bridge_deposit(
            account_id=account_id,
            wallet_address=owner_address,
            chain_completed_credit_wei=chain_completed_credit_wei,
            deposit_amount_units=deposit_amount_units,
            deposit_id=deposit_id,
            completion_tx_hash=completion_tx_hash,
            chain_id=chain_id,
            contract_address=contract_address,
            metadata=metadata,
        )
        return {
            **result,
            "chain_completed_credits_display": credit_wei_to_decimal_text(int(chain_completed_credit_wei)),
            "delta_credits_display": credit_wei_to_decimal_text(int(result["delta_credit_wei"])),
        }


class StableHubHTTPServer(BoundedHubHTTPServer):
    daemon_threads = True

    def __init__(
        self,
        server_address: tuple[str, int],
        topology: StableHubTopology,
        hub: StableHubNode,
        *,
        multisession_key_store: StableHubMultiSessionKeyStore | None = None,
        worker_session_store: StableHubWorkerSessionStore | None = None,
        work_offer_timeout_seconds: float = 10.0,
        bridge_completion_service: Any | None = None,
    ) -> None:
        self.resource_limits = load_hub_resource_policy()
        super().__init__(server_address, StableHubRequestHandler)
        self.topology = topology
        self.hub = hub
        self.identity = build_hub_identity(topology, hub.hub_id)
        self.multisession_key_store = multisession_key_store or stable_multisession_store_from_topology(topology)
        self.multisession_key_service = StableHubMultiSessionKeyService(
            topology=topology,
            hub_id=hub.hub_id,
            store=self.multisession_key_store,
        )
        self.worker_session_store = worker_session_store or stable_worker_session_store_from_topology(topology)
        self.worker_session_directory = StableHubWorkerSessionDirectory(
            topology=topology,
            hub_id=hub.hub_id,
            store=self.worker_session_store,
        )
        self.worker_market_directory = StableHubWorkerMarketDirectory(
            topology=topology,
            hub_id=hub.hub_id,
            store=self.worker_session_store,
        )
        self.accepted_work_session_directory = StableHubAcceptedWorkSessionDirectory(
            topology=topology,
            hub_id=hub.hub_id,
            store=self.worker_session_store,
        )
        self.payout_ledger_directory = StableHubPayoutLedgerDirectory(
            topology=topology,
            hub_id=hub.hub_id,
            store=self.worker_session_store,
        )
        # A missing or invalid private signer bundle fails closed when the
        # endpoint is used; a public Hub must never fall back to a mock credit
        # importer or mint unverified requester balances.
        bridge_config = replace(
            MainComputerConfig.from_env(),
            hub_network=str(topology.network.get("network_key") or "").strip(),
        )
        self.bridge_configuration = bridge_config
        self.bridge_completion_override = bridge_completion_service is not None
        self.credit_bridge_completion = bridge_completion_service or HubCreditBridgeCompletionService(
            _StableHubBridgeLedgerAdapter(self.payout_ledger_directory), bridge_config
        )
        self.temporal_runtime = None
        if temporal_address():
            from main_computer.stable_hub_worker_sessions import stable_temporal_namespace_for_topology
            self.temporal_runtime = StableHubTemporalRuntime(
                address=temporal_address(), namespace=stable_temporal_namespace_for_topology(topology),
                store=self.worker_session_store,
            )
        self.work_offer_timeout_seconds = max(0.001, float(work_offer_timeout_seconds))
        self._live_worker_sessions_lock = threading.RLock()
        self.live_worker_sessions: dict[str, LiveWorkerSession] = {}
        self._recovery_stop = threading.Event()
        self._recovery_thread: threading.Thread | None = None
        self._last_retention_sweep = 0.0
        # 90 seconds permits multiple missed 10-second keepalives. The
        # complete FDB identity/heartbeat proof is rechecked at commit time.
        self.recovery_lease_seconds = max(30.0, float(os.getenv(
            "MAIN_COMPUTER_STABLE_HUB_RECOVERY_LEASE_SECONDS", "90")))
        self.recovery_interval_seconds = max(5.0, float(os.getenv(
            "MAIN_COMPUTER_STABLE_HUB_RECOVERY_INTERVAL_SECONDS", "15")))

    def register_live_worker_session(self, session: LiveWorkerSession) -> None:
        with self._live_worker_sessions_lock:
            self.live_worker_sessions[session.connection_id] = session

    def get_live_worker_session(self, connection_id: str) -> LiveWorkerSession | None:
        with self._live_worker_sessions_lock:
            return self.live_worker_sessions.get(connection_id)

    def remove_live_worker_session(self, connection_id: str) -> LiveWorkerSession | None:
        with self._live_worker_sessions_lock:
            return self.live_worker_sessions.pop(connection_id, None)


    def recover_expired_workers_once(self) -> dict[str, Any]:
        return recover_expired_worker_leases(self, lease_seconds=self.recovery_lease_seconds)

    def _recovery_loop(self) -> None:
        while not self._recovery_stop.wait(self.recovery_interval_seconds):
            # Retention runs outside request handling; never block a paid job
            # on a purge of older terminal records.
            if time.monotonic() - self._last_retention_sweep >= 3600:
                self._last_retention_sweep = time.monotonic()
                try:
                    self.accepted_work_session_directory.purge_expired_terminal_payloads()
                except Exception as exc:
                    print(f"stable-hub {self.hub.hub_id} - retention sweep deferred: "
                          f"{type(exc).__name__}", file=sys.stderr, flush=True)
            try:
                result = self.recover_expired_workers_once()
                if result["recovered"]:
                    print(f"stable-hub {self.hub.hub_id} - recovery "
                          f"{result['recovered']} expired leases and "
                          f"{result['failed_sessions']} unfinished sessions", file=sys.stderr, flush=True)
                if result["errors"]:
                    print(f"stable-hub {self.hub.hub_id} - recovery deferred: "
                          f"{result['errors']}", file=sys.stderr, flush=True)
            except Exception as exc:
                # Database outage must not permanently stop future passes.
                print(f"stable-hub {self.hub.hub_id} - recovery scan deferred: "
                      f"{type(exc).__name__}: {exc}", file=sys.stderr, flush=True)

    def serve_forever(self, poll_interval: float = 0.5) -> None:
        if self._recovery_thread is None:
            self._recovery_stop.clear()
            self._recovery_thread = threading.Thread(
                target=self._recovery_loop, name=f"hub-recovery-{self.hub.hub_id}", daemon=True)
            self._recovery_thread.start()
        return super().serve_forever(poll_interval=poll_interval)

    def server_close(self) -> None:
        self._recovery_stop.set()
        if self._recovery_thread is not None:
            self._recovery_thread.join(timeout=2.0)
        if self.temporal_runtime is not None:
            self.temporal_runtime.close()
        super().server_close()

class StableHubRequestHandler(BaseHTTPRequestHandler):
    # RFC 6455 upgrades require an HTTP/1.1 handshake.  BaseHTTPRequestHandler
    # otherwise emits HTTP/1.0 even when the request is HTTP/1.1, which some
    # reverse proxies accept as a 101 response without tunnelling frames.
    # Every ordinary HTTP response below includes Content-Length.
    protocol_version = "HTTP/1.1"
    server: StableHubHTTPServer

    def _resource_policy(self):
        return getattr(self.server, "resource_limits", DEFAULT_RESOURCE_POLICY)

    def handle_one_request(self) -> None:
        if not self.server.resource_begin_headers(self.connection):
            self.close_connection = True
            return
        return super().handle_one_request()

    def parse_request(self) -> bool:
        if not super().parse_request():
            return False
        try:
            validate_http_headers(self.headers, self._resource_policy())
        except HubHTTPResourceError as exc:
            self.close_connection = True
            self.send_error(exc.status, exc.code)
            return False
        if not self.server.resource_headers_complete(self.connection):
            self.close_connection = True
            return False
        return True

    def handle_expect_100(self) -> bool:
        try:
            validate_http_headers(self.headers, self._resource_policy())
            http_content_length(self.headers, self._resource_policy())
        except HubHTTPResourceError as exc:
            self.close_connection = True
            self.send_error(exc.status, exc.code)
            return False
        return super().handle_expect_100()

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 - stdlib signature
        sys.stderr.write(
            "stable-hub %s - %s\n"
            % (self.server.hub.hub_id, format % args)
        )

    def _log_event(self, message: str) -> None:
        sys.stderr.write(f"stable-hub {self.server.hub.hub_id} - {message}\n")
        sys.stderr.flush()

    def _send_json(self, status: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, sort_keys=True).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> dict[str, Any]:
        cached = getattr(self, "_resource_json_payload", None)
        if cached is not None:
            return dict(cached)
        return read_bounded_json(self, self._resource_policy())

    def _preflight_post(self) -> bool:
        try:
            self._resource_json_payload = read_bounded_json(self, self._resource_policy())
        except HubHTTPResourceError as exc:
            self.close_connection = True
            self._send_json(exc.status, {"ok": False, "error": exc.code})
            return False
        return True

    def _ws_send_frame(self, opcode: int, payload: bytes = b"") -> None:
        length = len(payload)
        if length < 126:
            header = bytes([0x80 | opcode, length])
        elif length < 65536:
            header = bytes([0x80 | opcode, 126]) + length.to_bytes(2, "big")
        else:
            header = bytes([0x80 | opcode, 127]) + length.to_bytes(8, "big")
        self.wfile.write(header + payload)
        self.wfile.flush()

    def _ws_send_json(self, payload: dict[str, Any]) -> None:
        self._ws_send_frame(0x1, json.dumps(payload, sort_keys=True).encode("utf-8"))

    def _ws_read_frame(self) -> tuple[int, bytes]:
        policy = self._resource_policy()
        authenticated = getattr(self, "_ws_authenticated", False)
        deadline = time.monotonic() + (policy.ws_frame_deadline_seconds if authenticated else policy.ws_preauth_deadline_seconds)
        if not authenticated:
            # Absolute authentication deadline, not a sliding deadline which
            # can be indefinitely refreshed by unauthenticated ping frames.
            deadline = min(deadline, getattr(self, "_ws_auth_deadline_monotonic", deadline))
        original_timeout = self.connection.gettimeout()
        try:
            try:
                first, second = exact_read_with_deadline(self, 2, deadline)
            except ConnectionError:
                raise ConnectionError("websocket closed")
            fin = bool(first & 0x80)
            if first & 0x70:
                raise HubWebSocketResourceError(1002, "unsupported_websocket_rsv")
            opcode = first & 0x0F
            if opcode not in (0, 1, 8, 9, 10):
                raise HubWebSocketResourceError(1002, "invalid_websocket_opcode")
            if not second & 0x80:
                raise HubWebSocketResourceError(1002, "unmasked_client_frame")
            length = second & 0x7F
            if length == 126:
                length = int.from_bytes(exact_read_with_deadline(self, 2, deadline), "big")
                if length < 126:
                    raise HubWebSocketResourceError(1002, "noncanonical_websocket_length")
            elif length == 127:
                length = int.from_bytes(exact_read_with_deadline(self, 8, deadline), "big")
                if length < 65536 or length >= (1 << 63):
                    raise HubWebSocketResourceError(1002, "noncanonical_websocket_length")
            if opcode >= 8 and (not fin or length > 125):
                raise HubWebSocketResourceError(1002, "invalid_websocket_control_frame")
            if length > policy.ws_frame_max_bytes or length > policy.ws_message_max_bytes:
                raise HubWebSocketResourceError(1009, "websocket_frame_too_large")
            mask = exact_read_with_deadline(self, 4, deadline)
            payload = exact_read_with_deadline(self, length, deadline)
            if opcode == 8:
                if len(payload) == 1:
                    raise HubWebSocketResourceError(1002, "invalid_websocket_close")
                if len(payload) >= 2:
                    status = int.from_bytes(payload[:2], "big")
                    if status < 1000 or status in (1004, 1005, 1006, 1015) or status >= 5000:
                        raise HubWebSocketResourceError(1002, "invalid_websocket_close_status")
                    try:
                        payload[2:].decode("utf-8")
                    except UnicodeDecodeError as exc:
                        raise HubWebSocketResourceError(1007, "invalid_websocket_close_reason") from exc
            self._ws_frame_fin = fin
            return opcode, bytes(value ^ mask[index % 4] for index, value in enumerate(payload))
        except TimeoutError as exc:
            raise HubWebSocketResourceError(1002, "websocket_frame_timeout") from exc
        except ConnectionError:
            raise
        finally:
            self.connection.settimeout(original_timeout)

    def _ws_read_json_message(self) -> dict[str, Any]:
        fragments = bytearray()
        in_text_message = False
        try:
            while True:
                opcode, payload = self._ws_read_frame()
                fin = self._ws_frame_fin
                if opcode == 0x8:
                    raise ConnectionError("websocket close frame received")
                if opcode == 0x9:
                    self._ws_send_frame(0xA, payload)
                    continue
                if opcode == 0xA:
                    continue
                if opcode == 0 and not in_text_message:
                    raise HubWebSocketResourceError(1002, "unexpected_websocket_continuation")
                if opcode == 1 and in_text_message:
                    raise HubWebSocketResourceError(1002, "interleaved_websocket_messages")
                if opcode == 1:
                    in_text_message = True
                if len(fragments) + len(payload) > self._resource_policy().ws_message_max_bytes:
                    raise HubWebSocketResourceError(1009, "websocket_message_too_large")
                fragments.extend(payload)
                if not fin:
                    continue
                try:
                    decoded = json.loads(fragments.decode("utf-8"))
                except UnicodeDecodeError as exc:
                    raise HubWebSocketResourceError(1007, "invalid_websocket_utf8") from exc
                except json.JSONDecodeError as exc:
                    raise StableHubWorkerSessionError(f"websocket text frame is not JSON: {exc}") from exc
                if not isinstance(decoded, dict):
                    raise StableHubWorkerSessionError("websocket JSON message must be an object")
                return decoded
        except HubWebSocketResourceError as exc:
            close_ws_for_error(self, exc)
            raise

    def _accept_websocket(self) -> bool:
        if self.headers.get("Upgrade", "").lower() != "websocket":
            self._send_json(
                426,
                {
                    "ok": False,
                    "error": "websocket_upgrade_required",
                    "hub_id": self.server.hub.hub_id,
                },
            )
            return False
        key = self.headers.get("Sec-WebSocket-Key", "").strip()
        if not key:
            self._send_json(
                400,
                {
                    "ok": False,
                    "error": "missing_sec_websocket_key",
                    "hub_id": self.server.hub.hub_id,
                },
            )
            return False
        if not self.server.resource_claim_websocket(self.connection):
            self.close_connection = True
            self._send_json(503, {"ok": False, "error": "worker_websocket_capacity_exceeded"})
            return False
        accept = base64.b64encode(
            hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode("ascii")).digest()
        ).decode("ascii")
        self.send_response(101, "Switching Protocols")
        self.send_header("Upgrade", "websocket")
        self.send_header("Connection", "Upgrade")
        self.send_header("Sec-WebSocket-Accept", accept)
        self.end_headers()
        self.close_connection = True
        self._ws_auth_deadline_monotonic = time.monotonic() + self._resource_policy().ws_preauth_deadline_seconds
        return True

    def _handle_worker_terminal_message(
        self,
        *,
        session: LiveWorkerSession,
        worker_id: str,
        connection_id: str,
        message: dict[str, Any],
    ) -> None:
        message_type = str(message.get("type") or "")
        session_id = normalize_session_id(message.get("session_id"))
        request_id = normalize_request_id(message.get("request_id"))
        accepted_session = self.server.accepted_work_session_directory.get_session(session_id)
        if accepted_session is None:
            raise StableHubWorkerSessionError("accepted work session does not exist.")
        if not session.verify_durable_execution_authorization(
            session_id=session_id,
            request_id=request_id,
            run_id=str(accepted_session.get("run_id") or ""),
        ):
            raise StableHubWorkerSessionError("execution_not_authorized")
        # Ignore client worker labels. The socket's connection_id and durable
        # accepted session determine authorization for this terminal message.
        message_run_id = str(message.get("run_id") or "")
        if message_run_id and message_run_id != str(accepted_session.get("run_id") or ""):
            raise StableHubWorkerSessionError("worker terminal message run_id mismatch.")
        if str(accepted_session.get("request_id") or "") != request_id:
            raise StableHubWorkerSessionError("worker terminal message request_id mismatch.")
        if str(accepted_session.get("worker_id") or "") != worker_id:
            raise StableHubWorkerSessionError("worker terminal message worker_id mismatch.")
        if str(accepted_session.get("worker_connection_id") or "") != connection_id:
            raise StableHubWorkerSessionError("worker terminal message connection_id mismatch.")
        previous_status = str(accepted_session.get("status") or "")
        if previous_status in {"succeeded", "failed", "cancelled"}:
            session.send_json(
                {
                    "type": "hub.work.terminal.accepted",
                    "ok": True,
                    "idempotent": True,
                    "session_id": session_id,
                    "request_id": request_id,
                    "status": previous_status,
                }
            )
            return

        payout = dict(accepted_session.get("payout") or {})
        hold_id = str(payout.get("hold_id") or "")
        store = self.server.payout_ledger_directory.store

        def _atomic_terminal(action: Any) -> Any:
            # The funds transition and accepted-session state change must
            # commit (or conflict/retry) as one FoundationDB transaction.
            started = time.monotonic()
            outcome = "error"
            error_class = None
            fdb_code = None
            _emit_worker_terminal_fdb_diagnostic(
                self._log_event, phase="begin", request_id=request_id,
                session_id=session_id, message_type=message_type,
                hub_id=self.server.hub.hub_id)
            try:
                atomic = getattr(store, "atomic", None)
                result = atomic(action) if callable(atomic) else action()
                outcome = "returned"
                return result
            except BaseException as exc:
                error_class = type(exc).__name__
                fdb_code = getattr(exc, "code", None)
                raise
            finally:
                _emit_worker_terminal_fdb_diagnostic(
                    self._log_event, phase=outcome, request_id=request_id,
                    session_id=session_id, message_type=message_type,
                    hub_id=self.server.hub.hub_id,
                    elapsed_ms=round((time.monotonic() - started) * 1000, 1),
                    error_type=error_class, fdb_code=fdb_code)


        def _assert_active_generation() -> None:
            # Enforce fencing in the SAME transaction as charging or releasing
            # the hold. A terminal already in flight when a survivor retires a
            # dead owner must not settle against that expired generation.
            current = store.load()
            owner = current.get("workers", {}).get(worker_id)
            durable = current.get("accepted_sessions", {}).get(session_id)
            if (not isinstance(owner, dict) or owner.get("status") != "live"
                    or str(owner.get("connection_id") or "") != connection_id
                    or str(owner.get("owner_hub_id") or "") != self.server.hub.hub_id
                    or not isinstance(durable, dict)
                    or durable.get("status") not in {"accepted", "running"}
                    or str(durable.get("worker_connection_id") or "") != connection_id):
                raise StableHubWorkerSessionError("worker_owner_lease_fenced")

        if message_type == "worker.work.result":
            result_payload = message.get("result")
            from main_computer.model_execution_contract import (
                ModelContractError, verify_execution_result,
            )
            try:
                verify_execution_result(accepted_session.get("work"), result_payload)
            except ModelContractError:
                # Never settle earnings for an unproved or substituted model.
                # Use the existing atomic failure/hold-release transaction.
                message_type = "worker.work.failed"
                message = {**message, "type": message_type,
                           "error": {"error": "worker_model_execution_mismatch"}}
            else:
                def _record_success() -> dict[str, Any]:
                    _assert_active_generation()
                    final_payout = dict(payout)
                    if hold_id:
                        payment = self.server.payout_ledger_directory.spend_request_credit(
                            account_id=str(accepted_session.get("requester_account_id") or ""),
                            wallet_address=str(accepted_session.get("requester_wallet_address") or ""),
                            request_id=request_id, session_id=session_id,
                            run_id=str(accepted_session.get("run_id") or ""),
                            worker_id=worker_id,
                            worker_account_id=str(payout.get("worker_account_id") or ""),
                            selected_price=dict(payout.get("selected_price") or {}),
                            requester_max_price=(accepted_session.get("work") or {}).get("max_price"),
                            partition=str(accepted_session.get("partition") or ""),
                            hold_id=hold_id, result=result_payload,
                            metadata={"pricing_mode": "stable_market_price", "hub_id": self.server.hub.hub_id},
                        )
                        charge = dict(payment.get("charge") or {})
                        earning = dict(payment.get("worker_earning") or {})
                        final_payout.update({
                            "hold_status": "charged", "charge_id": charge.get("charge_id", ""),
                            "worker_earning_id": earning.get("earning_id", ""),
                            "charged_credits": str(charge.get("amount") or "0"),
                            "payment_status": "charged", "settlement_status": "earned",
                            "direct_spend": False, "released_credits": "0",
                        })
                    if final_payout.get("verification_authority") is not None:
                        terminal = {**accepted_session, "status": "succeeded", "payout": final_payout,
                                    "worker_result": {"type": message_type, "result": result_payload}}
                        final_payout["verification_outcome"] = blackball.settle(
                            terminal, self.server.accepted_work_session_directory,
                            self.server.multisession_key_service.ring0_registry, self.server.worker_session_store,
                        )
                    return self.server.accepted_work_session_directory.record_succeeded(
                        session_id=session_id, worker_connection_id=connection_id,
                        worker_result={"type": message_type, "result": result_payload}, payout=final_payout,
                    )

                updated = _atomic_terminal(_record_success)
                self._record_reliability(worker_id, accepted_session, 1.0)
                self.server.worker_market_directory.record_session_finished(
                    worker_id=worker_id, connection_id=connection_id,
                )
                session.send_json({"type": "hub.work.result.accepted", "ok": True,
                                   "session_id": session_id, "request_id": request_id,
                                   "status": updated.get("status")})
                return

        if message_type == "worker.work.failed":
            failure_payload = message.get("error")
            if not isinstance(failure_payload, dict):
                failure_payload = {"error": str(failure_payload or message.get("message") or "worker_failed")}

            def _record_failure() -> dict[str, Any]:
                _assert_active_generation()
                final_payout = dict(payout)
                if hold_id:
                    self.server.payout_ledger_directory.release_hold(
                        hold_id=hold_id, session_id=session_id,
                    )
                    final_payout.update({
                        "hold_status": "released", "payment_status": "released",
                        "released_credits": str(payout.get("reserved_credits") or "0"),
                        "settlement_status": "not_earned", "direct_spend": False,
                        "charge_id": "", "worker_earning_id": "", "charged_credits": "0",
                    })
                else:
                    # Preserve legacy pay-on-acceptance records as historical
                    # accounting facts; never synthesize a second refund.
                    final_payout["failure_reason"] = "worker_failed"
                return self.server.accepted_work_session_directory.record_failed(
                    session_id=session_id, worker_connection_id=connection_id,
                    worker_failure={"type": message_type, "error": failure_payload}, payout=final_payout,
                )

            updated = _atomic_terminal(_record_failure)
            self._record_reliability(worker_id, accepted_session, 0.0)
            self.server.worker_market_directory.record_session_finished(
                worker_id=worker_id, connection_id=connection_id,
            )
            session.send_json({"type": "hub.work.failed.accepted", "ok": True,
                               "session_id": session_id, "request_id": request_id,
                               "status": updated.get("status")})
            return

        raise StableHubWorkerSessionError("unsupported worker terminal message.")

    def _handle_worker_live_session_websocket(self) -> None:
        if not self._accept_websocket():
            return

        worker_id = ""
        connection_id = ""
        session: LiveWorkerSession | None = None
        session_registered = False
        diagnostic_attempt_id = "none"
        termination_reason = "handler_exit"
        last_message_type = ""
        last_worker_pong_at = ""
        graceful_close_requested = False
        try:
            auth_message = self._ws_read_json_message()
            raw_attempt_id = str(auth_message.get("diagnostic_attempt_id") or "")
            diagnostic_attempt_id = "".join(
                character for character in raw_attempt_id
                if character.isalnum() or character in "_-"
            )[:48] or "none"
            last_message_type = str(auth_message.get("type") or "<missing-type>")
            if auth_message.get("type") != "worker.auth":
                raise StableHubWorkerSessionError("first worker live-session message must be worker.auth")
            # Refuse pre-authorization execution by old Worker implementations.
            # The signed MSK still supplies identity; this advertises the
            # execution protocol supported by the live process.
            if auth_message.get("execution_protocol") != "durable-authorization-v1":
                self._ws_send_json({
                    "type": "hub.auth.rejected", "ok": False,
                    "reason_code": "worker_execution_protocol_unsupported",
                    "user_message": "Worker must support durable execution authorization.",
                })
                return
            # A caller-supplied worker_id is never an identity or routing key.
            # The signed authorization defines the account; the Hub owns sockets.
            authorization = auth_message.get("multisession_authorization")
            if not isinstance(authorization, dict):
                key_id = str(auth_message.get("multisession_key_id") or "").strip()
                authorization = {"kind": "multisession_key", "multisession_key_id": key_id} if key_id else {}
            validation = self.server.multisession_key_service.validate_key(
                {"multisession_authorization": authorization}
            )
            if validation.get("valid") is not True:
                termination_reason = f"auth_rejected:{str(validation.get('reason_code') or 'unknown')[:120]}"
                self._ws_send_json(
                    {
                        "type": "hub.auth.rejected",
                        "ok": False,
                        "reason_code": validation.get("reason_code"),
                        "user_message": validation.get("user_message"),
                        "hub_id": self.server.hub.hub_id,
                    }
                )
                return

            account_id = wallet_account_id(validation.get("wallet_address"))
            if str(validation.get("account_id") or "") != account_id:
                raise StableHubWorkerSessionError("worker_authorization_account_mismatch")
            connection_id = new_connection_id()
            worker_id = connection_id  # Hub-generated, connection-scoped routing slot.
            key_id = str(validation.get("multisession_key_id") or authorization.get("multisession_key_id") or "")
            raw_market_profile = auth_message.get("market")
            if not isinstance(raw_market_profile, dict):
                raw_market_profile = auth_message.get("worker_market")
            market_profile = normalize_worker_market_profile(
                raw_market_profile if isinstance(raw_market_profile, dict) else None
            )
            assigned_ring = int(validation.get("assigned_ring", 3))
            if assigned_ring == 0:
                market_profile["rings"] = ["ring-0"]
            else:
                market_profile["rings"] = [r for r in market_profile["rings"] if r != "ring-0"] or ["ring-3"]
            market_profile["partitions"] = list(market_profile["rings"])
            # An owner must never be observable separately from market publication.
            # The transaction callback performs durable operations only.
            def _register_worker_records():
                owner = self.server.worker_session_directory.record_connected(
                    worker_id=worker_id,
                    connection_id=connection_id,
                    multisession_key_id=key_id,
                    wallet_address=str(validation.get("wallet_address") or ""),
                    account_id=str(validation.get("account_id") or ""),
                )
                market_record = self.server.worker_market_directory.record_worker_live(
                    worker_id=worker_id,
                    owner=owner,
                    market_profile=market_profile,
                    worker_msk_id=key_id,
                    worker_wallet_address=str(validation.get("wallet_address") or ""),
                    worker_account_id=str(validation.get("account_id") or ""),
                    assigned_ring=assigned_ring,
                )
                return owner, market_record

            store = self.server.worker_session_directory.store
            atomic = getattr(store, "atomic", None)
            owner, market_record = (
                atomic(_register_worker_records) if callable(atomic) else _register_worker_records()
            )
            session = LiveWorkerSession(
                worker_id=worker_id,
                connection_id=connection_id,
                handler=self,
                opened_at=str(owner.get("connected_at") or ""),
                multisession_key_id=key_id,
                market_profile=market_profile,
            )
            self.server.register_live_worker_session(session)
            session_registered = True
            termination_reason = "authenticated_socket_loop"
            session.send_json(
                {
                    "type": "hub.auth.accepted",
                    "ok": True,
                    "execution_protocol": "durable-authorization-v1",
                    "hub_id": self.server.hub.hub_id,
                    "hub_url": self.server.hub.hub_url,
                    "cluster_id": self.server.topology.cluster_id,
                    "account_id": account_id,
                    "assigned_ring": assigned_ring,
                    "connection_id": connection_id,
                    "owner": owner,
                    "market": market_record,
                    "worker_hub": {
                        "hub_id": self.server.hub.hub_id,
                        "hub_url": self.server.hub.hub_url,
                        "local_owner": True,
                        "handoff": False,
                    },
                    "heartbeat": {
                        "transport": "websocket",
                        "mode": "hub-ping-worker-pong",
                    },
                }
            )

            self._ws_authenticated = True
            self.server.resource_websocket_authenticated(self.connection)
            ping_id = "ping_" + secrets.token_urlsafe(12).rstrip("=")
            session.send_json({"type": "hub.ping", "ping_id": ping_id, "connection_id": connection_id})
            while True:
                message = self._ws_read_json_message()
                current_key = self.server.multisession_key_service.validate_key({
                    "multisession_authorization": {
                        "kind": "multisession_key", "multisession_key_id": key_id,
                    }
                })
                if current_key.get("valid") is not True:
                    termination_reason = "worker_msk_revoked_or_expired"
                    session.send_json({"type": "hub.auth.rejected", "ok": False,
                                       "reason_code": current_key.get("reason_code")})
                    return
                message_type = str(message.get("type") or "")
                last_message_type = message_type or "<missing-type>"
                if message_type == "worker.pong":
                    last_worker_pong_at = datetime.now(timezone.utc).isoformat()
                    if str(message.get("connection_id") or connection_id) != connection_id:
                        session.send_json(
                            {
                                "type": "hub.error",
                                "ok": False,
                                "error": "connection_id_mismatch",
                                "connection_id": connection_id,
                            }
                        )
                        continue
                    owner = self.server.worker_session_directory.record_pong(
                        worker_id=worker_id,
                        connection_id=connection_id,
                    )
                    try:
                        self.server.worker_market_directory.touch_worker(
                            worker_id=worker_id,
                            market_advertisement=message.get("market_advertisement"))
                    except Exception as exc:
                        print(f"HUB SLOT advertisement update failed: {exc}", flush=True)
                    session.record_pong(owner)
                    session.send_json(
                        {
                            "type": "hub.pong.accepted",
                            "ok": True,
                            "worker_id": worker_id,
                            "connection_id": connection_id,
                            "owner": owner,
                        }
                    )
                    continue
                if message_type == "worker.work.accepted":
                    try:
                        session.record_work_accepted(message)
                    except StableHubWorkerSessionError as exc:
                        session.send_json(
                            {
                                "type": "hub.error",
                                "ok": False,
                                "error": str(exc),
                                "received_type": message_type,
                            }
                        )
                    continue
                if message_type in {"worker.work.result", "worker.work.failed"}:
                    try:
                        self._handle_worker_terminal_message(
                            session=session,
                            worker_id=worker_id,
                            connection_id=connection_id,
                            message=message,
                        )
                    except StableHubWorkerSessionError as exc:
                        session.send_json(
                            {
                                "type": "hub.error",
                                "ok": False,
                                "error": str(exc),
                                "received_type": message_type,
                                "session_id": message.get("session_id"),
                                "request_id": message.get("request_id"),
                            }
                        )
                    continue
                if message_type == "worker.close":
                    graceful_close_requested = True
                    termination_reason = "worker.close"
                    break
                session.send_json(
                    {
                        "type": "hub.error",
                        "ok": False,
                        "error": "unsupported_worker_message",
                        "received_type": message_type,
                    }
                )
        except (ConnectionError, OSError) as exc:
            detail = str(exc).strip() or exc.__class__.__name__
            termination_reason = f"{exc.__class__.__name__}: {detail[:240]}"
        except (StableHubWorkerSessionError, RuntimeError, ValueError) as exc:
            termination_reason = f"{exc.__class__.__name__}: {str(exc)[:240]}"
            try:
                if session is not None:
                    session.send_json(
                        {
                            "type": "hub.error",
                            "ok": False,
                            "error": str(exc),
                            "hub_id": self.server.hub.hub_id,
                        }
                    )
                else:
                    self._ws_send_json(
                        {
                            "type": "hub.error",
                            "ok": False,
                            "error": str(exc),
                            "hub_id": self.server.hub.hub_id,
                        }
                    )
            except Exception:
                pass
        except Exception as exc:
            fdb_error_code = getattr(exc, "code", None)
            if fdb_error_code not in {1020, 1031}:
                termination_reason = f"unhandled_{exc.__class__.__name__}: {str(exc)[:240]}"
                raise
            termination_reason = (
                "foundationdb_transaction_conflict" if fdb_error_code == 1020
                else "foundationdb_transaction_timeout"
            )
            # An aborted transaction is not proof of an accepted payment or
            # worker message. The Worker must reconnect after the failure.
            try:
                sender = session.send_json if session is not None else self._ws_send_json
                sender({"type": "hub.error", "ok": False,
                        "error": termination_reason,
                        "retryable": True, "hub_id": self.server.hub.hub_id})
            except OSError:
                pass
        finally:
            self._log_event(
                "worker live-session ended "
                f"attempt_id={diagnostic_attempt_id} "
                f"connection_id={connection_id or 'none'} "
                f"session_registered={session_registered} "
                f"last_message_type={last_message_type!r} "
                f"last_worker_pong_at={last_worker_pong_at or 'none'} "
                f"reason={termination_reason!r}"
            )
            if worker_id and connection_id:
                # Fence the socket in memory BEFORE accessing the shared FDB
                # document. A delayed/aborted close must never allow another
                # requester to offer work to this already-closed connection.
                # This is NOT a durable close or a credit-settlement receipt.
                if session is not None:
                    session.mark_closed(reason="socket_closed")
                self.server.remove_live_worker_session(connection_id)
                abandoned_sessions = 0
                close_committed = False
                # Owner close, market close, and unearned-hold settlement must
                # commit together. Otherwise a Hub crash between commits can
                # leave a closed Worker with credit held indefinitely.
                try:
                    closed_owner, abandoned_sessions = close_worker_connection_and_settle(
                        self.server, worker_id=worker_id, connection_id=connection_id,
                    )
                    close_committed = (
                        str(closed_owner.get("status") or "") == "closed"
                        and str(closed_owner.get("connection_id") or "") == connection_id
                    )
                    if graceful_close_requested:
                        # Only acknowledge AFTER the shared-store atomic commit.
                        # The client must never mistake a deferred or fenced
                        # cleanup for a durable refund/terminal transition.
                        response = (
                            {"type": "hub.worker.closed", "ok": True,
                             "connection_id": connection_id,
                             "settled_sessions": abandoned_sessions}
                            if close_committed else
                            {"type": "hub.error", "ok": False,
                             "error": "worker_close_generation_not_closed",
                             "connection_id": connection_id}
                        )
                        try:
                            session.send_close_response(response) if session is not None else self._ws_send_json(response)
                        except (ConnectionError, OSError):
                            # Abrupt client EOF does not undo committed cleanup.
                            pass
                except Exception as exc:
                    if getattr(exc, "code", None) not in {1020, 1031}:
                        raise
                    self._log_event(
                        "worker close/settlement deferred after FDB "
                        f"{'conflict' if getattr(exc, 'code', None) == 1020 else 'transaction timeout'} "
                        f"connection_id={connection_id}"
                    )
                    if graceful_close_requested:
                        try:
                            response = {"type": "hub.error", "ok": False,
                                        "error": "worker_close_cleanup_deferred",
                                        "retryable": True, "connection_id": connection_id}
                            session.send_close_response(response) if session is not None else self._ws_send_json(response)
                        except (ConnectionError, OSError):
                            pass
                if abandoned_sessions:
                    self._log_event(
                        f"settled {abandoned_sessions} abandoned accepted sessions "
                        f"for closed connection_id={connection_id}"
                    )




    def _accepted_response(self, session: dict[str, Any], *, idempotent: bool) -> dict[str, Any]:
        """Only requester-facing fields; never an internal market/session record."""
        session_id = normalize_session_id(session.get("session_id"))
        owner_id = str(session.get("owner_hub_id") or "")
        owner_url = str(session.get("owner_hub_url") or "")
        # Called only after the requester's wallet-bound MSK was validated.
        # Reissue a scoped secret for legacy/expired sessions without changing
        # the session ID, charge, selected Worker or execution state.
        token = self.server.accepted_work_session_directory.ensure_continuation_token(session_id)
        return {
            "ok": True, "accepted": True, "idempotent": idempotent,
            "session_id": session_id, "run_id": session.get("run_id"),
            "request_id": session.get("request_id"),
            "execution_hub": {"hub_id": owner_id, "hub_url": owner_url},
            "continuation_url": stable_work_session_continuation_url(owner_url, session_id),
            # Secret is sent in the request Authorization header, never URL.
            "continuation_token": token,
            "continuation": {"direct": True,
                             "stream_path": stable_work_session_stream_path(session_id),
                             "hub_id": owner_id, "hub_url": owner_url},
            "accepted_session": _public_work_session(session),
            "hub_id": self.server.hub.hub_id,
            "cluster_id": self.server.topology.cluster_id,
        }

    def _send_existing_accepted_work_session_response(
        self, *, accepted_session: dict[str, Any],
        request_id: str, idempotent: bool = True,
    ) -> None:
        reply = self._accepted_response(accepted_session, idempotent=idempotent)
        reply["duplicate_request_id"] = True
        self._send_json(200, reply)

    def _work_payloads_match(self, left: Any, right: Any) -> bool:
        # Stored session work is a summary (metadata + work_sha256, never
        # prompt bodies); compare incoming work by that hash when present.
        try:
            if isinstance(left, dict) and left.get("work_sha256"):
                import hashlib as _hashlib
                raw = json.dumps(right, sort_keys=True, default=str).encode("utf-8")
                return _hashlib.sha256(raw).hexdigest() == left["work_sha256"]
            return json.dumps(left, sort_keys=True, separators=(",", ":")) == json.dumps(
                right,
                sort_keys=True,
                separators=(",", ":"),
            )
        except (TypeError, ValueError):
            return False


    def _handle_work_session_stream(self, path: str) -> None:
        prefix = "/api/hub/v1/work/sessions/"
        suffix = "/stream"
        raw_session_id = path[len(prefix) : -len(suffix)]
        try:
            session_id = normalize_session_id(raw_session_id)
        except StableHubWorkerSessionError as exc:
            self._send_json(
                400,
                {
                    "ok": False,
                    "error": str(exc),
                    "hub_id": self.server.hub.hub_id,
                    "cluster_id": self.server.topology.cluster_id,
                },
            )
            return

        accepted_session = self.server.accepted_work_session_directory.get_session(session_id)
        if accepted_session is None:
            self._send_json(
                404,
                {
                    "ok": False,
                    "error": "work_session_not_found",
                    "message": "No accepted Stable Hub work session was found for that session_id.",
                    "session_id": session_id,
                    "hub_id": self.server.hub.hub_id,
                    "cluster_id": self.server.topology.cluster_id,
                },
            )
            return

        authorization = str(self.headers.get("Authorization") or "")
        prefix = "Bearer "
        supplied_token = authorization[len(prefix):].strip() if authorization.startswith(prefix) else ""
        stored_token = str(accepted_session.get("continuation_token") or "")
        if (not stored_token or not supplied_token
                or float(accepted_session.get("continuation_expires_at") or 0) <= time.time()
                or not secrets.compare_digest(stored_token, supplied_token)):
            self._send_json(403, {"ok": False, "error": "session_continuation_forbidden"})
            return

        owner_hub_id = str(accepted_session.get("owner_hub_id") or "")
        owner_hub_url = str(accepted_session.get("owner_hub_url") or "")
        try:
            continuation_url = stable_work_session_continuation_url(owner_hub_url, session_id)
        except StableHubWorkerSessionError as exc:
            self._send_json(
                500,
                {
                    "ok": False,
                    "error": "work_session_continuation_unavailable",
                    "message": str(exc),
                    "session_id": session_id,
                    "hub_id": self.server.hub.hub_id,
                    "cluster_id": self.server.topology.cluster_id,
                },
            )
            return

        execution_hub = {
            "hub_id": owner_hub_id,
            "hub_url": owner_hub_url,
        }
        if owner_hub_id != self.server.hub.hub_id:
            self._send_json(
                409,
                {
                    "ok": False,
                    "error": "session_continuation_not_on_this_hub",
                    "message": "Requester continuation must connect directly to the execution Hub.",
                    "session_id": session_id,
                    "run_id": accepted_session.get("run_id"),
                    "status": accepted_session.get("status"),
                    "execution_hub": execution_hub,
                    "continuation_url": continuation_url,
                    "hub_id": self.server.hub.hub_id,
                    "cluster_id": self.server.topology.cluster_id,
                },
            )
            return

        self._send_json(
            200,
            {
                "ok": True,
                "session_id": session_id,
                "run_id": accepted_session.get("run_id"),
                "request_id": accepted_session.get("request_id"),
                "status": accepted_session.get("status"),
                "execution_hub": execution_hub,
                "continuation_url": continuation_url,
                "accepted_session": _public_work_session(accepted_session),
                "stream": {
                    "transport": "stable-hub-session-stream",
                    "mode": "accepted-session-state",
                    "status": accepted_session.get("status"),
                    "source": "accepted-session-record",
                },
                "hub_id": self.server.hub.hub_id,
                "cluster_id": self.server.topology.cluster_id,
            },
        )


    def _post_same_request_to_owner_hub(
        self,
        *,
        owner_hub_id: str,
        owner_hub_url: str,
        body: dict[str, Any],
        timeout_seconds: float = 60.0,
    ) -> tuple[int, dict[str, Any]]:
        """Forward the normal requester work request to the concrete owner Hub.

        This is the stable Hub-to-Hub handoff boundary: the owner Hub receives
        the same requester-shaped JSON request and validates the requester MSK
        itself. The entry Hub does not send a worker-internal command and does
        not stream work/token messages through shared storage.
        """

        base_url = str(owner_hub_url or "").rstrip("/")
        if not base_url:
            raise StableHubWorkerSessionError("owner_hub_url is required for remote handoff.")
        if owner_hub_id == self.server.hub.hub_id:
            raise StableHubWorkerSessionError("remote handoff target must be a different Hub.")
        handoff_url = f"{base_url}/api/hub/v1/work/requests"
        payload = json.dumps(body, sort_keys=True).encode("utf-8")
        request = Request(
            handoff_url,
            data=payload,
            headers={
                "Content-Type": "application/json",
                # Cloudflare blocks urllib's default Python-urllib User-Agent (1010).
                # This is a transport signature, not Hub-to-Hub authentication.
                "User-Agent": "main-computer-hub-handoff/1.0",
                "X-Main-Computer-Stable-Hub-Handoff-From": self.server.hub.hub_id,
            },
            method="POST",
        )
        try:
            with open_internal_https(request, timeout=timeout_seconds, default_open=urlopen) as response:
                response_body = response.read().decode("utf-8") or "{}"
                decoded = json.loads(response_body)
                if not isinstance(decoded, dict):
                    decoded = {"ok": False, "error": "owner_hub_response_not_object"}
                return int(response.status), decoded
        except HTTPError as exc:
            response_body = exc.read().decode("utf-8") or "{}"
            try:
                decoded = json.loads(response_body)
                if not isinstance(decoded, dict):
                    decoded = {"ok": False, "error": "owner_hub_response_not_object"}
            except json.JSONDecodeError:
                decoded = {"ok": False, "error": "owner_hub_response_not_json", "body": response_body}
            return int(exc.code), decoded
        except (URLError, TimeoutError, OSError) as exc:
            raise ConnectionError(f"owner Hub handoff failed: {exc}") from exc


    def _validate_worker_payout_authorization(self, worker_id: str, body: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        worker_id = normalize_worker_id(worker_id)
        validation = self.server.multisession_key_service.validate_key(
            {"multisession_authorization": body.get("multisession_authorization")}, allow_blackballed=True
        )
        if validation.get("valid") is not True:
            raise StableHubWorkerSessionError("worker_payout_msk_invalid")
        account_id = wallet_account_id(validation.get("wallet_address"))
        if account_id != worker_id or str(validation.get("account_id") or "") != account_id:
            raise StableHubWorkerSessionError("worker_payout_account_mismatch")
        # No market/connection lookup: claims outlive sockets and are wallet-owned.
        return validation, {"worker_account_id": account_id}

    def _handle_worker_payout_claim(self, worker_id: str) -> None:
        try:
            body = self._read_json()
            self._validate_worker_payout_authorization(worker_id, body)
            claim = self.server.payout_ledger_directory.record_worker_claim(
                worker_id=worker_id,
                earning_ids=body.get("earning_ids") if isinstance(body.get("earning_ids"), list) else None,
                idempotency_key=str(body.get("idempotency_key") or ""),
            )
        except StableHubWorkerSessionError as exc:
            self._send_json(403 if ("msk" in str(exc) or "account_mismatch" in str(exc)) else 400, {"ok": False, "error": str(exc), "hub_id": self.server.hub.hub_id})
            return
        self._send_json(200, {"ok": True, "claim": claim, "hub_id": self.server.hub.hub_id, "cluster_id": self.server.topology.cluster_id})

    def _handle_worker_payout_settlement(self, worker_id: str) -> None:
        try:
            body = self._read_json()
            self._validate_worker_payout_authorization(worker_id, body)
            # The earning wallet may CREATE a batch, but cannot attest that
            # external settlement occurred. This former settle=True branch
            # allowed a Worker to finalize its own accounting record using
            # an arbitrary settlement_reference, without verified payment.
            if any(field in body for field in (
                "settle", "settlement_reference", "settlement_tx_hash",
                "settlement_proof", "settlement_proof_id", "chain_execution",
            )):
                raise StableHubWorkerSessionError("worker_http_settlement_finalization_forbidden")
            batch = self.server.payout_ledger_directory.create_worker_settlement_batch(
                worker_id=worker_id,
                claim_ids=body.get("claim_ids") if isinstance(body.get("claim_ids"), list) else None,
                idempotency_key=str(body.get("idempotency_key") or ""),
            )
        except StableHubWorkerSessionError as exc:
            self._send_json(403 if ("msk" in str(exc) or "account_mismatch" in str(exc)) else 400, {"ok": False, "error": str(exc), "hub_id": self.server.hub.hub_id})
            return
        self._send_json(200, {"ok": True, "settlement": batch, "hub_id": self.server.hub.hub_id, "cluster_id": self.server.topology.cluster_id})

    def _handle_worker_bridge_payout(self, worker_id: str) -> None:
        try:
            body = self._read_json()
            self._validate_worker_payout_authorization(worker_id, body)
            payout = self.server.payout_ledger_directory.request_bridge_payout(
                worker_id=worker_id,
                batch_id=str(body.get("batch_id") or ""),
                idempotency_key=str(body.get("idempotency_key") or ""),
            )
        except StableHubWorkerSessionError as exc:
            self._send_json(403 if ("msk" in str(exc) or "account_mismatch" in str(exc)) else 400, {"ok": False, "error": str(exc), "hub_id": self.server.hub.hub_id})
            return
        self._send_json(200, {"ok": True, "bridge_payout": payout, "hub_id": self.server.hub.hub_id, "cluster_id": self.server.topology.cluster_id})

    def _work_diagnostic_stage(self, stage: str, **fields: Any) -> None:
        """Opt-in, request-correlated timing; never emit request content or credentials."""
        if not getattr(self, "_work_diagnostic_enabled", False):
            return
        now = time.monotonic()
        started = self._work_diagnostic_started
        previous = self._work_diagnostic_previous
        self._work_diagnostic_previous = now
        event = {
            "stage": stage,
            "request_id": getattr(self, "_work_diagnostic_request_id", ""),
            "elapsed_ms": round((now - started) * 1000, 1),
            "step_ms": round((now - previous) * 1000, 1),
            "thread_id": threading.get_ident(),
            **fields,
        }
        self._log_event("work_request_diagnostic " + json.dumps(event, sort_keys=True))

    def _handle_work_request(self) -> None:
        times = getattr(self.server, "work_request_times", None)
        if times is None:
            times = self.server.work_request_times = []
        times.append(time.time())
        cutoff = time.time() - 600
        self.server.work_request_times = [t for t in times if t >= cutoff]
        # Enabled for the disposable three-Hub lab only; production defaults off.
        self._work_diagnostic_enabled = os.environ.get(
            "MAIN_COMPUTER_STABLE_HUB_TRACE_WORK_REQUESTS", ""
        ) == "1"
        self._work_diagnostic_started = time.monotonic()
        self._work_diagnostic_previous = self._work_diagnostic_started
        self._work_diagnostic_request_id = ""
        self._work_diagnostic_stage("request.begin")
        try:
            self._handle_work_request_impl()
        except Exception as exc:
            self._work_diagnostic_stage("request.error", error_type=type(exc).__name__,
                                        fdb_code=getattr(exc, "code", None))
            raise
        finally:
            self._work_diagnostic_stage("request.end")
            self._work_diagnostic_enabled = False

    def _handle_work_request_impl(self) -> None:
        try:
            body = self._read_json()
            request_id = normalize_request_id(body.get("request_id"))
            work = body.get("work")
            if not isinstance(work, dict):
                raise StableHubWorkerSessionError("work object is required.")
            # Reject incomplete model/operation contracts before MSK spending,
            # marketplace selection, acceptance or any credit commitment.
            partition = stable_partition_key_for_work(work)
        except (StableHubMultiSessionKeyError, StableHubWorkerSessionError, ValueError) as exc:
            self._send_json(
                400,
                {
                    "ok": False,
                    "error": str(exc),
                    "hub_id": self.server.hub.hub_id,
                    "cluster_id": self.server.topology.cluster_id,
                },
            )
            return

        self._work_diagnostic_request_id = request_id
        self._work_diagnostic_stage("request.parsed")
        self._work_diagnostic_stage("requester_auth.begin")
        validation = self.server.multisession_key_service.validate_key(
            {"multisession_authorization": body.get("multisession_authorization")}
        )
        self._work_diagnostic_stage("requester_auth.end", valid=validation.get("valid") is True)
        if validation.get("valid") is not True:
            self._send_json(
                401,
                {
                    "ok": False,
                    "error": "requester_msk_invalid",
                    "reason_code": validation.get("reason_code"),
                    "message": validation.get("user_message"),
                    "hub_id": self.server.hub.hub_id,
                    "cluster_id": self.server.topology.cluster_id,
                },
            )
            return

        requester_account_id = str(validation.get("account_id") or "")
        try:
            blackball.preflight(work, self.server.accepted_work_session_directory, validation)
        except (ValueError, KeyError, TypeError):
            self._send_json(400, {"ok": False, "error": "verification_target_unavailable_or_unqualified"})
            return
        self._work_diagnostic_stage("idempotency_lookup.begin")
        existing_session = self.server.accepted_work_session_directory.get_session_for_request(
            requester_account_id=requester_account_id,
            request_id=request_id,
        )
        self._work_diagnostic_stage("idempotency_lookup.end", existing=existing_session is not None)
        if existing_session is not None:
            if not self._work_payloads_match(existing_session.get("work", {}), work):
                self._send_json(
                    409,
                    {
                        "ok": False,
                        "error": "duplicate_request_id_work_mismatch",
                        "message": "A stable Hub work session already exists for this requester request_id with different work.",
                        "request_id": request_id,
                        "existing_session_id": existing_session.get("session_id"),
                        "existing_status": existing_session.get("status"),
                        "hub_id": self.server.hub.hub_id,
                        "cluster_id": self.server.topology.cluster_id,
                    },
                )
                return
            self._send_existing_accepted_work_session_response(
                accepted_session=existing_session,
                request_id=request_id,
                idempotent=True,
            )
            return

        # Legacy payout holds are no longer authoritative.  Idempotency is handled by
        # accepted-session and direct charge records instead of pre-reserved credit.

        # Market selection is advisory. Another transaction may close the
        # selected socket before we read its owner, so exclude rejected leases
        # and retry BEFORE sending any offer or accepting money.
        retired_missing_socket: tuple[str, dict[str, Any]] | None = None
        rejected_selection: dict[str, Any] | None = None
        excluded_connections: set[tuple[str, str, int]] = set()
        max_selection_attempts = 64
        market_record = None

        for selection_attempt in range(1, max_selection_attempts + 1):
            self._work_diagnostic_stage("market_select.begin", attempt=selection_attempt)
            selected_worker = self.server.worker_market_directory.select_worker_for_work(
                work, excluded_connections=excluded_connections,
            )
            self._work_diagnostic_stage("market_select.end", attempt=selection_attempt,
                                        selected=selected_worker is not None)
            if selected_worker is None:
                break
            worker_id = normalize_worker_id(selected_worker.get("worker_id"))
            identity = worker_market_identity(selected_worker)
            self._work_diagnostic_stage("owner_lookup.begin", attempt=selection_attempt)
            owner = self.server.worker_session_directory.get_owner(worker_id)
            self._work_diagnostic_stage("owner_lookup.end", attempt=selection_attempt,
                                        owner_live=bool(owner and owner.get("status") == "live"))

            def _reject_candidate(code: str, message: str) -> None:
                nonlocal rejected_selection
                excluded_connections.add(identity)
                rejected_selection = {
                    "ok": False, "error": code, "message": message,
                    "request_id": request_id,
                    "hub_id": self.server.hub.hub_id,
                    "cluster_id": self.server.topology.cluster_id,
                }
                self._log_event(
                    "worker_selection_retry "
                    f"request_id={request_id} worker_id={worker_id} "
                    f"connection_id={identity[1]} lease_epoch={identity[2]} "
                    f"reason={code} attempt={selection_attempt}"
                )

            if not owner or owner.get("status") != "live":
                _reject_candidate("worker_not_live", "Selected worker has no live owner record.")
                continue
            if (
                str(owner.get("owner_hub_id") or "") != str(selected_worker.get("owner_hub_id") or "")
                or str(owner.get("owner_hub_url") or "") != str(selected_worker.get("owner_hub_url") or "")
                or str(owner.get("connection_id") or "") != identity[1]
                or int(owner.get("lease_epoch") or 0) != identity[2]
            ):
                _reject_candidate("worker_owner_changed", "Selected worker owner record changed before work could be offered.")
                continue
            # Even an authenticated open socket must not continue receiving
            # *new* work after the underlying bearer key expires or is revoked.
            # Check before reserving Worker capacity or committing credits.
            owner_key_id = str(owner.get("multisession_key_id") or "")
            worker_key_valid = (self.server.multisession_key_service.validate_key({
                "multisession_authorization": {
                    "kind": "multisession_key", "multisession_key_id": owner_key_id,
                }
            }) if owner_key_id else {"valid": False})
            if worker_key_valid.get("valid") is not True:
                _reject_candidate("worker_msk_not_active", "Worker authorization is no longer active.")
                continue
            if partition == "ring-0" and worker_key_valid.get("assigned_ring") != 0:
                _reject_candidate("worker_ring0_not_active", "Worker Ring 0 membership is no longer active.")
                continue
            if str(owner.get("owner_hub_id") or "") != self.server.hub.hub_id:
                break  # Remote owner validates its own socket and reserves capacity.

            local_socket = self.server.get_live_worker_session(identity[1])
            if local_socket is None or not local_socket.is_live:
                # Retire exactly the stale local lease atomically. Never retire
                # a newer reconnect or a socket that reappeared meanwhile.
                def _retire_missing_socket() -> bool:
                    current = self.server.worker_session_directory.get_owner(worker_id)
                    if (
                        not current or current.get("status") != "live"
                        or str(current.get("owner_hub_id") or "") != self.server.hub.hub_id
                        or str(current.get("connection_id") or "") != identity[1]
                        or int(current.get("lease_epoch") or 0) != identity[2]
                    ):
                        return False
                    active = self.server.get_live_worker_session(identity[1])
                    if active is not None and active.is_live:
                        return False
                    # Do not separately close owner and market: an abandoned
                    # accepted session could otherwise strand an unearned hold.
                    closed_owner, _settled = close_worker_connection_and_settle(
                        self.server, worker_id=worker_id, connection_id=identity[1],
                    )
                    return (str(closed_owner.get("status") or "") == "closed"
                            and str(closed_owner.get("connection_id") or "") == identity[1])

                store = self.server.worker_session_directory.store
                atomic = getattr(store, "atomic", None)
                retired = atomic(_retire_missing_socket) if callable(atomic) else _retire_missing_socket()
                if retired:
                    retired_missing_socket = (worker_id, dict(owner))
                    self._log_event(f"retired missing local worker socket: {worker_id}")
                else:
                    # The connection may have reappeared while inspecting the
                    # store; selection is re-evaluated on the next request.
                    pass
                _reject_candidate(
                    "worker_owner_not_local",
                    "Selected worker has no local live socket. Worker must reconnect.",
                )
                continue

            # A configured Temporal runtime is required before reserving the
            # first capacity slot. Never run readiness checks inside FDB atomic.
            if self.server.temporal_runtime is not None:
                try:
                    self.server.temporal_runtime.require_ready()
                except TemporalLifecycleUnavailable as exc:
                    self._send_json(503, {"ok": False, "error": "temporal_unavailable", "message": str(exc)})
                    return

            self._work_diagnostic_stage("capacity_reserve.begin", attempt=selection_attempt)
            try:
                market_record = self.server.worker_market_directory.reserve_worker_capacity(
                    worker_id=worker_id,
                    connection_id=identity[1],
                    lease_epoch=identity[2],
                )
            except StableHubWorkerSessionError as exc:
                if str(exc) not in {
                    "worker_not_live", "worker_owner_changed", "worker_capacity_unavailable"
                }:
                    raise
                _reject_candidate(str(exc), "Selected worker no longer has an available live capacity slot.")
                continue
            self._work_diagnostic_stage("capacity_reserve.end", attempt=selection_attempt)
            break
        else:
            # Even a rapidly changing market must not create an unbounded loop.
            self._send_json(409, {
                "ok": False, "error": "worker_selection_unstable",
                "message": "Worker market changed repeatedly during selection; retry the request.",
                "request_id": request_id, "partition": partition,
                "hub_id": self.server.hub.hub_id,
                "cluster_id": self.server.topology.cluster_id,
            })
            return

        if selected_worker is None:
            if rejected_selection is not None:
                self._send_json(409, rejected_selection)
            elif retired_missing_socket is not None:
                stale_worker_id, stale_owner = retired_missing_socket
                self._send_json(409, {
                    "ok": False, "error": "worker_owner_not_local",
                    "message": "Selected worker has no local live socket. Worker must reconnect.",
                    "request_id": request_id,
                    "hub_id": self.server.hub.hub_id,
                    "cluster_id": self.server.topology.cluster_id,
                })
            else:
                try:
                    closest = self.server.worker_market_directory.closest_matches_for_work(work)
                except Exception:
                    closest = []
                self._send_json(409, {
                    "ok": False, "error": "worker_not_live",
                    "message": "No live worker matched the request market constraints.",
                    "request_id": request_id, "partition": partition,
                    "closest_matches": closest,
                    "hub_id": self.server.hub.hub_id,
                    "cluster_id": self.server.topology.cluster_id,
                })
            return
        self._log_event(
            "worker_selection_succeeded "
            f"request_id={request_id} worker_id={worker_id} "
            f"connection_id={identity[1]} lease_epoch={identity[2]} "
            f"excluded={len(excluded_connections)}"
        )

        owner_hub_id = str(owner.get("owner_hub_id") or "")
        owner_hub_url = str(owner.get("owner_hub_url") or "")
        if owner_hub_id != self.server.hub.hub_id:
            try:
                owner_status, owner_response = self._post_same_request_to_owner_hub(
                    owner_hub_id=owner_hub_id,
                    owner_hub_url=owner_hub_url,
                    body=body,
                )
            except (ConnectionError, StableHubWorkerSessionError) as exc:
                self._send_json(
                    502,
                    {
                        "ok": False,
                        "error": "owner_hub_handoff_failed",
                        "message": str(exc),
                        "request_id": request_id,
                        "owner_hub": {
                            "hub_id": owner_hub_id,
                            "hub_url": owner_hub_url,
                        },
                        "hub_id": self.server.hub.hub_id,
                        "cluster_id": self.server.topology.cluster_id,
                    },
                )
                return

            if owner_response.get("ok") is True and owner_response.get("accepted") is True:
                # Handoff is an untrusted cross-Hub response boundary. Even
                # when the owner is on an older release, never forward its raw
                # accepted_session, Worker market, owner or wallet records.
                token = str(owner_response.get("continuation_token") or "")
                if len(token) < 40:
                    self._send_json(503, {"ok": False,
                        "error": "owner_hub_missing_private_continuation",
                        "request_id": request_id,
                        "message": "Owner Hub requires the identity-boundary upgrade; preserve request ID for retry."})
                    return
                accepted_session_id = normalize_session_id(owner_response.get("session_id"))
                public_session = owner_response.get("accepted_session")
                public_session = _public_work_session(public_session) if isinstance(public_session, dict) else {}
                entry_response = {
                    "ok": True, "accepted": True,
                    "idempotent": bool(owner_response.get("idempotent", False)),
                    "session_id": accepted_session_id,
                    "run_id": owner_response.get("run_id"),
                    "request_id": request_id,
                    "execution_hub": {"hub_id": owner_hub_id, "hub_url": owner_hub_url},
                    "continuation_url": stable_work_session_continuation_url(owner_hub_url, accepted_session_id),
                    "continuation_token": token,
                    "continuation": {
                        "direct": True,
                        "stream_path": stable_work_session_stream_path(accepted_session_id),
                        "hub_id": owner_hub_id, "hub_url": owner_hub_url,
                    },
                    "accepted_session": public_session,
                    "hub_id": self.server.hub.hub_id,
                    "entry_hub_id": self.server.hub.hub_id,
                    "accepted_by_hub_id": owner_hub_id,
                    "cluster_id": self.server.topology.cluster_id,
                    "handoff": {
                        "routed": True,
                        "from_hub_id": self.server.hub.hub_id,
                        "to_hub_id": owner_hub_id,
                        "to_hub_url": owner_hub_url,
                        "request_shape": "stable-requester-work",
                    },
                }
                self._send_json(200, entry_response)
                return

            handoff_error = {
                "ok": False, "error": str(owner_response.get("error") or "owner_hub_rejected"),
                "request_id": request_id,
            }
            handoff_error["entry_hub_id"] = self.server.hub.hub_id
            handoff_error["hub_id"] = self.server.hub.hub_id
            handoff_error["owner_hub"] = {
                "hub_id": owner_hub_id,
                "hub_url": owner_hub_url,
            }
            handoff_error["handoff"] = {
                "routed": True,
                "from_hub_id": self.server.hub.hub_id,
                "to_hub_id": owner_hub_id,
                "to_hub_url": owner_hub_url,
                "request_shape": "stable-requester-work",
            }
            self._send_json(owner_status if 400 <= owner_status <= 599 else 502, handoff_error)
            return

        # For the local owner, the selection loop above validated the socket
        # and atomically reserved a capacity slot against the live owner lease.
        owner_connection_id = identity[1]
        live_session = local_socket
        assert market_record is not None

        session_id = new_session_id()
        continuation_token = secrets.token_urlsafe(32)
        run_id = new_run_id()
        task_queue = stable_task_queue_for_partition(partition)

        offer = {
            "type": "hub.work.offer",
            "session_id": session_id,
            "run_id": run_id,
            "request_id": request_id,
            "worker_id": worker_id,
            "partition": partition,
            "task_queue": task_queue,
            "execution_authorization_required": True,
            # Work payload is deliberately withheld until AFTER the atomic hold
            # and accepted-session commit. A buggy/legacy Worker cannot compute
            # the real request from an unreserved preparation message.
            "work": {
                "execution_authorization_pending": True,
                "model": work["model"],
                "operation": normalize_request_market_constraints(work)["operation"],
                "capabilities": normalize_request_market_constraints(work)["required_operations"],
            },
        }
        self._work_diagnostic_stage("worker_offer.begin", connection_id=owner_connection_id)
        try:
            worker_acceptance = live_session.offer_work_and_wait_for_acceptance(
                offer,
                timeout_seconds=self.server.work_offer_timeout_seconds,
            )
        except TimeoutError as exc:
            self.server.worker_market_directory.record_session_finished(
                worker_id=worker_id,
                connection_id=owner_connection_id,
            )
            self._send_json(
                504,
                {
                    "ok": False,
                    "error": "worker_offer_timeout",
                    "message": "Worker could not accept the request.",
                    "request_id": request_id,
                    "hub_id": self.server.hub.hub_id,
                    "cluster_id": self.server.topology.cluster_id,
                },
            )
            return
        except (ConnectionError, OSError) as exc:
            self.server.worker_market_directory.record_session_finished(
                worker_id=worker_id,
                connection_id=owner_connection_id,
            )
            self._send_json(
                409,
                {
                    "ok": False,
                    "error": "worker_owner_not_local",
                    "message": "Worker could not accept the request.",
                    "request_id": request_id,
                    "hub_id": self.server.hub.hub_id,
                    "cluster_id": self.server.topology.cluster_id,
                },
            )
            return
        except StableHubWorkerSessionError as exc:
            self.server.worker_market_directory.record_session_finished(
                worker_id=worker_id,
                connection_id=owner_connection_id,
            )
            self._send_json(
                409,
                {
                    "ok": False,
                    "error": "worker_acceptance_rejected",
                    "message": "Worker could not accept the request.",
                    "request_id": request_id,
                    "hub_id": self.server.hub.hub_id,
                    "cluster_id": self.server.topology.cluster_id,
                },
            )
            return

        self._work_diagnostic_stage("worker_offer.end", connection_id=owner_connection_id)
        # The worker has accepted the offer, but payment is not earned until
        # an authenticated successful result. Reserve the maximum agreed price
        # atomically with accepted-session creation; failures release the hold.
        created_reservation: dict[str, Any] = {}
        def _record_acceptance() -> dict[str, Any]:
            registry = self.server.multisession_key_service.ring0_registry
            for admitted_wallet in (validation.get("wallet_address"), worker_key_valid.get("wallet_address")):
                registry.require_eligible_for_acceptance(str(admitted_wallet or ""), self.server.worker_session_store)
            verification_authority = blackball.authorize(
                work, self.server.accepted_work_session_directory, registry,
                self.server.worker_session_store, validation,
                worker_key_valid.get("wallet_address"), selected_worker.get("price") or {},
            )
            minimum = normalize_request_market_constraints(work)["min_worker_bridge_credit_wei"]
            if minimum and not self.server.worker_market_directory.meets_worker_balance(
                self.server.payout_ledger_directory.store.load(),
                str(worker_key_valid.get("wallet_address") or ""), minimum,
            ):
                raise StableHubWorkerSessionError("worker_minimum_bridge_balance_not_met")
            if partition == "ring-0":
                registry = self.server.multisession_key_service.ring0_registry
                if registry.assigned_ring_for_acceptance(
                    str(worker_key_valid.get("wallet_address") or ""),
                    self.server.worker_session_store,
                ) != 0:
                    raise StableHubWorkerSessionError("worker_ring0_not_active")
            reservation = self.server.payout_ledger_directory.create_hold(
                account_id=str(validation.get("account_id") or ""),
                wallet_address=str(validation.get("wallet_address") or ""),
                request_id=request_id, session_id=session_id, worker_id=worker_id,
                run_id=run_id, partition=partition,
                selected_price=dict(selected_worker.get("price") or {}),
                requester_max_price=(work.get("max_price") if isinstance(work, dict) else None),
            )
            created_reservation.update(reservation)
            price = dict(selected_worker.get("price") or {})
            price["credit_wei"] = str(reservation["credit_wei"])
            return self.server.accepted_work_session_directory.record_accepted(
                session_id=session_id, run_id=run_id, request_id=request_id,
                requester_msk_id=str(validation.get("multisession_key_id") or ""),
                requester_account_id=str(validation.get("account_id") or ""),
                requester_wallet_address=str(validation.get("wallet_address") or ""),
                worker_id=worker_id, worker_connection_id=owner_connection_id,
                owner_hub_id=owner_hub_id, owner_hub_url=owner_hub_url,
                partition=partition, task_queue=task_queue, work=work,
                worker_acceptance=worker_acceptance,
                continuation_token=continuation_token,
                temporal_intent=self.server.temporal_runtime is not None,
                payout={
                    "unit": str(price.get("unit") or "credit"),
                    "pricing_mode": "stable_market_price",
                    "worker_account_id": wallet_account_id(worker_key_valid.get("wallet_address")),
                    **({"verification_authority": verification_authority} if verification_authority else {}),
                    "selected_price": price,
                    "requester_max_price": dict(work.get("max_price") or {}),
                    "hold_id": str(reservation["hold_id"]), "hold_status": "held",
                    "reserved_credits": str(reservation.get("amount") or "0"),
                    "charge_id": "", "worker_earning_id": "",
                    "charged_credits": "0", "released_credits": "0",
                    "settlement_status": "not_earned", "payment_status": "held",
                    "direct_spend": False,
                },
            )

        self._work_diagnostic_stage("durable_accept.begin", session_id=session_id)
        try:
            store = self.server.payout_ledger_directory.store
            atomic = getattr(store, "atomic", None)
            accepted_session = atomic(_record_acceptance) if callable(atomic) else _record_acceptance()
        except Exception as exc:
            # Real FDB rolls back the entire callback. Nontransactional local
            # stores used in development need an explicit release if a hold
            # was created before recording the session failed. Never authorize
            # work when the persistence boundary is ambiguous.
            if not callable(atomic) and created_reservation.get("hold_id"):
                hold_id = str(created_reservation["hold_id"])
                self.server.payout_ledger_directory.release_hold(
                    hold_id=hold_id, session_id=session_id,
                )
            self.server.worker_market_directory.record_session_finished(
                worker_id=worker_id, connection_id=owner_connection_id,
            )
            self._send_json(402 if "funds" in str(exc) else 503, {
                "ok": False, "error": str(exc) if isinstance(exc, StableHubWorkerSessionError) else "durable_session_commit_failed",
                "message": "Requester credit reservation or session acceptance failed.",
                "request_id": request_id, "hub_id": self.server.hub.hub_id,
                "cluster_id": self.server.topology.cluster_id,
            })
            return

        self._work_diagnostic_stage("durable_accept.end", session_id=session_id)
        # This is the sole execution permission. The preceding prepare frame
        # withheld the work payload and the atomic hold+accepted-session commit
        # has completed before we send it. A fast terminal can therefore always
        # find its durable session. A failed send must not strand the hold.
        self._work_diagnostic_stage("worker_authorize.begin", session_id=session_id)
        try:
            live_session.authorize_durable_execution({
                "type": "hub.work.authorized",
                "execution_protocol": "durable-authorization-v1",
                "session_id": session_id,
                "run_id": run_id,
                "request_id": request_id,
                "work": json.loads(json.dumps(work)),
            })
        except (ConnectionError, OSError) as exc:
            live_session.mark_closed(reason="execution_authorization_send_failed")
            close_worker_connection_and_settle(
                self.server, worker_id=worker_id, connection_id=owner_connection_id,
            )
            self._send_json(409, {
                "ok": False, "error": "worker_execution_authorization_failed",
                "message": str(exc), "request_id": request_id,
                "session_id": session_id, "hub_id": self.server.hub.hub_id,
            })
            return

        self._work_diagnostic_stage("worker_authorize.end", session_id=session_id)
        # Capacity was reserved before the offer was sent. Terminal settlement
        # releases the slot; failed pre-authorization messages never run work.
        market_record = self.server.worker_market_directory.get_worker(worker_id) or market_record

        continuation_url = stable_work_session_continuation_url(owner_hub_url, session_id)
        self._work_diagnostic_stage("response.begin", session_id=session_id)
        self._send_json(200, self._accepted_response(accepted_session, idempotent=False))

    def do_POST(self) -> None:  # noqa: N802 - stdlib handler method
        if not self._preflight_post():
            return
        path = urlparse(self.path).path
        self._log_event(f"POST {path} started")
        try:
            if path.startswith("/api/hub/v1/workers/") and path.endswith("/profile"):
                from main_computer.worker_market_backend import WorkerProfile
                worker_id = path[len("/api/hub/v1/workers/"):-len("/profile")]
                body = self._read_json()
                try:
                    stored = self.server.worker_market_directory.set_worker_profile(
                        worker_id=worker_id, discount_dial=body.get("discount_dial"),
                        base_price=body.get("base_price"))
                except ValueError as exc:
                    self._send_json(400, {"ok": False, "error": str(exc)}); return
                profile = WorkerProfile(dial=stored.get("discount_dial", 0.75),
                                        base_price=stored.get("base_price"))
                report = self.server.worker_market_directory.get_reliability(worker_id)
                overall = report.get("overall")
                shape = profile.shape(overall.get("score") if isinstance(overall, dict) else overall)
                self._send_json(200, {"ok": True, "worker_id": worker_id, "profile": shape})
                return
            if path == "/api/hub/v1/market/closest/accept":
                from main_computer.worker_market_backend import closest_accept
                body = self._read_json()
                result = closest_accept(body.get("closest_matches") or [],
                                        str(body.get("worker_id") or ""))
                self._send_json(200 if result["accepted"] else 409,
                                {"ok": result["accepted"], **result})
                return
            if path == "/api/hub/v1/credits/multisession-keys/request":
                self._send_json(200, self.server.multisession_key_service.request_key(self._read_json()))
                return
            if path == "/api/hub/v1/credits/multisession-keys/validate":
                self._send_json(200, self.server.multisession_key_service.validate_key(self._read_json()))
                return
            if path == "/api/hub/v1/ring-entitlement":
                # MSK-authenticated ring entitlement for the worker app
                # ring selector. Read-only; enforcement stays in the
                # enrollment/request acceptance paths.
                self._send_json(200, self.server.multisession_key_service.ring_entitlement(self._read_json()))
                return
            if path in ("/api/hub/v1/blackball", "/api/hub/v1/blackball/list"):
                # MSK required; from there cert, whitelist, proof,
                # chooser, and offered-workers filtering work out.
                # Ring 0 actors can request list for agent work.
                from main_computer.stable_hub_blackball_endpoint import (
                    handle_blackball, handle_blackball_list)
                from main_computer.stable_hub_blackball_store import (
                    PersistentBlackballRegistry)
                registry = getattr(self.server, "blackball_registry", None)
                if registry is None:
                    registry = PersistentBlackballRegistry(
                        "runtime/blackball-registry.sqlite3")
                    self.server.blackball_registry = registry
                handler = (handle_blackball_list if path.endswith("/list")
                           else handle_blackball)
                self._send_json(200, handler(
                    self.server.multisession_key_service, registry,
                    self._read_json()))
                return
            if path == "/api/hub/v1/integrated-economics":
                from main_computer.stable_hub_integrated_economics import (
                    handle_integrated_economics)
                from main_computer.stable_hub_blackball_store import (
                    PersistentBlackballRegistry)
                registry = getattr(self.server, "blackball_registry", None)
                if registry is None:
                    registry = PersistentBlackballRegistry(
                        "runtime/blackball-registry.sqlite3")
                    self.server.blackball_registry = registry
                self._send_json(200, handle_integrated_economics(
                    self.server.multisession_key_service, registry,
                    self.server.worker_market_directory,
                    self._read_json()))
                return
            if path == "/api/hub/v1/credits/multisession-keys/revoke":
                self._send_json(200, self.server.multisession_key_service.revoke_key(self._read_json()))
                return
            if path == "/api/hub/v1/credits/wallet-portfolio":
                from main_computer.wallet_portfolio import verify_read, ledger_view
                body = self._read_json()
                if set(body) not in ({'wallet_address','limit','before'}, {'intent','signature','limit','before'}):
                    raise ValueError('invalid_wallet_portfolio_request')
                directory = self.server.payout_ledger_directory
                if 'intent' in body:
                    wallet = verify_read(body['intent'],body['signature'],directory.cluster_id,directory.topology.network.get('chain_id'))
                else:
                    wallet = normalize_evm_address(body['wallet_address'],field_name='wallet_address')
                    if not self._balance_read_authorized(wallet):
                        self._send_json(403,{'ok':False,'error':'account_authorization_required'})
                        return
                self._send_json(200,ledger_view(directory,wallet,limit=body['limit'],before=body['before']))
                return
            if path == "/api/hub/v1/credits/org-transfer-status":
                from main_computer.wallet_portfolio import transfer_status
                body=self._read_json()
                if set(body)!={'intent','signature'}: raise ValueError('invalid_credit_transfer_request')
                self._send_json(200,transfer_status(self.server.payout_ledger_directory,body['intent'],body['signature']))
                return
            if path == "/api/hub/v1/credits/org-transfers":
                body = self._read_json()
                if set(body) != {'intent', 'signature'}:
                    raise ValueError('invalid_credit_transfer_request')
                receipt = self.server.payout_ledger_directory.transfer_org_credits(
                    intent=body['intent'], signature=body['signature'])
                self._send_json(200, receipt)
                return
            if path == "/api/hub/v1/credits/pinky-reserve/sweep":
                # Only a wallet-signed, recipient-fixed aggregate transfer can
                # move organizational credits. An MSK alone cannot authorize it.
                from main_computer.pinky_reserve_identity import reserve_for_hub
                try:
                    configured = reserve_for_hub(self.server)
                except (OSError, ValueError):
                    self._read_json()
                    self._send_json(503, {'ok':False,'error':'reserve_contract_identity_unavailable'})
                    return
                body = self._read_json()
                if set(body) != {'intent','signature'}:
                    raise ValueError('invalid_pinky_sweep_request')
                receipt = self.server.payout_ledger_directory.transfer_pinky_reserve(
                    intent=body['intent'],signature=body['signature'],
                    configured_reserve_wallet=configured)
                self._send_json(200,receipt)
                return
            if path == "/api/hub/v1/credits/worker-native-settlement":
                # This is an officer-signed operation, not worker self-attestation.
                # Chain RPC and the reserve address are server-selected.
                from main_computer.worker_earnings_settlement import ReserveChain, handle
                body = self._read_json()
                if set(body) != {'intent', 'signature'}:
                    raise ValueError('invalid_native_settlement_request')
                directory = self.server.payout_ledger_directory
                chain = ReserveChain.from_directory(directory)
                result = handle(directory, chain, body['intent'], body['signature'])
                self._send_json(200, {'ok': True, 'settlement': result,
                    'hub_id': self.server.hub.hub_id, 'cluster_id': directory.cluster_id})
                return
            if path == "/api/hub/v1/ring0/admin":
                # Captain-signed operator intent (office(0) on the reserve
                # contract, verified through this Hub's own chain RPC).
                # Applies to the shared registry, so registration through
                # any Hub in the cluster is visible to all of them. The
                # pass credential is verified, never stored or echoed.
                from main_computer.stable_hub_ring0_admin import handle as ring0_admin
                from main_computer.worker_earnings_settlement import ReserveChain
                body = self._read_json()
                if set(body) not in ({'intent', 'signature'},
                                     {'intent', 'signature', 'ring0_pass'}):
                    raise ValueError('ring0_admin_invalid_request')
                directory = self.server.payout_ledger_directory
                chain = ReserveChain.from_directory(directory)
                result = ring0_admin(
                    body['intent'], body['signature'],
                    registry=self.server.multisession_key_service.ring0_registry,
                    chain=chain, pass_record=body.get('ring0_pass'))
                self._send_json(200, {'ok': True, 'result': result,
                    'hub_id': self.server.hub.hub_id,
                    'cluster_id': self.server.topology.cluster_id,
                    'network': self.server.topology.network.get('network_key'),
                    'chain_id': str(self.server.topology.network.get('chain_id') or '')})
                return
            if path == "/api/hub/v1/credits/wallet-funding/complete":
                body = self._read_json()
                if not self.server.bridge_completion_override:
                    deployment = load_bridge_deployment(self.server.bridge_configuration)
                    topology_chain_id = str(self.server.topology.network.get("chain_id") or "").strip()
                    if not topology_chain_id or str(deployment.chain_id) != topology_chain_id:
                        raise RuntimeError("bridge deployment chain does not match Stable Hub topology")
                    if body.get("chain_id") not in (None, "") and str(body["chain_id"]) != str(deployment.chain_id):
                        raise ValueError("bridge completion chain_id does not match deployment")
                    if body.get("contract_address") not in (None, "") and normalize_evm_address(
                        body["contract_address"], field_name="contract_address"
                    ) != deployment.contract_address:
                        raise ValueError("bridge completion contract_address does not match deployment")
                result = self.server.credit_bridge_completion.complete_wallet_funding_deposit(body)
                self._send_json(200, result)
                return
            if path == "/api/hub/v1/work/requests":
                self._handle_work_request()
                return
            if path.startswith("/api/hub/v1/workers/") and path.endswith("/payout/claim"):
                worker_id = path[len("/api/hub/v1/workers/") : -len("/payout/claim")]
                self._handle_worker_payout_claim(worker_id)
                return
            if path.startswith("/api/hub/v1/workers/") and path.endswith("/payout/settlements"):
                worker_id = path[len("/api/hub/v1/workers/") : -len("/payout/settlements")]
                self._handle_worker_payout_settlement(worker_id)
                return
            if path.startswith("/api/hub/v1/workers/") and path.endswith("/payout/bridge"):
                worker_id = path[len("/api/hub/v1/workers/") : -len("/payout/bridge")]
                self._handle_worker_bridge_payout(worker_id)
                return
        except StableHubMultiSessionKeyError as exc:
            self._send_json(
                400,
                {
                    "ok": False,
                    "error": str(exc),
                    "hub_id": self.server.hub.hub_id,
                    "cluster_id": self.server.topology.cluster_id,
                },
            )
            return
        except ValueError as exc:
            self._send_json(
                400,
                {
                    "ok": False,
                    "error": str(exc),
                    "hub_id": self.server.hub.hub_id,
                    "cluster_id": self.server.topology.cluster_id,
                },
            )
            return
        except (FileNotFoundError, OSError) as exc:
            self._send_json(503, {
                "ok": False,
                "error": "bridge_completion_unavailable",
                "message": type(exc).__name__,
                "hub_id": self.server.hub.hub_id,
            })
            return
        except RuntimeError as exc:
            self._send_json(
                503,
                {
                    "ok": False,
                    "error": str(exc),
                    "hub_id": self.server.hub.hub_id,
                    "cluster_id": self.server.topology.cluster_id,
                },
            )
            return

        except Exception as exc:
            if getattr(exc, "code", None) != 1020:
                raise
            self._send_json(503, {
                "ok": False, "error": "foundationdb_transaction_conflict",
                "retryable": True, "hub_id": self.server.hub.hub_id,
            })
            return
        # Unknown POSTs are not parsed; close keep-alive connections so their
        # unread bodies cannot be interpreted as another HTTP request.
        self.close_connection = True
        self._send_json(
            404,
            {
                "ok": False,
                "error": "not_found",
                "path": path,
                "hub_id": self.server.hub.hub_id,
            },
        )

    def _balance_read_authorized(self, wallet: str) -> bool:
        """MSK is a bearer credential, not a public wallet-address query."""
        header = str(self.headers.get("Authorization") or "")
        if not header.startswith("Bearer "):
            return False
        key_id = header[len("Bearer "):].strip()
        if not 8 <= len(key_id) <= 512:
            return False
        try:
            validation = self.server.multisession_key_service.validate_key({
                "multisession_authorization": {"kind": "multisession_key",
                                               "multisession_key_id": key_id},
            }, allow_blackballed=True)
        except (ValueError, TypeError):
            return False
        return (validation.get("valid") is True
                and str(validation.get("wallet_address") or "").lower() == wallet.lower()
                and str(validation.get("account_id") or "") == wallet_account_id(wallet))

    def _record_reliability(self, worker_id, accepted_session, outcome):
        try:
            meta = accepted_session.get("metadata") or {}
            constraints = accepted_session.get("constraints") or {}
            work = accepted_session.get("work") or {}
            ctx = int(meta.get("context_tokens") or constraints.get("context_tokens")
                      or work.get("context_tokens") or 0)
            report = self.server.worker_market_directory.record_reliability_outcome(
                worker_id=worker_id, context_tokens=ctx, outcome=outcome)
            self._log_event(f"reliability_recorded worker_id={worker_id} ctx={ctx} outcome={outcome} overall={report['overall']}")
        except Exception as exc:
            self._log_event(f"reliability_record_failed worker_id={worker_id} error={exc!r}")

    def do_GET(self) -> None:  # noqa: N802 - stdlib handler method
        path = urlparse(self.path).path
        if path == "/api/hub/v1/workers/live-session":
            self._log_event(f"GET {path} websocket start")
            self._handle_worker_live_session_websocket()
            return
        if path == "/api/hub/v1/market/metrics":
            from main_computer.worker_market_backend import stable_metrics
            workers = self.server.worker_market_directory.list_workers()
            reports = self.server.worker_market_directory.list_reliability_reports()
            self._send_json(200, {"ok": True, "metrics": stable_metrics(reports, len(workers), request_times=getattr(self.server, "work_request_times", []), base_prices=[p["base_price"] for p in self.server.worker_market_directory.list_worker_profiles() if p.get("base_price") is not None]),
                                  "hub_id": self.server.hub.hub_id})
            return
        if path.startswith("/api/hub/v1/workers/") and path.endswith("/diagnosis"):
            from main_computer.worker_market_backend import stable_metrics, worker_diagnosis, WorkerProfile
            worker_id = path[len("/api/hub/v1/workers/"):-len("/diagnosis")]
            workers = self.server.worker_market_directory.list_workers()
            reports = self.server.worker_market_directory.list_reliability_reports()
            report = self.server.worker_market_directory.get_reliability(worker_id)
            stored = self.server.worker_market_directory.get_worker_profile(worker_id) or {}
            live_ids = {str(w.get("worker_id") or w.get("account_id") or "") for w in workers}
            diagnosis = worker_diagnosis(
                reliability_report=report,
                profile=WorkerProfile(dial=stored.get("discount_dial", 0.75),
                                      base_price=stored.get("base_price")),
                metrics=stable_metrics(reports, len(workers), request_times=getattr(self.server, "work_request_times", []), base_prices=[p["base_price"] for p in self.server.worker_market_directory.list_worker_profiles() if p.get("base_price") is not None]),
                live=worker_id in live_ids or bool(workers))
            self._send_json(200, {"ok": True, "worker_id": worker_id,
                                  "diagnosis": diagnosis,
                                  "hub_id": self.server.hub.hub_id})
            return
        if path.startswith("/api/hub/v1/workers/") and path.endswith("/reliability"):
            worker_id = path[len("/api/hub/v1/workers/"):-len("/reliability")]
            report = self.server.worker_market_directory.get_reliability(worker_id)
            self._send_json(200, {"ok": True, "worker_id": worker_id,
                                  "reliability": report,
                                  "hub_id": self.server.hub.hub_id})
            return
        if path.startswith("/api/hub/v1/work/sessions/") and path.endswith("/stream"):
            self._handle_work_session_stream(path)
            return
        if path == "/api/hub/v1/credits/wallet-funding/completion":
            self._send_json(200, self.server.credit_bridge_completion.status())
            return
        if path == "/api/hub/v1/credits/wallet-scope":
            directory=self.server.payout_ledger_directory
            self._send_json(200,{'ok':True,'cluster_id':directory.cluster_id,'chain_id':str(directory.topology.network.get('chain_id') or '')})
            return
        if path == "/api/hub/v1/credits/balance":
            query = parse_qs(urlparse(self.path).query)
            wallet = str(query.get("wallet_address", [""])[0] or "").strip()
            if not wallet:
                self._send_json(400, {"ok": False, "error": "wallet_address is required"})
                return
            try:
                wallet = normalize_evm_address(wallet, field_name="wallet_address")
                account_id = wallet_account_id(wallet)
            except ValueError as exc:
                self._send_json(400, {"ok": False, "error": str(exc)})
                return
            if not self._balance_read_authorized(wallet):
                self._send_json(403, {"ok": False, "error": "account_authorization_required"})
                return
            stored = self.server.payout_ledger_directory.get_account(account_id)
            if isinstance(stored, dict):
                account = dict(stored)
                if "available_credit_wei" not in account:
                    account["available_credit_wei"] = str(credit_decimal_text_to_wei(str(account.get("available_credits", "0"))))
                account.setdefault("wallet_address", wallet)
            else:
                account = {
                    "account_id": account_id, "wallet_address": wallet,
                    "owner_address": wallet, "available_credit_wei": "0",
                    "held_credit_wei": "0", "spent_credit_wei": "0",
                    "bridge_completed_credit_wei": "0",
                }
            available = int(account["available_credit_wei"])
            account["available_credits"] = credit_wei_to_whole_credits_floor(available)
            account["available_credits_display"] = credit_wei_to_decimal_text(available)
            self._send_json(200, {
                "ok": True, "wallet_address": wallet, "account_id": account_id,
                "account": account, "unit": "compute_credit",
                "funding_model": "hub_credit_bridge_escrow_wallet_v2",
            })
            return
        if path == "/api/hub/v1/credits/bridge-deposit":
            query = parse_qs(urlparse(self.path).query)
            fields = {name: str(query.get(name, [""])[0] or "").strip()
                      for name in ("chain_id", "contract_address", "deposit_id", "wallet_address")}
            try:
                evidence = read_stable_hub_bridge_deposit_provenance(
                    self.server.payout_ledger_directory, **fields,
                )
            except ValueError as exc:
                self._send_json(400, {"ok": False, "error": str(exc)})
                return
            self._send_json(200, evidence)
            return
        if path in ("/api/hub/v1/credits/charges", "/api/hub/v1/payout/status"):
            # Raw ledgers expose requester/payee correlation and routing slots.
            # No open administrative accounting API is part of this contract.
            self._send_json(403, {"ok": False, "error": "private_ledger_read_forbidden"})
            return
        if path == "/health":
            runtime = self.server.temporal_runtime
            ready = runtime is None or runtime.is_ready
            self._send_json(
                200 if ready else 503,
                {
                    "ok": ready,
                    "service": "main_computer.stable_hub",
                    "hub_id": self.server.hub.hub_id,
                    "cluster_id": self.server.topology.cluster_id,
                    "temporal": {
                        "configured": runtime is not None,
                        "ready": runtime.is_ready if runtime is not None else False,
                        "mode": "durable_lifecycle_observation_no_worker_reexecution",
                    },
                },
            )
            return
        if path == "/api/hub/v1/runtime-attestation":
            # Config proof must be tied to a fresh controller challenge. Never
            # disclose internal paths, namespaces, peer routes or RPC addresses.
            query = parse_qs(urlparse(self.path).query)
            nonce_values = query.get("nonce", [])
            if len(nonce_values) != 1 or not re.fullmatch(r"[0-9a-f]{32}", nonce_values[0]):
                self._send_json(400, {"ok": False, "error": "invalid_attestation_nonce"})
                return
            try:
                proof = stable_hub_runtime_attestation(
                    key_hex=os.environ.get(RUNTIME_ATTESTATION_ENV, ""),
                    nonce=nonce_values[0], hub_id=self.server.hub.hub_id,
                    network=self.server.topology.network,
                    storage=self.server.topology.storage,
                )
            except ValueError:
                self._send_json(503, {"ok": False, "error": "attestation_unavailable"})
                return
            self._send_json(200, {
                "ok": True, "schema": RUNTIME_ATTESTATION_SCHEMA,
                "hub_id": self.server.hub.hub_id,
                "nonce": nonce_values[0], "hmac_sha256": proof,
            })
            return
        if path == "/api/hub/v1/hub-identity":
            # Public identity is an explicit allowlist; never disclose FDB
            # cluster-file paths, namespaces, internal peer or RPC topology.
            identity = self.server.identity
            self._send_json(200, {
                **{key: identity[key] for key in (
                    "ok", "service", "hub_id", "hub_url", "cluster_id", "contract"
                ) if key in identity},
                "network": {key: identity.get("network", {}).get(key) for key in
                            ("chain_id", "network_key", "network_kind")},
            })
            return
        if path == "/api/hub/v1/topology":
            # The public discovery contract needs logical IDs and advertised
            # entry URLs, never private storage or network configuration.
            self._send_json(200, {
                "ok": True, "service": "main_computer.stable_hub",
                "hub_id": self.server.hub.hub_id,
                "topology": {
                    "kind": self.server.topology.kind,
                    "cluster_id": self.server.topology.cluster_id,
                    "entry_urls": list(self.server.topology.entry_urls),
                    "hubs": [{"hub_id": hub.hub_id,
                              "hub_url": hub.hub_url,
                              "public_url": hub.public_url}
                             for hub in self.server.topology.hubs],
                },
                "contract": stable_hub_contract(),
            })
            return
        self._send_json(
            404,
            {
                "ok": False,
                "error": "not_found",
                "path": path,
                "hub_id": self.server.hub.hub_id,
            },
        )


def create_stable_hub_server(
    *,
    topology: StableHubTopology,
    hub_id: str,
    bind_host: str | None = None,
    bind_port: int | None = None,
    multisession_key_store: StableHubMultiSessionKeyStore | None = None,
    worker_session_store: StableHubWorkerSessionStore | None = None,
    work_offer_timeout_seconds: float = 10.0,
    bridge_completion_service: Any | None = None,
) -> StableHubHTTPServer:
    hub = topology.hub_by_id(hub_id)
    default_host, default_port = _url_host_port(hub.hub_url)
    address = (bind_host or default_host, default_port if bind_port is None else bind_port)
    return StableHubHTTPServer(
        address,
        topology,
        hub,
        multisession_key_store=multisession_key_store,
        worker_session_store=worker_session_store,
        work_offer_timeout_seconds=work_offer_timeout_seconds,
        bridge_completion_service=bridge_completion_service,
    )


def _refresh_hub_control_topology(topology_path: str | Path, hub_id: str) -> None:
    """Materialize the accepted projection before loading the server topology.

    Coolify can launch the image's default CMD instead of the bootstrap shell.
    Only a Hub Control launch with an explicit environment projection is affected;
    ordinary file-based launches (including Mother and local labs) are unchanged.
    """
    encoded = os.environ.get("MAIN_COMPUTER_HUB_CONTROL_TOPOLOGY_B64")
    alias = os.environ.get("MCT")
    if encoded is None and alias is None:
        return
    path = Path(topology_path)
    configured_path = os.environ.get("MAIN_COMPUTER_HUB_CONTROL_TOPOLOGY_PATH", "")
    if (not configured_path or Path(configured_path).resolve() != path.resolve()
            or os.environ.get("MAIN_COMPUTER_HUB_CONTROL_HUB_ID") != hub_id):
        raise StableHubTopologyError("Hub Control topology path or Hub identity mismatch")
    try:
        if not encoded:
            raise ValueError("missing canonical projection")
        raw = base64.b64decode(encoded, validate=True)
        document = json.loads(raw.decode("utf-8"))
        if alias is not None and json.loads(base64.b64decode(alias, validate=True).decode("utf-8")) != document:
            raise ValueError("disagreeing projection")
    except (ValueError, UnicodeError) as exc:
        raise StableHubTopologyError("Invalid or disagreeing Hub Control topology projection") from exc
    if not isinstance(document, dict):
        raise StableHubTopologyError("Hub Control topology projection must be an object")
    projected = normalize_stable_hub_topology(document)
    node = projected.hub_by_id(hub_id)
    for key, actual in (
        ("NETWORK", projected.network.get("network_key")),
        ("CHAIN_ID", projected.network.get("chain_id")),
    ):
        expected = os.environ.get(f"MAIN_COMPUTER_HUB_CONTROL_{key}")
        if not expected or str(actual) != expected:
            raise StableHubTopologyError(f"Hub Control topology {key} mismatch")
    for key, actual in (
        ("NETWORK_KIND", projected.network.get("network_kind")),
        ("PUBLIC_URL", node.public_url),
        ("CHAIN_RPC_URL", projected.network.get("chain_rpc_url")),
        ("CLUSTER_FILE", projected.storage.get("cluster_file")),
        ("FDB_NAMESPACE", projected.storage.get("namespace")),
    ):
        expected = os.environ.get(f"MAIN_COMPUTER_HUB_CONTROL_{key}")
        if expected is not None and str(actual) != expected:
            raise StableHubTopologyError(f"Hub Control topology {key} mismatch")

    # Preserve an already-current file, and never expose a partially written
    # projection to readers. A failed replacement must prevent Hub startup.
    try:
        if path.read_bytes() == raw:
            return
    except FileNotFoundError:
        pass
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=f".{path.name}.", delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        except BaseException:
            stream.close()
            temporary.unlink(missing_ok=True)
            raise
    try:
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
    print("Stable Hub: refreshed Hub Control topology projection", flush=True)


def serve_stable_hub(
    *,
    topology_path: str | Path,
    hub_id: str,
    bind_host: str | None = None,
    bind_port: int | None = None,
) -> None:
    topology = load_stable_hub_topology(topology_path)
    server = create_stable_hub_server(
        topology=topology,
        hub_id=hub_id,
        bind_host=bind_host,
        bind_port=bind_port,
    )
    actual_host, actual_port = server.server_address
    identity = server.identity
    print(
        f"Stable Hub server: {identity['hub_id']} "
        f"{identity['hub_url']} listening on {actual_host}:{actual_port}",
        flush=True,
    )
    print(f"Stable Hub cluster: {identity['cluster_id']}", flush=True)
    print(
        "Stable Hub storage: "
        f"{identity['storage']['backend']} "
        f"{identity['storage']['cluster_file']} "
        f"namespace={identity['storage']['namespace']}",
        flush=True,
    )
    print("Stable Hub contract: multisession-wallet long-lived-msk-session", flush=True)
    try:
        server.serve_forever(poll_interval=0.2)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run one concrete stable Hub from a topology file.")
    parser.add_argument(
        "--topology",
        required=True,
        help="Path to a stable Hub topology JSON file.",
    )
    parser.add_argument(
        "--hub-id",
        required=True,
        help="Concrete hub_id from the topology to serve.",
    )
    parser.add_argument(
        "--bind-host",
        default=None,
        help="Override bind host for tests/dev. Defaults to the host in the concrete hub_url.",
    )
    parser.add_argument(
        "--bind-port",
        type=int,
        default=None,
        help="Override bind port for tests/dev. Defaults to the port in the concrete hub_url.",
    )
    parser.add_argument(
        "--print-identity",
        action="store_true",
        help="Print this Hub's resolved identity as JSON and exit.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        if args.print_identity:
            topology = load_stable_hub_topology(args.topology)
            identity = build_hub_identity(topology, args.hub_id)
            print(json.dumps(identity, indent=2, sort_keys=True))
            return 0
        _refresh_hub_control_topology(args.topology, args.hub_id)
        serve_stable_hub(
            topology_path=args.topology,
            hub_id=args.hub_id,
            bind_host=args.bind_host,
            bind_port=args.bind_port,
        )
        return 0
    except StableHubTopologyError as exc:
        print(f"stable Hub startup failed: {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"stable Hub startup failed: {exc}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
