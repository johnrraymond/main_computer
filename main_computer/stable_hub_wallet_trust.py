"""Internal, read-only wallet observations and experimental trust proxies.

Not imported by the live Hub. No endpoints, writes, ring authority, or
verification claims. Call only with an already authorized, scoped store.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from fractions import Fraction
import hashlib
import json
from pathlib import Path
from typing import Any, Mapping, Protocol

from main_computer.hub_credit_indexer import wallet_account_id

CREDIT_WEI = 10**18
VERSION = "wec05bc-wallet-proxy-v1"


class ReadOnlyStore(Protocol):
    def load(self) -> dict[str, Any]: ...


@dataclass(frozen=True)
class WalletFacts:
    cluster_id: str
    wallet: str
    available_credit_wei: int | None
    held_credit_wei: int | None
    spent_credit_wei: int | None
    settled_earned_credit_wei: int | None
    bridge_completed_credit_wei: int | None
    accepted: int
    running: int
    succeeded: int
    failed: int
    cancelled: int
    other: int
    # Populated only from a qualified independent verification history in
    # the store; absent history stays None, never zero-filled.
    independently_verified: int | None = None
    independently_contradicted: int | None = None

    @property
    def input_revision(self) -> str:
        # Only normalized facts, never prompt or response contents.
        encoded = json.dumps(asdict(self), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(encoded.encode()).hexdigest()


def _amount(row: Mapping[str, Any], key: str) -> int | None:
    value = row.get(key)
    if type(value) is int and value >= 0:
        return value
    if isinstance(value, str) and value.isascii() and value.isdecimal():
        return int(value)
    return None


def _mapping(value: Any) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ValueError("invalid scoped store record")
    return value


def observe_wallet(store: ReadOnlyStore, *, cluster_id: str, wallet: str) -> WalletFacts:
    """One existing store read, no writes or fallback to connection IDs.

    The caller is responsible for choosing its authorized cluster store. Older
    sessions lacking a canonical wallet association are not attributed. Counts
    cover retained, wallet-linked sessions, not lifetime or verified history.
    """
    account_id = wallet_account_id(wallet)
    if not isinstance(cluster_id, str) or not cluster_id.strip():
        raise ValueError("cluster scope required")
    data = _mapping(store.load())
    accounts = _mapping(data.get("payout_accounts", {}))
    account = _mapping(accounts.get(account_id, {}))
    if account and (account.get("cluster_id") != cluster_id
                    or account.get("account_id") != account_id
                    or account.get("wallet_address") != account_id):
        raise ValueError("wallet account scope or identity mismatch")
    counts = dict.fromkeys(("accepted", "running", "succeeded", "failed", "cancelled", "other"), 0)
    for session_id, item in _mapping(data.get("accepted_sessions", {})).items():
        row = _mapping(item)
        payout = _mapping(row.get("payout") or {})
        if payout.get("worker_account_id") != account_id:
            continue
        if row.get("cluster_id") != cluster_id:
            raise ValueError("wallet-linked session scope mismatch")
        if row.get("session_id") != session_id:
            raise ValueError("wallet-linked session identity mismatch")
        status = row.get("status")
        counts[status if isinstance(status, str) and status in counts else "other"] += 1
    history = _mapping(data.get("verification_history", {}))
    record = _mapping(history.get(account_id, {}))
    verified = record.get("independently_verified")
    contradicted = record.get("independently_contradicted")
    if record and (type(verified) is not int or verified < 0
                   or type(contradicted) is not int or contradicted < 0):
        raise ValueError("verification history malformed")
    return WalletFacts(cluster_id, account_id,
                       _amount(account, "available_credit_wei"),
                       _amount(account, "held_credit_wei"),
                       _amount(account, "spent_credit_wei"),
                       _amount(account, "earned_credit_wei"),
                       _amount(account, "bridge_completed_credit_wei"), **counts,
                       independently_verified=verified if record else None,
                       independently_contradicted=contradicted if record else None)


@dataclass(frozen=True)
class Policy:
    name: str
    prior_bps: int
    prior_weight: int
    economic_weight_bps: int
    cap_bps: int
    credit_scale_wei: int = 100 * CREDIT_WEI


POLICIES = (
    Policy("conservative", 1000, 20, 500, 6000),
    Policy("moderate", 3000, 10, 1000, 7500),
    Policy("permissive", 5000, 5, 2000, 9000),
)


@dataclass(frozen=True)
class Estimate:
    policy: Policy
    version: str
    input_revision: str
    proxy_bps: int | None
    correctness_trust_bps: None = None
    scope: str = "uncalibrated economic and reported completion proxy"


def estimate(facts: WalletFacts, policy: Policy) -> Estimate:
    """Pure, exact rational computation, rounded down to basis points.

    Completion is not correctness. Economic contribution is bounded and is not
    collateral. Missing balance/earnings or no terminal history leaves the
    proxy unknown rather than silently assigning a prior as earned trust.
    """
    if (not 0 <= policy.prior_bps <= 10000 or not 0 <= policy.economic_weight_bps <= 10000
            or not 0 <= policy.cap_bps < 10000 or policy.prior_weight <= 0
            or policy.credit_scale_wei <= 0):
        raise ValueError("invalid estimator policy")
    if min(facts.succeeded, facts.failed) < 0:
        raise ValueError("invalid completion counts")
    score = None
    if (facts.available_credit_wei is not None and facts.settled_earned_credit_wei is not None
            and facts.succeeded + facts.failed > 0):
        balance, earned = facts.available_credit_wei, facts.settled_earned_credit_wei
        if min(balance, earned) < 0:
            raise ValueError("negative economic observation")
        activity = Fraction(policy.prior_bps * policy.prior_weight + 10000 * facts.succeeded,
                            policy.prior_weight + facts.succeeded + facts.failed)
        # Separate bounded features; no summing balances with lifetime earnings.
        economic = (Fraction(balance, balance + policy.credit_scale_wei)
                    + Fraction(earned, earned + policy.credit_scale_wei)) / 2
        score = min(policy.cap_bps, int(activity * (10000 - policy.economic_weight_bps) / 10000
                                        + economic * policy.economic_weight_bps))
    return Estimate(policy, VERSION, facts.input_revision, score)


def estimate_three(facts: WalletFacts) -> tuple[Estimate, ...]:
    return tuple(estimate(facts, policy) for policy in POLICIES)


def record_confirmation(data: dict, *, wallet: str, outcome: str) -> dict:
    """Record one exact-confirmation outcome into verification_history.

    Screen results never reach here; only confirmed verified/contradicted
    outcomes count. Returns the mutated store dict for the caller to persist.
    """
    if outcome not in ("verified", "contradicted"):
        raise ValueError("outcome must be verified or contradicted")
    account_id = wallet_account_id(wallet)
    history = data.setdefault("verification_history", {})
    record = history.setdefault(account_id, {"independently_verified": 0,
                                              "independently_contradicted": 0})
    key = "independently_verified" if outcome == "verified" else "independently_contradicted"
    if type(record.get(key)) is not int or record[key] < 0:
        raise ValueError("verification history malformed")
    record[key] += 1
    return data


def persist_store(data: dict, path) -> None:
    """Atomically persist the store dict, verification history included."""
    import os
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + ".tmp")
    tmp.write_text(json.dumps(data, sort_keys=True), encoding="utf-8")
    os.replace(tmp, target)
