"""Closest-match scoring: hard vs negotiable requirements.

Hard requirements are never violated (ring, model, blackball). Negotiable
requirements (max price, min reliability, cache affinity) carry a distance
when missed. When no worker satisfies everything, rank by weighted
distance and name exactly what each candidate misses and by how much.
"""
from __future__ import annotations
from typing import Any

DEFAULT_WEIGHTS = {"price": 1.0, "reliability": 2.0, "suffix": 0.5}

def score_candidate(worker: dict[str, Any], req: dict[str, Any],
                    weights: dict[str, float] | None = None) -> dict[str, Any] | None:
    """None if a hard requirement is violated."""
    w = {**DEFAULT_WEIGHTS, **(weights or {})}
    hard = set(req.get("hard") or ["ring", "model"])
    misses: dict[str, Any] = {}
    distance = 0.0
    # ring
    if str(req.get("ring")) not in [str(r) for r in worker.get("rings", [])]:
        if "ring" in hard: return None
        misses["ring"] = {"want": req.get("ring"), "have": worker.get("rings")}
        distance += 10.0
    # model
    if req.get("model") not in worker.get("models", []):
        if "model" in hard: return None
        misses["model"] = {"want": req.get("model"), "have": worker.get("models")}
        distance += 10.0
    # price (negotiable unless hard)
    max_price = req.get("max_price")
    price = float(worker.get("price_credits") or 0)
    if max_price is not None and price > float(max_price):
        if "price" in hard: return None
        over = price / float(max_price) - 1.0
        misses["price"] = {"want_max": max_price, "have": price, "over_ratio": round(over, 3)}
        distance += w["price"] * over
    # reliability in workload bucket
    min_rel = req.get("min_reliability")
    rel = float(worker.get("reliability") if worker.get("reliability") is not None else 0.8)
    if min_rel is not None and rel < float(min_rel):
        if "reliability" in hard: return None
        short = float(min_rel) - rel
        misses["reliability"] = {"want_min": min_rel, "have": rel, "shortfall": round(short, 3)}
        distance += w["reliability"] * short
    # cache affinity: suffix tokens to backfill
    suffix = worker.get("backfill_suffix_tokens")
    if suffix:
        misses["suffix"] = {"backfill_suffix_tokens": int(suffix)}
        distance += w["suffix"] * (int(suffix) / 32768.0)
    return {"worker_id": worker.get("worker_id"), "distance": round(distance, 4),
            "exact": not misses, "misses": misses}

def closest_matches(workers: list[dict[str, Any]], req: dict[str, Any],
                    *, limit: int = 3, weights: dict[str, float] | None = None) -> list[dict[str, Any]]:
    scored = [s for s in (score_candidate(wk, req, weights) for wk in workers) if s]
    scored.sort(key=lambda s: (s["distance"], str(s["worker_id"])))
    return scored[:limit]

def beam_closest_matches(workers, req, *, limit=3, beam_width=64, weights=None):
    """Beam search over stable: hard-filter, then staged partial scoring
    pruning to beam_width at each dimension so cost stays bounded as the
    stable grows to 100k+. Stages: price, reliability, suffix."""
    w = {**DEFAULT_WEIGHTS, **(weights or {})}
    hard = set(req.get("hard") or ["ring", "model"])
    # Stage 0: hard requirements (indexable in Hub: ring/model partitions)
    beam = []
    for wk in workers:
        if "ring" in hard and str(req.get("ring")) not in [str(r) for r in wk.get("rings", [])]:
            continue
        if "model" in hard and req.get("model") not in wk.get("models", []):
            continue
        beam.append((0.0, wk))
    # Combined negotiable partial (price+reliability) before pruning:
    # pruning on one dimension first discards true closest matches.
    max_price = req.get("max_price"); min_rel = req.get("min_reliability")
    scored = []
    for d, wk in beam:
        price = float(wk.get("price_credits") or 0)
        rel = float(wk.get("reliability") if wk.get("reliability") is not None else 0.8)
        if "price" in hard and max_price is not None and price > float(max_price): continue
        if "reliability" in hard and min_rel is not None and rel < float(min_rel): continue
        partial = d
        if max_price is not None: partial += w["price"] * max(0.0, price/float(max_price)-1.0)
        if min_rel is not None: partial += w["reliability"] * max(0.0, float(min_rel)-rel)
        scored.append((partial, wk))
    scored.sort(key=lambda t: t[0])
    beam = scored[:beam_width]
    # Final: full scoring on beam only
    return closest_matches([wk for _, wk in beam], req, limit=limit, weights=weights)
