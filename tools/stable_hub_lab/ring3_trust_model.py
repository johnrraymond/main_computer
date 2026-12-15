"""Deterministic, in-memory Ring 3 economic trust experiment (not production).

The host owns fixture assignments and independent evidence. Worker/reviewer
claims are advisory. No network, wallet, FDB, chain, or model calls occur.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Sequence


@dataclass
class Account:
    bridge: int
    verified: int = 0
    fraud: int = 0
    cases: set[str] = field(default_factory=set)
    pending: int = 0
    suspended: bool = False


@dataclass
class Job:
    account: str
    key: str
    payout: int
    expected: int | None  # independent host predicate; None means undecidable
    value: int | None = None
    submitted: bool = False
    status: str = "assigned"
    # This is an independent fixture observation, not a Worker assertion.
    execution_observed: bool | None = None


class TrustModel:
    """One simulated shared Hub authority; integer credits; no live effects."""

    def __init__(self, balances: dict[str, int], keys: dict[str, str], budget: int = 1000):
        if budget < 0 or any(v < 0 for v in balances.values()):
            raise ValueError("negative balance")
        if not set(keys.values()) <= set(balances):
            raise ValueError("unbound account")
        self.accounts = {k: Account(v) for k, v in sorted(balances.items())}
        self.keys = dict(keys)
        self.key_verified = dict.fromkeys(keys, 0)
        self.key_fraud = dict.fromkeys(keys, 0)
        self.jobs: dict[str, Job] = {}
        self.budget = budget
        self.withdrawn = self.confiscated = 0
        self.initial = budget + sum(balances.values())
        self.events: list[dict] = []

    def event(self, event: str, **fields) -> None:
        self.events.append({"sequence": len(self.events) + 1, "event": event, **fields})
        self.invariant()

    def invariant(self) -> None:
        total = self.budget + self.withdrawn + self.confiscated
        for account_id, a in self.accounts.items():
            assert min(a.bridge, a.pending, a.verified, a.fraud) >= 0
            reserved = sum(j.payout for j in self.jobs.values()
                           if j.account == account_id and j.status in {"assigned", "submitted", "held"})
            assert a.pending == reserved, "pending/assignment mismatch"
            assert a.cases == {k for k, j in self.jobs.items()
                               if j.account == account_id and j.status == "held"}
            total += a.bridge + a.pending
        assert self.budget >= 0 and total == self.initial, "credit conservation"

    def quote(self, key: str, base: int, requested: int) -> int | None:
        """Illustrative premium, not a market price or authorization rule.

        Collateral and verified key history must both be present; cap premium
        at 50% and requested payout. Collateral cannot purchase immunity.
        """
        a = self.accounts[self.keys[key]]
        if a.suspended or a.cases or base <= 0 or requested < base:
            return None
        premium = min(base // 2, a.bridge // 20, self.key_verified[key])
        return min(requested, base + premium)

    def assign(self, job_id: str, key: str, payout: int, expected: int | None) -> None:
        account = self.keys[key]
        a = self.accounts[account]
        if job_id in self.jobs or a.cases or a.suspended or not 0 < payout <= self.budget:
            raise ValueError("assignment refused")
        self.budget -= payout
        a.pending += payout
        self.jobs[job_id] = Job(account, key, payout, expected)
        self.event("assigned", job=job_id, account=account, key=key, payout=payout)

    def submit(self, job_id: str, key: str, value: int) -> None:
        j = self.jobs[job_id]
        if j.key != key or j.status != "assigned":
            raise ValueError("submission refused")
        j.value, j.submitted, j.status = value, True, "submitted"
        self.event("submitted", job=job_id, account=j.account, value=value)

    def report_distrust(self, job_id: str, *, agent: str, hub: str, reason: str) -> bool:
        """Only the modeled authorized purchasing Agent can request a hold.

        Job/account binding is host-owned. A duplicate report is idempotent.
        """
        if agent != "ring3-agent" or hub not in {"hub-a", "hub-b", "hub-c"} or not reason:
            return False
        j = self.jobs[job_id]
        if j.status not in {"submitted", "held"}:
            return False
        if j.status == "held":
            return True
        j.status = "held"
        self.accounts[j.account].cases.add(job_id)
        self.event("account_hold", job=job_id, account=j.account, hub=hub, reason=reason)
        return True

    def withdraw(self, key: str, amount: int, *, hub: str) -> bool:
        a = self.accounts[self.keys[key]]
        # Conservative release rule: all bridge credits retained while any job
        # is open. A production release window is a separate design decision.
        if (hub not in {"hub-a", "hub-b", "hub-c"} or amount <= 0 or
                a.cases or a.pending or a.suspended or amount > a.bridge):
            self.event("withdrawal_refused", account=self.keys[key], hub=hub, amount=amount)
            return False
        a.bridge -= amount
        self.withdrawn += amount
        self.event("withdrawal", account=self.keys[key], hub=hub, amount=amount)
        return True

    def adjudicate(self, job_id: str, *, authority: str,
                   reviews: Sequence[tuple[str, str]],
                   execution_observed: bool | None = None) -> str:
        """Ring 0 alone consumes the independent fixture evidence.

        The fixture observation False means an authoritative contradiction of
        the submitted claim of execution, not absence of a log or disagreement.
        Reviewer votes cannot clear or convict. Unknown truth remains held.
        """
        if authority != "ring0":
            return "unauthorized"
        j = self.jobs[job_id]
        if j.status not in {"submitted", "held"}:
            return j.status  # terminal replay cannot mutate credits
        a = self.accounts[j.account]
        seen: set[str] = set()
        admitted = []
        for key, verdict in reviews:
            account = self.keys.get(key)
            if account is None or account == j.account or account in seen or verdict not in {"valid", "invalid"}:
                continue
            seen.add(account)
            admitted.append({"account": account, "verdict": verdict})
        j.execution_observed = execution_observed
        if execution_observed is False:
            status = "fraud"
        elif j.expected is None or execution_observed is not True:
            if j.status != "held":
                self.report_distrust(job_id, agent="ring3-agent", hub="hub-a", reason="unresolved evidence")
            self.event("abstain", job=job_id, reviews=admitted)
            return "unresolved"
        elif j.value == j.expected:
            status = "cleared"
        else:
            status = "invalid_work"  # wrong answer is not evidence of fraud
        a.cases.discard(job_id)
        a.pending -= j.payout
        j.status = status
        if status == "cleared" and not a.suspended:
            a.bridge += j.payout
            a.verified += 1
            self.key_verified[j.key] += 1
        else:
            self.budget += j.payout
            if status == "fraud":
                seized = a.bridge
                a.bridge = 0
                self.confiscated += seized
                a.fraud += 1
                self.key_fraud[j.key] += 1
                self.key_verified[j.key] = 0
                a.suspended = True
                self.event("confiscation", job=job_id, account=j.account, credits=seized)
        self.event("adjudicated", job=job_id, account=j.account, verdict=status,
                   reviews=admitted, expected=j.expected, execution_observed=execution_observed)
        return status

    def snapshot(self) -> dict:
        return {"accounts": {k: {"bridge": a.bridge, "pending": a.pending,
                                  "held_cases": sorted(a.cases), "verified": a.verified,
                                  "fraud": a.fraud, "suspended": a.suspended}
                             for k, a in self.accounts.items()},
                "key_verified": self.key_verified, "key_fraud": self.key_fraud,
                "budget": self.budget, "withdrawn": self.withdrawn,
                "confiscated": self.confiscated, "initial_credits": self.initial}


def _fixture() -> TrustModel:
    return TrustModel({"provider": 200, "reviewer-a": 100, "reviewer-b": 100,
                       "reviewer-c": 100},
                      {"worker": "provider", "rotated": "provider", "a": "reviewer-a",
                       "a2": "reviewer-a", "b": "reviewer-b", "c": "reviewer-c"})


def run_model() -> dict:
    """Reproducible scenario matrix; every check has an explicit expectation."""
    scenarios = []

    def finish(name, model, checks):
        model.invariant()
        scenarios.append({"name": name, "ok": all(checks.values()), "checks": checks,
                          "final": model.snapshot(), "events": model.events})

    # Colluding hostile majority votes to clear a demonstrably false execution
    # claim. Independent host evidence, not the votes, determines the verdict.
    m = _fixture()
    m.assign("job", "worker", 10, 42)
    before = m.withdraw("rotated", 200, hub="hub-b")
    m.submit("job", "worker", 42)  # even correct output cannot prove execution
    unauthorized = m.report_distrust("job", agent="worker", hub="hub-a", reason="claim")
    held = m.report_distrust("job", agent="ring3-agent", hub="hub-a", reason="execution discrepancy")
    repeat = m.report_distrust("job", agent="ring3-agent", hub="hub-c", reason="duplicate")
    flight = m.withdraw("rotated", 200, hub="hub-c")
    denied = m.adjudicate("job", authority="worker", reviews=[])
    result = m.adjudicate("job", authority="ring0", reviews=[("a", "valid"), ("b", "valid"), ("c", "invalid")], execution_observed=False)
    replay = m.adjudicate("job", authority="ring0", reviews=[], execution_observed=False)
    finish("colluding_majority_false_execution", m, {"pre_hold_withdrawal_blocked": not before,
           "worker_cannot_report": not unauthorized, "hold_and_replay": held and repeat,
           "cross_hub_rotated_key_blocked": not flight, "worker_cannot_adjudicate": denied == "unauthorized",
           "fraud_detected": result == replay == "fraud", "exactly_once_confiscation": m.confiscated == 200,
           "payout_refunded": m.budget == 1000, "account_suspended": m.accounts["provider"].suspended,
           "rotation_cannot_quote": m.quote("rotated", 10, 15) is None})

    # False allegation by hostile majority: host evidence exonerates.
    m = _fixture()
    m.assign("job", "worker", 10, 42); m.submit("job", "worker", 42)
    m.report_distrust("job", agent="ring3-agent", hub="hub-b", reason="reviewer disagreement")
    result = m.adjudicate("job", authority="ring0", reviews=[("a", "invalid"), ("a2", "invalid"), ("b", "invalid"), ("worker", "invalid"), ("c", "valid")], execution_observed=True)
    votes = m.events[-1]["reviews"]
    released = m.withdraw("rotated", 210, hub="hub-c")
    finish("false_accusation_by_majority", m, {"cleared": result == "cleared", "no_confiscation": m.confiscated == 0,
           "duplicate_and_self_votes_excluded": len(votes) == 3, "earned_and_unlocked": released and m.withdrawn == 210,
           "verified_key": m.key_verified["worker"] == 1})

    m = _fixture()
    m.assign("job", "worker", 10, 42); m.submit("job", "worker", 41)
    result = m.adjudicate("job", authority="ring0", reviews=[("a", "invalid")], execution_observed=True)
    finish("honest_incorrect_work", m, {"invalid_not_fraud": result == "invalid_work", "no_confiscation": m.confiscated == 0,
           "no_payout": m.budget == 1000, "not_suspended": not m.accounts["provider"].suspended})

    m = _fixture()
    m.assign("job", "worker", 10, None); m.submit("job", "worker", 42)
    result = m.adjudicate("job", authority="ring0", reviews=[("a", "invalid"), ("b", "invalid"), ("c", "invalid")], execution_observed=None)
    finish("all_hostile_undecidable", m, {"abstain": result == "unresolved", "hold_retained": m.accounts["provider"].cases == {"job"},
           "no_confiscation": m.confiscated == 0, "no_settlement": m.accounts["provider"].pending == 10,
           "withdrawal_blocked": not m.withdraw("worker", 1, hub="hub-b")})

    m = _fixture()
    m.assign("one", "worker", 10, 42); m.assign("two", "rotated", 10, 43)
    m.submit("one", "worker", 42); m.submit("two", "rotated", 43)
    for job in ("one", "two"):
        m.report_distrust(job, agent="ring3-agent", hub="hub-a", reason="review")
    first = m.adjudicate("one", authority="ring0", reviews=[], execution_observed=True)
    blocked = not m.withdraw("worker", 1, hub="hub-c")
    second = m.adjudicate("two", authority="ring0", reviews=[], execution_observed=True)
    finish("multiple_account_holds", m, {"first_cleared": first == "cleared", "second_hold_survives": blocked,
           "last_hold_released": second == "cleared" and not m.accounts["provider"].cases,
           "both_payouts": m.accounts["provider"].bridge == 220})

    m = _fixture()
    initial_quote = m.quote("worker", 10, 15)
    for i in range(5):
        job = f"good-{i}"
        m.assign(job, "worker", 10, i); m.submit(job, "worker", i)
        m.adjudicate(job, authority="ring0", reviews=[], execution_observed=True)
    established = m.quote("worker", 10, 15)
    m.withdraw("worker", 245, hub="hub-b")
    reduced = m.quote("worker", 10, 15)
    m.event("quote_comparison", initial=initial_quote, established=established, after_withdrawal=reduced)
    finish("collateral_and_earned_payout", m, {"initial_base": initial_quote == 10,
           "earned_premium": established == 15, "withdrawal_reduces_premium": reduced == 10,
           "rotated_key_no_inherited_competence": m.quote("rotated", 10, 15) == 10})

    return {"schema": "ring3-trust-model-v1", "scope": "deterministic_in_memory_fixture_only",
            "ok": all(s["ok"] for s in scenarios), "scenarios": scenarios,
            "limitations": ["No live Hub, FDB, bridge, signatures, model or network execution.",
                            "Independent execution observations are supplied by fixtures; real evidence acquisition is unqualified.",
                            "Indefinite unresolved holds require production review and appeal rules.",
                            "Premium and full-balance hold/confiscation are experimental policy, not deployed authority.",
                            "No universal Byzantine fault tolerance or detection guarantee."]}


def write_report(result: dict, root: Path = Path("runtime/reports/stable-hub-lab/ring3-trust-model")) -> Path:
    data = (json.dumps(result, indent=2, sort_keys=True) + "\n").encode("utf-8")
    path = root / hashlib.sha256(data).hexdigest() / "report.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def run_cli(*, as_json: bool = False) -> int:
    result = run_model()
    path = write_report(result)
    if as_json:
        print(json.dumps({**result, "report_path": str(path)}, indent=2, sort_keys=True))
    else:
        print("RING3 TRUST MODEL — deterministic fixture only")
        for s in result["scenarios"]:
            print(f"  {'PASS' if s['ok'] else 'FAIL'} {s['name']} ({sum(s['checks'].values())}/{len(s['checks'])})")
        print(f"{'PASS_MODEL' if result['ok'] else 'FAIL_MODEL'} REPORT {path}")
    return 0 if result["ok"] else 1


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true")
    return run_cli(as_json=parser.parse_args(argv).json)


if __name__ == "__main__":
    raise SystemExit(main())
