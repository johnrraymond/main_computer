from main_computer.worker_market_backend import *
def test_effective_price_discount():
    assert effective_price(10, 0.75, 0.44) == 5.8
    assert effective_price(10, 0.75, 1.0) == 10.0
def test_profile_roundtrip_and_validation():
    p = WorkerProfile(); s = p.update(dial=1.0, base_price=10)
    assert s["discount_dial"] == 1.0
    assert p.shape(0.5)["effective_price"] == 5.0
    try:
        p.update(dial=3); assert False
    except ValueError: pass
def test_stable_metrics_aggregates_only():
    m = stable_metrics([{"overall":0.5,"samples":10},{"overall":1.0,"samples":30}], 7)
    assert "mean_overall_reliability" not in m and m["reliability_buckets"]["0.5-0.7"] == "suppressed"
    assert "wallet" not in str(m)
def test_closest_accept_and_reject():
    ms=[{"worker_id":"w1","misses":[{"kind":"price"}]}]
    assert closest_accept(ms,"w1")["accepted"]
    assert not closest_accept(ms,"w9")["accepted"]
def test_market_values_sources_and_unavailable():
    v = market_values_shape()
    assert v["reliabilitySource"]=="unavailable" and v["effectivePrice"]=="unavailable"
    v = market_values_shape(reliability_report={"overall":0.44,"worst_bucket":"large"},
        slot_advertisement={"held_slots":3,"open_slots":1},
        profile=WorkerProfile(base_price=10), wallet_category="medium", credits_earned=12.5)
    assert v["reliabilitySource"]=="hub-kept" and v["slotsHeld"]==3
    assert v["effectivePrice"]=="5.8" and v["walletCategory"]=="medium"
def test_process_boundary_kill_observed():
    b = WorkerProcessBoundary()
    assert b.start()["outcome"]=="running" and b.status()["state"]=="running"
    r = b.kill(); assert r["outcome"]=="observed-dead"
    assert b.status()["state"]=="stopped" and b.receipts
def test_hub_endpoints_wired():
    from pathlib import Path
    hub = Path("main_computer/stable_hub.py").read_text()
    assert "/api/hub/v1/market/metrics" in hub
    assert "/profile" in hub and "WorkerProfile" in hub
    assert "/api/hub/v1/market/closest/accept" in hub
def test_open_slot_semantics_split():
    v = market_values_shape(slot_advertisement={"slots":[{"session_id":"a"}],"open_slots":49})
    assert v["slotsHeld"] == 1
    assert v["openAdvertisementSlot"] == 1
    assert v["freeSlotCapacity"] == 49
    assert "openSlots" not in v
def test_dict_overall_shapes():
    m = stable_metrics([{"overall":{"score":0.544,"samples":18,"worst_bucket":"medium<=8k"}}], 3)
    assert "mean_overall_reliability" not in m and m["total_samples_bucket"] == 1
    v = market_values_shape(reliability_report={"overall":{"score":0.544,"samples":18,"worst_bucket":"medium<=8k"}})
    assert v["reliabilityOverall"] == "0.544" and v["reliabilityWorst"] == "medium<=8k"

def test_worker_diagnosis_reasons():
    from main_computer.worker_market_backend import worker_diagnosis, WorkerProfile
    d = worker_diagnosis(reliability_report={"overall": {"score": 0.44, "samples": 9}},
                         profile=WorkerProfile(dial=0.75, base_price=20),
                         metrics={"live_workers": 5, "total_samples": 100,
                                  "mean_overall_reliability": 0.8},
                         live=True, slots_held=49, wallet_category="low")
    reasons = [r["reason"] for r in d["reasons"]]
    assert "reliability_below_prior" in reasons
    assert "base_price_high" in reasons
    assert "slots_full" in reasons
    assert "wallet_category_low" in reasons
    assert all(r["lever"] for r in d["reasons"])

def test_demand_buckets_rpm():
    from main_computer.worker_market_backend import demand_buckets
    now = 10000.0
    d = demand_buckets([now - 10] * 7 + [now - 90] * 2, now)
    assert d["requests_per_minute_bucket"] == 2  # 5-19
    assert d["demand_trend"] == "rising"
    assert demand_buckets([], now)["requests_per_minute_bucket"] == 0

def test_price_buckets_suppressed():
    from main_computer.worker_market_backend import price_buckets
    b = price_buckets([10, 10, 10, 50])
    assert b["base_price_buckets"]["10-25"] == 3
    assert b["base_price_buckets"]["25-100"] == "suppressed"
