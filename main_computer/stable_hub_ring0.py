"""Wallet-bound Ring 0 admission.

Pass IDs commit to their immutable envelope; only public commitments are stored.
The registry is scoped to the effective cluster/network/chain and never trusts a
Worker's market advertisement. Passes are registered either through the local
lab's direct shared-storage path or through the Captain-signed Hub admin
endpoint (stable_hub_ring0_admin); there is no unauthenticated mutation path.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import re
from typing import Any

from main_computer.credit_units import CREDIT_WEI_PER_CREDIT, credit_wei_to_decimal_text
from main_computer.multisession_key_signing import normalize_address, normalize_chain_id

SCHEMA = "main-computer.ring0-pass.v1"
SLUG_RE = re.compile(r"[a-z0-9]{6}")
ID_RE = re.compile(r"r0p-[0-9a-f]{64}")
CREDENTIAL_RE = re.compile(r"[0-9a-f]{64}")
WALLET_RE = re.compile(r"0x[0-9a-f]{40}")
FIELDS = frozenset({"schema", "ring", "network", "chain_id", "wallet_address", "slug", "credential", "pass_id"})


class Ring0PassError(ValueError):
    """Safe, credential-free error."""


# One default, in the same exact units used by the credit ledger.
DEFAULT_RING0_PRICE_WEI = 10 * CREDIT_WEI_PER_CREDIT


def parse_ring0_price_wei(value: str) -> int:
    """Positive exact decimal credits; no rounding, exponent or float input.

    Bound atomic amounts to 28 digits to stay exact in the existing Decimal
    market/accounting pathway (standard decimal precision).
    """
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,10}(?:\.[0-9]{1,18})?", value):
        raise Ring0PassError("Ring 0 price must be a positive decimal with at most 10 whole and 18 fractional digits")
    whole, _, fraction = value.partition(".")
    wei = int(whole) * CREDIT_WEI_PER_CREDIT + int(fraction.ljust(18, "0"))
    if wei <= 0:
        raise Ring0PassError("Ring 0 price must be positive")
    return wei


def _price_record(wei: int, source: str) -> dict[str, str]:
    return {"price_credit_wei": str(wei), "price_credits": credit_wei_to_decimal_text(wei), "source": source}


def pass_id(record: dict[str, Any]) -> str:
    body = {key: value for key, value in record.items() if key != "pass_id"}
    encoded = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")
    return "r0p-" + hashlib.sha256(b"main-computer/ring0-pass/v1\0" + encoded).hexdigest()


def public_pass(record: dict[str, Any]) -> dict[str, Any]:
    return {key: record[key] for key in ("pass_id", "slug", "wallet_address", "network", "chain_id", "ring")}


def validate_pass(record: Any, *, network: str, chain_id: int) -> dict[str, Any]:
    if not isinstance(record, dict) or record.keys() != FIELDS:
        raise Ring0PassError("invalid Ring 0 pass fields")
    if record["schema"] != SCHEMA or type(record["ring"]) is not int or record["ring"] != 0:
        raise Ring0PassError("unsupported pass schema or ring")
    if record["network"] != network or type(record["chain_id"]) is not int or record["chain_id"] != chain_id:
        raise Ring0PassError("pass network or chain identity does not match selected network")
    if not isinstance(record["wallet_address"], str) or not WALLET_RE.fullmatch(record["wallet_address"]):
        raise Ring0PassError("pass wallet address is not canonical")
    for field, pattern in (("slug", SLUG_RE), ("credential", CREDENTIAL_RE), ("pass_id", ID_RE)):
        if not isinstance(record[field], str) or not pattern.fullmatch(record[field]):
            raise Ring0PassError(f"invalid pass {field} format")
    if not hmac.compare_digest(record["pass_id"], pass_id(record)):
        raise Ring0PassError("pass binding commitment does not match contents")
    return dict(record)


class Ring0Registry:
    """Bounded point lookups and atomic changes via the existing MSK store."""

    def __init__(self, topology: Any, store: Any):
        self.cluster = str(topology.cluster_id)
        self.network = str(topology.network.get("network_key") or "")
        self.chain = normalize_chain_id(topology.network.get("chain_id"))
        self.store = store

    def _transaction(self, action):
        transaction = getattr(self.store, "ring0_transaction", None)
        if not self.cluster or not self.network or not self.chain.isdecimal() or not callable(transaction):
            raise Ring0PassError("Ring 0 registry unavailable for this topology/storage")
        try:
            return transaction((self.cluster, self.network, self.chain), action)
        except Ring0PassError:
            raise
        except Exception as exc:
            raise RuntimeError(f"Ring 0 registry unavailable: {type(exc).__name__}") from None

    def get_price(self):
        def action(get, put):
            row = get("policy", "verification-price")
            if row is None:
                return _price_record(DEFAULT_RING0_PRICE_WEI, "default")
            raw = row.get("price_credit_wei")
            if not isinstance(raw, str) or not re.fullmatch(r"[1-9][0-9]{0,27}", raw):
                raise Ring0PassError("Invalid stored Ring 0 price")
            return _price_record(int(raw), "configured")
        return self._transaction(action)

    @staticmethod
    def _claim_admin_nonce(get, put, nonce, action_name):
        """Consume a signed admin intent nonce in the mutation transaction.

        Claiming inside the same transaction as the mutation means a replayed
        intent can never apply twice, and a failed mutation (which aborts the
        transaction) does not burn the nonce.
        """
        if nonce is None:
            return
        if not isinstance(nonce, str) or not re.fullmatch(r"[0-9a-f]{32}", nonce):
            raise Ring0PassError("invalid Ring 0 admin nonce")
        if get("admin-nonce", nonce):
            raise Ring0PassError("Ring 0 admin intent already used")
        put("admin-nonce", nonce, {"action": action_name})

    def set_price(self, price: str, *, admin_nonce=None):
        return self.set_price_wei(parse_ring0_price_wei(price), admin_nonce=admin_nonce)

    def set_price_wei(self, wei: int, *, admin_nonce=None):
        if type(wei) is not int or not 0 < wei < 10**28:
            raise Ring0PassError("Ring 0 price must be positive")
        def action(get, put):
            self._claim_admin_nonce(get, put, admin_nonce, "set-price")
            put("policy", "verification-price", {"price_credit_wei": str(wei)})
            return _price_record(wei, "configured")
        return self._transaction(action)

    def _pass(self, record):
        if not self.chain.isdecimal():
            raise Ring0PassError("Ring 0 registry chain identity unavailable")
        return validate_pass(record, network=self.network, chain_id=int(self.chain))

    @staticmethod
    def _index_wallet_pass(get, put, wallet, pid):
        row = get("wallet-passes", wallet) or {}
        ids = list(row.get("pass_ids") or [])
        if pid not in ids:
            ids.append(pid)
            put("wallet-passes", wallet, {"pass_ids": ids})

    @staticmethod
    def _unindex_wallet_pass(get, put, wallet, pid):
        row = get("wallet-passes", wallet) or {}
        ids = [item for item in (row.get("pass_ids") or []) if item != pid]
        put("wallet-passes", wallet, {"pass_ids": ids} if ids else None)

    def register(self, record, *, admin_nonce=None):
        public = public_pass(self._pass(record))
        pid, slug = public["pass_id"], public["slug"]
        def action(get, put):
            self._claim_admin_nonce(get, put, admin_nonce, "register")
            prior = get("pass", pid)
            if prior:
                if prior.get("status") == "revoked" or any(prior.get(k) != v for k, v in public.items()):
                    raise Ring0PassError("pass already revoked or conflicting")
                # Idempotent re-registration also backfills the wallet
                # entitlement index for passes registered before it existed.
                self._index_wallet_pass(get, put, public["wallet_address"], pid)
                return dict(prior)
            if get("slug", slug):
                raise Ring0PassError("pass slug already registered")
            row = {**public, "status": "registered"}
            put("pass", pid, row)
            put("slug", slug, {"pass_id": pid})
            self._index_wallet_pass(get, put, public["wallet_address"], pid)
            return row
        return self._transaction(action)

    def redeem(self, record, *, authenticated_wallet: str):
        public = public_pass(self._pass(record))
        wallet = normalize_address(authenticated_wallet)
        if public["wallet_address"] != wallet:
            raise Ring0PassError("pass does not belong to authenticated wallet")
        pid = public["pass_id"]
        def action(get, put):
            row = get("pass", pid)
            if not row or row.get("status") not in {"registered", "redeemed"} or any(row.get(k) != v for k, v in public.items()):
                raise Ring0PassError("pass is not registered and active in this cluster")
            if get("blackball", wallet):
                raise Ring0PassError("wallet_blackballed")
            member = get("wallet", wallet)
            if row["status"] == "redeemed":
                if not member or member.get("pass_id") != pid:
                    raise Ring0PassError("redeemed pass is no longer active")
                return 0  # same wallet retries are idempotent
            if member:
                raise Ring0PassError("wallet already has active Ring 0 membership")
            put("pass", pid, {**row, "status": "redeemed"})
            put("wallet", wallet, {"pass_id": pid})
            self._index_wallet_pass(get, put, wallet, pid)
            return 0
        return self._transaction(action)

    def revoke(self, reference, *, admin_nonce=None):
        pid = reference.get("pass_id")
        slug = reference.get("slug")
        if not pid and not slug:
            raise Ring0PassError("pass ID or slug required")
        def action(get, put):
            self._claim_admin_nonce(get, put, admin_nonce, "revoke")
            target = pid or (get("slug", slug) or {}).get("pass_id")
            row = get("pass", target) if target else None
            if not row or (slug and row.get("slug") != slug):
                raise Ring0PassError("pass not found in this cluster")
            if reference.get("wallet_address") and reference["wallet_address"] != row.get("wallet_address"):
                raise Ring0PassError("pass wallet mismatch")
            if row.get("status") != "revoked":
                wallet = row["wallet_address"]
                member = get("wallet", wallet)
                if member and member.get("pass_id") == target:
                    put("wallet", wallet, None)
                self._unindex_wallet_pass(get, put, wallet, target)
                row = {**row, "status": "revoked"}
                put("pass", target, row)
            return row
        return self._transaction(action)

    @staticmethod
    def _entitled_pass_ids(get, wallet):
        ids = list((get("wallet-passes", wallet) or {}).get("pass_ids") or [])
        member = get("wallet", wallet)
        if member and member.get("pass_id") and member["pass_id"] not in ids:
            ids.append(member["pass_id"])
        return ids

    @classmethod
    def _assignment_action(cls, wallet):
        wallet = normalize_address(wallet)
        def action(get, put):
            if get("blackball", wallet):
                return -1
            # Entitlement, not application: an active registered pass bound
            # to this wallet grants Ring 0. No redemption step is required;
            # redeemed membership from the older flow counts the same.
            for pid in cls._entitled_pass_ids(get, wallet):
                row = get("pass", pid)
                if row and row.get("status") in {"registered", "redeemed"} \
                        and row.get("wallet_address") == wallet:
                    return 0
            return 3
        return action

    def entitlement(self, wallet: str) -> dict:
        """Ring entitlement for a wallet: 0 if allowed, 3 otherwise.

        Blackballed wallets have no ring access. This is the read model
        behind the worker app ring selector; enforcement stays in the
        acceptance transaction.
        """
        wallet = normalize_address(wallet)
        def action(get, put):
            if get("blackball", wallet):
                return {"wallet_address": wallet, "blackballed": True,
                        "entitled_ring": None, "available_rings": [],
                        "passes": []}
            passes = []
            for pid in self._entitled_pass_ids(get, wallet):
                row = get("pass", pid)
                if row and row.get("wallet_address") == wallet \
                        and row.get("status") in {"registered", "redeemed"}:
                    passes.append({"pass_id": pid, "slug": row.get("slug"),
                                   "status": row.get("status"), "ring": 0})
            entitled = 0 if passes else 3
            return {"wallet_address": wallet, "blackballed": False,
                    "entitled_ring": entitled,
                    "available_rings": [0, 3] if entitled == 0 else [3],
                    "passes": passes}
        if not self.cluster or not self.network or not self.chain.isdecimal() \
                or not callable(getattr(self.store, "ring0_transaction", None)):
            return {"wallet_address": wallet, "blackballed": False,
                    "entitled_ring": 3, "available_rings": [3], "passes": []}
        return self._transaction(action)

    def assigned_ring_for_acceptance(self, wallet, worker_store):
        # A normal registry read is NOT a fence. Ring 0 work may be accepted
        # only when the membership read joins the actual durable session/hold
        # commit. FDB conflicts serialize revocation against that commit.
        join = getattr(worker_store, "current_ring0_acceptance_transaction", None)
        tr = join(self.store) if callable(join) else None
        if tr is None:
            return 3  # nontransactional stores cannot authorize Ring 0 work
        return self.store.ring0_transaction(
            (self.cluster, self.network, self.chain), self._assignment_action(wallet), transaction=tr)

    def assigned_ring(self, wallet: str) -> int:
        # Local JSON and custom legacy stores cannot grant Ring 0. They do not
        # carry registry state; only the shared transactional stores do.
        if (not self.cluster or not self.network or not self.chain.isdecimal()
                or not callable(getattr(self.store, "ring0_transaction", None))):
            return 3
        return self._transaction(self._assignment_action(wallet))

    def acceptance_transaction(self, worker_store, action):
        join = getattr(worker_store, "current_ring0_acceptance_transaction", None)
        tr = join(self.store) if callable(join) else None
        if tr is None:
            raise Ring0PassError("shared verification transaction unavailable")
        return self.store.ring0_transaction((self.cluster, self.network, self.chain), action, transaction=tr)

    def require_eligible_for_acceptance(self, wallet, worker_store):
        # Legacy stores have no durable blackball authority. They cannot write
        # real bans; shared FDB must read the ban key in the acceptance commit.
        if not callable(getattr(worker_store, "current_ring0_acceptance_transaction", None)):
            if self.assigned_ring(wallet) == -1:
                raise Ring0PassError("wallet_blackballed")
            return
        if self.acceptance_transaction(worker_store, self._assignment_action(wallet)) == -1:
            raise Ring0PassError("wallet_blackballed")
