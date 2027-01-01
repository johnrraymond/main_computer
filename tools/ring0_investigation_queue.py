"""Ring0 investigation queue (R0-04).

Screen positives enter as candidates, never findings. Exact confirmation
decides: confirmed contradiction records contradicted history and yields a
bad-apple finding; clean adjudication records verified and clears the
candidate. Latency from enqueue to decision is measured per candidate.
"""
import time
from collections import deque

class InvestigationQueue:
    def __init__(self, adjudicate, record=None):
        self.adjudicate = adjudicate      # candidate -> {"confirmed": pos|None}
        self.record = record              # (wallet, adjudication) -> None
        self.pending = deque()
        self.decisions = []

    def enqueue(self, wallet, prompt, tokens, candidates, screen):
        item = {"wallet": wallet, "prompt": prompt, "tokens": tokens,
                "candidates": list(candidates), "screen": screen,
                "enqueued_at": time.perf_counter()}
        self.pending.append(item)
        return item

    def process_one(self):
        if not self.pending:
            return None
        item = self.pending.popleft()
        result = self.adjudicate(item)
        latency = time.perf_counter() - item["enqueued_at"]
        finding = result.get("confirmed") is not None
        if self.record is not None:
            self.record(item["wallet"], result)
        decision = {"wallet": item["wallet"], "screen": item["screen"],
                    "confirmed": result.get("confirmed"),
                    "finding": "bad_apple" if finding else "cleared",
                    "latency_seconds": latency}
        self.decisions.append(decision)
        return decision

    def process_all(self):
        out = []
        while self.pending:
            out.append(self.process_one())
        return out

    def summary(self):
        lat = [d["latency_seconds"] for d in self.decisions]
        return {"pending": len(self.pending), "decided": len(self.decisions),
                "bad_apples": sum(1 for d in self.decisions if d["finding"] == "bad_apple"),
                "cleared": sum(1 for d in self.decisions if d["finding"] == "cleared"),
                "mean_latency_seconds": (sum(lat) / len(lat)) if lat else None}


def feed_screen_positives(queue, wallet, prompt, tokens, screen_results):
    """Enqueue every screen positive as a candidate; screens decide nothing."""
    enqueued = 0
    for screen, positions in screen_results.items():
        if positions:
            queue.enqueue(wallet, prompt, tokens, sorted(positions), screen=screen)
            enqueued += 1
    return enqueued
