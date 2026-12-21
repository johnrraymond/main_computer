"""Shared worker-market request validation; no Hub stores or server imports."""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any
from main_computer.credit_units import exact_selection_credit_wei
from main_computer.worker_market import normalize_advertisement
from main_computer.chat_execution_contract import ChatContractError, normalize_chat_qos
from main_computer.model_execution_contract import (
    ModelContractError, advertised_models, advertised_operations, request_contract,
)


class StableHubWorkerSessionError(ValueError):
    """Raised when a stable Hub worker live-session request is malformed."""


def _normalize_market_token(value: Any, *, field_name: str, max_length: int = 128) -> str:
    text = str(value or "").strip()
    if not text:
        raise StableHubWorkerSessionError(f"{field_name} is required.")
    if len(text) > max_length:
        raise StableHubWorkerSessionError(f"{field_name} must be at most {max_length} characters.")
    allowed = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._:-")
    if any(ch not in allowed for ch in text):
        raise StableHubWorkerSessionError(
            f"{field_name} may only contain letters, digits, dot, underscore, colon, and dash."
        )
    return text


def _normalize_market_tokens(value: Any, *, field_name: str) -> list[str]:
    if value is None or value == "":
        return []
    raw_values = value if isinstance(value, list) else [value]
    tokens: list[str] = []
    seen: set[str] = set()
    for item in raw_values:
        token = _normalize_market_token(item, field_name=field_name)
        if token not in seen:
            seen.add(token)
            tokens.append(token)
    return tokens


def _decimal_from_value(value: Any, *, field_name: str) -> Decimal:
    text = str(value).strip()
    if not text:
        raise StableHubWorkerSessionError(f"{field_name} is required.")
    try:
        number = Decimal(text)
    except (InvalidOperation, ValueError) as exc:
        raise StableHubWorkerSessionError(f"{field_name} must be a decimal number.") from exc
    if number < Decimal("0"):
        raise StableHubWorkerSessionError(f"{field_name} must be zero or greater.")
    return number


def _decimal_to_string(value: Decimal) -> str:
    if value == value.to_integral_value():
        return str(value.quantize(Decimal("1")))
    return format(value.normalize(), "f")


def normalize_price(value: Any, *, field_name: str = "price", default_amount: str = "0") -> dict[str, str]:
    if value is None or value == "":
        amount = _decimal_from_value(default_amount, field_name=f"{field_name}.amount")
        unit = "credit"
    elif isinstance(value, dict):
        amount = _decimal_from_value(value.get("amount", default_amount), field_name=f"{field_name}.amount")
        unit = str(value.get("unit") or "credit").strip().lower()
    else:
        amount = _decimal_from_value(value, field_name=f"{field_name}.amount")
        unit = "credit"
    if not unit:
        raise StableHubWorkerSessionError(f"{field_name}.unit is required.")
    unit = _normalize_market_token(unit, field_name=f"{field_name}.unit", max_length=32).lower()
    return {"amount": _decimal_to_string(amount), "unit": unit}


