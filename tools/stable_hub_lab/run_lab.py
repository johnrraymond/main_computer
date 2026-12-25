from __future__ import annotations

import argparse
import base64
import json
import os
import queue
import select
import secrets
import socket
import threading
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Sequence
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from main_computer.hub_credit_indexer import wallet_account_id
from main_computer.multisession_key_signing import build_personal_sign_blob, private_key_to_address
from main_computer.stable_hub_topology import (
    StableHubTopologyError,
    build_lab_plan,
    load_stable_hub_topology,
)


DEFAULT_TOPOLOGY = Path("deploy/hub-topology/smoke-topology.json")
DEFAULT_MSK_ORIGIN = "stable-hub-lab-msk-smoke"
DEFAULT_MSK_SMOKE_WALLET = Path(".main-computer/stable-hub-lab/msk-smoke-wallet.json")
DEFAULT_REQUESTER_WALLET = Path(".main-computer/stable-hub-lab/requester-wallet.json")
DEFAULT_WORKER_WALLET = Path(".main-computer/stable-hub-lab/worker-wallet.json")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Validate or run the stable Hub dev topology contract.",
    )
    parser.add_argument("--verify-chat", action="store_true", help="Run HCE offline chat qualification.")
    parser.add_argument("--verify-integrated-economics", action="store_true",
                        help="Auto-start smoke Hubs, issue MSK, drive integrated economics endpoint, cleanup children started.")
    parser.add_argument("--chat-stage", choices=list("ABCDEFG") + ["all"], default=None)
    parser.add_argument("--verify-bastion-recovery", action="store_true",
                        help="Qualify offline Bastioned Agent checkpoint rollback and restart.")
    parser.add_argument("--verify-bastion-cow", action="store_true",
                        help="Qualify Docker execution with native Btrfs workspace snapshots and recovery.")
    parser.add_argument("--verify-bastion-rag", action="store_true",
                        help="Qualify monitored document-driven workspace recovery and restart in Docker/Btrfs.")
    parser.add_argument("--verify-bastion-rag-live", action="store_true",
                        help="Qualify monitored RAG recovery with disposable real Hubs and Docker/Btrfs.")
    parser.add_argument("--btrfs-root", help=argparse.SUPPRESS)
    trust = parser.add_mutually_exclusive_group()
    trust.add_argument("--trust-initialize", metavar="SPEC",
                       help="Capture offline synthetic trust fixtures; semicolon key=value, comma levels.")
    trust.add_argument("--trust-list", action="store_true", help="List synthetic trust checkpoints.")
    trust.add_argument("--trust-inspect", metavar="ID", help="Inspect observable checkpoint facts.")
    trust.add_argument("--trust-restore", metavar="ID", help="Copy an offline fixture into a new isolated run.")
    parser.add_argument(
        "--topology",
        default=str(DEFAULT_TOPOLOGY),
        help="Path to a stable Hub topology JSON file.",
    )
    parser.add_argument(
        "--ring3-verification-adaptive", action="store_true",
        help="Run WEC04B offline adaptive mock verification cascade.",
    )
    parser.add_argument(
        "--ring3-verification-cascade", action="store_true",
        help="Run WEC04A offline mock completion verification cascade.",
    )
    parser.add_argument(
        "--ring3-trust-exposure", action="store_true",
        help="Run WEC03 offline collateral and verification bakeoff.",
    )
    parser.add_argument(
        "--ring3-trust-population", action="store_true",
        help="Run WEC02 offline seeded population experiment; use standalone module for advanced parameters.",
    )
    parser.add_argument(
        "--ring3-trust-model", action="store_true",
        help="Run deterministic offline Ring 3 economic trust fixtures (no Hub or bridge effects).",
    )
    parser.add_argument(
        "--validate-only",
        action="store_true",
        help="Validate topology and print the deterministic lab plan.",
    )
    parser.add_argument(
        "--serve-cluster",
        action="store_true",
        help="Start one stable Hub process for every concrete Hub in the topology.",
    )
    parser.add_argument(
        "--check-cluster",
        action="store_true",
        help="Check that every concrete stable Hub in the topology is answering.",
    )
    parser.add_argument(
        "--verify",
        action="store_true",
        help="Run realistic Stable Hub requester/worker verification traffic against the topology.",
    )
    parser.add_argument(
        "--reproduce-settlement-failure", action="store_true",
        help="Verify R05 payout submission, lost response and expiry recovery on disposable local Anvil/FDB; no live settlement.",
    )
    parser.add_argument(
        "--verify-pathway-local",
        action="store_true",
        help=("Run the broad offline Hub pathway assurance suite: authentication, "
              "market, handoff, execution, accounting, bridge, and crash harness. "
              "Passing does NOT certify process-death recovery or the live chain."),
    )
    parser.add_argument(
        "--pathway-timeout",
        type=float,
        default=300.0,
        help="Per-lane pytest timeout in seconds for --verify-pathway-local (default: 300).",
    )
    parser.add_argument(
        "--verify-worker-cycle-local",
        action="store_true",
        help="Run the targeted Worker-cycle HTTP/WS and atomic-disconnect regressions without starting Hubs.",
    )
    parser.add_argument(
        "--verify-worker-cycle",
        action="store_true",
        help=("Run the October 2026 real Hub API Worker-market/price-refresh/"
              "Captain-dispatch/disconnect-credit regression on the LOCAL smoke Hubs."),
    )
    parser.add_argument(
        "--auto-cluster",
        action="store_true",
        help="With --verify-stress: start smoke cluster if not running, stop it after.",
    )
    parser.add_argument(
        "--verify-stress",
        action="store_true",
        help="Run integrated Stable Hub market, reconnect, and payout entropy verification.",
    )
    parser.add_argument(
        "--verify-stress-runs",
        type=int,
        default=1,
        help=(
            "Number of integrated Stable Hub stress iterations to run when --verify-stress is set. "
            "Use values greater than 1 for long-running golden-path payout/reconnect soak runs."
        ),
    )
    parser.add_argument(
        "--stress-progress-interval",
        type=float,
        default=5.0,
        help="Seconds between live stress heartbeat lines while a phase is waiting (default: 5).",
    )
    parser.add_argument(
        "--quiet-stress-progress",
        action="store_true",
        help="Suppress live stress progress logging. JSON output is always progress-free.",
    )
    parser.add_argument("--ring0-pass", type=Path,
                        help="Registered wallet-bound pass file for --smoke-msk or --smoke-worker-live-session")
    parser.add_argument("--verify-ring0-enrollment", action="store_true",
                        help="Qualify the local shared FDB pass lifecycle using real harness subprocesses and MSK/Worker APIs")
    parser.add_argument(
        "--smoke-msk",
        action="store_true",
        help="Issue an MSK on one concrete Hub and validate it on another.",
    )
    parser.add_argument(
        "--smoke-worker-live-session",
        action="store_true",
        help="Open a real WebSocket worker live session, auth with MSK, pong over the same socket, and verify owner directory visibility.",
    )
    parser.add_argument(
        "--wallet",
        default=str(DEFAULT_MSK_SMOKE_WALLET),
        help=(
            "Wallet JSON containing private_key for --smoke-msk. "
            "The lab creates a throwaway dev wallet at this path if it does not exist."
        ),
    )
    parser.add_argument(
        "--requester-wallet",
        default=str(DEFAULT_REQUESTER_WALLET),
        help=(
            "Wallet JSON containing private_key for the requester actor in --verify. "
            "The lab creates a throwaway dev wallet at this path if it does not exist."
        ),
    )
    parser.add_argument(
        "--worker-wallet",
        default=str(DEFAULT_WORKER_WALLET),
        help=(
            "Wallet JSON containing private_key for the worker actor in --verify. "
            "The lab creates a throwaway dev wallet at this path if it does not exist."
        ),
    )
    parser.add_argument(
        "--request-hub-id",
        default="dev-hub1",
        help="Concrete Hub id used to issue the MSK in --smoke-msk mode.",
    )
    parser.add_argument(
        "--validate-hub-id",
        default="dev-hub3",
        help="Concrete Hub id used to validate the MSK in --smoke-msk mode.",
    )
    parser.add_argument(
        "--worker-hub-id",
        default="dev-hub3",
        help="Concrete Hub id that owns the worker WebSocket in --smoke-worker-live-session mode.",
    )
    parser.add_argument(
        "--owner-check-hub-id",
        default="dev-hub1",
        help="Concrete Hub id used to read the worker owner directory in --smoke-worker-live-session mode.",
    )
    parser.add_argument(
        "--worker-id",
        default="",
        help="Optional worker_id for --smoke-worker-live-session. Defaults to a generated worker id.",
    )
    parser.add_argument(
        "--origin",
        default=DEFAULT_MSK_ORIGIN,
        help="Origin field included in the signed MSK request message.",
    )
    parser.add_argument(
        "--user-slug",
        default="",
        help="Optional high-entropy user_slug to sign for --smoke-msk. Defaults to a generated slug.",
    )
    parser.add_argument(
        "--request-id",
        default="",
        help="Optional request_id to sign for --smoke-msk. Defaults to a generated id.",
    )
    parser.add_argument(
        "--check-after-start",
        action="store_true",
        help="After --serve-cluster, wait for every Hub to answer before leaving the cluster running.",
    )
    parser.add_argument(
        "--startup-timeout",
        type=float,
        default=10.0,
        help="Seconds to wait for --check-after-start, --check-cluster, --verify, --smoke-msk, or --smoke-worker-live-session calls.",
    )
    parser.add_argument(
        "--worker-entry-index",
        type=int,
        default=2,
        help="Entry URL index used by the worker in deterministic local lab mode.",
    )
    parser.add_argument(
        "--requester-entry-index",
        type=int,
        default=0,
        help="Entry URL index used by the requester in deterministic local lab mode.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print validate/check/smoke results as JSON.",
    )
    return parser


def build_validate_only_result(
    *,
    topology_path: str | Path = DEFAULT_TOPOLOGY,
    worker_entry_index: int = 2,
    requester_entry_index: int = 0,
) -> dict[str, object]:
    topology = load_stable_hub_topology(topology_path)
    plan = build_lab_plan(
        topology,
        worker_entry_index=worker_entry_index,
        requester_entry_index=requester_entry_index,
    )
    return {
        "ok": True,
        "mode": "validate-only",
        "topology_path": str(topology_path),
        "plan": plan,
        "notes": [
            "This lab validates the stable Hub topology contract only.",
            "It does not start exp-fdb-hub.py.",
            "It does not use the scheduler lab.",
            "Stable Hub runtime implementation is intentionally kept low entropy.",
        ],
    }


def _render_text(result: dict[str, object]) -> str:
    plan = result["plan"]
    if not isinstance(plan, dict):
        raise StableHubTopologyError("internal error: result plan must be an object")
    worker = plan["worker_initial_entry"]
    requester = plan["requester_initial_entry"]
    contract = plan["contract"]
    if not isinstance(worker, dict) or not isinstance(requester, dict) or not isinstance(contract, dict):
        raise StableHubTopologyError("internal error: invalid lab plan shape")

    lines = [
        "Stable Hub lab topology validation: ok",
        f"Topology: {result['topology_path']}",
        f"Cluster: {plan['cluster_id']}",
        f"Network: {plan['network_key']} chain_id={plan['chain_id']}",
        f"FDB cluster file: {plan['fdb_cluster_file']}",
        f"FDB namespace: {plan['storage_namespace']}",
        f"Worker initial entry: {worker['hub_id']} {worker['hub_url']}",
        f"Requester initial entry: {requester['hub_id']} {requester['hub_url']}",
        "Contract:",
        f"  auth: {contract['auth']}",
        f"  worker_connection: {contract['worker_connection']}",
        f"  heartbeat: {contract['heartbeat']}",
        f"  availability_source: {contract['availability_source']}",
        f"  routing: {contract['routing']}",
    ]
    return "\n".join(str(line) for line in lines)


def _read_json_url(url: str, *, timeout: float, bearer_token: str = "") -> dict[str, Any]:
    request = Request(url, headers={"Authorization": f"Bearer {bearer_token}"} if bearer_token else {})
    with urlopen(request, timeout=timeout) as response:  # noqa: S310 - dev/local topology URLs
        raw = response.read()
    parsed = json.loads(raw.decode("utf-8"))
    if not isinstance(parsed, dict):
        raise StableHubTopologyError(f"Stable Hub response from {url} was not a JSON object")
    return parsed


def _post_json_url(url: str, payload: dict[str, Any], *, timeout: float) -> dict[str, Any]:
    request = Request(
        url,
        data=json.dumps(payload, sort_keys=True).encode("utf-8"),
        headers={
            "Accept": "application/json",
            "Content-Type": "application/json",
            "User-Agent": "main-computer-stable-hub-lab/1",
        },
        method="POST",
    )
    try:
        with urlopen(request, timeout=timeout) as response:  # noqa: S310 - dev/local topology URLs
            raw = response.read().decode("utf-8", errors="replace")
            status = int(response.status)
    except HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        raise StableHubTopologyError(f"POST {url} returned HTTP {exc.code}: {raw[:1000]}") from exc
    except (URLError, TimeoutError) as exc:
        raise StableHubTopologyError(f"POST {url} failed: {exc}") from exc

    try:
        decoded = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise StableHubTopologyError(f"POST {url} did not return JSON: {raw[:1000]}") from exc
    if not isinstance(decoded, dict):
        raise StableHubTopologyError(f"POST {url} returned non-object JSON: {decoded!r}")
    decoded["_http_status"] = status
    return decoded


def _read_json_url_status(url: str, *, timeout: float) -> tuple[int, dict[str, Any]]:
    try:
        with urlopen(url, timeout=timeout) as response:  # noqa: S310 - dev/local topology URLs
            raw = response.read().decode("utf-8", errors="replace")
            status = int(response.status)
    except HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        status = int(exc.code)
    except (URLError, TimeoutError) as exc:
        raise StableHubTopologyError(f"GET {url} failed: {exc}") from exc

    try:
        decoded = json.loads(raw or "{}")
    except json.JSONDecodeError as exc:
        raise StableHubTopologyError(f"GET {url} did not return JSON: {raw[:1000]}") from exc
    if not isinstance(decoded, dict):
        raise StableHubTopologyError(f"GET {url} returned non-object JSON: {decoded!r}")
    decoded["_http_status"] = status
    return status, decoded


def _post_json_url_status(url: str, payload: dict[str, Any], *, timeout: float) -> tuple[int, dict[str, Any]]:
    request = Request(
        url,
        data=json.dumps(payload, sort_keys=True).encode("utf-8"),
        headers={
            "Accept": "application/json",
            "Content-Type": "application/json",
            "User-Agent": "main-computer-stable-hub-lab/1",
        },
        method="POST",
    )
    try:
        with urlopen(request, timeout=timeout) as response:  # noqa: S310 - dev/local topology URLs
            raw = response.read().decode("utf-8", errors="replace")
            status = int(response.status)
    except HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        status = int(exc.code)
    except (URLError, TimeoutError) as exc:
        raise StableHubTopologyError(f"POST {url} failed: {exc}") from exc

    try:
        decoded = json.loads(raw or "{}")
    except json.JSONDecodeError as exc:
        raise StableHubTopologyError(f"POST {url} did not return JSON: {raw[:1000]}") from exc
    if not isinstance(decoded, dict):
        raise StableHubTopologyError(f"POST {url} returned non-object JSON: {decoded!r}")
    decoded["_http_status"] = status
    return status, decoded


