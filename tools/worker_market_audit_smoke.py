"""Bare: python -u -m tools.worker_market_audit_smoke
Exercises backend shapes, process boundary, oracle, DSL intents,
endpoint wiring presence. Lab footer + screenshot remain user evidence.
"""
from __future__ import annotations
import json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from main_computer.worker_market_backend import (
    WorkerProfile, WorkerProcessBoundary, closest_accept,
    market_values_shape, stable_metrics, worker_diagnosis, selection_likelihood)
from tools.mcel_worker_layout_oracle import check_observation

def main() -> int:
    claims = []
    def claim(name, ok, evidence=""):
        claims.append({"name": name, "pass": bool(ok), "evidence": str(evidence)})
    v = market_values_shape(reliability_report={"overall":0.44,"worst_bucket":"large"},
        slot_advertisement={"slots":[{"session_id":"a"}],"open_slots":49},
        profile=WorkerProfile(base_price=10), wallet_category="medium", credits_earned=3)
    claim("market-values-live", v["effectivePrice"]=="5.8" and v["openAdvertisementSlot"]==1
          and v["freeSlotCapacity"]==49, v)
    claim("metrics-aggregates", "mean_overall_reliability" not in stable_metrics([{"overall":0.44,"samples":9}],1))
    import time as _t
    metrics = stable_metrics([{"overall":0.44,"samples":9},{"overall":0.9,"samples":50},
        {"overall":0.85,"samples":40},{"overall":0.8,"samples":30}], 7,
        request_times=[_t.time()-5]*7, base_prices=[10,10,10,50])
    claim("hub-emits-bucketed-market-values",
          metrics["requests_per_minute_bucket"]==2 and metrics["demand_trend"] in {"rising","flat","falling"}
          and metrics["base_price_buckets"]["10-25"]==3
          and "mean_overall_reliability" not in metrics, metrics)
    diag = worker_diagnosis(reliability_report={"overall":{"score":0.44,"samples":9}},
        profile=WorkerProfile(base_price=20), metrics=metrics, live=True, wallet_category="low")
    claim("hub-diagnosis-intelligence",
          any(r["reason"]=="reliability_below_prior" and r["lever"] for r in diag["reasons"]), diag["reasons"])
    like = selection_likelihood(reliability_report={"overall":{"score":0.44,"samples":9}},
        profile=WorkerProfile(base_price=20), metrics=metrics, live=True)
    claim("setting-time-likelihood-explanation",
          like["likelihood_bucket"]=="unlikely" and bool(like["reasons"]), like["likelihood_bucket"])
    claim("closest-accept", closest_accept([{"worker_id":"w1","misses":[]}],"w1")["accepted"])
    # Ownership closure: page preference published in market profile ->
    # durable Hub profile (shared store, account-keyed) -> selection
    # effective price -> candidate price settlement charges.
    try:
        from types import SimpleNamespace
        from main_computer.stable_hub_worker_sessions import (
            InMemoryStableWorkerSessionStore, StableHubWorkerMarketDirectory)
        store = InMemoryStableWorkerSessionStore()
        topo = SimpleNamespace(cluster_id="smoke",
            hub_by_id=lambda hid: SimpleNamespace(hub_id=hid, hub_url="http://127.0.0.1:8870"))
        d1 = StableHubWorkerMarketDirectory(topology=topo, hub_id="hub1", store=store)
        d1.record_worker_live(worker_id="conn1",
            owner={"connection_id":"conn1","owner_hub_id":"hub1","owner_hub_url":"http://127.0.0.1:8870","lease_epoch":1},
            market_profile={"rings":["ring-3"],"capabilities":["chat.completions"],
                "models":["m"],"price":{"amount":"10","unit":"credit"},
                "discount_dial":1.0,"base_price":10.0},
            worker_msk_id="k", worker_wallet_address="0xabc", worker_account_id="0xabc",
            assigned_ring=3)
        d1.record_reliability_outcome(worker_id="conn1", context_tokens=100, outcome=0.0)
        # Second Hub over the same store sees the published profile.
        d2 = StableHubWorkerMarketDirectory(topology=topo, hub_id="hub2", store=store)
        prof = d2.get_worker_profile("0xabc") or {}
        sel = d2.select_worker_for_work({"ring":"ring-3","capabilities":["chat.completions"],
            "model":"m","context_tokens":100})
        claim("ownership-profile-to-selection",
              prof.get("discount_dial")==1.0 and prof.get("source")=="hub-published-profile"
              and sel is not None and sel.get("pricing",{}).get("source")=="hub-effective-price"
              and float(sel["price"]["amount"]) < 10.0,
              {"profile": prof, "price": (sel or {}).get("price"), "pricing": (sel or {}).get("pricing")})
    except Exception as exc:
        claim("ownership-profile-to-selection", False, repr(exc))
    b = WorkerProcessBoundary(); b.start(); r = b.kill()
    claim("process-kill-observed", r["outcome"]=="observed-dead", r)
    claim("oracle", check_observation({
        "worker-market-values":{"zone":"workspace","visible":True},
        "refresh-market-values":{"zone":"tools","visible":True},
        "pause-selling":{"zone":"tools","visible":True}})==[])
    dsl = (ROOT/"mcel_apps/worker/application.js").read_text()
    claim("page-control-intents", "kill-worker" in dsl and "restart-worker" in dsl
          and "pause-selling" in dsl)
    hub = (ROOT/"main_computer/stable_hub.py").read_text()
    claim("hub-endpoints-wired", all(x in hub for x in
          ["/api/hub/v1/market/metrics","/profile","/api/hub/v1/market/closest/accept","/diagnosis"]))
    lab = (ROOT/"tools/stable_hub_lab/run_lab.py").read_text()
    claim("lab-endpoint-exercise-wired", "market_metrics_endpoint_live" in lab
          and "worker_profile_endpoint_live" in lab and "closest_accept_endpoint_live" in lab and "worker_diagnosis_endpoint_live" in lab)
    try:
        from main_computer.mcel_worker_application import compile_worker_application, render_worker_page
        compile_worker_application()
        html = render_worker_page(canonical=True)
        claim("worker-page-compiles-renders", len(html) > 1000, len(html))
    except Exception as exc:
        claim("worker-page-compiles-renders", False, repr(exc))
    from main_computer.worker_market_backend import (bootstrap_recovery_proof,
        demand_buckets_by_partition, beta_price, effective_cost, terminal_outcome, NanoJevScorer)
    proof = bootstrap_recovery_proof()
    claim("bootstrap-recovery-sybil", proof["sybil"]["unprofitable"] and proof["exploration_share"]==0.10, proof)
    claim("partition-demand-buckets", demand_buckets_by_partition([{"ring":3,"model":"m"}]*7)=={"ring3:m":"5-19"})
    claim("beta-effective-cost", beta_price(18000)>0 and effective_cost(10,0.5)>effective_cost(10,0.9))
    claim("slow-early-outcomes", terminal_outcome(10,1)=="slow" and terminal_outcome(1,1,False)=="early_termination")
    claim("nanojev-shadow-seam", NanoJevScorer().score("x")["authorizes_blackball"] is False)
    ok = all(c["pass"] for c in claims)
    for c in claims:
        print(f"{'PASS' if c['pass'] else 'FAIL'} {c['name']} {c['evidence']}", flush=True)
    print(json.dumps({"ok": ok, "claims": claims,
        "user_evidence_owed": ["lab footer proof lines", "worker screenshot/twiddle"]}, indent=2))
    return 0 if ok else 1
if __name__ == "__main__":
    raise SystemExit(main())
