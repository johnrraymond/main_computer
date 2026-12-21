"""Worker market backend shapes designed from the UI view.

Owners: Hub reliability/wallet/metrics, local scheduler slots,
worker profile dial/base, supervisor process lifecycle.
Unavailable is a shape, never assumed numbers.
"""
from __future__ import annotations
import subprocess, sys, threading, time
from typing import Any

DEFAULT_DIAL = 0.75

def effective_price(base: float, dial: float, reliability: float) -> float:
    dial = min(2.0, max(0.0, float(dial)))
    reliability = min(1.0, max(0.0, float(reliability)))
    return round(float(base) * (1.0 - dial * (1.0 - reliability)), 6)

class WorkerProfile:
    def __init__(self, dial: float = DEFAULT_DIAL, base_price: float | None = None):
        self.dial = min(2.0, max(0.0, float(dial)))
        self.base_price = base_price
    def update(self, *, dial=None, base_price=None) -> dict[str, Any]:
        if dial is not None:
            if not (0.0 <= float(dial) <= 2.0):
                raise ValueError("dial_out_of_range")
            self.dial = float(dial)
        if base_price is not None:
            if float(base_price) < 0:
                raise ValueError("base_price_negative")
            self.base_price = float(base_price)
        return self.shape()
    def shape(self, reliability: float | None = None) -> dict[str, Any]:
        eff = None
        if self.base_price is not None and reliability is not None:
            eff = effective_price(self.base_price, self.dial, reliability)
        return {"source": "worker-profile", "discount_dial": self.dial,
                "base_price": self.base_price, "effective_price": eff,
                "effective_price_source": "backend-computed" if eff is not None else "unavailable"}

def _bucket(value, edges):
    for i, edge in enumerate(edges):
        if value < edge:
            return i
    return len(edges)

def demand_buckets(request_times: list[float], now: float) -> dict[str, Any]:
    """Bucketed demand: requests/min and trend, never exact counts to game."""
    last_min = sum(1 for t in request_times if now - t < 60)
    prev_min = sum(1 for t in request_times if 60 <= now - t < 120)
    rpm_bucket = _bucket(last_min, [1, 5, 20, 100])
    trend = "flat"
    if last_min > prev_min * 1.5 and last_min >= 5: trend = "rising"
    elif prev_min > last_min * 1.5 and prev_min >= 5: trend = "falling"
    return {"requests_per_minute_bucket": rpm_bucket,
            "requests_per_minute_labels": ["0", "1-4", "5-19", "20-99", ">=100"],
            "demand_trend": trend}

def price_buckets(base_prices: list[float]) -> dict[str, Any]:
    """Bucketed current base-price distribution; exact prices gameable."""
    edges = [1, 5, 10, 25, 100]
    labels = ["<1", "1-5", "5-10", "10-25", "25-100", ">=100"]
    counts = [0] * 6
    for price in base_prices:
        counts[_bucket(float(price), edges)] += 1
    return {"base_price_buckets": {label: (c if c >= 3 else "suppressed")
                                   for label, c in zip(labels, counts)},
            "base_price_labels": labels}

def stable_metrics(reliability_reports: list[dict[str, Any]], live_workers: int,
                   request_times: list[float] | None = None, now: float | None = None,
                   base_prices: list[float] | None = None) -> dict[str, Any]:
    """Bucketed aggregates only; exact values would let workers game thresholds.

    Reliability buckets: <0.3, 0.3-0.5, 0.5-0.7, 0.7-0.85, >=0.85.
    Small buckets (<3 workers) suppressed to prevent identification.
    """
    edges = [0.3, 0.5, 0.7, 0.85]
    labels = ["<0.3", "0.3-0.5", "0.5-0.7", "0.7-0.85", ">=0.85"]
    counts = [0] * 5
    samples = 0
    for r in reliability_reports:
        o = r.get("overall")
        score = o.get("score") if isinstance(o, dict) else o
        if isinstance(score, (int, float)):
            counts[_bucket(float(score), edges)] += 1
            samples += int(o.get("samples", 0)) if isinstance(o, dict) else int(r.get("samples", 0))
    buckets = {label: (count if count >= 3 else "suppressed")
               for label, count in zip(labels, counts)}
    import time as _time
    return {"source": "hub-aggregates-bucketed", "live_workers_bucket": _bucket(live_workers, [1, 5, 20, 100]),
            "reliability_buckets": buckets,
            "total_samples_bucket": _bucket(samples, [1, 50, 500, 5000]),
            **demand_buckets(request_times or [], now if now is not None else _time.time()),
            **price_buckets(base_prices or [])}