def normalize_worker_market_profile(value: Any | None, *, chat_preview: bool = False) -> dict[str, Any]:
    profile = dict(value) if isinstance(value, dict) else {}
    rings = _normalize_market_tokens(
        profile.get("rings", profile.get("ring", profile.get("partitions", profile.get("partition", "ring-1")))),
        field_name="worker market ring",
    )
    if not rings:
        rings = ["ring-1"]
    capabilities = _normalize_market_tokens(profile.get("capabilities", []), field_name="worker capability")
    try:
        models = advertised_models(profile)
        advertised_operations({"capabilities": capabilities})
    except ModelContractError as exc:
        raise StableHubWorkerSessionError(str(exc)) from exc
    chat_fields = "chat" in capabilities or "chat_qos" in profile
    chat_qos = None
    if chat_fields:
        if not chat_preview:
            raise StableHubWorkerSessionError("stateful chat advertisement is not enabled in production")
        if "chat" not in capabilities:
            raise StableHubWorkerSessionError("chat_qos requires the explicit chat capability")
        try:
            chat_qos = normalize_chat_qos(profile.get("chat_qos"))
        except ChatContractError as exc:
            raise StableHubWorkerSessionError(str(exc)) from exc
    raw_max_concurrency = profile.get("max_concurrency", 1)
    max_concurrency = int(raw_max_concurrency if raw_max_concurrency is not None else 1)
    if max_concurrency < 1:
        raise StableHubWorkerSessionError("worker market max_concurrency must be at least 1.")
    raw_active_sessions = profile.get("active_sessions", 0)
    active_sessions = int(raw_active_sessions if raw_active_sessions is not None else 0)
    if active_sessions < 0:
        raise StableHubWorkerSessionError("worker market active_sessions must be zero or greater.")
    if active_sessions > max_concurrency:
        raise StableHubWorkerSessionError("worker market active_sessions cannot exceed max_concurrency.")
    price = normalize_price(profile.get("price"), field_name="worker market price")
    discount_dial = None
    if profile.get("discount_dial") is not None:
        discount_dial = float(profile["discount_dial"])
        if not (0.0 <= discount_dial <= 2.0):
            raise StableHubWorkerSessionError("worker market discount_dial must be between 0 and 2.")
    base_price = None
    if profile.get("base_price") is not None:
        base_price = float(_decimal_from_value(profile["base_price"], field_name="worker market base_price"))
    result = {
        "rings": rings,
        "partitions": list(rings),
        "capabilities": capabilities,
        "models": models,
        "model": models[0] if models else "",
        "price": price,
        "max_concurrency": max_concurrency,
        "active_sessions": active_sessions,
    }
    if discount_dial is not None:
        result["discount_dial"] = discount_dial
    if base_price is not None:
        result["base_price"] = base_price
    if chat_qos is not None:
        result["chat_qos"] = chat_qos
    advertisement = normalize_advertisement(profile.get("market_advertisement"))
    if advertisement:
        result["market_advertisement"] = advertisement
    return result


WALLET_CATEGORIES = ("low", "medium", "high")
# Bridged-credits wallet categories (user-approved thresholds 2026-12-20):
# low <100, medium 100-<10,000, high >=10,000 bridged credits.
WALLET_CATEGORY_THRESHOLDS_CREDITS = (100, 10_000)

def wallet_category(bridged_credits: float) -> str:
    low_max, medium_max = WALLET_CATEGORY_THRESHOLDS_CREDITS
    if bridged_credits < low_max:
        return "low"
    if bridged_credits < medium_max:
        return "medium"
    return "high"

def normalize_request_market_constraints(work: Any) -> dict[str, Any]:
    request = dict(work) if isinstance(work, dict) else {}
    ring = _normalize_market_token(
        request.get("ring", request.get("partition", "ring-1")),
        field_name="request work ring",
    )
    capabilities = _normalize_market_tokens(
        request.get("capabilities", request.get("required_capabilities", [])),
        field_name="request capability",
    )
    try:
        model, operation, required_operations = request_contract(request)
    except ModelContractError as exc:
        raise StableHubWorkerSessionError(str(exc)) from exc
    minimum = (exact_selection_credit_wei(request["min_worker_bridge_credits"], field_name="min_worker_bridge_credits")
               if "min_worker_bridge_credits" in request else 0)
    max_price_raw = request.get("max_price")
    max_price = normalize_price(max_price_raw, field_name="request max_price") if max_price_raw is not None else None
    return {
        "ring": ring,
        "partition": ring,
        "capabilities": capabilities,
        "model": model,
        "operation": operation,
        "required_operations": list(required_operations),
        "max_price": max_price,
        "min_worker_bridge_credit_wei": minimum,
        "session_id": str(request.get("session_id") or ""),
        "context_tokens": max(0, int(request.get("context_tokens") or 0)),
        "min_reliability": (max(0.0, min(1.0, float(request["min_reliability"])))
                            if request.get("min_reliability") is not None else None),
        "exclude_wallet_categories": [c for c in
            (str(v).strip().lower() for v in (request.get("exclude_wallet_categories") or []))
            if c in WALLET_CATEGORIES],
    }


def stable_partition_key_for_work(work: Any) -> str:
    return str(normalize_request_market_constraints(work)["partition"])


