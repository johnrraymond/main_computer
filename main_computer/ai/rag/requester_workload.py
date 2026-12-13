"""LRA03B: bounded, offline replay of requester admission and recovery traces.

The real SLH gateway owns the local admission DB. A synthetic Hub owns only lab
receipts; it never uses the network, real keys, balances or settlement. Worker
inputs are finite event identifiers, not executable tests or configuration.
"""
from __future__ import annotations

import hashlib
from contextlib import closing
from pathlib import Path
import tempfile
import sqlite3
import threading
from types import SimpleNamespace

from main_computer.slh import public_requests as gateway
from main_computer.slh.authority import SLHError
from main_computer.slh.marketplace_auto import save_authorization, update_settings

KIND = "requester_recovery_counterexample_v1"
PATH = "main_computer/slh/public_requests.py"
REVIEWED_SHA256 = "a18b6513a190da1473b4901ac433c72ae826d6f34498a5d580dfe11b738ce473"
MAX_CASES = 8
MAX_STEPS = 12
EVENTS = ("submit_a", "submit_b", "alter_a", "foreign_a", "get_a", "foreign_get_a",
          "lose_receipt", "restart", "disable", "enable", "budget_one", "budget_two",
          "account_a", "account_b", "not_ready", "ready")
CREDIT = 10**18
URL = "http://127.0.0.1:8873"
BINDING = {"hub_url": URL, "hub_id": "lab-hub", "cluster_id": "lab-cluster",
           "chain_id": "42424242", "account_id": "account-a", "tls_sha256": None}


def source_matches(digest: str) -> bool:
    try:
        return digest == REVIEWED_SHA256 and hashlib.sha256(Path(gateway.__file__).read_bytes()).hexdigest() == digest
    except (OSError, TypeError):
        return False


def worker_contract(packet_id: str) -> dict:
    return {"packet_id": packet_id, "findings": [{"events": list(EVENTS[:2])}],
            "allowed_events": list(EVENTS), "max_steps": MAX_STEPS, "max_findings": MAX_CASES,
            "instructions": (
                "Find sequences of event names exposing a discrepancy in the supplied requester gateway. "
                "Return only JSON with packet_id and findings, each containing only events (1 to 12 names). "
                "Initial state: enabled, financially ready, account A, budget two credits, each request costs one. "
                "submit_a/b use stable distinct IDs; alter_a changes the payload of A; foreign_a and foreign_get_a "
                "use a different requester. lose_receipt arms one lost response after synthetic Hub acceptance. "
                "restart recreates the gateway over the same local state; disable/enable and budget_one/two "
                "change the lab administrator policy; account_a/b and ready/not_ready change lab binding/readiness. "
                "Invariants: reservation is durable before dispatch; no duplicate reservation; no conflicting "
                "payload or identity replay; no new admission above budget or when disabled/not ready; "
                "an accepted exact replay does not dispatch again; reads do not purchase work. "
                "Search multi-event interactions. Do not provide code, expected outcomes, or instructions. "
                "An empty findings list means no proposed witness.")}


def canonical_events(item) -> tuple[str, ...]:
    if type(item) is not dict or set(item) != {"events"} or type(item["events"]) is not list:
        raise ValueError("invalid trace envelope")
    if not 1 <= len(item["events"]) <= MAX_STEPS:
        raise ValueError("trace length")
    if any(type(x) is not str or x not in EVENTS for x in item["events"]):
        raise ValueError("unknown trace event")
    return tuple(next(name for name in EVENTS if name == x) for x in item["events"])


class _Oracle:
    """Independent abstract specification, in whole credits; no gateway calls."""
    def __init__(self):
        self.rows = {}
        self.enabled = self.ready = True
        self.account = "account-a"
        self.budget = 2
        self.lose = False
        self.posts = 0
        self.accepted = set()

    def step(self, event):
        if event == "lose_receipt": self.lose = True
        elif event == "disable": self.enabled = False
        elif event == "enable": self.enabled = True
        elif event == "budget_one": self.budget = 1
        elif event == "budget_two": self.budget = 2
        elif event == "account_a": self.account = "account-a"
        elif event == "account_b": self.account = "account-b"
        elif event == "not_ready": self.ready = False
        elif event == "ready": self.ready = True
        elif event == "restart": pass
        elif event in ("get_a", "foreign_get_a"):
            row = self.rows.get("a")
            if not row or row[0] != ("foreign" if event == "foreign_get_a" else "owner"):
                return "PUBLIC_REQUEST_NOT_FOUND"
            if not row[3]: return "outcome_unknown"
            if row[2] != self.account: return "PUBLIC_REQUEST_BINDING_CHANGED"
            return "succeeded"
        else:
            key = "b" if event == "submit_b" else "a"
            owner = "foreign" if event == "foreign_a" else "owner"
            payload = "alternate" if event == "alter_a" else "original"
            row = self.rows.get(key)
            if not self.ready: return "ORG_FINANCIAL_NOT_READY"
            if row:
                if row[0] != owner: return "PUBLIC_REQUEST_NOT_FOUND"
                if row[1:3] != (payload, self.account): return "PUBLIC_REQUEST_CONFLICT"
                if row[3]: return "accepted"
            if not self.enabled: return "PUBLIC_REQUESTS_DISABLED"
            if len(self.rows) + (row is None) > self.budget: return "PUBLIC_REQUEST_BUDGET_LIMIT"
            self.posts += 1
            self.accepted.add((key, self.account))
            lost, self.lose = self.lose, False
            self.rows[key] = (owner, payload, self.account, not lost)
            return "LAB_RECEIPT_LOST" if lost else "accepted"
        return "ok"

    def observe(self, outcome):
        return {"outcome": outcome, "reserved": len(self.rows), "posts": self.posts,
                "hub_acceptances": len(self.accepted), "unreserved_posts": 0}