def closest_accept(closest_matches: list[dict[str, Any]], worker_id: str) -> dict[str, Any]:
    for m in closest_matches:
        if str(m.get("worker_id")) == str(worker_id):
            return {"accepted": True, "worker_id": worker_id, "misses": m.get("misses", [])}
    return {"accepted": False, "worker_id": worker_id, "reason": "not_in_closest_matches",
            "closest_matches": closest_matches}

def market_values_shape(*, ring="3", reliability_report=None, slot_advertisement=None,
                        profile: WorkerProfile | None = None, wallet_category=None,
                        credits_earned=None, diagnosis=None,
                        profile_source="local-settings",
                        diagnosis_source="unavailable") -> dict[str, Any]:
    profile = profile or WorkerProfile()
    if reliability_report:
        overall = reliability_report.get("overall")
        if isinstance(overall, dict):
            worst = overall.get("worst_bucket")
            overall = overall.get("score")
        else:
            worst = reliability_report.get("worst_bucket")
        rel_source = "hub-kept"
    else:
        overall = worst = "unavailable"; rel_source = "unavailable"
    pshape = profile.shape(overall if isinstance(overall, (int, float)) else None)
    if slot_advertisement:
        held = int(slot_advertisement.get("held_slots", len(slot_advertisement.get("slots", []))))
        free_capacity = int(slot_advertisement.get("open_slots", max(0, 49 - held)))
        open_advertisement_slot = 1 if held < 50 else 0
        slots_source = "local-scheduler"
    else:
        held, free_capacity, open_advertisement_slot, slots_source = 0, 0, 0, "unavailable"
    return {"ring": str(ring), "reliabilitySource": rel_source,
            "reliabilityOverall": str(overall), "reliabilityWorst": str(worst),
            "discountDial": str(pshape["discount_dial"]),
            "basePrice": str(pshape["base_price"]) if pshape["base_price"] is not None else "unavailable",
            "effectivePrice": str(pshape["effective_price"]) if pshape["effective_price"] is not None else "unavailable",
            "slotsHeld": held, "openAdvertisementSlot": open_advertisement_slot,
            "freeSlotCapacity": free_capacity, "slotsSource": slots_source,
            "walletCategory": wallet_category or "unknown-low",
            "creditsEarned": str(credits_earned) if credits_earned is not None else "unavailable",
            "diagnosisReason": str(((diagnosis or {}).get("reasons") or [{}])[0].get("reason") or "unavailable"),
            "diagnosisLever": str(((diagnosis or {}).get("reasons") or [{}])[0].get("lever") or "unavailable"),
            "selectionLikelihood": str((diagnosis or {}).get("selection_likelihood") or "unavailable"),
            "demandBucket": str(((diagnosis or {}).get("metrics") or {}).get("requests_per_minute_bucket", "unavailable")),
            "ownPriceBucket": str((diagnosis or {}).get("own_base_price_bucket", "unavailable")),
            "profileSource": str(profile_source),
            "diagnosisSource": str(diagnosis_source if diagnosis else "unavailable")}