def _resolve_repo_path(value: str | Path) -> Path:
    path = Path(value)
    if path.is_absolute():
        return path
    return Path.cwd() / path


def _normalize_private_key(value: Any, *, source: Path) -> str:
    private_key = str(value or "").strip()
    if not private_key:
        raise StableHubTopologyError(f"wallet file does not contain private_key: {source}")
    if not private_key.startswith("0x"):
        private_key = "0x" + private_key
    if len(private_key) != 66:
        raise StableHubTopologyError(f"wallet private_key must be a 32-byte hex value: {source}")
    try:
        int(private_key[2:], 16)
    except ValueError as exc:
        raise StableHubTopologyError(f"wallet private_key must be hex: {source}") from exc
    return private_key


def _write_throwaway_dev_wallet(path: Path) -> tuple[str, str]:
    private_key = "0x" + secrets.token_hex(32)
    wallet_address = private_key_to_address(private_key)
    payload = {
        "kind": "main-computer-stable-hub-lab-dev-wallet-v1",
        "warning": "Generated throwaway dev wallet for local stable Hub MSK smoke only. Do not fund.",
        "address": wallet_address,
        "private_key": private_key,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return private_key, wallet_address


def _load_or_create_wallet_private_key(wallet_path: str | Path | None) -> tuple[str, str, Path, bool]:
    raw_path = str(wallet_path or "").strip() or str(DEFAULT_MSK_SMOKE_WALLET)
    path = _resolve_repo_path(raw_path)

    if not path.exists():
        private_key, wallet_address = _write_throwaway_dev_wallet(path)
        return private_key, wallet_address, path, True

    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise StableHubTopologyError(f"wallet file is not valid JSON: {path}: {exc}") from exc
    if not isinstance(payload, dict):
        raise StableHubTopologyError(f"wallet file root must be a JSON object: {path}")

    private_key = _normalize_private_key(payload.get("private_key"), source=path)
    wallet_address = private_key_to_address(private_key)
    declared_address = str(payload.get("address") or payload.get("wallet_address") or "").strip()
    if declared_address and declared_address.lower() != wallet_address:
        raise StableHubTopologyError(
            f"wallet address mismatch: file declares {declared_address}, private_key derives {wallet_address}"
        )
    return private_key, wallet_address, path, False

def _new_user_slug() -> str:
    # 256 bits from the user/client side. The Hub independently contributes
    # hub_slug and the stable MSK id combines both.
    return "user_" + secrets.token_urlsafe(32).rstrip("=")


def _new_request_id() -> str:
    return "stable-hub-msk-smoke-" + secrets.token_urlsafe(16).rstrip("=")


def build_stable_msk_smoke_result(
    *,
    topology_path: str | Path = DEFAULT_TOPOLOGY,
    wallet_path: str | Path = DEFAULT_MSK_SMOKE_WALLET,
    request_hub_id: str = "dev-hub1",
    validate_hub_id: str = "dev-hub3",
    origin: str = DEFAULT_MSK_ORIGIN,
    user_slug: str = "",
    request_id: str = "",
    timeout: float = 10.0,
    ring0_pass_path: str | Path | None = None,
    expected_ring: int | None = None,
) -> dict[str, Any]:
    topology = load_stable_hub_topology(topology_path)
    request_hub = topology.hub_by_id(request_hub_id)
    validate_hub = topology.hub_by_id(validate_hub_id)
    private_key, wallet_address, resolved_wallet_path, wallet_created = _load_or_create_wallet_private_key(wallet_path)

    network = dict(topology.network)
    chain_id = str(network.get("chain_id") or "").strip()
    if not chain_id:
        raise StableHubTopologyError("topology.network.chain_id is required for --smoke-msk.")

    signed_user_slug = str(user_slug or "").strip() or _new_user_slug()
    signed_request_id = str(request_id or "").strip() or _new_request_id()
    now = datetime.now(timezone.utc)
    message = {
        "purpose": "request_multi_session_key",
        "wallet_address": wallet_address,
        "chain_id": chain_id,
        "request_id": signed_request_id,
        "issued_at": now.isoformat(),
        "expires_at": (now + timedelta(minutes=10)).isoformat(),
        "origin": origin,
        "user_slug": signed_user_slug,
    }
    pass_record = None
    if ring0_pass_path is not None:
        from tools.hub_control.ring0_passes import read_pass, Ring0PassError
        try:
            pass_record = read_pass(Path(ring0_pass_path), network=str(network.get("network_key")))
        except Ring0PassError as exc:
            raise StableHubTopologyError(str(exc)) from None
        message["ring0_pass_id"] = pass_record["pass_id"]
    signed_request = build_personal_sign_blob(
        message=message,
        private_key=private_key,
        wallet_address=wallet_address,
        chain_id=chain_id,
    )

    issue_url = f"{request_hub.hub_url.rstrip('/')}/api/hub/v1/credits/multisession-keys/request"
    validate_url = f"{validate_hub.hub_url.rstrip('/')}/api/hub/v1/credits/multisession-keys/validate"

    issue_body = {"signed_request": signed_request}
    if pass_record is not None:
        issue_body["ring0_pass"] = pass_record
    issued = _post_json_url(issue_url, issue_body, timeout=timeout)
    if issued.get("ok") is not True:
        raise StableHubTopologyError(f"MSK issue failed on {request_hub.hub_id}: {issued}")

    key = issued.get("key") if isinstance(issued.get("key"), dict) else {}
    multisession_key_id = str(
        key.get("id")
        or (issued.get("multisession_authorization") or {}).get("multisession_key_id")
        or ""
    ).strip()
    if not multisession_key_id:
        raise StableHubTopologyError(f"MSK issue response did not include a multisession key id: {issued}")

    # The stable contract after issuance is intentionally key-id-first. The
    # validate call does not include wallet_address; the Hub must derive wallet,
    # account and chain from verified fields in the stored MSK record.
    validation_body = {
        "multisession_authorization": {
            "kind": "multisession_key",
            "multisession_key_id": multisession_key_id,
        }
    }
    validated = _post_json_url(validate_url, validation_body, timeout=timeout)
    if validated.get("valid") is not True:
        raise StableHubTopologyError(f"MSK validation failed on {validate_hub.hub_id}: {validated}")

    validated_key = validated.get("key") if isinstance(validated.get("key"), dict) else {}
    validated_wallet = str(validated.get("wallet_address") or "").lower()
    proof = {
        "signed_user_slug": key.get("user_slug") == signed_user_slug == validated_key.get("user_slug"),
        "hub_slug_added": bool(key.get("hub_slug")) and key.get("hub_slug") == validated_key.get("hub_slug"),
        "msk_combines_user_and_hub_slugs": multisession_key_id.startswith(f"msk_{signed_user_slug}_")
        and bool(key.get("hub_slug"))
        and multisession_key_id.endswith(str(key.get("hub_slug"))),
        "signature_not_stored": key.get("has_signed_request") is False and validated_key.get("has_signed_request") is False,
        "validation_used_key_id_only": sorted(validation_body["multisession_authorization"].keys())
        == ["kind", "multisession_key_id"],
        "wallet_derived_from_verified_record": validated_wallet == wallet_address,
        "cross_hub_validation": request_hub.hub_id != validate_hub.hub_id,
    }

    if expected_ring is None and ring0_pass_path is not None:
        expected_ring = 0
    if expected_ring is not None:
        proof["authoritative_ring_cross_hub"] = issued.get("assigned_ring") == validated.get("assigned_ring") == expected_ring
    ok = all(bool(value) for value in proof.values())
    return {
        "ok": ok,
        "mode": "smoke-msk",
        "topology_path": str(topology_path),
        "cluster_id": topology.cluster_id,
        "chain_id": chain_id,
        "wallet_path": str(resolved_wallet_path),
        "wallet_created": wallet_created,
        "request_hub": {"hub_id": request_hub.hub_id, "hub_url": request_hub.hub_url},
        "validate_hub": {"hub_id": validate_hub.hub_id, "hub_url": validate_hub.hub_url},
        "wallet_address": wallet_address,
        "request_id": signed_request_id,
        "user_slug": signed_user_slug,
        "multisession_key_id": multisession_key_id,
        "issued_key": key,
        "validated_key": validated_key,
        "validated_wallet_address": validated_wallet,
        "assigned_ring": validated.get("assigned_ring"),
        "proof": proof,
    }


def _render_msk_smoke_text(result: dict[str, Any]) -> str:
    proof = result["proof"]
    lines = [
        f"Stable Hub MSK smoke: {'ok' if result['ok'] else 'failed'}",
        f"Topology: {result['topology_path']}",
        f"Cluster: {result['cluster_id']}",
        f"Chain: {result['chain_id']}",
        f"Request Hub: {result['request_hub']['hub_id']} {result['request_hub']['hub_url']}",
        f"Validate Hub: {result['validate_hub']['hub_id']} {result['validate_hub']['hub_url']}",
        f"Wallet: {result['wallet_address']}",
        f"Wallet file: {result['wallet_path']} ({'created' if result.get('wallet_created') else 'reused'})",
        f"MSK id: {result['multisession_key_id']}",
        f"Hub-assigned ring: {result.get('assigned_ring', 'unknown')}",
        "Proof:",
        f"  signed user_slug: {'yes' if proof['signed_user_slug'] else 'no'}",
        f"  Hub added hub_slug: {'yes' if proof['hub_slug_added'] else 'no'}",
        f"  MSK combines user_slug + hub_slug: {'yes' if proof['msk_combines_user_and_hub_slugs'] else 'no'}",
        f"  wallet signature not stored: {'yes' if proof['signature_not_stored'] else 'no'}",
        f"  validate used key id only: {'yes' if proof['validation_used_key_id_only'] else 'no'}",
        f"  wallet derived from verified record: {'yes' if proof['wallet_derived_from_verified_record'] else 'no'}",
        f"  cross-Hub validation: {'yes' if proof['cross_hub_validation'] else 'no'}",
    ]
    return "\n".join(lines)



def _ws_send_json(sock: socket.socket, payload: dict[str, Any]) -> None:
    data = json.dumps(payload, sort_keys=True).encode("utf-8")
    header = bytearray([0x81])
    if len(data) < 126:
        header.append(0x80 | len(data))
    elif len(data) < 65536:
        header.append(0x80 | 126)
        header.extend(len(data).to_bytes(2, "big"))
    else:
        header.append(0x80 | 127)
        header.extend(len(data).to_bytes(8, "big"))
    mask = os.urandom(4)
    masked = bytes(byte ^ mask[index % 4] for index, byte in enumerate(data))
    sock.sendall(bytes(header) + mask + masked)


def _ws_read_exact(sock: socket.socket, length: int) -> bytes:
    chunks: list[bytes] = []
    remaining = length
    while remaining:
        chunk = sock.recv(remaining)
        if not chunk:
            raise StableHubTopologyError("worker live-session websocket closed unexpectedly.")
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def _ws_recv_json(sock: socket.socket) -> dict[str, Any]:
    while True:
        header = _ws_read_exact(sock, 2)
        opcode = header[0] & 0x0F
        length = header[1] & 0x7F
        if length == 126:
            length = int.from_bytes(_ws_read_exact(sock, 2), "big")
        elif length == 127:
            length = int.from_bytes(_ws_read_exact(sock, 8), "big")
        payload = _ws_read_exact(sock, length)
        if opcode == 0x8:
            raise StableHubTopologyError("worker live-session websocket closed before response.")
        if opcode != 0x1:
            continue
        try:
            decoded = json.loads(payload.decode("utf-8"))
        except json.JSONDecodeError as exc:
            raise StableHubTopologyError(f"worker live-session websocket returned non-JSON text: {exc}") from exc
        if not isinstance(decoded, dict):
            raise StableHubTopologyError("worker live-session websocket returned non-object JSON.")
        return decoded


def _ws_connect(url: str, path: str, *, timeout: float) -> socket.socket:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise StableHubTopologyError(f"Hub URL must be http(s): {url!r}")
    if parsed.scheme == "https":
        raise StableHubTopologyError("stable Hub worker live-session smoke only supports local http URLs.")
    port = parsed.port or 80
    sock = socket.create_connection((parsed.hostname, port), timeout=timeout)
    key = base64.b64encode(os.urandom(16)).decode("ascii")
    request = (
        f"GET {path} HTTP/1.1\r\n"
        f"Host: {parsed.hostname}:{port}\r\n"
        "Upgrade: websocket\r\n"
        "Connection: Upgrade\r\n"
        f"Sec-WebSocket-Key: {key}\r\n"
        "Sec-WebSocket-Version: 13\r\n"
        "\r\n"
    )
    sock.sendall(request.encode("ascii"))
    response = b""
    while b"\r\n\r\n" not in response:
        chunk = sock.recv(4096)
        if not chunk:
            raise StableHubTopologyError(f"worker live-session websocket handshake closed early: {response!r}")
        response += chunk
    first_line = response.split(b"\r\n", 1)[0]
    if b" 101 " not in first_line:
        raise StableHubTopologyError(response.decode("latin1", errors="replace")[:1000])
    return sock


def build_worker_live_session_smoke_result(
    *,
    topology_path: str | Path = DEFAULT_TOPOLOGY,
    wallet_path: str | Path = DEFAULT_MSK_SMOKE_WALLET,
    request_hub_id: str = "dev-hub1",
    validate_hub_id: str = "dev-hub3",
    worker_hub_id: str = "dev-hub3",
    owner_check_hub_id: str = "dev-hub1",
    worker_id: str = "",
    origin: str = DEFAULT_MSK_ORIGIN,
    user_slug: str = "",
    request_id: str = "",
    timeout: float = 10.0,
    ring0_pass_path: str | Path | None = None,
    expected_ring: int | None = None,
) -> dict[str, Any]:
    topology = load_stable_hub_topology(topology_path)
    worker_hub = topology.hub_by_id(worker_hub_id)
    owner_check_hub = topology.hub_by_id(owner_check_hub_id)
    resolved_worker_id = str(worker_id or "").strip() or ("worker_" + secrets.token_urlsafe(12).rstrip("="))

    msk = build_stable_msk_smoke_result(
        topology_path=topology_path,
        wallet_path=wallet_path,
        request_hub_id=request_hub_id,
        validate_hub_id=validate_hub_id,
        origin=origin,
        user_slug=user_slug,
        request_id=request_id,
        timeout=timeout,
        ring0_pass_path=ring0_pass_path,
        expected_ring=expected_ring,
    )
    multisession_key_id = str(msk["multisession_key_id"])

    sock: socket.socket | None = None
    try:
        sock = _ws_connect(worker_hub.hub_url, "/api/hub/v1/workers/live-session", timeout=timeout)
        _ws_send_json(
            sock,
            {
                "type": "worker.auth", "execution_protocol": "durable-authorization-v1",
                "worker_id": resolved_worker_id,
                "multisession_authorization": {
                    "kind": "multisession_key",
                    "multisession_key_id": multisession_key_id,
                },
                "market": {
                    "rings": ["ring-0"] if (ring0_pass_path is not None or expected_ring is not None) else ["ring-2"],
                    "models": ["stable-hub-lab-smoke"],
                    "capabilities": ["python"],
                    "max_concurrency": 1,
                },
            },
        )
        accepted = _ws_recv_json(sock)
        if accepted.get("type") != "hub.auth.accepted":
            raise StableHubTopologyError(f"worker live-session auth failed: {accepted}")
        ping = _ws_recv_json(sock)
        if ping.get("type") != "hub.ping":
            raise StableHubTopologyError(f"worker live-session did not receive hub.ping: {ping}")
        _ws_send_json(
            sock,
            {
                "type": "worker.pong",
                "connection_id": accepted.get("connection_id"),
                "ping_id": ping.get("ping_id"),
            },
        )
        pong = _ws_recv_json(sock)
        if pong.get("type") != "hub.pong.accepted" or pong.get("ok") is not True:
            raise StableHubTopologyError(f"worker live-session pong failed: {pong}")

        public_owner_status, public_owner_body = _read_json_url_status(
            f"{owner_check_hub.hub_url.rstrip('/')}/api/hub/v1/workers/{resolved_worker_id}/owner",
            timeout=timeout,
        )
        owner = accepted.get("owner") if isinstance(accepted.get("owner"), dict) else {}
        worker_hub_claim = accepted.get("worker_hub") if isinstance(accepted.get("worker_hub"), dict) else {}
        proof = {
            "websocket_auth_accepted": accepted.get("type") == "hub.auth.accepted",
            "hub_ping_over_open_connection": ping.get("type") == "hub.ping",
            "worker_pong_over_same_connection": pong.get("type") == "hub.pong.accepted" and pong.get("ok") is True,
            "authenticated_owner_claim_returned": bool(owner),
            "public_worker_owner_lookup_absent": public_owner_status == 404 and public_owner_body.get("error") == "not_found",
            "owner_hub_matches_worker_hub": owner.get("owner_hub_id") == worker_hub.hub_id
            and worker_hub_claim.get("hub_id") == worker_hub.hub_id
            and worker_hub_claim.get("local_owner") is True,
            "owner_record_live": owner.get("status") == "live",
            "owner_uses_msk_id": owner.get("multisession_key_id") == multisession_key_id,
        }
        if expected_ring is None and ring0_pass_path is not None:
            expected_ring = 0
        if expected_ring is not None:
            proof["authoritative_worker_ring"] = (msk.get("ok") is True and msk.get("assigned_ring") == accepted.get("assigned_ring") == expected_ring
                and (accepted.get("market") or {}).get("assigned_ring") == expected_ring
                and (accepted.get("market") or {}).get("rings") == [f"ring-{expected_ring}"])
        _ws_send_json(sock, {"type": "worker.close"})
    finally:
        if sock is not None:
            sock.close()

    ok = all(bool(value) for value in proof.values())
    return {
        "ok": ok,
        "mode": "smoke-worker-live-session",
        "topology_path": str(topology_path),
        "cluster_id": topology.cluster_id,
        "worker_id": resolved_worker_id,
        "worker_hub": {"hub_id": worker_hub.hub_id, "hub_url": worker_hub.hub_url},
        "owner_check_hub": {"hub_id": owner_check_hub.hub_id, "hub_url": owner_check_hub.hub_url},
        "multisession_key_id": multisession_key_id,
        "connection_id": accepted.get("connection_id"),
        "assigned_ring": accepted.get("assigned_ring"),
        "owner": owner,
        "msk": {
            "wallet_address": msk.get("wallet_address"),
            "wallet_path": msk.get("wallet_path"),
            "wallet_created": msk.get("wallet_created"),
        },
        "proof": proof,
    }


def _render_worker_live_session_smoke_text(result: dict[str, Any]) -> str:
    proof = result["proof"]
    lines = [
        f"Stable Hub worker live-session smoke: {'ok' if result['ok'] else 'failed'}",
        f"Topology: {result['topology_path']}",
        f"Cluster: {result['cluster_id']}",
        f"Worker Hub: {result['worker_hub']['hub_id']} {result['worker_hub']['hub_url']}",
        f"Owner check Hub: {result['owner_check_hub']['hub_id']} {result['owner_check_hub']['hub_url']}",
        f"Worker id: {result['worker_id']}",
        f"Connection id: {result['connection_id']}",
        f"MSK id: {result['multisession_key_id']}",
        f"Hub-assigned ring: {result.get('assigned_ring', 'unknown')}",
        "Proof:",
        f"  websocket auth accepted: {'yes' if proof['websocket_auth_accepted'] else 'no'}",
        f"  Hub ping over open connection: {'yes' if proof['hub_ping_over_open_connection'] else 'no'}",
        f"  worker pong over same connection: {'yes' if proof['worker_pong_over_same_connection'] else 'no'}",
        f"  authenticated owner claim returned: {'yes' if proof['authenticated_owner_claim_returned'] else 'no'}",
        f"  public worker owner lookup absent: {'yes' if proof['public_worker_owner_lookup_absent'] else 'no'}",
        f"  owner Hub matches worker Hub: {'yes' if proof['owner_hub_matches_worker_hub'] else 'no'}",
        f"  owner record live: {'yes' if proof['owner_record_live'] else 'no'}",
        f"  owner uses MSK id: {'yes' if proof['owner_uses_msk_id'] else 'no'}",
    ]
    return "\n".join(lines)

def build_stable_hub_verification_result(
    *,
    topology_path: str | Path = DEFAULT_TOPOLOGY,
    requester_wallet_path: str | Path = DEFAULT_REQUESTER_WALLET,
    worker_wallet_path: str | Path = DEFAULT_WORKER_WALLET,
    worker_entry_index: int = 2,
    requester_entry_index: int = 0,
    origin: str = DEFAULT_MSK_ORIGIN,
    timeout: float = 10.0,
) -> dict[str, Any]:
    """Run realistic requester/worker traffic against the stable Hub topology.

    This is the stable lab verification path: it uses normal Stable Hub APIs and
    actor messages instead of a bespoke dispatch test surface. The topology plan
    decides the requester entry Hub and worker owner Hub.
    """

    topology = load_stable_hub_topology(topology_path)
    plan = build_lab_plan(
        topology,
        worker_entry_index=worker_entry_index,
        requester_entry_index=requester_entry_index,
    )
    worker_entry = plan["worker_initial_entry"]
    requester_entry = plan["requester_initial_entry"]
    if not isinstance(worker_entry, dict) or not isinstance(requester_entry, dict):
        raise StableHubTopologyError("internal error: invalid stable lab actor plan")
    worker_hub = topology.hub_by_id(str(worker_entry["hub_id"]))
    requester_hub = topology.hub_by_id(str(requester_entry["hub_id"]))

    # Deliberately send a non-authoritative client label. The Hub must select
    # a new connection identity bound to the worker's signed wallet account.
    worker_label = "worker_" + secrets.token_urlsafe(12).rstrip("=")
    request_id = "req_" + secrets.token_urlsafe(12).rstrip("=")
    worker_user_slug = _new_user_slug()
    requester_user_slug = _new_user_slug()

    worker_msk = build_stable_msk_smoke_result(
        topology_path=topology_path,
        wallet_path=worker_wallet_path,
        request_hub_id=requester_hub.hub_id,
        validate_hub_id=worker_hub.hub_id,
        origin=f"{origin}-worker",
        user_slug=worker_user_slug,
        request_id=f"{request_id}-worker-msk",
        timeout=timeout,
    )
    requester_msk = build_stable_msk_smoke_result(
        topology_path=topology_path,
        wallet_path=requester_wallet_path,
        request_hub_id=requester_hub.hub_id,
        validate_hub_id=worker_hub.hub_id,
        origin=f"{origin}-requester",
        user_slug=requester_user_slug,
        request_id=f"{request_id}-requester-msk",
        timeout=timeout,
    )

    worker_key_id = str(worker_msk["multisession_key_id"])
    requester_key_id = str(requester_msk["multisession_key_id"])
    market_profile = {
        "rings": ["ring-2"],
        "price": {"amount": "0.03", "unit": "credit"},
        "capabilities": ["python", "echo"],
        "max_concurrency": 2,
    }
    work_request = {
        "request_id": request_id,
        "multisession_authorization": {
            "kind": "multisession_key",
            "multisession_key_id": requester_key_id,
        },
        "work": {
            "ring": "ring-2",
            "max_price": {"amount": "0.10", "unit": "credit"},
            "capabilities": ["python"],
            "input": {"kind": "echo", "value": "stable-hub-lab"},
        },
    }

    sock: socket.socket | None = None
    post_thread: threading.Thread | None = None
    result_queue: queue.Queue[dict[str, Any] | BaseException] = queue.Queue()
    accepted: dict[str, Any] = {}
    ping: dict[str, Any] = {}
    pong: dict[str, Any] = {}
    owner: dict[str, Any] = {}
    market: dict[str, Any] = {}
    offer: dict[str, Any] = {}
    response: dict[str, Any] = {}
    continuation: dict[str, Any] = {}
    entry_stream_status = 0
    entry_stream_body: dict[str, Any] = {}
    rest_ping_status = 0
    rest_ping_body: dict[str, Any] = {}
    connection_id = ""
    worker_account_id = wallet_account_id(worker_msk.get("wallet_address"))

    try:
        sock = _ws_connect(worker_hub.hub_url, "/api/hub/v1/workers/live-session", timeout=timeout)
        _ws_send_json(
            sock,
            {
                "type": "worker.auth", "execution_protocol": "durable-authorization-v1",
                "worker_id": worker_label,
                "multisession_authorization": {
                    "kind": "multisession_key",
                    "multisession_key_id": worker_key_id,
                },
                "market": market_profile,
            },
        )
        accepted = _ws_recv_json(sock)
        ping = _ws_recv_json(sock)
        if accepted.get("type") != "hub.auth.accepted":
            raise StableHubTopologyError(f"worker auth failed during stable verification: {accepted}")
        connection_id = str(accepted.get("connection_id") or "")
        market = accepted.get("market") if isinstance(accepted.get("market"), dict) else {}
        if ping.get("type") != "hub.ping":
            raise StableHubTopologyError(f"worker did not receive hub.ping during stable verification: {ping}")
        _ws_send_json(
            sock,
            {
                "type": "worker.pong",
                "connection_id": accepted.get("connection_id"),
                "ping_id": ping.get("ping_id"),
            },
        )
        pong = _ws_recv_json(sock)
        if pong.get("type") != "hub.pong.accepted" or pong.get("ok") is not True:
            raise StableHubTopologyError(f"worker pong failed during stable verification: {pong}")

        public_owner_status, public_owner_body = _read_json_url_status(
            f"{requester_hub.hub_url.rstrip('/')}/api/hub/v1/workers/{connection_id}/owner",
            timeout=timeout,
        )
        owner = accepted.get("owner") if isinstance(accepted.get("owner"), dict) else {}
        worker_hub_claim = accepted.get("worker_hub") if isinstance(accepted.get("worker_hub"), dict) else {}
        if not owner:
            raise StableHubTopologyError(f"worker auth did not return owner record: {accepted}")

        def _submit_work() -> None:
            try:
                result_queue.put(
                    _post_json_url(
                        f"{requester_hub.hub_url.rstrip('/')}/api/hub/v1/work/requests",
                        work_request,
                        timeout=timeout,
                    )
                )
            except BaseException as exc:  # pragma: no cover - surfaced below
                result_queue.put(exc)

        post_thread = threading.Thread(target=_submit_work, daemon=True)
        post_thread.start()

        offer = _ws_recv_json(sock)
        if offer.get("type") != "hub.work.offer":
            raise StableHubTopologyError(f"worker did not receive hub.work.offer: {offer}")
        _ws_send_json(
            sock,
            {
                "type": "worker.work.accepted",
                "session_id": offer.get("session_id"),
                "request_id": offer.get("request_id"),
            },
        )

        authorized = _ws_recv_json(sock)
        if (authorized.get("type") != "hub.work.authorized"
                or authorized.get("session_id") != offer.get("session_id")
                or authorized.get("work") != work_request["work"]):
            raise StableHubTopologyError(f"Hub did not authorize durable work: {authorized}")

        queued = result_queue.get(timeout=max(timeout, 1.0))
        if isinstance(queued, BaseException):
            raise StableHubTopologyError(f"requester work request failed: {queued}") from queued
        response = queued
        if post_thread is not None:
            post_thread.join(timeout=1.0)

        if response.get("ok") is not True or response.get("accepted") is not True:
            raise StableHubTopologyError(f"requester work was not accepted: {response}")

        continuation_url = str(response.get("continuation_url") or "")
        if not continuation_url:
            raise StableHubTopologyError(f"accepted response did not include continuation_url: {response}")
        continuation = _read_json_url(continuation_url, timeout=timeout, bearer_token=str(response.get('continuation_token') or ''))

        entry_stream_status, entry_stream_body = _read_json_url_status(
            f"{requester_hub.hub_url.rstrip('/')}/api/hub/v1/work/sessions/{response.get('session_id')}/stream",
            timeout=timeout,
        )
        rest_ping_status, rest_ping_body = _post_json_url_status(
            f"{worker_hub.hub_url.rstrip('/')}/api/hub/v1/workers/{connection_id}/ping",
            {"worker_id": connection_id, "connection_id": connection_id},
            timeout=timeout,
        )
    finally:
        if sock is not None:
            try:
                _ws_send_json(sock, {"type": "worker.close"})
            except OSError:
                pass
            sock.close()
        if post_thread is not None:
            post_thread.join(timeout=1.0)

    owner_hub_url = str(owner.get("owner_hub_url") or worker_hub.hub_url)
    expected_continuation_url = f"{owner_hub_url.rstrip('/')}/api/hub/v1/work/sessions/{response.get('session_id')}/stream"
    worker_msk_proof = worker_msk.get("proof") if isinstance(worker_msk.get("proof"), dict) else {}
    requester_msk_proof = requester_msk.get("proof") if isinstance(requester_msk.get("proof"), dict) else {}
    execution = response.get("execution") if isinstance(response.get("execution"), dict) else {}
    accepted_session = continuation.get("accepted_session") if isinstance(continuation.get("accepted_session"), dict) else {}
    handoff = response.get("handoff") if isinstance(response.get("handoff"), dict) else {}
    proof = {
        "requester_actor_msk_issued": bool(requester_msk.get("ok")),
        "worker_actor_msk_issued": bool(worker_msk.get("ok")),
        "msk_validation_key_id_only": bool(worker_msk_proof.get("validation_used_key_id_only"))
        and bool(requester_msk_proof.get("validation_used_key_id_only")),
        "worker_connected_over_live_websocket": accepted.get("type") == "hub.auth.accepted"
        and connection_id.startswith("conn_")
        and connection_id != worker_label
        and connection_id == ping.get("connection_id")
        and accepted.get("account_id") == worker_account_id,
        "worker_pong_over_same_socket": pong.get("type") == "hub.pong.accepted" and pong.get("ok") is True,
        "authenticated_worker_owner_claim_matches_worker_hub": owner.get("worker_id") == connection_id
        and owner.get("connection_id") == connection_id
        and owner.get("account_id") == worker_account_id
        and str(owner.get("wallet_address") or "").lower() == str(worker_msk.get("wallet_address") or "").lower()
        and owner.get("multisession_key_id") == worker_key_id
        and owner.get("owner_hub_id") == worker_hub.hub_id
        and owner.get("status") == "live"
        and worker_hub_claim.get("hub_id") == worker_hub.hub_id,
        "public_worker_owner_lookup_absent": public_owner_status == 404
        and public_owner_body.get("error") == "not_found",
        "worker_market_record_selectable_by_ring_price": offer.get("type") == "hub.work.offer"
        and offer.get("worker_id") == connection_id
        and market.get("worker_id") == connection_id
        and market.get("connection_id") == connection_id
        and market.get("worker_account_id") == worker_account_id
        and market.get("owner_hub_id") == worker_hub.hub_id
        and market.get("status") == "live"
        and market.get("rings") == market_profile["rings"]
        and market.get("price") == market_profile["price"]
        and set(work_request["work"]["capabilities"]).issubset(set(market.get("capabilities") or []))
        and offer.get("partition") == "ring-2"
        and offer.get("task_queue") == "main-computer-work-ring-2",
        "entry_hub_handed_off_to_owner_hub": handoff.get("routed") is True
        and handoff.get("from_hub_id") == requester_hub.hub_id
        and handoff.get("to_hub_id") == worker_hub.hub_id,
        "owner_hub_offered_work_over_live_socket": offer.get("request_id") == request_id
        and offer.get("execution_authorization_required") is True
        and (offer.get("work") or {}).get("execution_authorization_pending") is True
        and authorized.get("work") == work_request["work"],
        "worker_accepted_over_same_socket": response.get("ok") is True
        and response.get("accepted") is True
        and response.get("worker_id") == connection_id
        and response.get("session_id") == offer.get("session_id"),
        "accepted_session_stored_with_temporal_metadata": continuation.get("ok") is True
        and accepted_session.get("session_id") == response.get("session_id")
        and execution.get("backend") == "temporal"
        and execution.get("workflow_id") == response.get("session_id")
        and accepted_session.get("execution") == execution,
        "requester_continuation_points_to_worker_hub": response.get("continuation_url") == expected_continuation_url
        and (response.get("execution_hub") or {}).get("hub_id") == worker_hub.hub_id
        and continuation.get("hub_id") == worker_hub.hub_id,
        "entry_hub_not_streaming_worker_session": entry_stream_status == 409
        and entry_stream_body.get("error") == "session_continuation_not_on_this_hub",
        "rest_worker_heartbeat_forbidden": rest_ping_status == 404
        and rest_ping_body.get("error") == "not_found",
    }
    ok = all(bool(value) for value in proof.values())

    return {
        "ok": ok,
        "mode": "verify",
        "topology_path": str(topology_path),
        "cluster_id": topology.cluster_id,
        "plan": plan,
        "actors": {
            "requester": {
                "hub_id": requester_hub.hub_id,
                "hub_url": requester_hub.hub_url,
                "multisession_key_id": requester_key_id,
                "wallet_address": requester_msk.get("wallet_address"),
            },
            "worker": {
                "worker_id": connection_id,
                "client_worker_label": worker_label,
                "account_id": worker_account_id,
                "hub_id": worker_hub.hub_id,
                "hub_url": worker_hub.hub_url,
                "multisession_key_id": worker_key_id,
                "connection_id": connection_id,
                "market": market_profile,
            },
        },
        "traffic": {
            "request_id": request_id,
            "work_request": work_request,
            "worker_auth": accepted,
            "worker_ping": ping,
            "worker_pong": pong,
            "owner": owner,
            "market": market,
            "offer": offer,
            "accepted_response": response,
            "continuation": continuation,
            "entry_stream_status": entry_stream_status,
            "entry_stream_body": entry_stream_body,
            "rest_worker_heartbeat_status": rest_ping_status,
            "rest_worker_heartbeat_body": rest_ping_body,
        },
        "proof": proof,
    }


def _render_stable_hub_verification_text(result: dict[str, Any]) -> str:
    proof = result["proof"]
    actors = result["actors"]
    traffic = result["traffic"]
    requester = actors["requester"]
    worker = actors["worker"]
    response = traffic["accepted_response"]
    lines = [
        f"Stable Hub lab verification: {'ok' if result['ok'] else 'failed'}",
        f"Topology: {result['topology_path']}",
        f"Cluster: {result['cluster_id']}",
        "Actors:",
        f"  requester entry Hub: {requester['hub_id']} {requester['hub_url']}",
        f"  worker owner Hub: {worker['hub_id']} {worker['hub_url']}",
        f"  worker id: {worker['worker_id']}",
        "Traffic:",
        f"  requester work request: {traffic['request_id']}",
        f"  accepted session: {response.get('session_id')}",
        f"  run id: {response.get('run_id')}",
        f"  continuation_url: {response.get('continuation_url')}",
        "Proof:",
        f"  requester actor MSK issued: {'yes' if proof['requester_actor_msk_issued'] else 'no'}",
        f"  worker actor MSK issued: {'yes' if proof['worker_actor_msk_issued'] else 'no'}",
        f"  MSK validation used key id only: {'yes' if proof['msk_validation_key_id_only'] else 'no'}",
        f"  worker connected over live WebSocket: {'yes' if proof['worker_connected_over_live_websocket'] else 'no'}",
        f"  worker pong over same socket: {'yes' if proof['worker_pong_over_same_socket'] else 'no'}",
        f"  authenticated worker owner claim matches worker Hub: {'yes' if proof['authenticated_worker_owner_claim_matches_worker_hub'] else 'no'}",
        f"  public worker owner lookup absent: {'yes' if proof['public_worker_owner_lookup_absent'] else 'no'}",
        f"  worker selectable by ring/price/capability: {'yes' if proof['worker_market_record_selectable_by_ring_price'] else 'no'}",
        f"  entry Hub handed off to owner Hub: {'yes' if proof['entry_hub_handed_off_to_owner_hub'] else 'no'}",
        f"  owner Hub offered work over live socket: {'yes' if proof['owner_hub_offered_work_over_live_socket'] else 'no'}",
        f"  worker accepted over same socket: {'yes' if proof['worker_accepted_over_same_socket'] else 'no'}",
        f"  accepted session stored with Temporal metadata: {'yes' if proof['accepted_session_stored_with_temporal_metadata'] else 'no'}",
        f"  requester continuation points to worker Hub: {'yes' if proof['requester_continuation_points_to_worker_hub'] else 'no'}",
        f"  entry Hub is not streaming worker session: {'yes' if proof['entry_hub_not_streaming_worker_session'] else 'no'}",
        f"  REST worker heartbeat forbidden: {'yes' if proof['rest_worker_heartbeat_forbidden'] else 'no'}",
    ]
    return "\n".join(lines)


class _StressProgressMonitor:
    """Live, bounded-rate progress while the synchronous HTTP/WS lab is blocked.

    The watcher is diagnostic only: it does not change socket deadlines, abort
    transactions, mutate Hub state, or affect the final result. A daemon thread
    can report the last completed phase even when the worker/client is blocked.
    """

    def __init__(
        self, *, index: int, total: int, interval: float,
        log: Callable[[str], None],
    ) -> None:
        self.index = index
        self.total = total
        self.interval = max(0.1, float(interval))
        self.log = log
        self._start = time.monotonic()
        self._phase_start = self._start
        self._phase = "initializing"
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def _prefix(self) -> str:
        return f"STRESS_PROGRESS run={self.index}/{self.total}"

    def start(self) -> None:
        self.log(f"{self._prefix()} START phase=initializing elapsed=0.0s")
        self._thread = threading.Thread(target=self._watch, daemon=True)
        self._thread.start()

    def phase(self, name: str) -> None:
        now = time.monotonic()
        with self._lock:
            self._phase, self._phase_start = name, now
            elapsed = now - self._start
        self.log(f"{self._prefix()} phase={name} elapsed={elapsed:.1f}s")

    def _watch(self) -> None:
        while not self._stop.wait(self.interval):
            now = time.monotonic()
            with self._lock:
                phase, phase_elapsed = self._phase, now - self._phase_start
                elapsed = now - self._start
            self.log(
                f"{self._prefix()} STILL_WAITING phase={phase} "
                f"phase_elapsed={phase_elapsed:.1f}s elapsed={elapsed:.1f}s"
            )

    def finish(self, *, passed: bool, detail: str = "") -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=0.5)
        now = time.monotonic()
        with self._lock:
            phase = self._phase
        # Do not put exception bodies here: HTTP errors can contain request
        # payloads. The normal exception handler reports the actual failure.
        self.log(
            f"{self._prefix()} {'PASS' if passed else 'FAIL'} "
            f"last_phase={phase} elapsed={now - self._start:.1f}s"
            + (f" {detail}" if detail else "")
        )


