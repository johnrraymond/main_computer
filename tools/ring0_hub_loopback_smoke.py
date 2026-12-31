#!/usr/bin/env python3
"""R0-APP-SIM02 bounded smoke: actual Stable Hub, loopback, in-memory stores.
Run from repo root of fresh slice: python3 <this> [--repo PATH]
No architecture invention: exercises existing factory/routes only.
"""
import argparse, json, sys, threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError

def call(base, method, path, payload=None):
    req = Request(base+path, data=json.dumps(payload).encode() if payload is not None else None,
                  headers={"Content-Type":"application/json"}, method=method)
    try:
        with urlopen(req, timeout=5) as r: return r.status, json.loads(r.read() or b"{}")
    except HTTPError as e:
        try: return e.code, json.loads(e.read() or b"{}")
        except Exception: return e.code, {}

def main():
    ap=argparse.ArgumentParser(); ap.add_argument("--repo", default=".")
    repo=Path(ap.parse_args().repo).resolve(); sys.path.insert(0,str(repo))
    from main_computer.stable_hub import create_stable_hub_server
    from main_computer.stable_hub_msk import InMemoryStableMultiSessionKeyStore
    from main_computer.stable_hub_worker_sessions import InMemoryStableWorkerSessionStore
    from main_computer.stable_hub_topology import load_stable_hub_topology
    from main_computer.multisession_key_signing import build_personal_sign_blob, private_key_to_address
    topo=load_stable_hub_topology(repo/"deploy/hub-topology/dev-topology.json")
    server=create_stable_hub_server(topology=topo, hub_id="dev-hub1", bind_host="127.0.0.1", bind_port=0,
        multisession_key_store=InMemoryStableMultiSessionKeyStore(),
        worker_session_store=InMemoryStableWorkerSessionStore())
    t=threading.Thread(target=server.serve_forever, daemon=True); t.start()
    base=f"http://127.0.0.1:{server.server_port}"; out={"base":base}
    try:
        for name,path in [("health","/health"),("identity","/api/hub/v1/hub-identity"),
                          ("topology","/api/hub/v1/topology"),("market_metrics","/api/hub/v1/market/metrics"),
]:
            s,b=call(base,"GET",path); out[name]={"status":s,"ok":b.get("ok"),"keys":sorted(b)[:12]}
        # Identity: issue + validate MSK with dev test key pattern from existing tests
        pk="0x"+"11"*32; addr=private_key_to_address(pk); now=datetime.now(timezone.utc)
        slug="user_slug_"+"a"*40
        signed=build_personal_sign_blob(message={"purpose":"request_multi_session_key","wallet_address":addr,
            "chain_id":"42424242","request_id":"r0-sim02-1","issued_at":now.isoformat(),
            "expires_at":(now+timedelta(minutes=10)).isoformat(),"origin":"r0-sim02","user_slug":slug},
            private_key=pk, wallet_address=addr, chain_id="42424242")
        s,issued=call(base,"POST","/api/hub/v1/credits/multisession-keys/request",{"signed_request":signed})
        out["msk_issue"]={"status":s,"ok":issued.get("ok"),"key_status":(issued.get("key") or {}).get("status")}
        kid=(issued.get("key") or {}).get("id")
        if kid:
            s,val=call(base,"POST","/api/hub/v1/credits/multisession-keys/validate",
                {"multisession_authorization":{"kind":"multisession_key","multisession_key_id":kid}})
            out["msk_validate"]={"status":s,"ok":val.get("ok")}
            auth={"kind":"multisession_key","multisession_key_id":kid}
            for name,path,payload in [
                ("integrated_economics","/api/hub/v1/integrated-economics",{"multisession_authorization":auth}),
                ("blackball_list","/api/hub/v1/blackball/list",{"multisession_authorization":auth}),
                ("wallet_portfolio","/api/hub/v1/credits/wallet-portfolio",{"multisession_authorization":auth}),
                ("ring_entitlement","/api/hub/v1/ring-entitlement",{"multisession_authorization":auth}),
                ("work_requests","/api/hub/v1/work/requests",{"multisession_authorization":auth})]:
                s,b=call(base,"POST",path,payload)
                out[name]={"status":s,"ok":b.get("ok"),"error":b.get("error"),"keys":sorted(b)[:12]}
    finally:
        server.shutdown(); server.server_close(); t.join(timeout=2)
    print(json.dumps(out,indent=2))
    core=all(out.get(k,{}).get("ok") for k in ("health","identity","msk_issue","msk_validate"))
    print("SMOKE", "PASS" if core else "BLOCKED")
    return 0 if core else 1
if __name__=="__main__": raise SystemExit(main())
