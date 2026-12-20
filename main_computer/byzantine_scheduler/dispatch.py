"""BS01D Monitor dispatch policy seam.

Priority: critical containment > user-reported response > worker
investigation > recovery prerequisite > routine. Priority burst reserves
one-in-four for Routine; per-user fairness within class; pause preserves
obligations and age. Pure policy: no live Monitor import in core.
"""
from __future__ import annotations

CLASSES = ("critical", "reported_response", "worker_investigation",
           "recovery_prerequisite", "routine")
MAX_PRIORITY_BURST = 3


class DispatchQueue:
    def __init__(self, workers=1):
        if not 1 <= workers <= 8:
            raise ValueError("workers must be 1..8")
        self.workers = workers
        self.paused = False
        self.items = []          # dicts: id, cls, owner, tick, seq
        self._seq = 0
        self._burst = 0
        self._last_owner = {}

    def enqueue(self, item_id, cls, owner, tick):
        if cls not in CLASSES:
            raise ValueError(f"unknown dispatch class {cls}")
        if any(i["id"] == item_id for i in self.items):
            return False  # no duplicate dispatch
        self._seq += 1
        self.items.append({"id": item_id, "cls": cls, "owner": owner,
                           "tick": tick, "seq": self._seq})
        return True

    def pause(self):
        self.paused = True

    def resume(self):
        self.paused = False

    def _pick(self, candidates):
        # Per-user fairness: prefer owner not served last in this class.
        cls = candidates[0]["cls"]
        fresh = [c for c in candidates if c["owner"] != self._last_owner.get(cls)]
        pick = sorted(fresh or candidates, key=lambda c: c["seq"])[0]
        self._last_owner[cls] = pick["owner"]
        return pick

    def dispatch_next(self):
        if self.paused or not self.items:
            return None
        routine = [i for i in self.items if i["cls"] == "routine"]
        non_routine = [i for i in self.items if i["cls"] != "routine"]
        if routine and (not non_routine or self._burst >= MAX_PRIORITY_BURST):
            pick = self._pick(routine)
            self._burst = 0
        else:
            best_cls = min((i["cls"] for i in non_routine), key=CLASSES.index)
            pick = self._pick([i for i in non_routine if i["cls"] == best_cls])
            self._burst += 1
        self.items.remove(pick)
        return pick

    def drain(self):
        order = []
        while True:
            pick = self.dispatch_next()
            if pick is None:
                return order
            order.append(pick["id"])

    def status(self):
        return {"workers": self.workers, "paused": self.paused,
                "pending": len(self.items),
                "oldest_tick": min((i["tick"] for i in self.items), default=None)}