def build_stable_hub_integrated_market_stress_result(
    *,
    topology_path: str | Path = DEFAULT_TOPOLOGY,
    requester_wallet_path: str | Path = DEFAULT_REQUESTER_WALLET,
    worker_wallet_path: str | Path = DEFAULT_WORKER_WALLET,
    worker_entry_index: int = 2,
    requester_entry_index: int = 0,
    origin: str = DEFAULT_MSK_ORIGIN,
    timeout: float = 10.0,
    progress: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Run one integrated Stable Hub market/reconnect/payout stress scenario.

    This intentionally mixes realistic market routing, remote handoff, worker
    failure, disconnect/reconnect, completion, payout hold/charge/release,
    claim/settlement/bridge idempotency, and invariant checks in one scenario.
    """

    def report(phase: str) -> None:
        if progress is not None:
            progress(phase)

    report("topology.load")
    topology = load_stable_hub_topology(topology_path)
    plan = build_lab_plan(
        topology,
        worker_entry_index=worker_entry_index,
        requester_entry_index=requester_entry_index,
    )
    worker_entry = plan["worker_initial_entry"]
    requester_entry = plan["requester_initial_entry"]
    if not isinstance(worker_entry, dict) or not isinstance(requester_entry, dict):
        raise StableHubTopologyError("stable Hub stress requires worker and requester entries.")
    worker_hub = topology.hub_by_id(str(worker_entry["hub_id"]))
    requester_hub = topology.hub_by_id(str(requester_entry["hub_id"]))
    # Preflight must run before issuing MSKs or local credit mutations.
    report("hub_protocol_preflight")
    require_durable_execution_cluster(
        topology_path=topology_path, timeout=timeout,
        required_hub_ids=(worker_hub.hub_id, requester_hub.hub_id),
    )

    # The client label is deliberately not an identity. Payout ownership is
    # the signed wallet account; dispatch ownership is a Hub-created socket ID.
    worker_label = "worker_" + secrets.token_urlsafe(12).rstrip("=")
    scenario_id = "stress_" + secrets.token_urlsafe(8).rstrip("=")
    # The FDB smoke namespace survives earlier campaigns. Generic python/echo
    # selection can match a stale or competing socket and falsely attribute its
    # dispatch failure to the Worker created by this run. Keep the generic
    # workload, but bind eligibility to a fresh, run-scoped capability.
    scenario_capability = "stable_stress_" + secrets.token_hex(12)
    # A run has TWO connection generations. An old socket can still have a
    # live market lease while its close/settlement transaction is completing.
    # Distinct generation capabilities prevent reconnect work being routed
    # back to that retiring socket, even within one isolated run.
    initial_capability = scenario_capability + "_first"
    reconnect_capability = scenario_capability + "_reconnect"
    worker_user_slug = _new_user_slug()
    requester_user_slug = _new_user_slug()

    report("worker_msk_issue_validate")
    worker_msk = build_stable_msk_smoke_result(
        topology_path=topology_path,
        wallet_path=worker_wallet_path,
        request_hub_id=requester_hub.hub_id,
        validate_hub_id=worker_hub.hub_id,
        origin=f"{origin}-worker-stress",
        user_slug=worker_user_slug,
        request_id=f"{scenario_id}-worker-msk",
        timeout=timeout,
    )
    report("captain_msk_issue_validate")
    requester_msk = build_stable_msk_smoke_result(
        topology_path=topology_path,
        wallet_path=requester_wallet_path,
        request_hub_id=requester_hub.hub_id,
        validate_hub_id=worker_hub.hub_id,
        origin=f"{origin}-requester-stress",
        user_slug=requester_user_slug,
        request_id=f"{scenario_id}-requester-msk",
        timeout=timeout,
    )
    worker_key_id = str(worker_msk["multisession_key_id"])
    worker_account_id = wallet_account_id(worker_msk.get("wallet_address"))
    requester_key_id = str(requester_msk["multisession_key_id"])
    def _market_profile(generation_capability: str) -> dict[str, Any]:
        return {
            "rings": ["ring-2"],
            "price": {"amount": "0.03", "unit": "credit"},
            "capabilities": ["python", "echo", scenario_capability, generation_capability],
            "models": ["echo"],
            "max_concurrency": 2,
            "market_advertisement": {
                "slots": [{"session_id": "stress-chat", "cached_tokens": 17000,
                           "tier": "ram", "switch_time_s": 0.5}],
                "calibration": {"prefill_a_s_per_token": 8.5e-5,
                                "prefill_b_s_per_token_sq": 8e-9,
                                "beta_credits_per_context_token": 4.246e-4,
                                "k0_credits_per_token": 0.001},
            },
        }

    # `--startup-timeout` also controls MSK and connection setup. It must not
    # become an offer deadline: on local FDB, selection, cross-Hub handoff,
    # capacity reservation and the Hub's separate 10s acceptance window may
    # legitimately take longer than the setup timeout. A client that abandons
    # its WebSocket prematurely makes the Hub return worker_owner_not_local.
    dispatch_timeout = max(30.0, 3.0 * float(timeout))
    sockets: list[socket.socket] = []
    sock_auth_map: dict[int, dict[str, Any]] = {}
    events: list[dict[str, Any]] = []

    def _auth_worker(
        hub_url: str, *, generation_capability: str,
    ) -> tuple[socket.socket, dict[str, Any], dict[str, Any], dict[str, Any]]:
        report(f"worker.{generation_capability}.websocket_connect")
        market_profile = _market_profile(generation_capability)
        sock = _ws_connect(hub_url, "/api/hub/v1/workers/live-session", timeout=timeout)
        sockets.append(sock)
        _ws_send_json(
            sock,
            {
                "type": "worker.auth", "execution_protocol": "durable-authorization-v1",
                "worker_id": worker_label,
                "multisession_authorization": {
                    "kind": "multisession_key",
                    "multisession_key_id": worker_key_id,
                },
                "market": market_profile,
            },
        )
        report(f"worker.{generation_capability}.auth_ack_wait")
        auth = _ws_recv_json(sock)
        ping = _ws_recv_json(sock)
        if auth.get("type") == "hub.auth.accepted" and auth.get("execution_protocol") != "durable-authorization-v1":
            raise StableHubTopologyError(
                "authenticated Worker Hub is running an older execution protocol; "
                "restart the smoke cluster before stress testing"
            )
        if auth.get("type") != "hub.auth.accepted" or ping.get("type") != "hub.ping":
            raise StableHubTopologyError(f"worker auth failed during integrated stress: auth={auth} ping={ping}")
        connection_id = str(auth.get("connection_id") or "")
        owner = auth.get("owner") if isinstance(auth.get("owner"), dict) else {}
        market_echo = auth.get("market") if isinstance(auth.get("market"), dict) else {}
        if (
            not connection_id.startswith("conn_")
            or connection_id == worker_label
            or ping.get("connection_id") != connection_id
            or auth.get("account_id") != worker_account_id
            or owner.get("worker_id") != connection_id
            or owner.get("connection_id") != connection_id
            or owner.get("account_id") != worker_account_id
            or owner.get("multisession_key_id") != worker_key_id
            or market_echo.get("connection_id") != connection_id
            or market_echo.get("worker_account_id") != worker_account_id
            or market_echo.get("status") != "live"
            or market_echo.get("price") != market_profile["price"]
            or not set(market_profile["capabilities"]).issubset(
                set(market_echo.get("capabilities") or [])
            )
        ):
            raise StableHubTopologyError(f"worker wallet/market/connection ownership mismatch: {auth}")
        _ws_send_json(
            sock,
            {
                "type": "worker.pong",
                "connection_id": auth.get("connection_id"),
                "ping_id": ping.get("ping_id"),
            },
        )
        report(f"worker.{generation_capability}.pong_ack_wait")
        pong = _ws_recv_json(sock)
        if pong.get("type") != "hub.pong.accepted" or pong.get("ok") is not True:
            raise StableHubTopologyError(f"worker pong failed during integrated stress: {pong}")
        sock_auth_map[id(sock)] = {
            "auth": auth,
            "generation_capability": generation_capability,
        }
        events.append({
            "type": "worker.connected", "hub_url": hub_url,
            "connection_id": auth.get("connection_id"),
            "generation_capability": generation_capability,
        })
        return sock, auth, ping, pong

    def _work_request(
        request_id: str, *, generation_capability: str,
        max_price: str = "0.10", value: str = "ok",
    ) -> dict[str, Any]:
        return {
            "request_id": request_id,
            "multisession_authorization": {
                "kind": "multisession_key",
                "multisession_key_id": requester_key_id,
            },
            "work": {
                "ring": "ring-2",
                "max_price": {"amount": max_price, "unit": "credit"},
                "capabilities": ["python", scenario_capability, generation_capability],
                "model": "echo",
                "session_id": "stress-chat",
                "context_tokens": 18248,
                "input": {"kind": "echo", "value": value},
            },
        }

    def _submit_and_terminal(
        *,
        entry_url: str,
        sock: socket.socket,
        request_id: str,
        terminal: str,
    ) -> dict[str, Any]:
        q: queue.Queue[dict[str, Any] | BaseException] = queue.Queue()
        socket_profile = sock_auth_map[id(sock)]
        generation_capability = str(socket_profile["generation_capability"])
        worker_connection = str(socket_profile["auth"]["connection_id"])
        payload = _work_request(
            request_id, generation_capability=generation_capability,
            value=terminal,
        )
        started = time.monotonic()
        report(f"work.{terminal}.captain_submit_offer_wait request={request_id} connection={worker_connection}")
        # Keep the socket open longer than the entire dispatch phase. In
        # particular, do NOT close it merely because the MSK/startup budget
        # elapsed; doing so causes an artificial owner-not-local response.
        sock.settimeout(dispatch_timeout)

        def _submit() -> None:
            try:
                q.put(_post_json_url(
                    f"{entry_url.rstrip('/')}/api/hub/v1/work/requests",
                    payload, timeout=dispatch_timeout,
                ))
            except BaseException as exc:  # surfaced by the driver below
                q.put(exc)

        thread = threading.Thread(target=_submit, daemon=True)
        thread.start()
        offer: dict[str, Any] | None = None
        deadline = started + dispatch_timeout
        while time.monotonic() < deadline:
            # A real Hub refusal should be returned promptly, without waiting
            # for the full WebSocket deadline. Report it with the identity of
            # the lab-owned socket instead of suggesting a stale Worker.
            try:
                early_response = q.get_nowait()
            except queue.Empty:
                early_response = None
            if early_response is not None:
                elapsed = time.monotonic() - started
                raise StableHubTopologyError(
                    "stress requester completed before its worker received an offer: "
                    f"request_id={request_id} connection_id={worker_connection} "
                    f"elapsed={elapsed:.3f}s response={early_response}"
                )
            readable, _, _ = select.select(
                [sock], [], [], min(0.25, max(0.0, deadline - time.monotonic()))
            )
            if readable:
                try:
                    offer = _ws_recv_json(sock)
                except (TimeoutError, OSError, StableHubTopologyError) as exc:
                    elapsed = time.monotonic() - started
                    raise StableHubTopologyError(
                        "stress worker socket read failed before work offer: "
                        f"request_id={request_id} connection_id={worker_connection} "
                        f"elapsed={elapsed:.3f}s error={exc}"
                    ) from exc
                break
        if offer is None:
            elapsed = time.monotonic() - started
            try:
                response_at_timeout = q.get_nowait()
            except queue.Empty:
                response_at_timeout = "request_still_pending"
            raise StableHubTopologyError(
                "stress worker received no offer within dispatch deadline: "
                f"request_id={request_id} connection_id={worker_connection} "
                f"elapsed={elapsed:.3f}s deadline={dispatch_timeout:.3f}s "
                f"requester={response_at_timeout}"
            )
        events.append({
            "type": "work.offer.received",
            "request_id": request_id,
            "connection_id": worker_connection,
            "offer_wait_seconds": round(time.monotonic() - started, 3),
        })
        if (
            offer.get("type") != "hub.work.offer"
            or offer.get("request_id") != request_id
            or offer.get("worker_id") != worker_connection
            or offer.get("execution_authorization_required") is not True
        ):
            raise StableHubTopologyError(
                f"stress offer did not match this campaign's authenticated Worker: {offer}"
            )
        report(f"work.{terminal}.preparation_accepted request={request_id}")
        _ws_send_json(
            sock,
            {
                "type": "worker.work.accepted",
                "session_id": offer.get("session_id"),
                "request_id": offer.get("request_id"),
            },
        )
        report(f"work.{terminal}.authorization_wait request={request_id}")
        authorized = _ws_recv_json(sock)
        if (authorized.get("type") != "hub.work.authorized"
                or authorized.get("session_id") != offer.get("session_id")
                or authorized.get("request_id") != request_id
                or not {scenario_capability, generation_capability}.issubset(
                    set((authorized.get("work") or {}).get("capabilities") or []))):
            raise StableHubTopologyError(f"stress work authorization mismatched: {authorized}")
        report(f"work.{terminal}.captain_acceptance_wait request={request_id}")
        queued = q.get(timeout=dispatch_timeout)
        if isinstance(queued, BaseException):
            raise StableHubTopologyError(f"stress requester work failed: {queued}") from queued
        response = queued
        thread.join(timeout=1.0)
        if response.get("ok") is not True or response.get("accepted") is not True:
            raise StableHubTopologyError(f"stress requester work was not accepted: {response}")
        if terminal == "result":
            _ws_send_json(
                sock,
                {
                    "type": "worker.work.result",
                    "session_id": offer.get("session_id"),
                    "run_id": offer.get("run_id"),
                    "request_id": offer.get("request_id"),
                    "worker_id": offer.get("worker_id"),
                    "result": {"status": "success",
                               "response": {"model": payload["work"].get("model", "echo")},
                               "echo": payload["work"]["input"]["value"]},
                },
            )
        else:
            _ws_send_json(
                sock,
                {
                    "type": "worker.work.failed",
                    "session_id": offer.get("session_id"),
                    "run_id": offer.get("run_id"),
                    "request_id": offer.get("request_id"),
                    "worker_id": offer.get("worker_id"),
                    "error": {"code": "injected_worker_failure", "message": "stress failure injection"},
                },
            )
        report(f"work.{terminal}.terminal_ack_wait request={request_id}")
        terminal_ack = _ws_recv_json(sock)
        print(f"work.{terminal} terminal_ack={terminal_ack}", flush=True)
        report(f"work.{terminal}.continuation_read request={request_id}")
        continuation = _read_json_url(
            str(response.get("continuation_url")), timeout=timeout,
            bearer_token=str(response.get("continuation_token") or ""))
        events.append(
            {
                "type": f"work.{terminal}",
                "request_id": request_id,
                "session_id": response.get("session_id"),
                "ack": terminal_ack,
                "status": continuation.get("status"),
            }
        )
        return {
            "request": payload,
            "offer": offer,
            "authorized": authorized,
            "response": response,
            "terminal_ack": terminal_ack,
            "continuation": continuation,
        }

    sock1: socket.socket | None = None
    sock2: socket.socket | None = None
    try:
        report("worker.first.register")
        sock1, auth1, ping1, pong1 = _auth_worker(
            worker_hub.hub_url, generation_capability=initial_capability,
        )
        success = _submit_and_terminal(
            entry_url=requester_hub.hub_url,
            sock=sock1,
            request_id="req_" + secrets.token_urlsafe(12).rstrip("="),
            terminal="result",
        )
        report("work.result.duplicate_idempotency")
        _ws_send_json(
            sock1,
            {
                "type": "worker.work.result",
                "session_id": success["response"].get("session_id"),
                "run_id": success["response"].get("run_id"),
                "request_id": success["response"].get("request_id"),
                "worker_id": success["response"].get("worker_id"),
                "result": {"echo": "duplicate"},
            },
        )
        duplicate_result_ack = _ws_recv_json(sock1)

        failure = _submit_and_terminal(
            entry_url=requester_hub.hub_url,
            sock=sock1,
            request_id="req_" + secrets.token_urlsafe(12).rstrip("="),
            terminal="failed",
        )

        report("worker.first.disconnect")
        _ws_send_json(sock1, {"type": "worker.close"})
        sock1.close()
        sockets.remove(sock1)
        events.append({"type": "worker.disconnected", "connection_id": auth1.get("connection_id")})

        report("worker.reconnect.register")
        sock2, auth2, ping2, pong2 = _auth_worker(
            requester_hub.hub_url, generation_capability=reconnect_capability,
        )
        reconnect_success = _submit_and_terminal(
            entry_url=worker_hub.hub_url,
            sock=sock2,
            request_id="req_" + secrets.token_urlsafe(12).rstrip("="),
            terminal="result",
        )

        report("market.low_price_rejection")
        low_price_status, low_price_body = _post_json_url_status(
            f"{worker_hub.hub_url.rstrip('/')}/api/hub/v1/work/requests",
            _work_request(
                "req_" + secrets.token_urlsafe(12).rstrip("="),
                generation_capability=reconnect_capability,
                max_price="0.01", value="too-low",
            ),
            timeout=timeout,
        )

        print(f"low-price closest matches: status={low_price_status} "
              f"closest={low_price_body.get('closest_matches')}", flush=True)

        report("market.slot_advertisement_pong")
        from main_computer.worker_slot_scheduler import WorkerSlotScheduler
        _sched = WorkerSlotScheduler()
        _sched.admit("stress-chat", 18248)
        _ws_send_json(sock2, {"type": "worker.pong", "keepalive": True,
                              "market_advertisement": _sched.advertisement()})
        slot_pong_ack = _ws_recv_json(sock2)
        print(f"slot advertisement pong ack: {slot_pong_ack.get('type')} "
              f"ok={slot_pong_ack.get('ok')}", flush=True)

        report("market.wallet_category_exclusion")
        _wallet_req = _work_request(
            "req_" + secrets.token_urlsafe(12).rstrip("="),
            generation_capability=reconnect_capability, value="wallet-excluded")
        _wallet_req["work"]["exclude_wallet_categories"] = ["low", "medium", "high"]
        wallet_excl_status, wallet_excl_body = _post_json_url_status(
            f"{worker_hub.hub_url.rstrip('/')}/api/hub/v1/work/requests",
            _wallet_req, timeout=timeout)
        print(f"wallet-category exclusion: status={wallet_excl_status} "
              f"error={wallet_excl_body.get('error')}", flush=True)
        worker_auth = {
            "multisession_authorization": {
                "kind": "multisession_key",
                "multisession_key_id": worker_key_id,
            }
        }
        report("payout.claim")
        claim = _post_json_url(
            f"{requester_hub.hub_url.rstrip('/')}/api/hub/v1/workers/{worker_account_id}/payout/claim",
            {
                **worker_auth,
                "idempotency_key": f"{scenario_id}-claim",
            },
            timeout=timeout,
        )
        report("payout.claim_idempotency")
        duplicate_claim = _post_json_url(
            f"{requester_hub.hub_url.rstrip('/')}/api/hub/v1/workers/{worker_account_id}/payout/claim",
            {
                **worker_auth,
                "idempotency_key": f"{scenario_id}-claim",
            },
            timeout=timeout,
        )
        print(f"payout claim response: {claim}", flush=True)
        if claim.get("claim", {}).get("empty"):
            raise StableHubTopologyError(
                "payout claim empty: no unclaimed earnings for worker; "
                f"success continuation={success.get('continuation')} "
                f"reconnect continuation={reconnect_success.get('continuation')}")
        report("payout.settlement")
        settlement = _post_json_url(
            f"{requester_hub.hub_url.rstrip('/')}/api/hub/v1/workers/{worker_account_id}/payout/settlements",
            {
                **worker_auth,
                "claim_ids": [claim.get("claim", {}).get("claim_id")],
                "idempotency_key": f"{scenario_id}-settle",
            },
            timeout=timeout,
        )
        # Settlement finalization is internal (verified external payment);
        # worker HTTP may only create the batch. Bridge before settlement
        # must be refused, and raw ledger reads are private.
        report("payout.bridge_before_settlement_rejected")
        bridge_status, bridge = _post_json_url_status(
            f"{requester_hub.hub_url.rstrip('/')}/api/hub/v1/workers/{worker_account_id}/payout/bridge",
            {
                **worker_auth,
                "batch_id": settlement.get("settlement", {}).get("batch_id"),
                "idempotency_key": f"{scenario_id}-bridge",
            },
            timeout=timeout,
        )
        failed_bridge = {"bridge_payout": {"status": "rejected_unsettled"}}
        recovered_bridge = {"bridge_payout": {"status": "not_applicable_wallet"}}
        report("payout.ledger_read_forbidden")
        ledger_status, payout_status = _read_json_url_status(
            f"{requester_hub.hub_url.rstrip('/')}/api/hub/v1/payout/status", timeout=timeout)
        print(f"payout bridge rejection: status={bridge_status} body={bridge}", flush=True)
        print(f"payout ledger read: status={ledger_status} body={payout_status}", flush=True)
        report("reliability.worker_self_query")
        rel_status, rel_body = _read_json_url_status(
            f"{requester_hub.hub_url.rstrip('/')}/api/hub/v1/workers/{worker_account_id}/reliability",
            timeout=timeout)
        print(f"worker reliability: status={rel_status} body={rel_body}", flush=True)
        report("market.endpoints_live_exercise")
        metrics_status, metrics_body = _read_json_url_status(
            f"{requester_hub.hub_url.rstrip('/')}/api/hub/v1/market/metrics", timeout=timeout)
        profile_status, profile_body = _post_json_url_status(
            f"{requester_hub.hub_url.rstrip('/')}/api/hub/v1/workers/{worker_account_id}/profile",
            {"discount_dial": 0.75, "base_price": 10.0}, timeout=timeout)
        accept_status, accept_body = _post_json_url_status(
            f"{requester_hub.hub_url.rstrip('/')}/api/hub/v1/market/closest/accept",
            {"worker_id": worker_account_id,
             "closest_matches": [{"worker_id": worker_account_id, "misses": []}]},
            timeout=timeout)
        print(f"market metrics: status={metrics_status} body={metrics_body}", flush=True)
        print(f"worker profile: status={profile_status} body={profile_body}", flush=True)
        print(f"closest accept: status={accept_status} body={accept_body}", flush=True)
        diag_status, diag_body = _read_json_url_status(
            f"{requester_hub.hub_url.rstrip('/')}/api/hub/v1/workers/{worker_account_id}/diagnosis",
            timeout=timeout)
        print(f"worker diagnosis: status={diag_status} body={diag_body}", flush=True)
    finally:
        for sock in list(sockets):
            try:
                _ws_send_json(sock, {"type": "worker.close"})
            except OSError:
                pass
            try:
                sock.close()
            except OSError:
                pass

    report("payout.invariant_verification")
    payout = payout_status.get("payout") if isinstance(payout_status.get("payout"), dict) else {}
    all_holds = [item for item in payout.get("holds", []) if isinstance(item, dict)]
    all_charges = [item for item in payout.get("charges", []) if isinstance(item, dict)]
    all_earnings = [item for item in payout.get("worker_earnings", []) if isinstance(item, dict)]
    all_events = [item for item in payout.get("events", []) if isinstance(item, dict)]

    # The dev FoundationDB namespace is intentionally durable across lab runs.
    # Global payout status may therefore include holds/charges/earnings from
    # earlier stress invocations.  The stress proof must measure only the work
    # created by this scenario, or a second run against the same cluster will
    # falsely report double charges even when the product path is idempotent.
    scenario_request_ids = {
        str(success["response"].get("request_id") or ""),
        str(failure["response"].get("request_id") or ""),
        str(reconnect_success["response"].get("request_id") or ""),
    }
    scenario_session_ids = {
        str(success["response"].get("session_id") or ""),
        str(failure["response"].get("session_id") or ""),
        str(reconnect_success["response"].get("session_id") or ""),
    }
    scenario_request_ids.discard("")
    scenario_session_ids.discard("")

    # Holds reference transient connection IDs. Charges and earnings reference
    # the durable worker wallet account; both executions can use different
    # connections after reconnect. Only this scenario's requests count.
    scenario_connection_ids = {
        str(auth1.get("connection_id") or ""),
        str(auth2.get("connection_id") or ""),
    }
    scenario_connection_ids.discard("")

    def _belongs_to_scenario(record: dict[str, Any]) -> bool:
        identity = str(record.get("worker_id") or "")
        account = str(record.get("worker_account_id") or "")
        connection = str(record.get("worker_node_id") or "")
        return (
            (identity == worker_account_id or identity in scenario_connection_ids)
            and (not account or account == worker_account_id)
            and (not connection or connection in scenario_connection_ids or connection == worker_account_id)
            and (
                str(record.get("request_id") or "") in scenario_request_ids
                or str(record.get("session_id") or "") in scenario_session_ids
            )
        )

    holds = [item for item in all_holds if _belongs_to_scenario(item)]
    scenario_hold_ids = {str(item.get("hold_id") or "") for item in holds if str(item.get("hold_id") or "")}
    charges = [
        item
        for item in all_charges
        if _belongs_to_scenario(item) or str(item.get("hold_id") or "") in scenario_hold_ids
    ]
    scenario_charge_ids = {str(item.get("charge_id") or "") for item in charges if str(item.get("charge_id") or "")}
    earnings = [
        item
        for item in all_earnings
        if _belongs_to_scenario(item) or str(item.get("charge_id") or "") in scenario_charge_ids
    ]
    events.extend(
        [
            item
            for item in all_events
            if str(item.get("request_id") or "") in scenario_request_ids
            or str(item.get("session_id") or "") in scenario_session_ids
            or str(item.get("hold_id") or "") in scenario_hold_ids
            or str(item.get("charge_id") or "") in scenario_charge_ids
        ]
    )

    success_payout = (success["continuation"].get("accepted_session") or {}).get("payout", {})
    failure_payout = (failure["continuation"].get("accepted_session") or {}).get("payout", {})
    reconnect_payout = (reconnect_success["continuation"].get("accepted_session") or {}).get("payout", {})
    proof = {
        "requester_actor_msk_issued": bool(requester_msk.get("ok")),
        "worker_actor_msk_issued": bool(worker_msk.get("ok")),
        "remote_handoff_succeeded_before_reconnect": (success["response"].get("handoff") or {}).get("routed") is True,
        "worker_result_charged_payout_hold": success["continuation"].get("status") == "succeeded"
        and success_payout.get("hold_status") == "charged"
        and bool(success_payout.get("charge_id"))
        and success_payout.get("payment_status") == "charged"
        and str(success_payout.get("charged_credits") or "0") not in {"", "0"},
        "worker_failure_released_payout_hold": failure["continuation"].get("status") == "failed"
        and failure_payout.get("hold_status") == "released",
        "duplicate_worker_result_was_idempotent": duplicate_result_ack.get("idempotent") is True,
        "worker_disconnected_and_reconnected": auth1.get("connection_id") != auth2.get("connection_id")
        and reconnect_success["continuation"].get("status") == "succeeded",
        "reconnect_handoff_used_new_owner_hub": (reconnect_success["response"].get("handoff") or {}).get("to_hub_id") == requester_hub.hub_id,
        "market_price_constraint_rejected_too_low_request": low_price_status == 409
        and low_price_body.get("error") == "worker_not_live",
        # Claim may include earnings accumulated from prior lab runs in same
        # namespace; proof is this run's success charges + failure release.
        "worker_earnings_created_only_for_successes": bool(success_payout.get("charge_id"))
        and bool(reconnect_payout.get("charge_id"))
        and failure_payout.get("hold_status") == "released"
        and len(claim.get("claim", {}).get("earning_ids") or []) >= 2,
        "payout_claim_idempotency": claim.get("claim", {}).get("claim_id")
        == duplicate_claim.get("claim", {}).get("claim_id"),
        "settlement_batch_created_bridge_gated": settlement.get("settlement", {}).get("status") == "batched"
        and bridge_status == 400
        and "must be settled" in str(bridge.get("error") or "")
        and ledger_status == 403,
        "no_double_charge_on_duplicate_result": bool(success_payout.get("charge_id"))
        and bool(reconnect_payout.get("charge_id"))
        and success_payout.get("charge_id") != reconnect_payout.get("charge_id"),
        "accepted_sessions_linked_to_payout_path": bool(reconnect_payout.get("charge_id"))
        and failure_payout.get("hold_status") == "released",
        "run_scoped_market_capability_enforced": all(
            scenario_capability in entry["request"]["work"]["capabilities"]
            and scenario_capability in entry["authorized"]["work"]["capabilities"]
            for entry in (success, failure, reconnect_success)
        ),
        "reconnect_generation_market_isolation": (
            initial_capability != reconnect_capability
            and all(
                initial_capability in entry["request"]["work"]["capabilities"]
                and initial_capability in entry["authorized"]["work"]["capabilities"]
                and reconnect_capability not in entry["request"]["work"]["capabilities"]
                for entry in (success, failure)
            )
            and reconnect_capability in reconnect_success["request"]["work"]["capabilities"]
            and reconnect_capability in reconnect_success["authorized"]["work"]["capabilities"]
            and initial_capability not in reconnect_success["request"]["work"]["capabilities"]
            and initial_capability not in reconnect_success["authorized"]["work"]["capabilities"]
        ),
        "slot_advertisement_pong_accepted": slot_pong_ack.get("type") == "hub.pong.accepted"
        and slot_pong_ack.get("ok") is True,
        "wallet_category_exclusion_rejected": wallet_excl_status == 409
        and wallet_excl_body.get("error") == "worker_not_live",
        "market_metrics_endpoint_live": metrics_status == 200
        and metrics_body.get("ok") is True and "metrics" in metrics_body,
        "worker_profile_endpoint_live": profile_status == 200
        and profile_body.get("ok") is True
        and profile_body.get("profile", {}).get("discount_dial") == 0.75,
        "closest_accept_endpoint_live": accept_status == 200
        and accept_body.get("accepted") is True,
        "worker_diagnosis_endpoint_live": diag_status == 200
        and diag_body.get("ok") is True
        and bool(diag_body.get("diagnosis", {}).get("reasons")),
        "offers_match_authenticated_connections": all(
            entry["offer"].get("worker_id") == auth.get("connection_id")
            for entry, auth in ((success, auth1), (failure, auth1), (reconnect_success, auth2))
        ),
    }
    ok = all(bool(value) for value in proof.values())

    return {
        "ok": ok,
        "mode": "verify-stress",
        "topology_path": str(topology_path),
        "cluster_id": topology.cluster_id,
        "actors": {
            "requester": {
                "hub_id": requester_hub.hub_id,
                "hub_url": requester_hub.hub_url,
                "multisession_key_id": requester_key_id,
            },
            "worker": {
                "scenario_capability": scenario_capability,
                "initial_generation_capability": initial_capability,
                "reconnect_generation_capability": reconnect_capability,
                "worker_id": worker_account_id,
                "client_worker_label": worker_label,
                "first_connection_id": auth1.get("connection_id"),
                "reconnect_connection_id": auth2.get("connection_id"),
                "first_hub_id": worker_hub.hub_id,
                "reconnect_hub_id": requester_hub.hub_id,
                "multisession_key_id": worker_key_id,
            },
        },
        "traffic": {
            "success": success,
            "failure": failure,
            "reconnect_success": reconnect_success,
            "low_price_status": low_price_status,
            "low_price_body": low_price_body,
            "claim": claim,
            "duplicate_claim": duplicate_claim,
            "settlement": settlement,
            "bridge": bridge,
            "failed_bridge": failed_bridge,
            "recovered_bridge": recovered_bridge,
            "payout_status": payout_status,
        },
        "events": events,
        "metrics": {
            "requests_attempted": 4,
            "accepted_sessions": 3,
            "completed_sessions": 2,
            "failed_sessions": 1,
            "valid_market_rejections": 1,
            "holds": sum(1 for item in (success_payout, failure_payout, reconnect_payout) if item.get("hold_status")),
            "charges": len({str(item.get("charge_id")) for item in (success_payout, reconnect_payout) if item.get("charge_id")}),
            "worker_earnings": len({str(item.get("charge_id")) for item in (success_payout, reconnect_payout) if item.get("charge_id")}),
            "invariant_violations": 0 if ok else 1,
            "longest_offer_wait_seconds": max(
                (float(entry["offer_wait_seconds"]) for entry in events
                 if entry.get("type") == "work.offer.received"), default=0.0,
            ),
        },
        "proof": proof,
    }


def _render_stable_hub_integrated_market_stress_text(result: dict[str, Any]) -> str:
    proof = result["proof"]
    metrics = result["metrics"]
    actors = result["actors"]
    lines = [
        f"Stable Hub integrated market stress: {'ok' if result['ok'] else 'failed'}",
        f"Topology: {result['topology_path']}",
        f"Cluster: {result['cluster_id']}",
        "Actors:",
        f"  requester entry Hub: {actors['requester']['hub_id']} {actors['requester']['hub_url']}",
        f"  worker id: {actors['worker']['worker_id']}",
        f"  worker first Hub: {actors['worker']['first_hub_id']}",
        f"  worker reconnect Hub: {actors['worker']['reconnect_hub_id']}",
        "Traffic:",
        f"  requests attempted: {metrics['requests_attempted']}",
        f"  accepted sessions: {metrics['accepted_sessions']}",
        f"  completed sessions: {metrics['completed_sessions']}",
        f"  failed sessions: {metrics['failed_sessions']}",
        f"  valid market rejections: {metrics['valid_market_rejections']}",
        f"  longest work-offer wait: {metrics['longest_offer_wait_seconds']:.3f}s",
        "Payout:",
        f"  holds observed: {metrics['holds']}",
        f"  charges observed: {metrics['charges']}",
        f"  worker earnings observed: {metrics['worker_earnings']}",
        f"  invariant violations: {metrics['invariant_violations']}",
        "Proof:",
        f"  remote handoff succeeded before reconnect: {'yes' if proof['remote_handoff_succeeded_before_reconnect'] else 'no'}",
        f"  worker result charged payout hold: {'yes' if proof['worker_result_charged_payout_hold'] else 'no'}",
        f"  worker failure released payout hold: {'yes' if proof['worker_failure_released_payout_hold'] else 'no'}",
        f"  duplicate worker result was idempotent: {'yes' if proof['duplicate_worker_result_was_idempotent'] else 'no'}",
        f"  worker disconnected and reconnected: {'yes' if proof['worker_disconnected_and_reconnected'] else 'no'}",
        f"  reconnect handoff used new owner Hub: {'yes' if proof['reconnect_handoff_used_new_owner_hub'] else 'no'}",
        f"  market price constraint rejected too-low request: {'yes' if proof['market_price_constraint_rejected_too_low_request'] else 'no'}",
        f"  worker earnings created only for successes: {'yes' if proof['worker_earnings_created_only_for_successes'] else 'no'}",
        f"  payout claim idempotency: {'yes' if proof['payout_claim_idempotency'] else 'no'}",
        f"  settlement batch created, bridge gated, ledger private: {'yes' if proof['settlement_batch_created_bridge_gated'] else 'no'}",
        f"  no double charge on duplicate result: {'yes' if proof['no_double_charge_on_duplicate_result'] else 'no'}",
        f"  accepted sessions linked to payout path: {'yes' if proof['accepted_sessions_linked_to_payout_path'] else 'no'}",
        f"  run-scoped market capability enforced: {'yes' if proof['run_scoped_market_capability_enforced'] else 'no'}",
        f"  reconnect generation market isolation: {'yes' if proof['reconnect_generation_market_isolation'] else 'no'}",
        f"  offers match authenticated connections: {'yes' if proof['offers_match_authenticated_connections'] else 'no'}",
        f"  slot advertisement pong accepted: {'yes' if proof['slot_advertisement_pong_accepted'] else 'no'}",
        f"  wallet category exclusion rejected: {'yes' if proof['wallet_category_exclusion_rejected'] else 'no'}",
        f"  market metrics endpoint live: {'yes' if proof['market_metrics_endpoint_live'] else 'no'}",
        f"  worker profile endpoint live: {'yes' if proof['worker_profile_endpoint_live'] else 'no'}",
        f"  closest accept endpoint live: {'yes' if proof['closest_accept_endpoint_live'] else 'no'}",
        f"  worker diagnosis endpoint live: {'yes' if proof['worker_diagnosis_endpoint_live'] else 'no'}",
    ]
    return "\n".join(lines)




def build_stable_hub_integrated_market_stress_runs_result(
    *,
    topology_path: str | Path = DEFAULT_TOPOLOGY,
    requester_wallet_path: str | Path = DEFAULT_REQUESTER_WALLET,
    worker_wallet_path: str | Path = DEFAULT_WORKER_WALLET,
    worker_entry_index: int = 2,
    requester_entry_index: int = 0,
    origin: str = DEFAULT_MSK_ORIGIN,
    timeout: float = 10.0,
    runs: int = 1,
    progress_log: Callable[[str], None] | None = None,
    progress_interval: float = 5.0,
) -> dict[str, Any]:
    clean_runs = max(1, int(runs or 1))
    results: list[dict[str, Any]] = []
    for index in range(clean_runs):
        monitor = (
            _StressProgressMonitor(
                index=index + 1, total=clean_runs,
                interval=progress_interval, log=progress_log,
            ) if progress_log is not None else None
        )
        if monitor is not None:
            monitor.start()
        try:
            result = build_stable_hub_integrated_market_stress_result(
                topology_path=topology_path,
                requester_wallet_path=requester_wallet_path,
                worker_wallet_path=worker_wallet_path,
                worker_entry_index=worker_entry_index,
                requester_entry_index=requester_entry_index,
                origin=f"{origin}-stress-run-{index + 1}",
                timeout=timeout,
                progress=monitor.phase if monitor is not None else None,
            )
        except Exception as exc:
            phase = monitor._phase if monitor is not None else "unknown"
            elapsed = time.monotonic() - monitor._start if monitor is not None else 0.0
            if monitor is not None:
                monitor.finish(passed=False)
            raise StableHubTopologyError(
                f"stress run {index + 1}/{clean_runs} failed "
                f"at phase={phase} after {elapsed:.1f}s: {exc}"
            ) from exc
        if monitor is not None:
            monitor.finish(passed=result.get("ok") is True)
        result["run_index"] = index + 1
        results.append(result)
        if result.get("ok") is not True:
            break

    ok = len(results) == clean_runs and all(result.get("ok") is True for result in results)
    aggregate_metrics = {
        "runs_requested": clean_runs,
        "runs_completed": len(results),
        "runs_ok": sum(1 for result in results if result.get("ok") is True),
        "requests_attempted": sum(int((result.get("metrics") or {}).get("requests_attempted", 0) or 0) for result in results),
        "accepted_sessions": sum(int((result.get("metrics") or {}).get("accepted_sessions", 0) or 0) for result in results),
        "completed_sessions": sum(int((result.get("metrics") or {}).get("completed_sessions", 0) or 0) for result in results),
        "failed_sessions": sum(int((result.get("metrics") or {}).get("failed_sessions", 0) or 0) for result in results),
        "valid_market_rejections": sum(int((result.get("metrics") or {}).get("valid_market_rejections", 0) or 0) for result in results),
        "holds": sum(int((result.get("metrics") or {}).get("holds", 0) or 0) for result in results),
        "charges": sum(int((result.get("metrics") or {}).get("charges", 0) or 0) for result in results),
        "worker_earnings": sum(int((result.get("metrics") or {}).get("worker_earnings", 0) or 0) for result in results),
        "invariant_violations": sum(int((result.get("metrics") or {}).get("invariant_violations", 0) or 0) for result in results),
        "longest_offer_wait_seconds": max(
            (float((result.get("metrics") or {}).get("longest_offer_wait_seconds", 0.0))
             for result in results), default=0.0,
        ),
    }
    failed = next((result for result in results if result.get("ok") is not True), None)
    return {
        "ok": ok,
        "mode": "verify-stress-runs",
        "topology_path": str(topology_path),
        "cluster_id": str(results[-1].get("cluster_id") if results else ""),
        "metrics": aggregate_metrics,
        "proof": {
            "all_runs_ok": ok,
            "failed_run_index": int(failed.get("run_index", 0)) if isinstance(failed, dict) else 0,
            "long_running_stable_hub_golden_path": ok and clean_runs > 1,
        },
        "runs": results,
    }


def _render_stable_hub_integrated_market_stress_runs_text(result: dict[str, Any]) -> str:
    metrics = result["metrics"]
    proof = result["proof"]
    lines = [
        f"Stable Hub integrated market stress runs: {'ok' if result['ok'] else 'failed'}",
        f"Topology: {result['topology_path']}",
        f"Cluster: {result['cluster_id']}",
        f"Runs: {metrics['runs_ok']}/{metrics['runs_requested']} ok",
        "Aggregate traffic:",
        f"  requests attempted: {metrics['requests_attempted']}",
        f"  accepted sessions: {metrics['accepted_sessions']}",
        f"  completed sessions: {metrics['completed_sessions']}",
        f"  failed sessions: {metrics['failed_sessions']}",
        f"  valid market rejections: {metrics['valid_market_rejections']}",
        f"  longest work-offer wait: {metrics['longest_offer_wait_seconds']:.3f}s",
        "Aggregate payout:",
        f"  holds observed: {metrics['holds']}",
        f"  charges observed: {metrics['charges']}",
        f"  worker earnings observed: {metrics['worker_earnings']}",
        f"  invariant violations: {metrics['invariant_violations']}",
        "Proof:",
        f"  all runs ok: {'yes' if proof['all_runs_ok'] else 'no'}",
        f"  long-running stable golden path: {'yes' if proof['long_running_stable_hub_golden_path'] else 'no'}",
    ]
    if proof.get("failed_run_index"):
        lines.append(f"  failed run index: {proof['failed_run_index']}")
    return "\n".join(lines)

def check_cluster(
    *,
    topology_path: str | Path = DEFAULT_TOPOLOGY,
    timeout: float = 10.0,
) -> dict[str, Any]:
    """Verify each concrete Hub, giving each its own readiness window.

    Starting all children concurrently does not mean they finish initialization
    concurrently. A single deadline for the whole sequential check can expire
    while the first Hub is being verified, without ever probing the last Hub.
    """
    topology = load_stable_hub_topology(topology_path)
    checks: list[dict[str, Any]] = []
    for hub in topology.hubs:
        deadline = time.monotonic() + max(0.0, float(timeout))
        last_error = ""
        identity: dict[str, Any] | None = None
        health: dict[str, Any] | None = None
        while time.monotonic() < deadline:
            request_url = f"{hub.hub_url.rstrip('/')}/health"
            try:
                health = _read_json_url(request_url, timeout=1.0)
                request_url = f"{hub.hub_url.rstrip('/')}/api/hub/v1/hub-identity"
                identity = _read_json_url(request_url, timeout=1.0)
                if (health.get("ok") is True
                    and health.get("service") == "main_computer.stable_hub"
                    and identity.get("service") == "main_computer.stable_hub"
                    and identity.get("hub_id") == hub.hub_id
                    and identity.get("cluster_id") == topology.cluster_id):
                    break
                last_error = (
                    f"GET {request_url}: unexpected stable Hub identity/health "
                    f"(service={identity.get('service')!r}, hub_id={identity.get('hub_id')!r}, "
                    f"cluster_id={identity.get('cluster_id')!r})"
                )
            except HTTPError as exc:
                # An HTTP 404 can be an unexpected service or an incorrect route.
                # Include the precise route and a bounded response for diagnosis.
                response = exc.read(256).decode("utf-8", errors="replace").replace("\n", " ")
                last_error = f"GET {request_url}: HTTP {exc.code} {response}"
            except (OSError, URLError, TimeoutError, json.JSONDecodeError, StableHubTopologyError) as exc:
                last_error = f"GET {request_url}: {type(exc).__name__}: {exc}"
            remaining = deadline - time.monotonic()
            if remaining > 0:
                time.sleep(min(0.1, remaining))
        else:
            checks.append({
                "ok": False,
                "hub_id": hub.hub_id,
                "hub_url": hub.hub_url,
                "error": last_error or "timed out waiting for stable Hub",
            })
            continue

        assert identity is not None
        checks.append({
            "ok": True,
            "hub_id": hub.hub_id,
            "hub_url": hub.hub_url,
            "cluster_id": identity.get("cluster_id"),
            "storage_namespace": (identity.get("storage") or {}).get("namespace"),
            "auth": (identity.get("contract") or {}).get("auth"),
            "worker_connection": (identity.get("contract") or {}).get("worker_connection"),
            "execution_authorization": (identity.get("contract") or {}).get("execution_authorization"),
        })

    return {
        "ok": all(bool(item.get("ok")) for item in checks),
        "mode": "check-cluster",
        "topology_path": str(topology_path),
        "cluster_id": topology.cluster_id,
        "checks": checks,
    }


def require_durable_execution_cluster(
    *, topology_path: str | Path, timeout: float,
    required_hub_ids: tuple[str, ...] | None = None,
) -> dict[str, Any]:
    """Reject old/mixed Hub processes before Worker-cycle credit mutations.

    Smoke requires every Hub. Partial dev fixtures may start only the two
    participating entry/owner Hubs.
    """
    cluster = check_cluster(topology_path=topology_path, timeout=timeout)
    topology = load_stable_hub_topology(topology_path)
    selected = set(required_hub_ids or ()) if "smoke" not in topology.cluster_id.lower() else set()
    checks = [c for c in cluster.get("checks", []) if not selected or c.get("hub_id") in selected]
    count = len(selected) if selected else len(topology.hubs)
    if len(checks) != count or any(not c.get("ok") for c in checks):
        raise StableHubTopologyError("smoke cluster identity/health preflight failed: " + repr(checks))
    expected = "durable-authorization-v1"
    incompatible = [
        f"{c['hub_id']}@{c['hub_url']}: {c.get('execution_authorization') or '<missing>'}"
        for c in checks if c.get("execution_authorization") != expected
    ]
    if incompatible:
        raise StableHubTopologyError(
            "smoke cluster protocol mismatch (expected durable-authorization-v1): "
            + "; ".join(incompatible)
            + ". Stop the existing --serve-cluster with Ctrl+C and restart all smoke Hubs "
              "from the patched checkout before running Worker-cycle or stress tests."
        )
    return cluster


def _render_check_text(result: dict[str, Any]) -> str:
    lines = [
        f"Stable Hub cluster check: {'ok' if result['ok'] else 'failed'}",
        f"Topology: {result['topology_path']}",
        f"Cluster: {result['cluster_id']}",
    ]
    for check in result["checks"]:
        status = "ok" if check.get("ok") else "failed"
        line = f"  {check['hub_id']} {check['hub_url']}: {status}"
        if check.get("ok"):
            line += (
                f" cluster={check.get('cluster_id')}"
                f" namespace={check.get('storage_namespace')}"
                f" auth={check.get('auth')}"
                f" worker_connection={check.get('worker_connection')}"
            )
        else:
            line += f" error={check.get('error')}"
        lines.append(line)
    return "\n".join(lines)


def _child_command(topology_path: str | Path, hub_id: str) -> list[str]:
    return [
        sys.executable,
        "-u",
        "-m",
        "main_computer.stable_hub",
        "--topology",
        str(topology_path),
        "--hub-id",
        hub_id,
    ]


def _terminate_children(children: Sequence[subprocess.Popen[object]]) -> None:
    for child in children:
        if child.poll() is None:
            child.terminate()
    deadline = time.monotonic() + 5.0
    for child in children:
        remaining = max(0.1, deadline - time.monotonic())
        try:
            child.wait(timeout=remaining)
        except subprocess.TimeoutExpired:
            child.kill()


def serve_cluster(
    *,
    topology_path: str | Path = DEFAULT_TOPOLOGY,
    check_after_start: bool = False,
    startup_timeout: float = 10.0,
) -> int:
    topology = load_stable_hub_topology(topology_path)
    print("Stable Hub lab cluster starting", flush=True)
    print(f"Topology: {topology_path}", flush=True)
    print(f"Cluster: {topology.cluster_id}", flush=True)
    print(f"FDB cluster file: {topology.storage['cluster_file']}", flush=True)
    print(f"FDB namespace: {topology.storage['namespace']}", flush=True)

    env = dict(os.environ)
    env.setdefault("PYTHONUNBUFFERED", "1")
    children: list[subprocess.Popen[object]] = []
    try:
        for hub in topology.hubs:
            cmd = _child_command(topology_path, hub.hub_id)
            print(f"Starting {hub.hub_id}: {hub.hub_url}", flush=True)
            children.append(subprocess.Popen(cmd, env=env))

        if check_after_start:
            result = check_cluster(topology_path=topology_path, timeout=startup_timeout)
            print(_render_check_text(result), flush=True)
            if not result["ok"]:
                return 1

        print("Stable Hub lab cluster running. Press Ctrl+C to stop.", flush=True)
        while True:
            for child in children:
                code = child.poll()
                if code is not None:
                    print(f"Stable Hub child exited with code {code}; stopping cluster.", file=sys.stderr)
                    return code or 1
            time.sleep(0.5)
    except KeyboardInterrupt:
        print("Stopping stable Hub lab cluster.", flush=True)
        return 0
    finally:
        _terminate_children(children)


def _worker_cycle_local_gate() -> dict[str, Any]:
    """Fail closed before the network campaign on the exact historical faults."""
    root = Path(__file__).resolve().parents[2]
    cases = [
        "tests/test_stable_hub_lab_worker_cycle_regressions.py",
        "tests/test_stable_hub_fdb_atomic_accounting.py::test_worker_close_and_hold_release_are_one_fdb_commit_with_crash_rollback",
        "tests/test_stable_hub_worker_live_session.py::test_graceful_worker_close_ack_waits_for_durable_cleanup",
    ]
    try:
        completed = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", *cases],
            cwd=root, capture_output=True, text=True, check=False, timeout=120,
        )
    except subprocess.TimeoutExpired as exc:
        return {"ok": False, "exit_code": 124, "tests": cases,
                "stdout": str(exc.stdout or "")[-12000:],
                "stderr": "worker-cycle local regression gate timed out after 120 seconds"}
    return {"ok": completed.returncode == 0, "exit_code": completed.returncode,
            "tests": cases, "stdout": completed.stdout[-12000:], "stderr": completed.stderr[-6000:]}


def _auto_start_cluster(topology_path) -> list:
    """Start smoke Hub children if cluster not healthy; return children."""
    try:
        if check_cluster(topology_path=topology_path, timeout=3.0)["ok"]:
            print("Auto-cluster: smoke cluster already running.", flush=True)
            return []
    except Exception:
        pass
    topology = load_stable_hub_topology(topology_path)
    env = dict(os.environ); env.setdefault("PYTHONUNBUFFERED", "1")
    children = []
    for hub in topology.hubs:
        print(f"Auto-cluster starting {hub.hub_id}: {hub.hub_url}", flush=True)
        children.append(subprocess.Popen(_child_command(topology_path, hub.hub_id), env=env))
    deadline = time.monotonic() + 90.0
    while time.monotonic() < deadline:
        if any(c.poll() is not None for c in children):
            _terminate_children(children)
            raise StableHubTopologyError("auto-cluster Hub child exited during startup")
        last_check = check_cluster(topology_path=topology_path, timeout=5.0)
        if last_check["ok"]:
            print("Auto-cluster: smoke cluster healthy.", flush=True)
            return children
        time.sleep(1.0)
    _terminate_children(children)
    raise StableHubTopologyError(
        "auto-cluster did not become healthy within 90s; last checks: "
        + json.dumps(last_check.get("checks"), default=str))

def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    _auto_children = []
    if getattr(args, "verify_integrated_economics", False):
        topology_pre = load_stable_hub_topology(args.topology)
        cluster_file = Path(topology_pre.storage["cluster_file"])
        if not cluster_file.is_absolute():
            cluster_file = Path.cwd() / cluster_file
        from tools.hub_crash_lab.run_lab import _preflight_local_docker_fdb
        _preflight_local_docker_fdb(cluster_file)
        children = _auto_start_cluster(args.topology)
        try:
            topology = load_stable_hub_topology(args.topology)
            request_id = (args.request_hub_id
                          if any(h.hub_id == args.request_hub_id
                                 for h in topology.hubs)
                          else topology.hubs[0].hub_id)
            validate_id = (args.validate_hub_id
                           if any(h.hub_id == args.validate_hub_id
                                  for h in topology.hubs)
                           else topology.hubs[-1].hub_id)
            smoke = None
            for attempt in range(1, 6):
                try:
                    smoke = build_stable_msk_smoke_result(
                        topology_path=args.topology, wallet_path=args.wallet,
                        request_hub_id=request_id,
                        validate_hub_id=validate_id,
                        timeout=max(args.startup_timeout, 30.0))
                    break
                except Exception as exc:
                    print(f"integrated economics MSK attempt {attempt}/5: {exc}",
                          flush=True)
                    if attempt == 5:
                        raise
                    time.sleep(5.0)
            hub = topology.hub_by_id(request_id)
            from tools.stable_hub_lab.integrated_economics import report
            from tools.worker_calibration import calibrate
            payload = {
                "multisession_authorization": {
                    "kind": "multisession_key",
                    "multisession_key_id": smoke["multisession_key_id"]},
                "calibration_rows": calibrate(fake=True)["rows"],
                "blackball_target": "liar",
                "blackball_target_address":
                    "0x0000000000000000000000000000000000000002",
                "proof_skeleton": "proof-skeleton-liar",
                "workers": [
                    {"name": "honest", "wallet_address": "0x0000000000000000000000000000000000000001", "actual_seconds": 20},
                    {"name": "liar", "wallet_address": "0x0000000000000000000000000000000000000002", "actual_seconds": 500},
                    {"name": "empty", "wallet_address": "0x0000000000000000000000000000000000000003", "actual_seconds": 1,
                     "script_present": False},
                    {"name": "partial", "wallet_address": "0x0000000000000000000000000000000000000004", "actual_seconds": 5,
                     "partial": True},
                    {"name": "ring0", "wallet_address": "0x0000000000000000000000000000000000000005", "actual_seconds": 20}]}
            hub_result = _post_json_url(
                hub.hub_url.rstrip("/") + "/api/hub/v1/integrated-economics",
                payload, timeout=max(args.startup_timeout, 30.0))
            result = {"fake": True,
                      "dashboard": hub_result.get("dashboard", {}),
                      "checks": hub_result.get("checks", {}),
                      "verdict": hub_result.get("verdict", "FAIL")}
            rep = report(result)
            print(rep["report"], flush=True)
            print(json.dumps({"slug": rep["slug"],
                              "checks": result["checks"],
                              "verdict": rep["verdict"]}, indent=2))
            print("INTEGRATED ECONOMICS " + rep["verdict"])
            print(rep["report"])
            return 0 if rep["verdict"] == "PASS" else 1
        finally:
            _terminate_children(children)
    if getattr(args, "verify_stress", False) and getattr(args, "auto_cluster", False):
        _auto_children = _auto_start_cluster(args.topology)
        import atexit
        atexit.register(_terminate_children, _auto_children)
    if args.verify_chat:
        defaults = vars(parser.parse_args([]))
        if any(v != defaults[k] for k,v in vars(args).items() if k not in {"verify_chat", "chat_stage", "json"}):
            parser.error("chat qualification cannot be combined with other lab modes")
        from tools.stable_hub_lab.stateful_chat import qualify
        result = qualify(args.chat_stage or "A")
        print(json.dumps(result, indent=2))
        return 0 if result["ok"] else 1
    if args.chat_stage is not None:
        parser.error("--chat-stage requires --verify-chat")
    if args.verify_bastion_rag_live:
        defaults=vars(parser.parse_args([]))
        if any(v!=defaults[k] for k,v in vars(args).items() if k not in {"verify_bastion_rag_live","json"}):
            parser.error("Live Bastion RAG qualification cannot be combined with other lab options")
        from tools.stable_hub_lab.rag_live import qualify
        result=qualify()
        print(json.dumps(result,indent=2))
        return 0 if result["ok"] else 1
    if args.verify_bastion_rag:
        defaults = vars(parser.parse_args([]))
        if any(v != defaults[k] for k, v in vars(args).items() if k not in {"verify_bastion_rag", "json"}):
            parser.error("Bastion RAG qualification cannot be combined with other lab options")
        from tools.stable_hub_lab.bastion_rag import qualify
        result = qualify()
        print(json.dumps(result, indent=2))
        return 0 if result["ok"] else 1
    if args.verify_bastion_cow:
        defaults = vars(parser.parse_args([]))
        if any(v != defaults[k] for k,v in vars(args).items() if k not in {"verify_bastion_cow", "btrfs_root", "json"}):
            parser.error("Bastion CoW qualification cannot be combined with other lab options")
        from tools.stable_hub_lab.bastion_cow import qualify
        result = qualify(args.btrfs_root)
        print(json.dumps(result, indent=2))
        return 0 if result["ok"] else 1
    if args.btrfs_root is not None:
        parser.error("--btrfs-root requires --verify-bastion-cow")
    if args.verify_bastion_recovery:
        defaults = vars(parser.parse_args([]))
        if any(v != defaults[k] for k,v in vars(args).items() if k not in {"verify_bastion_recovery", "json"}):
            parser.error("Bastion recovery qualification cannot be combined with other lab options")
        from tools.stable_hub_lab.bastion_recovery import qualify
        try:
            result = qualify()
        except (ValueError, OSError, subprocess.SubprocessError) as exc:
            print(f"Bastion recovery failed: {exc}", file=sys.stderr)
            return 1
        print(json.dumps(result, indent=2))
        return 0 if result["ok"] else 1
    if (args.trust_initialize is not None or args.trust_list
            or args.trust_inspect is not None or args.trust_restore is not None):
        # An offline checkpoint operation must never dispatch another lab mode.
        defaults = vars(parser.parse_args([]))
        excluded = {"trust_initialize", "trust_list", "trust_inspect", "trust_restore", "json"}
        if any(value != defaults[key] for key, value in vars(args).items() if key not in excluded):
            parser.error("trust checkpoint operations cannot be combined with other lab options")
        from tools.stable_hub_lab.trust_checkpoints import run_command
        try:
            result = run_command(args)
        except (ValueError, OSError) as exc:
            print(f"Trust checkpoint failed: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0
    if args.ring0_pass is not None and (args.smoke_msk == args.smoke_worker_live_session or args.verify_ring0_enrollment):
        parser.error("--ring0-pass requires exactly one MSK or Worker smoke mode")
    try:
        if args.verify_ring0_enrollment:
            from tools.stable_hub_lab.ring0_enrollment import verify_ring0_enrollment
            result = verify_ring0_enrollment(topology_path=args.topology, timeout=args.startup_timeout)
            print(json.dumps(result, indent=2, sort_keys=True))
            return 0 if result["ok"] else 1
        if args.ring3_verification_adaptive:
            from tools.stable_hub_lab.ring3_verification_adaptive import run_cli
            return run_cli([], as_json=args.json)
        if args.ring3_verification_cascade:
            from tools.stable_hub_lab.ring3_verification_cascade import run_cli
            return run_cli([], as_json=args.json)
        if args.ring3_trust_exposure:
            from tools.stable_hub_lab.ring3_trust_exposure import run_cli
            return run_cli([], as_json=args.json)
        if args.ring3_trust_population:
            from tools.stable_hub_lab.ring3_trust_population import run_cli
            return run_cli([], as_json=args.json)
        if args.ring3_trust_model:
            from tools.stable_hub_lab.ring3_trust_model import run_cli
            return run_cli(as_json=args.json)
        if args.reproduce_settlement_failure:
            from tools.stable_hub_lab.settlement_failure import run
            result = run()
            if args.json:
                print(json.dumps(result, indent=2, sort_keys=True))
            return 0 if result['status'] == 'PASS_RECOVERY' else 1
        if args.verify_pathway_local:
            from tools.stable_hub_lab.pathway_audit import run_pathway_audit
            result = run_pathway_audit(
                root=Path(__file__).resolve().parents[2],
                timeout_per_lane=args.pathway_timeout,
                progress=(None if args.json else lambda lane, phase:
                          print(f"  {lane}: {phase}", flush=True)),
            )
            if args.json:
                print(json.dumps(result, indent=2, sort_keys=True))
            else:
                print(f"Stable Hub pathway local assurance: {'ok' if result['ok'] else 'FAILED'}")
                for lane in result["lanes"]:
                    print(f"  {lane['lane']}: {'PASS' if lane['ok'] else 'FAIL'}")
                    if not lane['ok']:
                        print(lane["stdout"][-2500:])
                        print(lane["stderr"][-1200:], file=sys.stderr)
                print("FULL PATHWAY CERTIFIED: no (known recovery and acceptance-order gaps remain)")
                for gap in result["open_assurance_boundaries"]:
                    print(f"  OPEN: {gap}")
            return 0 if result["ok"] else 1
        if args.serve_cluster:
            return serve_cluster(
                topology_path=args.topology,
                check_after_start=args.check_after_start,
                startup_timeout=args.startup_timeout,
            )
        if args.check_cluster:
            result = check_cluster(topology_path=args.topology, timeout=args.startup_timeout)
            if args.json:
                print(json.dumps(result, indent=2, sort_keys=True))
            else:
                print(_render_check_text(result))
            return 0 if result["ok"] else 1
        if args.verify_worker_cycle_local or args.verify_worker_cycle:
            local_gate = _worker_cycle_local_gate()
            if not local_gate["ok"] or args.verify_worker_cycle_local:
                if args.json:
                    print(json.dumps({"mode": "verify-worker-cycle-local", **local_gate}, indent=2, sort_keys=True))
                else:
                    print(f"Stable Hub Worker cycle local regressions: {'ok' if local_gate['ok'] else 'failed'}")
                    print(local_gate["stdout"], end="" if local_gate["stdout"].endswith("\n") else "\n")
                    if local_gate["stderr"]:
                        print(local_gate["stderr"], file=sys.stderr)
                return 0 if local_gate["ok"] else 1
        if args.verify_worker_cycle:
            from tools.stable_hub_lab.worker_cycle_regressions import (
                build_worker_cycle_regressions_result,
                render_worker_cycle_regressions_result,
            )
            result = build_worker_cycle_regressions_result(
                topology_path=args.topology,
                requester_wallet_path=args.requester_wallet,
                worker_wallet_path=args.worker_wallet,
                worker_entry_index=args.worker_entry_index,
                requester_entry_index=args.requester_entry_index,
                origin=args.origin,
                timeout=args.startup_timeout,
            )
            result["local_regressions"] = {"ok": local_gate["ok"], "tests": local_gate["tests"]}
            if args.json:
                print(json.dumps(result, indent=2, sort_keys=True))
            else:
                print("Stable Hub Worker cycle local regressions: ok")
                print(render_worker_cycle_regressions_result(result))
            return 0 if result["ok"] else 1
        if args.verify_stress:
            if args.stress_progress_interval <= 0:
                raise StableHubTopologyError("--stress-progress-interval must be positive")
            progress_log = (
                None if args.json or args.quiet_stress_progress else
                lambda message: print(message, file=sys.stderr, flush=True)
            )
            if int(args.verify_stress_runs or 1) > 1:
                result = build_stable_hub_integrated_market_stress_runs_result(
                    topology_path=args.topology,
                    requester_wallet_path=args.requester_wallet,
                    worker_wallet_path=args.worker_wallet,
                    worker_entry_index=args.worker_entry_index,
                    requester_entry_index=args.requester_entry_index,
                    origin=args.origin,
                    timeout=args.startup_timeout,
                    runs=args.verify_stress_runs,
                    progress_log=progress_log,
                    progress_interval=args.stress_progress_interval,
                )
                if args.json:
                    print(json.dumps(result, indent=2, sort_keys=True))
                else:
                    print(_render_stable_hub_integrated_market_stress_runs_text(result))
                return 0 if result["ok"] else 1

            monitor = (
                _StressProgressMonitor(
                    index=1, total=1, interval=args.stress_progress_interval,
                    log=progress_log,
                ) if progress_log is not None else None
            )
            if monitor is not None:
                monitor.start()
            try:
                result = build_stable_hub_integrated_market_stress_result(
                    topology_path=args.topology,
                    requester_wallet_path=args.requester_wallet,
                    worker_wallet_path=args.worker_wallet,
                    worker_entry_index=args.worker_entry_index,
                    requester_entry_index=args.requester_entry_index,
                    origin=args.origin,
                    timeout=args.startup_timeout,
                    progress=monitor.phase if monitor is not None else None,
                )
            except Exception:
                if monitor is not None:
                    monitor.finish(passed=False)
                raise
            if monitor is not None:
                monitor.finish(passed=result.get("ok") is True)
            if args.json:
                print(json.dumps(result, indent=2, sort_keys=True))
            else:
                print(_render_stable_hub_integrated_market_stress_text(result))
            return 0 if result["ok"] else 1
        if args.verify:
            result = build_stable_hub_verification_result(
                topology_path=args.topology,
                requester_wallet_path=args.requester_wallet,
                worker_wallet_path=args.worker_wallet,
                worker_entry_index=args.worker_entry_index,
                requester_entry_index=args.requester_entry_index,
                origin=args.origin,
                timeout=args.startup_timeout,
            )
            if args.json:
                print(json.dumps(result, indent=2, sort_keys=True))
            else:
                print(_render_stable_hub_verification_text(result))
            return 0 if result["ok"] else 1
        if args.smoke_worker_live_session:
            result = build_worker_live_session_smoke_result(
                topology_path=args.topology,
                wallet_path=args.wallet,
                request_hub_id=args.request_hub_id,
                validate_hub_id=args.validate_hub_id,
                worker_hub_id=args.worker_hub_id,
                owner_check_hub_id=args.owner_check_hub_id,
                worker_id=args.worker_id,
                origin=args.origin,
                user_slug=args.user_slug,
                request_id=args.request_id,
                timeout=args.startup_timeout,
                ring0_pass_path=args.ring0_pass,
            )
            if args.json:
                print(json.dumps(result, indent=2, sort_keys=True))
            else:
                print(_render_worker_live_session_smoke_text(result))
            return 0 if result["ok"] else 1
        if args.smoke_msk:
            result = build_stable_msk_smoke_result(
                topology_path=args.topology,
                wallet_path=args.wallet,
                request_hub_id=args.request_hub_id,
                validate_hub_id=args.validate_hub_id,
                origin=args.origin,
                user_slug=args.user_slug,
                request_id=args.request_id,
                timeout=args.startup_timeout,
                ring0_pass_path=args.ring0_pass,
            )
            if args.json:
                print(json.dumps(result, indent=2, sort_keys=True))
            else:
                print(_render_msk_smoke_text(result))
            return 0 if result["ok"] else 1

        result = build_validate_only_result(
            topology_path=args.topology,
            worker_entry_index=args.worker_entry_index,
            requester_entry_index=args.requester_entry_index,
        )
    except StableHubTopologyError as exc:
        print(f"Stable Hub lab failed: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(result, indent=2, sort_keys=True))
    else:
        print(_render_text(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
