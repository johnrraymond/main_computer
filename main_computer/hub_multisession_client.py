"""Shared client-side multisession authorization without CLI or Hub server imports."""
from __future__ import annotations

import json
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from main_computer.hub_multisession_protocol import HUB_MULTISESSION_KEY_EXPECTED_CHAIN_ID
from main_computer.multisession_key_signing import build_personal_sign_blob, normalize_address


@dataclass(frozen=True)
class MultisessionWallet:
    address: str
    private_key: str


def _hub_post(hub_url: str, path: str, body: dict[str, Any], *, timeout_s: float = 15.0) -> dict[str, Any]:
    url = hub_url.rstrip("/") + path
    request = Request(
        url, data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json", "Accept": "application/json",
                 "User-Agent": "main-computer-cli-live-session/1.0"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=max(1.0, timeout_s)) as response:
            value = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Hub {path} returned HTTP {exc.code}: {detail[:800]}") from exc
    except URLError as exc:
        raise RuntimeError(f"Hub {path} is unreachable: {exc}") from exc
    if not isinstance(value, dict) or value.get("ok") is False:
        raise RuntimeError(f"Hub {path} failed: {str(value)[:800]}")
    return value


def issue_cli_multisession_authorization(
    hub_url: str,
    *,
    wallet: Any,
    timeout_s: float = 15.0,
    stable_identity: dict[str, Any] | None = None,
    post_json: Callable[[str, dict[str, Any]], dict[str, Any]] | None = None,
    origin: str = "main-computer-cli",
) -> dict[str, Any]:
    """Ask the Hub for its existing wallet's active key, without storing secrets.

    The deployed Hub defines the multi-session signature domain independently
    from the chain used for escrow. Follow its expected signature domain; do
    not misrepresent the Mainnet escrow chain ID as the signing domain.
    """
    wallet_address = normalize_address(wallet.address)
    if not getattr(wallet, "private_key", ""):
        raise RuntimeError("An existing wallet private key is required for Hub multi-session authorization.")
    stable = stable_identity is not None
    chain_id = HUB_MULTISESSION_KEY_EXPECTED_CHAIN_ID
    if stable:
        if str(stable_identity.get("service") or "") != "main_computer.stable_hub":
            raise RuntimeError("Signed Stable Hub authorization requires a verified Stable Hub identity.")
        network = stable_identity.get("network")
        chain_id = str(network.get("chain_id") or "").strip() if isinstance(network, dict) else ""
        if not chain_id.isdecimal() or int(chain_id) <= 0:
            raise RuntimeError("Stable Hub identity did not advertise a valid signing chain ID.")
    now = datetime.now(timezone.utc)
    message = {
        "purpose": "request_multi_session_key",
        "request_id": "msk_req_" + uuid.uuid4().hex,
        "wallet_address": wallet_address,
        "chain_id": chain_id,
        "origin": origin,
        "issued_at": now.isoformat().replace("+00:00", "Z"),
        "expires_at": (now + timedelta(minutes=10)).isoformat().replace("+00:00", "Z"),
        "version": "main-computer-multisession-key-request-v1",
    }
    if stable:
        # Stable Hub requires signed user-side entropy and adds independent
        # Hub entropy when issuing its multi-session key.
        message["user_slug"] = "user_slug_" + secrets.token_hex(20)
    signed_request = build_personal_sign_blob(
        message=message, private_key=wallet.private_key,
        wallet_address=wallet_address, chain_id=chain_id,
    )
    path = "/api/hub/v1/credits/multisession-keys/request"
    body = {"signed_request": signed_request}
    result = (post_json(path, body) if post_json is not None else
              _hub_post(hub_url, path, body, timeout_s=timeout_s))
    key = result.get("key") if isinstance(result.get("key"), dict) else {}
    key_id = str(key.get("id") or "").strip()
    if not key_id or str(key.get("status") or "") != "active":
        raise RuntimeError("Hub did not return an active multi-session key for the existing wallet.")
    if normalize_address(key.get("wallet_address")) != wallet_address:
        raise RuntimeError("Hub returned a multi-session key for the wrong wallet.")
    return {
        "kind": "multisession_key",
        "wallet_address": wallet_address,
        "key_id": key_id,
        "multisession_key_id": key_id,
        "chain_id": chain_id,
        **({"cluster_id": str(stable_identity.get("cluster_id") or "")} if stable else {}),
    }


