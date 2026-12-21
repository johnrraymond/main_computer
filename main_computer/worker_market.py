"""Worker/requester market: unified slot advertisement and suffix matching.

Scheme (pretty_docs/worker-requester-scheme.md):
- 50 advertisement slots per worker, at most 49 held, one always open.
- Open slot = advertisement at 0 cached tokens, claimable only with work.
- Matching by suffix = context - cached, pricing suffix prefill + switch.
- Price per generated token k0 + beta*C, beta from calibrated alpha.
- Enforcement by backfill withholding (requester sends only suffix).
"""
from __future__ import annotations
from typing import Any

MAX_SLOTS = 50
TIERS = ("gpu", "ram", "disk")

def normalize_advertisement(payload: Any) -> dict[str, Any]:
    """Validate/cap a worker market advertisement. Returns {} if absent."""
    if not isinstance(payload, dict):
        return {}
    slots_in = payload.get("slots") if isinstance(payload.get("slots"), list) else []
    held = []
    for slot in slots_in:
        if not isinstance(slot, dict):
            continue
        session = str(slot.get("session_id") or "").strip()
        try:
            cached = max(0, int(slot.get("cached_tokens") or 0))
        except (TypeError, ValueError):
            cached = 0
        if not session or cached == 0:
            continue  # open slots are implicit, never advertised as held
        tier = str(slot.get("tier") or "gpu").strip().lower()
        if tier not in TIERS:
            tier = "gpu"
        try:
            switch = max(0.0, float(slot.get("switch_time_s") or 0.0))
        except (TypeError, ValueError):
            switch = 0.0
        held.append({"session_id": session, "cached_tokens": cached,
                     "tier": tier, "switch_time_s": switch})
    held.sort(key=lambda s: -s["cached_tokens"])
    held = held[: MAX_SLOTS - 1]  # one slot always open
    cal = payload.get("calibration") if isinstance(payload.get("calibration"), dict) else {}
    def _f(key):
        try:
            return max(0.0, float(cal.get(key) or 0.0))
        except (TypeError, ValueError):
            return 0.0
    return {
        "slots": held,
        "open_slots": MAX_SLOTS - len(held),
        "calibration": {
            "t0_s": _f("t0_s"), "alpha_s_per_context_token": _f("alpha_s_per_context_token"),
            "prefill_a_s_per_token": _f("prefill_a_s_per_token"),
            "prefill_b_s_per_token_sq": _f("prefill_b_s_per_token_sq"),
            "max_context_tokens": int(_f("max_context_tokens")),
            "beta_credits_per_context_token": _f("beta_credits_per_context_token"),
            "k0_credits_per_token": _f("k0_credits_per_token"),
        },
    }

def suffix_tokens(advertisement: dict[str, Any], session_id: str, context_tokens: int) -> int | None:
    """Tokens requester must backfill. None if worker cannot take work."""
    context = max(0, int(context_tokens or 0))
    for slot in advertisement.get("slots", []):
        if slot["session_id"] == session_id:
            return max(0, context - slot["cached_tokens"])
    if advertisement.get("open_slots", 0) > 0:
        return context  # open slot: cached 0
    return None

def match_cost_s(advertisement: dict[str, Any], session_id: str, context_tokens: int) -> float | None:
    """Suffix prefill + switch time, seconds. Lower is better."""
    suffix = suffix_tokens(advertisement, session_id, context_tokens)
    if suffix is None:
        return None
    cal = advertisement.get("calibration", {})
    a = cal.get("prefill_a_s_per_token", 0.0)
    b = cal.get("prefill_b_s_per_token_sq", 0.0)
    ctx = max(0, int(context_tokens or 0))
    cached = ctx - suffix
    prefill = (a * ctx + b * ctx * ctx) - (a * cached + b * cached * cached)
    switch = 0.0
    for slot in advertisement.get("slots", []):
        if slot["session_id"] == session_id:
            switch = slot["switch_time_s"]
    return max(0.0, prefill) + switch

def price_credits(advertisement: dict[str, Any], context_tokens: int, decode_tokens: int) -> float:
    cal = advertisement.get("calibration", {})
    per_token = cal.get("k0_credits_per_token", 0.0) + \
        cal.get("beta_credits_per_context_token", 0.0) * max(0, int(context_tokens or 0))
    return per_token * max(0, int(decode_tokens or 0))

# Price calibration: Ring 1 is the market numeraire (Ring 0 reserved for
# entitled requesters/workers, not a market signal). 10x across rings:
# ring1 = 10, ring2 = 1, ring3 = 0.1 (credits per GPU-second at reference).
RING_PRICE_CREDITS_PER_GPU_S = {1: 10.0, 2: 1.0, 3: 0.1}

def ring_price(ring: int) -> float:
    return RING_PRICE_CREDITS_PER_GPU_S[int(ring)]

def beta_for_ring(alpha_s_per_context_token: float, ring: int) -> float:
    """Rent beta (credits per generated token per context token)."""
    return alpha_s_per_context_token * ring_price(ring)

def k0_for_ring(t0_s: float, ring: int) -> float:
    return t0_s * ring_price(ring)