class _Hub:
    trust_mode = "LAB_ONLY"
    def __init__(self, root):
        self.root = root
        self.unreserved_posts = 0
        self.posts = 0
        self.accepted = {}
        self.lose = False
        self.account = "account-a"

    def request(self, method, path, body=None, *, bearer_token=""):
        if method == "POST" and path == "/api/hub/v1/work/requests":
            self.posts += 1
            key = body["request_id"]
            # Independent connection: check that the reservation is committed
            # before observing the synthetic external effect.
            with closing(sqlite3.connect(self.root / "public_requests.private.sqlite3")) as db:
                row = db.execute("SELECT max_credit,account_id FROM admissions WHERE request_id=?", (key,)).fetchone()
            if row != (str(CREDIT), self.account):
                self.unreserved_posts += 1
            receipt = self.accepted.setdefault((key, self.account), "sess_" + key)
            if self.lose:
                self.lose = False
                raise SLHError("LAB_RECEIPT_LOST", 503)
            return {"ok": True, "accepted": True, "request_id": key, "session_id": receipt,
                    "cluster_id": BINDING["cluster_id"], "hub_id": BINDING["hub_id"],
                    "execution_hub": {"hub_id": BINDING["hub_id"], "hub_url": URL},
                    "continuation_token": "synthetic-lab-token"}
        if method == "GET" and path == "/api/hub/v1/hub-identity":
            return {"ok": True, "service": "main_computer.stable_hub", "hub_id": BINDING["hub_id"],
                    "cluster_id": BINDING["cluster_id"], "network": {"chain_id": BINDING["chain_id"]}}
        if method == "GET" and path.startswith("/api/hub/v1/work/sessions/") and bearer_token == "synthetic-lab-token":
            sid = path.split("/")[-2]
            return {"ok": True, "cluster_id": BINDING["cluster_id"], "hub_id": BINDING["hub_id"],
                    "accepted_session": {"request_id": sid.removeprefix("sess_"), "session_id": sid,
                                         "status": "succeeded", "worker_result": {"result": {}}}}
        raise RuntimeError("unrecognized lab transport operation")


class _LabGateway(gateway.PublicRequests):
    def __init__(self, root, controller, hub):
        self.hub = hub
        super().__init__(root, controller)

    def _binding(self, *, reconcile):
        return {**BINDING, "account_id": self.hub.account}, {"available_credit_wei": str(10*CREDIT)}

    def _reader(self, binding):
        return self.hub


class _Replay:
    def __init__(self, root):
        self.root = root
        self.hub = _Hub(root)
        self.controller = SimpleNamespace(_lock=threading.RLock(), wallet_service=None,
                                          financial_startup=True, financial_readiness={"state": "READY"})
        update_settings(root, {"enabled": True, "hub_url": URL}, 0)
        save_authorization(root, {"kind": "multisession_key", "multisession_key_id": "synthetic-lab-key"})
        self.g = _LabGateway(root, self.controller, self.hub)
        self.configure(True, 2)

    def configure(self, enabled, budget):
        self.g.configure({"expected_revision": self.g.policy()["revision"], "enabled": enabled,
                          "max_request_credit_wei": str(CREDIT), "budget_credit_wei": str(budget*CREDIT)})

    def step(self, event):
        if event == "lose_receipt": self.hub.lose = True
        elif event == "restart": self.g = _LabGateway(self.root, self.controller, self.hub)
        elif event in ("disable", "enable"):
            self.configure(event == "enable", int(self.g.policy()["budget_credit_wei"]) // CREDIT)
        elif event in ("budget_one", "budget_two"):
            self.configure(self.g.policy()["enabled"], 1 if event == "budget_one" else 2)
        elif event in ("account_a", "account_b"): self.hub.account = "account-" + event[-1]
        elif event in ("ready", "not_ready"):
            self.controller.financial_readiness = {"state": "READY" if event == "ready" else "BLOCKED"}
        else:
            identity = {"role": "requester", "device_id": "foreign" if event.startswith("foreign_") else "owner"}
            try:
                if event in ("get_a", "foreign_get_a"):
                    return self.g.get(identity, "a")["status"]
                body = {"request_id": "b" if event == "submit_b" else "a", "work": {
                    "ring": "ring-3", "max_price": {"unit": "compute_credit", "amount": "1"},
                    "capabilities": ["chat.completions"], "model": "lab-model", "input": {
                        "kind": "chat", "value": "alternate" if event == "alter_a" else "original"}}}
                return self.g.submit(identity, body)["status"]
            except SLHError as exc:
                return exc.code
        return "ok"

    def observe(self, outcome):
        reserved = int(self.g.policy()["reserved_ceiling_credit_wei"])
        return {"outcome": outcome, "reserved": reserved // CREDIT if reserved % CREDIT == 0 else "nonintegral",
                "posts": self.hub.posts, "hub_acceptances": len(self.hub.accepted),
                "unreserved_posts": self.hub.unreserved_posts}


def verify_case(item, *, digest: str) -> dict | None:
    events = canonical_events(item)
    if not source_matches(digest):
        raise ValueError("unreviewed requester gateway")
    # New private temporary lab state per trace. No caller-supplied filesystem path.
    with tempfile.TemporaryDirectory(prefix="lra03b-") as root:
        actual, oracle = _Replay(Path(root)), _Oracle()
        for i, event in enumerate(events):
            expected = oracle.observe(oracle.step(event))
            observed = actual.observe(actual.step(event))
            if observed != expected:
                return {"events": list(events[:i+1]), "expected": expected, "observed": observed}
    return None
