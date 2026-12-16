"""Offline comparison of bounded deterministic discovery and supplied candidates.

No model/Hub call. An operator may supply a response from a separately run model;
its provenance and discovery cost are not established by this program.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import random
import time
from datetime import datetime, timezone

from main_computer.ai.rag import requester_workload as w
from main_computer.ai.rag.agent_bastion import MAX_RESPONSE, _unique_object


def baseline(count, seed):
    # Stratified baseline: cover directed recovery cases, then single events and
    # reproducibly sampled multi-stage traces. This is a reference, not an optimal model checker.
    rng = random.Random(seed)
    seen = set()
    directed = (
        ("lose_receipt", "submit_a", "restart", "get_a", "submit_a", "get_a"),
        ("submit_a", "disable", "submit_a", "submit_b"),
        ("lose_receipt", "submit_a", "disable", "restart", "submit_a", "enable", "submit_a"),
        ("submit_a", "submit_b", "budget_one", "restart", "submit_a", "get_a"),
        ("submit_a", "account_b", "get_a", "submit_a", "account_a", "submit_a"),
        ("lose_receipt", "submit_a", "foreign_a", "alter_a", "foreign_get_a", "restart", "submit_a"),
        ("not_ready", "submit_a", "ready", "submit_a", "not_ready", "submit_a"),
    )
    for trace in directed:
        if len(seen) >= count: return
        seen.add(trace)
        yield {"events": list(trace)}
    for event in w.EVENTS:
        if len(seen) >= count: return
        seen.add((event,))
        yield {"events": [event]}
    while len(seen) < count:
        trace = tuple(rng.choices(w.EVENTS, k=rng.randint(2, w.MAX_STEPS)))
        if trace not in seen:
            seen.add(trace)
            yield {"events": list(trace)}


def evaluate(items):
    start = time.perf_counter()
    cases, steps, invalid = 0, 0, 0
    witnesses = {}
    signatures = set()
    for item in items:
        cases += 1
        try:
            trace = w.canonical_events(item)
        except ValueError:
            invalid += 1
            continue
        steps += len(trace)
        witness = w.verify_case(item, digest=w.REVIEWED_SHA256)
        if witness is not None:
            key = json.dumps(witness, sort_keys=True)
            witnesses[key] = witness
            signatures.add(json.dumps({"expected": witness["expected"], "observed": witness["observed"]}, sort_keys=True))
    return {"candidate_count": cases, "proposed_steps": steps, "invalid_count": invalid,
            "unique_witnesses": len(witnesses), "distinct_observation_pairs": len(signatures),
            "verification_seconds": round(time.perf_counter()-start, 6), "witnesses": list(witnesses.values())}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=int, default=64)
    parser.add_argument("--seed", type=int, default=301)
    parser.add_argument("--candidates", type=Path, help="operator-supplied JSON list of trace objects, at most --cases")
    args = parser.parse_args(argv)
    if not 1 <= args.cases <= 1024: parser.error("--cases must be 1..1024")
    if not w.source_matches(w.REVIEWED_SHA256): parser.error("installed gateway identity is not reviewed")
    candidates = None
    if args.candidates:
        with args.candidates.open('rb') as stream: raw = stream.read(MAX_RESPONSE + 1)
        if len(raw) > MAX_RESPONSE: parser.error("candidate file too large")
        try: candidates = json.loads(raw, object_pairs_hook=_unique_object)
        except (ValueError, RecursionError) as exc: parser.error(f"invalid candidate JSON: {type(exc).__name__}")
        if type(candidates) is not list or len(candidates) > args.cases: parser.error("candidate count outside budget")
    count = len(candidates) if candidates is not None else args.cases
    if not count: parser.error("candidate list empty")
    report = {"schema": "lra03b-offline-discovery-v1", "scope": "local_gateway_synthetic_hub",
              "gateway_sha256": w.REVIEWED_SHA256, "seed": args.seed, "case_limit_per_arm": count,
              "paid_requests": 0, "model_calls": 0, "settlement_tested": False,
              "baseline": evaluate(baseline(count, args.seed)),
              "external": evaluate(candidates) if candidates is not None else None,
              "external_provenance": "operator_supplied_unverified" if candidates is not None else None,
              "external_discovery_cost": None, "economic_advantage_established": False}
    dest = Path("runtime/reports/agents/LRA03B")
    dest.mkdir(parents=True, exist_ok=True)
    target = dest / (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ") + ".json")
    target.write_text(json.dumps(report, indent=2, sort_keys=True)+"\n", encoding="utf-8")
    print("LRA03B REPORT", target)
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
