"""GLR05D: read-only deployed settlement capability probe.
Never run a job, sign with an incumbent wallet, submit a transfer or mint CC.
A report of earnings or a native payout is not a spendable Hub balance.
"""
from __future__ import annotations
import argparse
import json
import secrets
import re
import time
import uuid
from pathlib import Path

REPO=Path(__file__).resolve().parents[1]


def need(ok,reason):
    if not ok: raise ValueError(reason)


def probe(network,check):
    from main_computer.hub_networks import load_hub_network_registry
    from main_computer.multisession_key_signing import private_key_to_address,sign_personal_message
    from main_computer.org_credit_transfer import canonical_transfer_intent
    from tools import mcel_worker_employment_acceptance as worker
    profile=load_hub_network_registry().get(network)
    cluster='main-computer-'+network+'-hubs'; chain=str(profile.chain_id)
    urls=[(None,profile.hub_url)]+[(member,worker.hub_url(member,network)) for member in worker.MEMBERS[network]]
    key=secrets.randbelow(2**255-1)+1
    recipient=private_key_to_address(secrets.randbelow(2**255-1)+1)
    intent={'schema':'main-computer.org-credit-transfer.v1','transfer_id':'glr05de-probe-'+uuid.uuid4().hex,
            'cluster_id':cluster,'chain_id':chain,'wallet_address':private_key_to_address(key),
            'recipient_wallet_address':recipient,'credit_wei':'1','expires_at':int(time.time())+300}
    body={'intent':intent,'signature':sign_personal_message(canonical_transfer_intent(intent),key)}
    for member,url in urls:
        name=member or 'canonical'
        client=worker.reader(url)
        def identity():
            row=worker.identity(client,profile,member)
            need(row.get('storage',{}).get('backend')=='foundationdb','FDB_NOT_ADVERTISED')
            return {'hub_id':row['hub_id'],'cluster_id':cluster,'chain_id':chain,'storage_backend_advertised':'foundationdb'}
        check(name+'-https-identity',identity)
        def scope():
            row=client.request('GET','/api/hub/v1/credits/wallet-scope')
            need(row.get('ok') is True and row.get('cluster_id')==cluster and str(row.get('chain_id'))==chain,'HUB_SCOPE_MISMATCH')
            return {'cluster_id':cluster,'chain_id':chain}
        check(name+'-wallet-scope',scope)
        def observe():
            # Fresh unexpired ID: no transfer submission and no expiry tombstone.
            need(time.time()<intent['expires_at']-60,'PROBE_WINDOW_EXPIRED')
            row=client.request('POST','/api/hub/v1/credits/org-transfer-status',body)
            need(row.get('ok') is True and row.get('status')=='not_found' and all(type(row.get(k)) is type(v) and row.get(k)==v for k,v in intent.items()),'UNEXPECTED_STATUS_RESPONSE')
            return {'status':'not_found','signed_scope_verified':True,'settlement_performed':False}
        check(name+'-signed-status-absence',observe)
        def bridge():
            row=client.request('GET','/api/hub/v1/credits/wallet-funding/completion')
            need(row.get('ok') is True and row.get('mode')=='hub-credit-bridge-completion-v1' and str(row.get('deployment',{}).get('chain_id'))==chain,'FUNDING_BRIDGE_NOT_READY')
            return {'mode':row['mode'],'chain_id':chain}
        check(name+'-native-funding-bridge-configuration',bridge)


def historical(root,network):
    directory=root/'runtime/reports/mcel_worker_employment_acceptance'
    found=[]
    for path in sorted(directory.glob('*/report.json')):
        try: row=json.loads(path.read_text(encoding='utf-8'))
        except (OSError,ValueError): continue
        if row.get('schema')!='mcel.worker.employment.acceptance.v1' or row.get('network')!=network or row.get('run_id')!=path.parent.name: continue
        checks=row.get('checks') or {}
        def passed(*names): return all(checks.get(k,{}).get('status')=='PASS' for k in names)
        if row.get('status')=='PASS_MANAGED_LANE_ONLY' and passed('actual_model_result','requester_charge_and_hold','org_earning_claim'):
            found.append({'run_id':row['run_id'],'kind':'historical_actual_model_and_claim'})
        elif row.get('status')=='PASS_R05_NATIVE_EARNINGS_SETTLED' and passed('r05_live_claim_status','r05_resident_payout','r05_cross_hub_payout'):
            found.append({'run_id':row['run_id'],'kind':'historical_native_payout_not_hub_balance'})
    return {'reports':found,'certifies_same_funds':False}


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--network',choices=('mainnet','testnet'),default='mainnet')
    parser.add_argument('--worker-root',type=Path,default=REPO,help='Optional existing MC checkout containing prior worker reports')
    args=parser.parse_args(argv)
    run=uuid.uuid4().hex; path=REPO/'runtime/reports/great_library_runtime'/run/'report.json'; path.parent.mkdir(parents=True)
    report={'schema':'mc.glr05d.live-preflight.v1','run_id':run,'network':args.network,'status':'BLOCKED_WORKER_EARNINGS_BRIDGE_NOT_CERTIFIED','production_enabled':False,'financial_mutations_attempted':False,'checks':{},'not_run':['actual_paid_work_in_this_run','native_payout_in_this_run','native_to_hub_bridge_of_same_earnings','confirmed_fdb_transfer_and_durable_replay','culturecoin_issuance_from_real_earnings','treasury_compute_purchase','production_privilege_separation','production_policy_approval']}
    def check(name,fn):
        print('GLR05D '+name+' BEGIN',flush=True)
        try: evidence=fn()
        except Exception as exc:
            reason=str(exc) if isinstance(exc,ValueError) and re.fullmatch(r'[A-Z][A-Z0-9_]{2,100}',str(exc)) else type(exc).__name__
            report['checks'][name]={'status':'FAIL','reason':reason}
            print('GLR05D '+name+' FAIL '+reason,flush=True)
        else:
            report['checks'][name]={'status':'PASS','evidence':evidence}; print('GLR05D '+name+' PASS',flush=True)
    try:
        check('historical-worker-evidence-intake',lambda:historical(args.worker_root,args.network))
        probe(args.network,check)
        if any(x['status']!='PASS' for x in report['checks'].values()): report['status']='BLOCKED_DEPLOYED_HUB_PREFLIGHT'
    except Exception as exc:
        report['status']='BLOCKED_DEPLOYED_HUB_PREFLIGHT'; report['error_type']=type(exc).__name__
    finally:
        path.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8'); print('GLR05D '+report['status']+' report='+str(path),flush=True)
    # Preflight is never a full-cycle PASS.
    return 2

if __name__=='__main__': raise SystemExit(main())
