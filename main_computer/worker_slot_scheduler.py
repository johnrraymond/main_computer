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
    def __init__(self, tiers=TIERS, max_slots=MAX_SLOTS):
        self.tiers = list(tiers)
        self.max_slots = max_slots
        self.sessions: dict[str, dict[str, Any]] = {}
        self.generating: str | None = None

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
                                         cached_tokens=int(context_tokens), tier=tier)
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
