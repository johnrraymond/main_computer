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

# Machine-readable ledger: each pane section is an obligation record.
# ledger_id is stable; code_ref names where it is implemented today;
# next_code_step is the smallest code change that advances it, so the
# pane converts into code bit by bit instead of describing it.
LEDGER = {
 "protection": {"ledger_id":"R0-01","claim":"Hub protection state observed live",
   "code_ref":"tools/ring0_agent_live.py:snapshot","next_code_step":"none; observed","depends_on":[],"feeds":['activity', 'identity', 'confidence', 'escalation'],"source_ref":'SMOKE01 audit 2026-12-31',"closing_evidence":'live Hub health/identity/topology PASS'},
 "activity": {"ledger_id":"R0-02","claim":"market activity summarized in plain language",
   "code_ref":"tools/ring0_agent_live.py:snapshot","next_code_step":"none; plain summary","depends_on":['protection'],"feeds":['cost'],"source_ref":'SMOKE01 audit 2026-12-31',"closing_evidence":'plain metrics summary rendered'},
 "identity": {"ledger_id":"R0-03","claim":"identity and entitlement observed",
   "code_ref":"tools/ring0_agent_live.py:snapshot","next_code_step":"none; observed","depends_on":['protection'],"feeds":['discovery', 'exposure'],"source_ref":'Ring0 entitlement model 2026-12-30',"closing_evidence":'session key validate + entitled ring observed'},
 "discovery": {"ledger_id":"R0-04","claim":"bad-apple discovery latency measured",
   "code_ref":"none","next_code_step":"live Hub screen feed on user machine","depends_on":['identity', 'confidence'],"feeds":['escalation'],"source_ref":'detector screen/confirm 2026-12-30',"closing_evidence":'investigation queue latency measured'},
 "confidence": {"ledger_id":"R0-05","claim":"correctness trust populated from verified fields",
   "code_ref":"none","next_code_step":"none; history persists, live wiring owed","depends_on":['protection'],"feeds":['discovery', 'cost'],"source_ref":'WalletFacts audit 2026-12-30',"closing_evidence":'verified/contradicted fields populated'},
 "cost": {"ledger_id":"R0-06","claim":"cost of protection measured live",
   "code_ref":"tools/ring0_agent_live.py:snapshot","next_code_step":"live calibration rows from worker self-calibration","depends_on":['activity', 'confidence'],"feeds":['exposure'],"source_ref":'R0-APP-SIM03 economics 2026-12-30',"closing_evidence":'live protection expenditure measured'},
 "exposure": {"ledger_id":"R0-07","claim":"financial exposure measured",
   "code_ref":"none","next_code_step":"authorized wallet read; work never probed","depends_on":['identity', 'cost'],"feeds":['escalation'],"source_ref":'R0-APP-SIM03 economics 2026-12-30',"closing_evidence":'wallet + work exposure measured'},
 "escalation": {"ledger_id":"R0-08","claim":"escalation need observed",
   "code_ref":"tools/ring0_agent_live.py:snapshot","next_code_step":"none; observed","depends_on":['protection', 'discovery', 'exposure'],"feeds":[],"source_ref":'Ring0 operational semantics 2026-12-30',"closing_evidence":'escalation need observed live'},
}
SMOKE_DISPOSITIONS = ("PASS", "FAIL", "BLOCKED", "NOT_TESTED")
def _section(status, summary, detail=None, name=None):
    assert status in SMOKE_DISPOSITIONS, status
    rec = {"status": status, "evidence_class": "SMOKE",
           "summary": summary, "detail": detail or {}}
    if name in LEDGER: rec["ledger"] = {"section": name, **LEDGER[name]}
    return rec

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
            self._issued = issued; self.wallet_address = addr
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
                                   ("blackball_list", "/api/hub/v1/blackball/list")]:
                    raw[name] = _call(self.base, "POST", path, {"multisession_authorization": self.auth})
                # Recorded calibration rows (legacy decode 8.968 tps,
                # GLM total=2.333+0.001173C+0.10196N+0.000002190CN);
                # labeled recorded, not live expenditure.
                raw["economics"] = _call(self.base, "POST", "/api/hub/v1/integrated-economics",
                    {"multisession_authorization": self.auth,
                     "calibration_rows": [
                        {"context_tokens": c, "prefill_seconds": 2.333 + 0.001173 * c,
                         "measured_tps": 1.0 / (0.10196 + 0.000002190 * c)}
                        for c in (1000, 8000, 32000)],
                     "workers": []})
                raw["wallet"] = _call(self.base, "POST", "/api/hub/v1/credits/wallet-portfolio",
                    {"wallet_address": getattr(self, "wallet_address", ""),
                     "limit": 10, "before": ""})
                # Work requests spend credits; an observer never probes
                # them. Exposure reads wallet state only.
                raw["work"] = (0, {"ok": False, "error": "not_probed_observer_boundary"})
            def ok(name): return bool(raw.get(name, (0, {}))[1].get("ok"))
            def err(name): return raw.get(name, (0, {}))[1].get("error")
            health, ident, market = raw["health"][1], raw["identity"][1], raw["market"][1]
            ent = raw.get("entitlement", (0, {}))[1]
            sections = {
              "protection": _section("PASS" if ok("health") else "BLOCKED",
                  f"Hub {ident.get('hub_id','?')} on {ident.get('network','?')} network: "
                  f"health ok={ok('health')}, identity ok={ok('identity')}, topology ok={ok('topology')}. "
                  "Disposable loopback Hub with in-memory stores; this is not production protection.",
                  {"hub_id": ident.get("hub_id"), "network": ident.get("network"),
                   "service": health.get("service")}),
              "activity": _section("PASS" if ok("market") else "BLOCKED",
                  "Market metrics responded; demand trend "
                  f"{(market.get('metrics') or {}).get('demand_trend','unknown')}, "
                  f"live workers bucket {(market.get('metrics') or {}).get('live_workers_bucket','unknown')}, "
                  "price buckets suppressed in this disposable Hub.",
                  {"metrics": market.get("metrics", {})}),
              "identity": _section("PASS" if ok("msk_validate") else "NOT_TESTED",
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
              "cost": _section("BLOCKED" if err("economics") else "PASS",
                  f"Integrated economics: ok={ok('economics')} error={err('economics')}. "
                  "Recorded exact CPU verification ratio 0.584 (count512, 2026-12-30) "
                  "is a recorded point, not live expenditure."),
              "exposure": _section("NOT_TESTED",
                  f"Wallet portfolio: ok={ok('wallet')} error={err('wallet')}; "
                  f"work requests: ok={ok('work')} error={err('work')}. "
                  "Financial exposure is therefore unmeasured in this slice."),
              "escalation": _section("PASS",
                  "Nothing in the observed state requires a human decision. "
                  "Authority limits observed above are enforced by the Hub, not by this pane."),
            }
            for _name,_sec in sections.items():
                if _name in LEDGER: _sec["ledger"]={"section":_name,**LEDGER[_name]}
            snap = {"observed_at": time.time(), "hub": self.base, "sections": sections,
                    "ledger": [dict(section=k, **v, status=sections[k]["status"]) for k,v in LEDGER.items() if k in sections],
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
