"""Byzantine Ledger contracts: envelope, canonical form, strength semantics.

AD03/AD05/AD07: findings bind property+subject+scope+method+strength;
strength is categorical; outcome is separate from strength.
Budget amounts are BigInt minor units, never floats (uint256 ingress bound).
"""
from __future__ import annotations

import hashlib
import json
from enum import Enum

SCHEMA_VERSION = 1
UINT256_MAX = 2**256 - 1


class ContractError(ValueError):
    pass


class Strength(str, Enum):
    SIGNAL = "signal"
    HEURISTIC = "heuristic"
    CORROBORATED = "corroborated"
    QUALIFIED_REFERENCE = "qualified_reference"
    FORMAL = "formal"


class Outcome(str, Enum):
    SUPPORT = "support"
    ADVERSE = "adverse"
    INCONCLUSIVE = "inconclusive"


class Corroboration(str, Enum):
    SELF_ATTESTATION = "self_attestation"
    SAME_WORKER_RERUN = "same_worker_rerun"
    PEER_RING3_RERUN = "peer_ring3_rerun"
    RING0_CHECK = "ring0_check"
    DETERMINISTIC_ORACLE = "deterministic_oracle"
    FORMAL = "formal"


EVENT_KINDS = frozenset({
    "TURN_REQUESTED", "TURN_GENERATED", "TURN_FAILED", "TURN_DELIVERED",
    "DEPENDENCY_RECORDED", "RELIANCE_RECORDED",
    "SETTLEMENT_OBSERVED", "SETTLEMENT_DISPUTE_OBSERVED",
    "SUSPICION_RECORDED", "BLACKBALL_OBSERVED",
    "OBLIGATION_CREATED", "PLAN_RECORDED", "ATTEMPT_REQUESTED",
    "FINDING_RECORDED", "OBLIGATION_RESOLVED",
    "WINDOW_SET", "WINDOW_CLOSED", "CHAT_REOPENED",
    "REMEDY_ELIGIBILITY_SET", "CONSENT_GRANTED", "CONSENT_REVOKED",
    "REMEDY_CLAIMED", "TURN_INVALIDATED", "REPLACEMENT_LINKED",
    "REMEDY_COMPLETED", "BRANCH_ABANDONED",
    "DEPENDENCY_HELD", "DEPENDENCY_RELEASED",
    "POLICY_VERSION_ADOPTED", "BUDGET_RESERVED", "BUDGET_RELEASED",
})

_MONEY_KEYS = ("amount_minor", "budget_minor", "cost_minor", "max_cost_minor",
               "charged_minor", "reserved_minor")


def validate_amount(value, *, field="amount_minor"):
    """BigInt minor units: int or decimal string, 0..uint256, never float/bool."""
    if isinstance(value, bool) or isinstance(value, float):
        raise ContractError(f"{field} must be integer minor units, never float/bool")
    if isinstance(value, str):
        if not value.isdigit():
            raise ContractError(f"{field} decimal string must be non-negative digits")
        value = int(value)
    if not isinstance(value, int):
        raise ContractError(f"{field} must be int or decimal string")
    if value < 0 or value > UINT256_MAX:
        raise ContractError(f"{field} outside uint256 bounds")
    return value


def _reject_floats(obj, path="$"):
    if isinstance(obj, float):
        raise ContractError(f"float forbidden in canonical event at {path}")
    if isinstance(obj, dict):
        for k, v in obj.items():
            if not isinstance(k, str):
                raise ContractError(f"non-string key at {path}")
            _reject_floats(v, f"{path}.{k}")
    elif isinstance(obj, (list, tuple)):
        for i, v in enumerate(obj):
            _reject_floats(v, f"{path}[{i}]")


def canonical_dumps(obj) -> str:
    _reject_floats(obj)
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def digest_of(obj) -> str:
    return hashlib.sha256(canonical_dumps(obj).encode()).hexdigest()


def make_event(*, event_id, kind, owner_scope, subject, payload=None, tick=0,
               actor="fixture", authority_ref="fixture", policy_revision="bs01-v1",
               source="fixture", cause_event_ids=(), evidence_refs=(),
               correlation_id=None, idempotency_key=None):
    if kind not in EVENT_KINDS:
        raise ContractError(f"unknown event kind {kind!r}")
    if not event_id or not owner_scope or not subject:
        raise ContractError("event_id, owner_scope, subject are required")
    if isinstance(tick, bool) or not isinstance(tick, int) or tick < 0:
        raise ContractError("tick must be a non-negative integer logical tick")
    payload = dict(payload or {})
    for key in _MONEY_KEYS:
        if key in payload:
            payload[key] = str(validate_amount(payload[key], field=key))
    event = {
        "schema_version": SCHEMA_VERSION,
        "event_id": event_id, "kind": kind, "owner_scope": owner_scope,
        "subject": subject, "payload": payload, "tick": tick,
        "actor": actor, "authority_ref": authority_ref,
        "policy_revision": policy_revision, "source": source,
        "cause_event_ids": list(cause_event_ids),
        "evidence_refs": list(evidence_refs),
        "correlation_id": correlation_id or event_id,
        "idempotency_key": idempotency_key or event_id,
    }
    canonical_dumps(event)  # validates float-freedom
    return event


def validate_finding(payload):
    for field in ("subject_digest", "property", "scope", "method", "strength", "outcome"):
        if not payload.get(field):
            raise ContractError(f"finding missing {field}")
    Strength(payload["strength"])  # raises ValueError if unknown
    Outcome(payload["outcome"])
    if payload.get("corroboration"):
        Corroboration(payload["corroboration"])
        for field in ("corroborator_id", "corroborator_ring", "independence_group"):
            if payload.get(field) is None:
                raise ContractError(f"corroborated finding missing {field}")
    return payload
