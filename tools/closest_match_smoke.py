"""Smoke: closest-match scoring in isolation. No Hub, no lab."""
from main_computer.closest_match import closest_matches, score_candidate

WORKERS = [
    dict(worker_id="exact", rings=["ring-2"], models=["echo"], price_credits=0.03, reliability=0.95, backfill_suffix_tokens=0),
    dict(worker_id="pricey", rings=["ring-2"], models=["echo"], price_credits=0.06, reliability=0.99, backfill_suffix_tokens=0),
    dict(worker_id="shaky", rings=["ring-2"], models=["echo"], price_credits=0.02, reliability=0.55, backfill_suffix_tokens=0),
    dict(worker_id="cold-cache", rings=["ring-2"], models=["echo"], price_credits=0.03, reliability=0.95, backfill_suffix_tokens=18248),
    dict(worker_id="wrong-ring", rings=["ring-3"], models=["echo"], price_credits=0.01, reliability=0.99, backfill_suffix_tokens=0),
    dict(worker_id="wrong-model", rings=["ring-2"], models=["other"], price_credits=0.01, reliability=0.99, backfill_suffix_tokens=0),
]
REQ = dict(ring="ring-2", model="echo", max_price=0.04, min_reliability=0.9,
           hard=["ring", "model"])

def main() -> int:
    checks = []
    ranked = closest_matches(WORKERS, REQ, limit=10)
    ids = [r["worker_id"] for r in ranked]
    checks.append(("exact_first", ids[0] == "exact" and ranked[0]["exact"]))
    checks.append(("hard_ring_excluded", "wrong-ring" not in ids))
    checks.append(("hard_model_excluded", "wrong-model" not in ids))
    by_id = {r["worker_id"]: r for r in ranked}
    checks.append(("price_miss_named", by_id["pricey"]["misses"]["price"]["over_ratio"] == 0.5))
    checks.append(("reliability_miss_named", by_id["shaky"]["misses"]["reliability"]["shortfall"] == 0.35))
    checks.append(("suffix_miss_named", by_id["cold-cache"]["misses"]["suffix"]["backfill_suffix_tokens"] == 18248))
    # reliability shortfall weighted heavier than price overage:
    # shaky distance 0.70 > pricey 0.50 > cold-cache ~0.28
    checks.append(("distance_order", ids == ["exact", "cold-cache", "pricey", "shaky"]))
    # negotiable ring: wrong-ring becomes offerable with named miss
    req2 = dict(REQ, hard=["model"])
    ids2 = [r["worker_id"] for r in closest_matches(WORKERS, req2, limit=10)]
    checks.append(("negotiable_ring_offerable", "wrong-ring" in ids2))
    # hard price: pricey excluded
    req3 = dict(REQ, hard=["ring", "model", "price"])
    ids3 = [r["worker_id"] for r in closest_matches(WORKERS, req3, limit=10)]
    checks.append(("hard_price_excluded", "pricey" not in ids3))
    # no candidates at all
    checks.append(("empty_stable", closest_matches([], REQ) == []))
    for name, ok in checks:
        print(f"{'PASS' if ok else 'FAIL'} {name}", flush=True)
    print("ranked:", [(r["worker_id"], r["distance"], list(r["misses"])) for r in ranked], flush=True)
    ok = all(v for _, v in checks)
    print("CLOSEST-MATCH SMOKE", "PASS" if ok else "FAIL", flush=True)
    return 0 if ok else 1

if __name__ == "__main__":
    raise SystemExit(main())
