"""Hub-kept worker reliability metrics, bucketed by workload.

The Hub observes every session outcome; it keeps the metrics. Score per
context bucket plus overall (sample-weighted, worst bucket named).
Seeded by tuning loop (tools/worker_slot_scheduler_smoke, 243 combos,
3 seeds; objectives completed work tokens + global earnings, which
agree): gentle failure, fast recovery, strong history blend.
Recent EMA blended with long-run historical rate; evidence shrinkage
toward prior for selection. Bootstrap: score 1.0, zero samples,
effective = prior until evidence accumulates.
"""
from __future__ import annotations
from typing import Any

CONTEXT_BUCKETS = [(0, 2048, "small<=2k"), (2048, 8192, "medium<=8k"),
                   (8192, 32768, "large<=32k"), (32768, None, "huge>32k")]
PRIOR = 0.5  # user decision 2026-12-20: newcomers below established souls; anti-Sybil
PRIOR_WEIGHT = 20
UP_RATE = 0.16
DOWN_RATE = 0.15
HIST_BLEND = 0.6

def context_bucket(context_tokens: int) -> str:
    for lo, hi, name in CONTEXT_BUCKETS:
        if context_tokens >= lo and (hi is None or context_tokens < hi):
            return name
    return CONTEXT_BUCKETS[-1][2]

def empty_reliability() -> dict[str, Any]:
    return {"buckets": {name: {"score": 1.0, "hist": 1.0, "samples": 0}
                        for _, _, name in CONTEXT_BUCKETS}}

def record_outcome(reliability: dict[str, Any] | None, *,
                   context_tokens: int, outcome: float) -> dict[str, Any]:
    rel = reliability if isinstance(reliability, dict) and "buckets" in reliability else empty_reliability()
    bucket = context_bucket(int(context_tokens or 0))
    entry = rel["buckets"].setdefault(bucket, {"score": 1.0, "hist": 1.0, "samples": 0})
    outcome = max(0.0, min(1.0, float(outcome)))
    rate = UP_RATE if outcome >= entry["score"] else DOWN_RATE
    entry["score"] = round(entry["score"] + rate * (outcome - entry["score"]), 6)
    n = int(entry["samples"])
    hist = float(entry.get("hist", entry["score"]))
    entry["hist"] = round((hist * n + outcome) / (n + 1), 6) if n else outcome
    entry["samples"] = n + 1
    return rel

def effective_score(entry: dict[str, Any]) -> float:
    """Selection score: history-blended, evidence-shrunk toward prior."""
    n = int(entry.get("samples", 0))
    blended = (1 - HIST_BLEND) * float(entry.get("score", 1.0)) \
        + HIST_BLEND * float(entry.get("hist", entry.get("score", 1.0)))
    return round((blended * n + PRIOR * PRIOR_WEIGHT) / (n + PRIOR_WEIGHT), 6)

def reliability_report(reliability: dict[str, Any] | None) -> dict[str, Any]:
    rel = reliability if isinstance(reliability, dict) and "buckets" in reliability else empty_reliability()
    buckets = {}
    total = 0; weighted = 0.0
    for _, _, name in CONTEXT_BUCKETS:
        e = rel["buckets"].get(name) or {"score": 1.0, "hist": 1.0, "samples": 0}
        buckets[name] = {"score": effective_score(e), "recent": round(float(e["score"]), 3),
                         "hist": round(float(e.get("hist", e["score"])), 3),
                         "samples": int(e["samples"])}
        total += int(e["samples"]); weighted += effective_score(e) * int(e["samples"])
    overall = weighted / total if total else PRIOR
    worst = min(buckets, key=lambda n: buckets[n]["score"])
    return {"buckets": buckets,
            "overall": {"score": round(overall, 3), "samples": total,
                        "worst_bucket": worst, "worst_score": buckets[worst]["score"]}}
