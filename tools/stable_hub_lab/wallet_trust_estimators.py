"""Offline WEC05BC screening, using synthetic wallet records only."""
from __future__ import annotations

import argparse
from dataclasses import asdict
import json
from pathlib import Path
import random

from main_computer.stable_hub_wallet_trust import CREDIT_WEI, POLICIES, estimate_three, observe_wallet
from main_computer.stable_hub_worker_sessions import InMemoryStableWorkerSessionStore


def run(seed: int, samples: int = 100) -> dict:
    if not 1 <= samples <= 10000:
        raise ValueError("samples must be 1..10000")
    rng = random.Random(seed)
    cluster = "offline-wallet-estimator-fixtures"
    observations = []
    for i in range(samples):
        wallet = f"0x{i + 1:040x}"
        balance = rng.choice((0, 10, 100, 1000)) * CREDIT_WEI
        earned = rng.choice((0, 10, 100, 1000)) * CREDIT_WEI
        completion_rate = rng.choice((0.5, 0.8, 0.95))
        # Independent correctness is deliberately not inferred from completion.
        correctness_rate = rng.choice((0.2, 0.5, 0.95))
        sessions = {}
        for j in range(rng.choice((1, 5, 20, 100))):
            sid = f"fixture-{j}"
            sessions[sid] = {"session_id": sid, "cluster_id": cluster,
                             "status": "succeeded" if rng.random() < completion_rate else "failed",
                             "payout": {"worker_account_id": wallet}}
        store = InMemoryStableWorkerSessionStore({"payout_accounts": {wallet: {
            "account_id": wallet, "wallet_address": wallet, "cluster_id": cluster,
            "available_credit_wei": str(balance), "earned_credit_wei": str(earned)}},
            "accepted_sessions": sessions})
        before = store.load()
        facts = observe_wallet(store, cluster_id=cluster, wallet=wallet)
        estimates = estimate_three(facts)
        if before != store.load():
            raise AssertionError("observation mutated store")
        observations.append({"facts": asdict(facts), "estimates": [asdict(e) for e in estimates],
                             "fixture_completion_probability": completion_rate,
                             "fixture_correctness_probability": correctness_rate})
    metrics = {}
    for j, policy in enumerate(POLICIES):
        scores = [o["estimates"][j]["proxy_bps"] / 10000 for o in observations]
        metrics[policy.name] = {
            "mean_proxy": sum(scores) / samples,
            "mae_vs_fixture_completion_probability": sum(abs(s - o["fixture_completion_probability"]) for s, o in zip(scores, observations)) / samples,
            "mae_vs_fixture_correctness_probability": sum(abs(s - o["fixture_correctness_probability"]) for s, o in zip(scores, observations)) / samples,
        }
    return {"schema": "wec05bc.offline.v1", "status": "COMPLETE_SYNTHETIC_PROXY_SCREEN",
            "seed": seed, "samples": samples, "metrics": metrics, "observations": observations,
            "production_admitted": False, "independent_live_correctness_evidence": False}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seeds", type=int, nargs="+", default=[62028421, 62028422, 62028423])
    parser.add_argument("--samples", type=int, default=100)
    args = parser.parse_args()
    root = Path("runtime/reports/stable-hub-lab/wallet-trust-estimators")
    root.mkdir(parents=True, exist_ok=True)
    for seed in args.seeds:
        report = run(seed, args.samples)
        path = root / f"seed-{seed}-samples-{args.samples}.json"
        path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(f"WEC05BC {report['status']} seed={seed} metrics={json.dumps(report['metrics'])} REPORT {path}")


if __name__ == "__main__":
    main()