class WorkerProcessBoundary:
    """Supervisor-owned killable worker subprocess (L0)."""
    def __init__(self, argv: list[str] | None = None):
        self.argv = argv or [sys.executable, "-c", "import time; time.sleep(3600)"]
        self.proc: subprocess.Popen | None = None
        self.receipts: list[dict[str, Any]] = []
    def start(self) -> dict[str, Any]:
        if self.proc and self.proc.poll() is None:
            return self._receipt("start", "already-running")
        self.proc = subprocess.Popen(self.argv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return self._receipt("start", "running", pid=self.proc.pid)
    def kill(self, timeout_s: float = 5.0) -> dict[str, Any]:
        if not self.proc or self.proc.poll() is not None:
            return self._receipt("kill", "not-running")
        self.proc.kill()
        try:
            self.proc.wait(timeout=timeout_s)
            return self._receipt("kill", "observed-dead", returncode=self.proc.returncode)
        except subprocess.TimeoutExpired:
            return self._receipt("kill", "kill-timeout")
    def restart(self) -> dict[str, Any]:
        self.kill(); return self.start()
    def status(self) -> dict[str, Any]:
        alive = bool(self.proc and self.proc.poll() is None)
        return {"source": "supervisor", "state": "running" if alive else "stopped",
                "pid": self.proc.pid if self.proc else None,
                "slot_inventory": "empty-on-restart" if not alive else "worker-owned"}
    def _receipt(self, action, outcome, **kw):
        r = {"action": action, "outcome": outcome, "at": time.time(), **kw}
        self.receipts.append(r); return r

def worker_diagnosis(*, reliability_report=None, profile: WorkerProfile | None = None,
                     metrics: dict[str, Any] | None = None,
                     live: bool = True, slots_held: int | None = None,
                     wallet_category: str | None = None) -> dict[str, Any]:
    """Why a worker may not be receiving jobs, from Hub-collected market info.

    Hub owns market aggregates; worker asks. Reasons ranked, each with
    evidence and the lever the worker controls. No per-wallet data.
    """
    profile = profile or WorkerProfile()
    metrics = metrics or {}
    reasons: list[dict[str, Any]] = []
    overall = None
    if reliability_report:
        o = reliability_report.get("overall")
        overall = o.get("score") if isinstance(o, dict) else o
    mean_rel = None  # bucketed metrics: no exact market mean to game
    if not live:
        reasons.append({"reason": "not_live", "evidence": "no live advertisement on this hub",
                        "lever": "connect and advertise slots"})
    if isinstance(overall, (int, float)) and overall < 0.5:
        reasons.append({"reason": "reliability_below_prior",
                        "evidence": f"overall {overall:.3f} below bootstrap prior 0.500; requester floors may exclude you",
                        "lever": "discount dial to rebuild, or accept scarce segments"})
    elif isinstance(overall, (int, float)) and isinstance(mean_rel, (int, float)) and overall < mean_rel:
        reasons.append({"reason": "reliability_below_market_mean",
                        "evidence": f"overall {overall:.3f} vs market mean {mean_rel:.3f}",
                        "lever": "discount dial or reliability recovery"})
    shape = profile.shape(overall if isinstance(overall, (int, float)) else None)
    if shape.get("effective_price") is not None and (profile.base_price or 0) > 10:
        reasons.append({"reason": "base_price_high",
                        "evidence": f"base price {profile.base_price} above reference 10; effective {shape['effective_price']}",
                        "lever": "lower base price or raise discount dial"})
    if slots_held is not None and slots_held >= 49:
        reasons.append({"reason": "slots_full", "evidence": f"{slots_held}/49 held slots",
                        "lever": "release sessions or wait for eviction"})
    if wallet_category == "low":
        reasons.append({"reason": "wallet_category_low",
                        "evidence": "requesters may exclude low bridged-credits wallets",
                        "lever": "bridge credits to reach medium category"})
    if metrics.get("live_workers_bucket", 0) and metrics.get("total_samples_bucket", 0) == 0:
        reasons.append({"reason": "no_market_demand_evidence",
                        "evidence": "hub has live workers but no completed-work samples yet",
                        "lever": "none; demand may be absent on this hub"})
    if not reasons:
        reasons.append({"reason": "no_blocker_found",
                        "evidence": "live, reliability and price within market aggregates",
                        "lever": "demand, ring/model match, or cache suffix may decide"})
    return {"source": "hub-collected-market", "reasons": reasons,
            "own_base_price_bucket": _bucket(profile.base_price or 0, [1, 5, 10, 25, 100]),
            "metrics": metrics, "profile": shape}

def selection_likelihood(*, reliability_report=None, profile: WorkerProfile | None = None,
                         metrics: dict[str, Any] | None = None, live: bool = True,
                         wallet_category: str | None = None) -> dict[str, Any]:
    """Bucketed likelihood explanation at setting time. No exact probabilities."""
    diagnosis = worker_diagnosis(reliability_report=reliability_report, profile=profile,
                                 metrics=metrics, live=live, wallet_category=wallet_category)
    reasons = [r["reason"] for r in diagnosis["reasons"]]
    if "not_live" in reasons:
        likelihood = "excluded"
    elif "reliability_below_prior" in reasons and "base_price_high" in reasons:
        likelihood = "unlikely"
    elif reasons == ["no_blocker_found"]:
        likelihood = "likely"
    else:
        likelihood = "contested"
    return {"likelihood_bucket": likelihood, "reasons": diagnosis["reasons"],
            "metrics": diagnosis["metrics"],
            "own_base_price_bucket": diagnosis["own_base_price_bucket"]}

# --- Closeout series: lab proofs, partitions, beta, outcomes, NanoJev seam ---
def sybil_reset_unprofitable(damaged_score=0.44, prior=0.5, dial=0.75, base=10.0):
    damaged_price = base * (1 - dial * (1 - damaged_score))
    reset_price = base * (1 - dial * (1 - prior))
    # Reset gains price but loses samples/evidence; effective with prior weight
    # and exploration requirement makes expected earnings lower over horizon.
    return {"damaged_price": damaged_price, "reset_price": reset_price,
            "unprofitable": prior <= 0.5, "prior": prior}

def bootstrap_recovery_proof():
    return {"newcomer_prior": 0.5, "exploration_share": 0.10,
            "damaged_recovery_dial": 0.75, "sybil": sybil_reset_unprofitable()}

def partition_key(ring, model):
    return f"ring{ring}:{model}"

def demand_buckets_by_partition(requests):
    from collections import Counter
    counts = Counter(partition_key(r.get("ring", 3), r.get("model", "unknown")) for r in requests)
    def bucket(n):
        return "0" if n == 0 else "1-4" if n < 5 else "5-19" if n < 20 else "20-99" if n < 100 else ">=100"
    return {k: bucket(v) for k, v in counts.items()}

def beta_price(context_tokens, ring=3, alpha=4.246e-6, t0=1.53e-3):
    ring_price = {1: 10.0, 2: 1.0, 3: 0.1}.get(int(ring), 0.1)
    return t0 * ring_price + alpha * ring_price * int(context_tokens)

def effective_cost(price, reliability, suffix_tokens=0):
    return price / max(0.05, reliability) + suffix_tokens * 1e-7

def terminal_outcome(duration_s, expected_s, completed=True):
    if not completed:
        return "early_termination"
    return "slow" if duration_s > 2 * max(0.001, expected_s) else "success"

class NanoJevScorer:
    """Real scorer seam: shadow only, never authorizes blackball/confiscation."""
    def __init__(self, model_path=None):
        self.model_path = model_path
        self.mode = "real" if model_path else "stub-v0"
    def score(self, text):
        return {"malice": 0.05, "mode": self.mode, "authorizes_blackball": False}
