"""Hub-lab verification of the worker/requester market pathway.

Disposable lab only: fake registry, temp stores, no live Hub, no model.
Exercises advertisement normalization through the real offer function,
suffix-ranked selection through the real plex service, and quote
backfill recording. Run: python -u -m tools.stable_hub_lab.worker_market_lab
"""
from __future__ import annotations
import json, tempfile
from pathlib import Path

CAL = {"prefill_a_s_per_token": 8.5e-5, "prefill_b_s_per_token_sq": 8e-9,
       "beta_credits_per_context_token": 4.246e-4, "k0_credits_per_token": 0.001}

def worker(node, cached, price=5):
    return {"node_id": node, "status": "available", "models": ["m"],
            "credits_per_request": price,
            "capabilities": {"market_advertisement": {
                "slots": [{"session_id": "chat-1", "cached_tokens": cached,
                           "tier": "ram", "switch_time_s": 0.5}],
                "calibration": CAL}}}

class Registry:
    def status(self):
        return {"workers": [worker("cold-cheap", 0, price=1),
                            worker("warm", 17000, price=9)]}

def main() -> int:
    from main_computer.energy import EnergyCreditLedger
    from main_computer.hub_plex_models import HubAIRequest
    from main_computer.hub_plex_service import AIRequestPlexService
    checks = {}
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        svc = AIRequestPlexService(Registry(), EnergyCreditLedger(root / "ledger.json"),
                                   root=root)
        # Continuation: warm worker must win despite higher flat price.
        req = HubAIRequest.from_payload({
            "model": "m", "account_id": "acct", "max_credits": 10000,
            "messages": [{"role": "user", "content": "continue"}],
            "metadata": {"session_id": "chat-1", "context_tokens": 18248}})
        quote, _ = svc._quote_market_paid_request(req)
        checks["warm_worker_selected"] = quote["selected_worker_node_id"] == "warm"
        checks["backfill_suffix"] = quote["backfill_suffix_tokens"] == 18248 - 17000
        checks["beta_pricing_mode"] = quote["pricing_mode"] == "market_beta_context_v1"
        checks["beta_quote_amount"] = abs(float(quote["quoted_credits"]) - 3099.6) < 2.0
        # New session: open slot, full backfill.
        req2 = HubAIRequest.from_payload({
            "model": "m", "account_id": "acct", "max_credits": 10000,
            "messages": [{"role": "user", "content": "new"}],
            "metadata": {"session_id": "chat-new", "context_tokens": 4000}})
        quote2, _ = svc._quote_market_paid_request(req2)
        checks["open_slot_full_backfill"] = quote2["backfill_suffix_tokens"] == 4000
        # Advertisement cap through real offer normalization.
        from main_computer.hub_plex_service import market_worker_offer_from_payload
        offer = market_worker_offer_from_payload({
            "node_id": "spam", "models": ["m"], "credits_per_request": 5,
            "capabilities": {"market_advertisement": {"slots": [
                {"session_id": f"s{i}", "cached_tokens": 1000}
                for i in range(1000)]}}})
        adv = offer["market_advertisement"]
        checks["slot_cap_49_plus_open"] = len(adv["slots"]) == 49 and adv["open_slots"] == 1
    # --- hardness: bad things happen ---
    from main_computer.worker_market import normalize_advertisement, suffix_tokens
    checks["malformed_advertisement_survives"] = normalize_advertisement(
        {"slots": "junk", "calibration": [1,2]})["open_slots"] == 50
    checks["negative_cached_rejected"] = normalize_advertisement(
        {"slots": [{"session_id": "x", "cached_tokens": -5}]})["slots"] == []
    checks["lying_worker_suffix"] = suffix_tokens(
        normalize_advertisement({"slots": [{"session_id": "chat-1",
        "cached_tokens": 999999}]}), "chat-1", 18248) == 0  # claims all; backfill 0, result must fail verification
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        from main_computer.energy import EnergyCreditLedger
        from main_computer.hub_plex_models import HubAIRequest
        from main_computer.hub_plex_service import AIRequestPlexService
        svc = AIRequestPlexService(Registry(), EnergyCreditLedger(root/"l.json"), root=root)
        req = HubAIRequest.from_payload({
            "model": "m", "account_id": "acct", "max_credits": 10000,
            "idempotency_key": "k1",
            "messages": [{"role": "user", "content": "continue"}],
            "metadata": {"session_id": "chat-1", "context_tokens": 18248}})
        q1, _ = svc._quote_market_paid_request(req)
        # Hub death/restart: new service instance, same stores on disk.
        svc2 = AIRequestPlexService(Registry(), EnergyCreditLedger(root/"l.json"), root=root)
        q2, idem = svc2._quote_market_paid_request(req)
        checks["hub_restart_idempotent_quote"] = idem and q1["quote_id"] == q2["quote_id"]
        # Worker disappears: empty registry must fail cleanly, not crash/hang.
        class Empty:
            def status(self): return {"workers": []}
        svc3 = AIRequestPlexService(Empty(), EnergyCreditLedger(root/"l2.json"), root=root)
        req_gone = HubAIRequest.from_payload({
            "model": "m", "account_id": "acct", "max_credits": 10000,
            "idempotency_key": "k-gone",
            "messages": [{"role": "user", "content": "continue"}],
            "metadata": {"session_id": "chat-1", "context_tokens": 18248}})
        try:
            svc3._quote_market_paid_request(req_gone); checks["worker_gone_clean_failure"] = False
        except ValueError:
            checks["worker_gone_clean_failure"] = True
        # Over-budget beta quote refused.
        req3 = HubAIRequest.from_payload({
            "model": "m", "account_id": "acct", "max_credits": 10,
            "messages": [{"role": "user", "content": "continue"}],
            "metadata": {"session_id": "chat-1", "context_tokens": 18248}})
        try:
            svc._quote_market_paid_request(req3); checks["over_budget_refused"] = False
        except ValueError:
            checks["over_budget_refused"] = True
    ok = all(checks.values())
    print(json.dumps({"ok": ok, "checks": checks,
                      "boundary": "disposable hub lab; no live Hub/model/settlement"},
                     indent=2))
    print("WORKER-MARKET LAB", "PASS" if ok else "FAIL")
    return 0 if ok else 1

if __name__ == "__main__":
    raise SystemExit(main())
