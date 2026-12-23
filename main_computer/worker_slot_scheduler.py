"""Worker-side slot scheduler: cache inventory, admission, eviction.

50 advertisement slots, at most 49 held, one always open. Tiers
GPU/RAM/disk with token capacities and switch times. Smallest-first
eviction, tier demotion under pressure, never evict generating session.
Emits advertisement the Hub already accepts.
"""
from __future__ import annotations
from typing import Any

MAX_SLOTS = 50
TIERS = [("gpu", 60_000, 0.0), ("ram", 400_000, 0.5), ("disk", 4_000_000, 3.0)]

class WorkerSlotScheduler:
    def __init__(self, tiers=TIERS, max_slots=MAX_SLOTS,
                 preserve_threshold=1000, max_idle_hold_s=1800,
                 advertised_cap=100, preset="maximum_earnings"):
        self.tiers = list(tiers)
        self.max_slots = max_slots
        self.sessions: dict[str, dict[str, Any]] = {}
        self.generating: str | None = None
        self.preserve_threshold = preserve_threshold
        self.max_idle_hold_s = max_idle_hold_s
        self.advertised_cap = advertised_cap
        self.preset = preset
        self.clock = 0.0

    def tick(self, seconds):
        self.clock += seconds
        expired = [sid for sid, s in self.sessions.items()
                   if sid != self.generating
                   and self.clock - s.get("last_used", 0) > self.max_idle_hold_s
                   and s["cached_tokens"] < self.preserve_threshold]
        for sid in expired:
            del self.sessions[sid]
        return expired

    def expected_value(self, session_id, return_prob=0.5,
                       win_prob=0.8, opportunity_cost_s=0.001):
        saved = self.value(session_id)
        return return_prob * win_prob * saved - opportunity_cost_s

    def should_preserve(self, session_id, **kw):
        s = self.sessions.get(session_id)
        if s is None:
            return False
        if s["cached_tokens"] >= self.preserve_threshold:
            return True
        return self.expected_value(session_id, **kw) > 0

    def diagnostics(self):
        return {
            "preset": self.preset,
            "held": len(self.sessions),
            "open_slots": self.max_slots - len(self.sessions),
            "preserve_threshold": self.preserve_threshold,
            "max_idle_hold_s": self.max_idle_hold_s,
            "advertised_cap": self.advertised_cap,
            "sessions": [
                {"session_id": sid, "cached_tokens": s["cached_tokens"],
                 "tier": s["tier"], "value_s": round(self.value(sid), 3),
                 "age_s": round(self.clock - s.get("last_used", 0), 1)}
                for sid, s in sorted(self.sessions.items())],
            "invariants": self.invariants(),
        }

    def value(self, session_id):
        s = self.sessions.get(session_id)
        if s is None:
            return 0.0
        # expected saved seconds, 35b prefill measured 2026-12-22
        ready = s["cached_tokens"]
        return 0.002972120632611802 * ready + 4.765981960189995e-09 * ready * ready

    def evict_lowest_value(self, exclude=None):
        candidates = [s for s in self.sessions.values()
                      if s["session_id"] != exclude
                      and s["session_id"] != self.generating]
        if not candidates:
            return False
        lowest = min(candidates, key=lambda s: self.value(s["session_id"]))
        del self.sessions[lowest["session_id"]]
        return True

    def _tier_used(self, tier):
        return sum(s["cached_tokens"] for s in self.sessions.values() if s["tier"] == tier)

    def _place(self, session_id, tokens):
        for name, cap, _ in self.tiers:
            if self._tier_used(name) + tokens <= cap:
                return name
        return None

    def admit(self, session_id: str, context_tokens: int) -> bool:
        """Claim open slot with actual work. False if full/oversized."""
        if session_id in self.sessions:
            return self.grow(session_id, context_tokens)
        if len(self.sessions) >= self.max_slots - 1:
            return False
        tier = self._place(session_id, context_tokens)
        while tier is None and self._evict_smallest(exclude=session_id):
            tier = self._place(session_id, context_tokens)
        if tier is None:
            return False
        self.sessions[session_id] = dict(session_id=session_id,
                                         cached_tokens=int(context_tokens), tier=tier,
                                         last_used=self.clock)
        return True

    def grow(self, session_id: str, context_tokens: int) -> bool:
        s = self.sessions.get(session_id)
        if s is None:
            return self.admit(session_id, context_tokens)
        delta = int(context_tokens) - s["cached_tokens"]
        if delta <= 0:
            s["cached_tokens"] = int(context_tokens); return True
        cap = dict((n, c) for n, c, _ in self.tiers)[s["tier"]]
        while self._tier_used(s["tier"]) + delta > cap:
            if not self._demote_or_evict(exclude=session_id):
                return False
            if s["tier"] != self.sessions[session_id]["tier"]:
                s = self.sessions[session_id]
        s["cached_tokens"] = int(context_tokens)
        s["last_used"] = self.clock
        return True

    def _demote_or_evict(self, exclude):
        # demote smallest session in fuller tiers first, else evict smallest
        order = [n for n, _, _ in self.tiers]
        candidates = [s for s in self.sessions.values()
                      if s["session_id"] != exclude and s["session_id"] != self.generating]
        if not candidates:
            return False
        smallest = min(candidates, key=lambda s: s["cached_tokens"])
        idx = order.index(smallest["tier"])
        if idx + 1 < len(order):
            nxt = order[idx + 1]
            cap = dict((n, c) for n, c, _ in self.tiers)[nxt]
            if self._tier_used(nxt) + smallest["cached_tokens"] <= cap:
                smallest["tier"] = nxt; return True
        del self.sessions[smallest["session_id"]]
        return True

    def _evict_smallest(self, exclude=None):
        candidates = [s for s in self.sessions.values()
                      if s["session_id"] != exclude and s["session_id"] != self.generating]
        if not candidates:
            return False
        smallest = min(candidates, key=lambda s: s["cached_tokens"])
        del self.sessions[smallest["session_id"]]
        return True

    def release(self, session_id: str) -> None:
        self.sessions.pop(session_id, None)

    def advertisement(self) -> dict[str, Any]:
        switch = dict((n, r) for n, _, r in self.tiers)
        slots = [dict(session_id=s["session_id"], cached_tokens=s["cached_tokens"],
                      tier=s["tier"],
                      switch_time_s=round(switch[s["tier"]] * s["cached_tokens"] / 10_000.0, 4))
                 for s in sorted(self.sessions.values(),
                                 key=lambda s: -s["cached_tokens"])[: self.max_slots - 1]]
        return {"slots": slots, "open_slots": self.max_slots - len(slots)}

    def invariants(self) -> list[str]:
        problems = []
        if len(self.sessions) > self.max_slots - 1:
            problems.append("held exceeds 49")
        for name, cap, _ in self.tiers:
            if self._tier_used(name) > cap:
                problems.append(f"tier {name} over capacity")
        return problems
