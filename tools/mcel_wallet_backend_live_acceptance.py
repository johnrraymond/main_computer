"""Read-only authenticated Wallet backend smoke (no financial mutations)."""
from __future__ import annotations
import json
from pathlib import Path
import re
import time
import uuid
from tools.mcel_functional_auth import ORIGIN, authenticated_request

BASE='/api/applications/wallet/'


def main():
    report={'schema':'mcel.wallet.backend-live.v1','mode':'read-only','status':'BLOCKED','checks':[],'run_id':uuid.uuid4().hex,'started_at':int(time.time())}
    def check(name,status,**fields):
        report['checks'].append({'name':name,'status':status,**fields})
        print('MCEL_WALLET_BACKEND',name,status,flush=True)
    def safe_code(value):
        return value if isinstance(value,str) and re.fullmatch(r'[A-Z0-9_-]{1,100}',value) else 'UNCLASSIFIED'
    try:
        with authenticated_request(ORIGIN) as req:
            check('authenticated-gateway','PASS')
            def post(name,body,kind='backend',header=None,**kwargs):
                resp=req.post(ORIGIN+BASE+kind,data=body,headers={'X-MCEL-Wallet-Operation':header or kind},timeout=60000,**kwargs)
                try: out=resp.json()
                except ValueError: out={}
                if resp.status!=200 or out.get('ok') is not True:
                    error=out.get('error',{})
                    check(name,'BLOCKED',http=resp.status,code=safe_code(error.get('code') if isinstance(error,dict) else error))
                    return None
                check(name,'PASS',http=resp.status)
                return out.get('result')
            inventory=post('inventory',{'operation':'inventory'})
            post('existing-portfolio',{'operation':'inventory'},kind='portfolio')
            for operation in ('summary','organization','pending'):
                post(operation,{'operation':operation})
            post('history',{'operation':'history','filters':{},'limit':5,'cursor':''})
            post('history-export',{'operation':'history-export','filters':{},'limit':5,'cursor':''})
            for n in (inventory or {}).get('networks',[]):
                network=n.get('network')
                if network not in ('dev','test','testnet','mainnet'):continue
                result=post('network-health-'+network,{'operation':'network-health','network':network})
                if result:
                    good=result.get('hub_state')=='SCOPE_VERIFIED' and result.get('native_state') in ('CHAIN_VERIFIED','NOT_CONFIGURED')
                    check('network-scope-'+network,'PASS' if good else 'NOT_RUNNING' if network=='test' and result.get('network_state')=='NOT_RUNNING' else 'BLOCKED',hub=safe_code(result.get('hub_state')),native=safe_code(result.get('native_state')),upstream_http=(result.get('hub_error') or {}).get('http_status'))
            # Explicitly invalid operation/header must be refused before any effect.
            bad=req.post(ORIGIN+BASE+'backend',data={'operation':'not-admitted'},headers={'X-MCEL-Wallet-Operation':'invalid'},timeout=10000)
            check('invalid-operation-header','PASS' if bad.status==403 else 'FAIL',http=bad.status)
            report['not_run']=['ORG admin authentication/target pairing','signing and transfer submission','native recovery writes','browser navigation','legacy pending migration']
        check('disposable-session-revoked','PASS')
        statuses={c['status'] for c in report['checks']}
        report['status']='FAIL' if 'FAIL' in statuses else 'BLOCKED' if 'BLOCKED' in statuses else 'PASS_READ_ONLY_ENDPOINTS'
    except Exception as exc:
        check('live-dependency','BLOCKED',error_type=type(exc).__name__)
    finally:
        report['ended_at']=int(time.time());dest=Path('runtime/reports/mcel_wallet_backend_live_acceptance')/report['run_id']/'report.json'
        dest.parent.mkdir(parents=True,exist_ok=True);dest.write_text(json.dumps(report,indent=2),encoding='utf-8')
        print('MCEL_WALLET_BACKEND',report['status'],'report='+str(dest),flush=True)
    return 0 if report['status']=='PASS_READ_ONLY_ENDPOINTS' else 1


if __name__=='__main__':raise SystemExit(main())
