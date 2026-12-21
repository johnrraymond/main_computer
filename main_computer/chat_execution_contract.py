"""HCE01 v1 candidate contracts. Validation is not admission or qualification."""
from __future__ import annotations

from datetime import datetime, timezone
import re
from typing import Any

CHAT_OPERATION = "chat"
CHAT_CONTRACT_VERSION = 1
CHAT_ERRORS = frozenset({"chat_not_available", "chat_stale_revision", "chat_recovery_required",
                         "chat_capacity_exceeded", "chat_retention_unavailable", "chat_conflict"})


class ChatContractError(ValueError):
    pass


def _object(value: Any, required: set[str], optional: set[str] = frozenset()) -> dict:
    if not isinstance(value, dict) or not required <= value.keys() or value.keys() - required - optional:
        raise ChatContractError("invalid chat contract fields")
    return value


def _integer(value: Any, name: str, minimum: int = 1) -> int:
    if type(value) is not int or not minimum <= value <= 2**63-1:
        raise ChatContractError(f"invalid {name}")
    return value


def _identity(value: Any, name: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}", value):
        raise ChatContractError(f"invalid {name}")
    return value


def _version(value: Any) -> int:
    if type(value) is not int or value != CHAT_CONTRACT_VERSION:
        raise ChatContractError("unsupported chat contract version")
    return value


def _utc(value: Any) -> datetime:
    if not isinstance(value, str) or len(value) > 40:
        raise ChatContractError("invalid UTC operating deadline")
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.utcoffset() != timezone.utc.utcoffset(dt):
            raise ValueError
        return dt.astimezone(timezone.utc)
    except (ValueError, OverflowError) as exc:
        raise ChatContractError("invalid UTC operating deadline") from exc


def normalize_chat_qos(value: Any) -> dict:
    fields = {"contract_version", "available_until", "retention_seconds", "max_context_tokens_per_chat",
              "max_retained_chats", "available_context_capacity", "runtime_qualification_id"}
    obj = _object(value, fields, {"retention_policy"})
    result = {"contract_version": _version(obj["contract_version"]),
              "available_until": _utc(obj["available_until"]).isoformat(),
              "runtime_qualification_id": _identity(obj["runtime_qualification_id"], "runtime qualification")}
    for key in ("retention_seconds", "max_context_tokens_per_chat", "max_retained_chats", "available_context_capacity"):
        result[key] = _integer(obj[key], key, 0 if key == "available_context_capacity" else 1)
    if result["available_context_capacity"] > result["max_retained_chats"] * result["max_context_tokens_per_chat"]:
        raise ChatContractError("available context exceeds advertised capacity")
    policy = obj.get("retention_policy", "resident-context")
    if policy != "resident-context":
        raise ChatContractError("unsupported retention policy")
    result["retention_policy"] = policy
    return result


def normalize_chat_request(value: Any) -> dict:
    """Candidate internal action envelope; transport authority is out of scope."""
    if not isinstance(value, dict):
        raise ChatContractError("chat request must be an object")
    action = value.get("action")
    common = {"contract_version", "action", "request_id"}
    identity = {"chat_id", "lineage_id", "expected_revision", "expected_history_digest", "lease_id", "lease_generation"}
    if action == "start":
        required = common | {"model", "ring", "messages", "qos", "max_output_tokens"}
    elif action == "continue":
        required = common | identity | {"messages", "max_output_tokens"}
    elif action == "recover":
        required = common | identity | {"model", "ring", "messages", "qos", "max_output_tokens", "recovery_quote_id"}
    elif action == "release":
        required = common | identity
    else:
        raise ChatContractError("unsupported chat action")
    obj = _object(value, required)
    out = dict(obj)
    _version(obj["contract_version"])
    for key in ("request_id", "model", "ring", "chat_id", "lineage_id", "lease_id", "recovery_quote_id"):
        if key in obj:
            _identity(obj[key], key)
    if action != "start":
        _integer(obj["expected_revision"], "expected revision", 0)
        _integer(obj["lease_generation"], "lease generation")
        digest = obj["expected_history_digest"]
        if not isinstance(digest, str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
            raise ChatContractError("invalid history digest")
    if "messages" in obj:
        messages = obj["messages"]
        if not isinstance(messages, list) or not messages or len(messages) > 4096:
            raise ChatContractError("invalid messages")
        out["messages"] = []
        for message in messages:
            m = _object(message, {"role", "content"})
            roles = {"user"} if action == "continue" else {"system", "user", "assistant"}
            if not isinstance(m["role"], str) or m["role"] not in roles or not isinstance(m["content"], str) or not m["content"]:
                raise ChatContractError("unsupported message role or content")
            out["messages"].append(dict(m))
        _integer(obj["max_output_tokens"], "max output tokens")
    if "qos" in obj:
        qos = _object(obj["qos"], {"min_retention_seconds", "reserved_context_tokens"})
        out["qos"] = {k: _integer(v, k) for k, v in qos.items()}
        if out["max_output_tokens"] >= qos["reserved_context_tokens"]:
            raise ChatContractError("reservation must include input and output headroom")
    return out



def normalize_chat_commitment(value: Any) -> dict:
    """Validate accepted-term shape only; B owns reservation, authority and persistence."""
    fields = {"contract_version", "chat_id", "lineage_id", "lease_id", "lease_generation",
              "worker_id", "model", "runtime_qualification_id", "reserved_context_tokens",
              "retention_seconds", "available_until", "committed_at", "retention_until", "renewable"}
    obj = _object(value, fields)
    out = dict(obj)
    _version(obj["contract_version"])
    for key in ("chat_id", "lineage_id", "lease_id", "worker_id", "model", "runtime_qualification_id"):
        _identity(obj[key], key)
    for key in ("lease_generation", "reserved_context_tokens", "retention_seconds"):
        _integer(obj[key], key)
    for key in ("available_until", "committed_at", "retention_until"):
        out[key] = _utc(obj[key]).isoformat()
    start, end, availability = (_utc(obj[key]) for key in ("committed_at", "retention_until", "available_until"))
    if (end - start).total_seconds() != obj["retention_seconds"] or end > availability:
        raise ChatContractError("commitment deadline conflicts with accepted duration or operating window")
    if type(obj["renewable"]) is not bool:
        raise ChatContractError("renewable must be boolean")
    return out

def preview_chat_offer(market: dict, request: dict, *, now: datetime) -> bool:
    """Pure offer matching, NOT an accepted lease or qualification check."""
    try:
        req = normalize_chat_request(request)
        if req["action"] not in ("start", "recover") or now.utcoffset() is None:
            return False
        if CHAT_OPERATION not in market.get("capabilities", ()) or req["model"] not in market.get("models", ()) or req["ring"] not in market.get("rings", ()):
            return False
        qos = normalize_chat_qos(market.get("chat_qos"))
        need = req["qos"]
        return (need["min_retention_seconds"] <= qos["retention_seconds"]
                and need["min_retention_seconds"] <= (_utc(qos["available_until"]) - now).total_seconds()
                and need["reserved_context_tokens"] <= min(qos["max_context_tokens_per_chat"], qos["available_context_capacity"]))
    except (ChatContractError, TypeError, AttributeError):
        return False
