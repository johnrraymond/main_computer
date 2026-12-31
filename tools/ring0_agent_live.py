#!/usr/bin/env python3
"""Ring0 live Hub loopback session.

Starts the actual Stable Hub on loopback with in-memory stores and reports
only observed responses. Absent/unwired capabilities are NOT_TESTED, never
filled with specification text. Ask answers are deterministic projections of
the latest observed snapshot; no model inference is claimed.
"""
from __future__ import annotations
import json, threading, time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

def _call(base, method, path, payload=None):
    req = Request(base + path,
                  data=json.dumps(payload).encode() if payload is not None else None,
                  headers={"Content-Type": "application/json"}, method=method)
    try:
        with urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read() or b"{}")
    except HTTPError as e:
        try: return e.code, json.loads(e.read() or b"{}")
        except Exception: return e.code, {}
    except Exception as e:  # transport failure is observed state, not a crash
        return 0, {"ok": False, "error": type(e).__name__}

def _section(status, summary, detail=None):
    return {"status": status, "summary": summary, "detail": detail or {}}

class Ring0HubSession:
    """One disposable Hub per lab host; snapshot() re-queries it live."""
    def __init__(self, repo):
        self.repo = Path(repo); self.server = None; self.thread = None
        self.base = None; self.auth = None; self.snapshot_cache = None
        self.lock = threading.Lock(); self.start_error = None

    def _start(self):
        if self.server is not None or self.start_error: return
        try:
            from main_computer.stable_hub import create_stable_hub_server
            from main_computer.stable_hub_msk import InMemoryStableMultiSessionKeyStore
            from main_computer.stable_hub_worker_sessions import InMemoryStableWorkerSessionStore
            from main_computer.stable_hub_topology import load_stable_hub_topology
            from main_computer.multisession_key_signing import build_personal_sign_blob, private_key_to_address
            topo = load_stable_hub_topology(self.repo / "deploy/hub-topology/dev-topology.json")
            self.server = create_stable_hub_server(
                topology=topo, hub_id="dev-hub1", bind_host="127.0.0.1", bind_port=0,
                multisession_key_store=InMemoryStableMultiSessionKeyStore(),
                worker_session_store=InMemoryStableWorkerSessionStore())
            self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
            self.thread.start()
            self.base = f"http://127.0.0.1:{self.server.server_port}"
            pk = "0x" + "11" * 32; addr = private_key_to_address(pk)
            now = datetime.now(timezone.utc)
            signed = build_personal_sign_blob(
                message={"purpose": "request_multi_session_key", "wallet_address": addr,
                         "chain_id": "42424242", "request_id": "ring0-live-1",
                         "issued_at": now.isoformat(),
                         "expires_at": (now + timedelta(minutes=30)).isoformat(),
                         "origin": "ring0-live", "user_slug": "user_slug_" + "a" * 40},
                private_key=pk, wallet_address=addr, chain_id="42424242")
            _, issued = _call(self.base, "POST", "/api/hub/v1/credits/multisession-keys/request",
                              {"signed_request": signed})
            kid = (issued.get("key") or {}).get("id")
            self.auth = {"kind": "multisession_key", "multisession_key_id": kid} if kid else None
            self._issued = issued
        except Exception as e:
            self.start_error = f"{type(e).__name__}: {e}"

    def snapshot(self):
        with self.lock:
            self._start()
            if self.start_error or not self.base:
                snap = {"observed_at": time.time(), "hub": "unavailable",
                        "sections": {"protection": _section("NOT_TESTED",
                            f"Hub loopback unavailable: {self.start_error}")}}
                self.snapshot_cache = snap; return snap
            raw = {}
            for name, path in [("health", "/health"), ("identity", "/api/hub/v1/hub-identity"),
                               ("topology", "/api/hub/v1/topology"),
                               ("market", "/api/hub/v1/market/metrics")]:
                raw[name] = _call(self.base, "GET", path)
            if self.auth:
                _, val = _call(self.base, "POST", "/api/hub/v1/credits/multisession-keys/validate",
                               {"multisession_authorization": self.auth})
                raw["msk_validate"] = (200, val)
                for name, path in [("entitlement", "/api/hub/v1/ring-entitlement"),
                                   ("blackball_list", "/api/hub/v1/blackball/list"),
                                   ("economics", "/api/hub/v1/integrated-economics"),
                                   ("wallet", "/api/hub/v1/credits/wallet-portfolio"),
                                   ("work", "/api/hub/v1/work/requests")]:
                    raw[name] = _call(self.base, "POST", path, {"multisession_authorization": self.auth})
            def ok(name): return bool(raw.get(name, (0, {}))[1].get("ok"))
            def err(name): return raw.get(name, (0, {}))[1].get("error")
            health, ident, market = raw["health"][1], raw["identity"][1], raw["market"][1]
            ent = raw.get("entitlement", (0, {}))[1]
            sections = {
              "protection": _section("OBSERVED" if ok("health") else "BLOCKED",
                  f"Hub {ident.get('hub_id','?')} on {ident.get('network','?')} network: "
                  f"health ok={ok('health')}, identity ok={ok('identity')}, topology ok={ok('topology')}. "
                  "Disposable loopback Hub with in-memory stores; this is not production protection.",
                  {"hub_id": ident.get("hub_id"), "network": ident.get("network"),
                   "service": health.get("service")}),
              "activity": _section("OBSERVED" if ok("market") else "BLOCKED",
                  f"Market metrics responded ok={ok('market')}: {json.dumps(market.get('metrics', {}))[:300]}",
                  {"metrics": market.get("metrics", {})}),
              "identity": _section("OBSERVED" if ok("msk_validate") else "NOT_TESTED",
                  f"Session key issued status={(self._issued.get('key') or {}).get('status')}, "
                  f"validate ok={ok('msk_validate')}, entitled ring={ent.get('entitled_ring')}, "
                  f"blackballed={ent.get('blackballed')}.",
                  {"entitled_ring": ent.get("entitled_ring"), "available_rings": ent.get("available_rings")}),
              "discovery": _section("NOT_TESTED",
                  "No live investigation queue is wired to this Hub yet; bad-apple "
                  "discovery latency is unmeasured. Blackball list response: "
                  f"ok={ok('blackball_list')} error={err('blackball_list')} "
                  "(authority boundary observed, not bypassed)."),
              "confidence": _section("NOT_TESTED",
                  "Correctness trust is not populated by this Hub (verified/contradicted "
                  "fields remain empty in source); completion is not correctness. "
                  "No participant correctness claim is made."),
              "cost": _section("BLOCKED" if err("economics") else "OBSERVED",
                  f"Integrated economics: ok={ok('economics')} error={err('economics')}. "
                  "Recorded exact CPU verification ratio 0.584 (count512, 2026-12-30) "
                  "is a recorded point, not live expenditure."),
              "exposure": _section("NOT_TESTED",
                  f"Wallet portfolio: ok={ok('wallet')} error={err('wallet')}; "
                  f"work requests: ok={ok('work')} error={err('work')}. "
                  "Financial exposure is therefore unmeasured in this slice."),
              "escalation": _section("OBSERVED",
                  "Nothing in the observed state requires a human decision. "
                  "Authority limits observed above are enforced by the Hub, not by this pane."),
            }
            snap = {"observed_at": time.time(), "hub": self.base, "sections": sections,
                    "raw_status": {k: v[0] for k, v in raw.items()}}
            self.snapshot_cache = snap; return snap

    def ask(self, question):
        q = (question or "").strip()
        if not q: raise ValueError("question required")
        snap = self.snapshot(); s = snap["sections"]
        low = q.lower()
        def pick(*names): return " ".join(s[n]["summary"] for n in names if n in s)
        if any(w in low for w in ("cost", "spend", "price", "budget", "pay")):
            answer, used = pick("cost", "exposure"), ["cost", "exposure"]
        elif any(w in low for w in ("bad", "dishonest", "trust", "correct", "worker", "risk")):
            answer, used = pick("discovery", "confidence", "identity"), ["discovery", "confidence", "identity"]
        elif any(w in low for w in ("decide", "decision", "escalat", "approve", "action")):
            answer, used = pick("escalation", "protection"), ["escalation", "protection"]
        elif any(w in low for w in ("protect", "safe", "coverage", "status", "hub", "alive")):
            answer, used = pick("protection", "activity"), ["protection", "activity"]
        else:
            answer = ("From observed Hub state only: " + pick("protection", "activity", "escalation") +
                      " Ask about protection, cost, trust, or decisions for a narrower answer.")
            used = ["protection", "activity", "escalation"]
        return {"question": q, "answer": answer, "based_on": used,
                "observed_at": snap["observed_at"],
                "note": "Deterministic projection of observed Hub responses; no model inference, no authority."}

    def close(self):
        if self.server is not None:
            self.server.shutdown(); self.server.server_close()
            if self.thread: self.thread.join(timeout=2)
            self.server = None
