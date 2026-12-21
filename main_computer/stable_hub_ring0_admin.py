"""Captain-signed Ring 0 administration over the Hub's public HTTPS surface.

This is the remote operator transport for mainnet/testnet: the operator
harness submits a short-lived signed intent to any Hub in the cluster and the
Hub applies it to the shared (FoundationDB) Ring 0 registry, so a pass
registered through one Hub is visible to every Hub in the cluster.

Authority follows the existing officer-signed settlement precedent
(worker_earnings_settlement): the signer must be office(0) -- the Captain --
on the network's XLagBridgeReserve contract, read through the Hub's own
server-selected chain RPC. The client never supplies an RPC endpoint, a
reserve address, or a registry location. Intents are scoped to one
cluster/network/chain, expire within minutes, and carry a single-use nonce
that is consumed in the same registry transaction as the mutation.

The pass credential travels only inside the register request body over TLS so
the Hub can verify the envelope commitment; it is never stored, echoed, or
logged. The registry keeps only the public commitment, as before.
"""
from __future__ import annotations

import json
import re
import time
from typing import Any

from main_computer.multisession_key_signing import recover_personal_sign_address
from main_computer.stable_hub_ring0 import (
    ID_RE, SLUG_RE, WALLET_RE, Ring0PassError, public_pass, validate_pass,
)

SCHEMA = "main-computer.ring0-admin.v1"
ACTIONS = {"register", "revoke", "set-price", "get-price"}
CHAINS = {"mainnet": 42424240, "testnet": 42424241}
MAX_INTENT_LIFETIME_SECONDS = 600
_FIELDS = {
    "schema", "action", "cluster_id", "network", "chain_id", "pass_id",
    "slug", "wallet_address", "price_credit_wei", "nonce", "expires_at",
}


def _require(ok: bool, reason: str) -> None:
    if not ok:
        raise Ring0PassError(reason)


def canonical_intent(intent: Any) -> str:
    """Validate an admin intent's exact shape; return its signing text."""
    _require(type(intent) is dict and set(intent) == _FIELDS
             and intent["schema"] == SCHEMA, "ring0_admin_invalid_intent")
    _require(isinstance(intent["action"], str) and intent["action"] in ACTIONS,
             "ring0_admin_invalid_action")
    _require(isinstance(intent["cluster_id"], str)
             and bool(re.fullmatch(r"[A-Za-z0-9._:-]{1,128}", intent["cluster_id"])),
             "ring0_admin_invalid_scope")
    _require(intent["network"] in CHAINS
             and type(intent["chain_id"]) is int
             and intent["chain_id"] == CHAINS[intent["network"]],
             "ring0_admin_invalid_scope")
    _require(isinstance(intent["nonce"], str)
             and bool(re.fullmatch(r"[0-9a-f]{32}", intent["nonce"])),
             "ring0_admin_invalid_nonce")
    _require(type(intent["expires_at"]) is int, "ring0_admin_invalid_expiry")
    action = intent["action"]
    if action == "register":
        _require(bool(ID_RE.fullmatch(str(intent["pass_id"])))
                 and bool(SLUG_RE.fullmatch(str(intent["slug"])))
                 and bool(WALLET_RE.fullmatch(str(intent["wallet_address"])))
                 and intent["price_credit_wei"] == "",
                 "ring0_admin_invalid_register")
    elif action == "revoke":
        _require(intent["price_credit_wei"] == ""
                 and (intent["pass_id"] == "" or bool(ID_RE.fullmatch(str(intent["pass_id"]))))
                 and (intent["slug"] == "" or bool(SLUG_RE.fullmatch(str(intent["slug"]))))
                 and bool(intent["pass_id"] or intent["slug"])
                 and (intent["wallet_address"] == ""
                      or bool(WALLET_RE.fullmatch(str(intent["wallet_address"])))),
                 "ring0_admin_invalid_revoke")
    elif action == "set-price":
        _require(intent["pass_id"] == intent["slug"] == intent["wallet_address"] == ""
                 and isinstance(intent["price_credit_wei"], str)
                 and bool(re.fullmatch(r"[1-9][0-9]{0,27}", intent["price_credit_wei"])),
                 "ring0_admin_invalid_price")
    else:  # get-price
        _require(intent["pass_id"] == intent["slug"] == intent["wallet_address"]
                 == intent["price_credit_wei"] == "",
                 "ring0_admin_invalid_price")
    return json.dumps(intent, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def authorize(intent: Any, signature: Any, *, registry: Any, chain: Any,
              now: int | None = None) -> str:
    """Verify scope, expiry, and Captain authority; return the signer."""
    message = canonical_intent(intent)
    now = int(time.time()) if now is None else now
    _require(intent["cluster_id"] == registry.cluster
             and intent["network"] == registry.network
             and str(intent["chain_id"]) == registry.chain
             and intent["chain_id"] == chain.chain_id,
             "ring0_admin_scope_mismatch")
    _require(now < intent["expires_at"] <= now + MAX_INTENT_LIFETIME_SECONDS,
             "ring0_admin_intent_expired")
    _require(isinstance(signature, str)
             and bool(re.fullmatch(r"0x[0-9a-fA-F]{130}", signature)),
             "ring0_admin_captain_signature_required")
    try:
        signer = recover_personal_sign_address(message, signature).lower()
    except Exception:
        raise Ring0PassError("ring0_admin_captain_signature_required") from None
    _require(signer == chain.office(0), "ring0_admin_captain_signature_required")
    return signer


def handle(intent: Any, signature: Any, *, registry: Any, chain: Any,
           pass_record: Any = None, now: int | None = None) -> dict[str, Any]:
    """Apply one authorized admin intent to the shared registry."""
    authorize(intent, signature, registry=registry, chain=chain, now=now)
    action = intent["action"]
    nonce = intent["nonce"]
    if action == "register":
        record = validate_pass(pass_record, network=intent["network"],
                               chain_id=intent["chain_id"])
        public = public_pass(record)
        _require(public["pass_id"] == intent["pass_id"]
                 and public["slug"] == intent["slug"]
                 and public["wallet_address"] == intent["wallet_address"],
                 "ring0_admin_pass_mismatch")
        row = registry.register(record, admin_nonce=nonce)
        return {**row, "action": action}
    _require(pass_record is None, "ring0_admin_unexpected_pass")
    if action == "revoke":
        reference = {"pass_id": intent["pass_id"], "slug": intent["slug"],
                     "wallet_address": intent["wallet_address"]}
        row = registry.revoke(reference, admin_nonce=nonce)
        return {**row, "action": action}
    if action == "set-price":
        row = registry.set_price_wei(int(intent["price_credit_wei"]),
                                     admin_nonce=nonce)
        return {**row, "action": action}
    # A signed read consumes no nonce; replaying it changes nothing.
    return {**registry.get_price(), "action": action}
