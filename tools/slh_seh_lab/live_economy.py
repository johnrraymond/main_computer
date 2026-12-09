"""Public-network extensions of org_msk_passthrough and pinky_integrated.

No synthetic funding, no production changes. Each lane is deliberately one-shot:
keep its protected state and journal on failure, never start another payment
while its disposition is unknown. Resident policy is read, never changed.
"""
from __future__ import annotations

import argparse
from contextlib import ExitStack
import hashlib
import http.client
import ssl
import json
import os
from pathlib import Path
import secrets
import time
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlsplit

from tools import mcel_worker_employment_acceptance as r03
from tools.fa06_fa08_acceptance import ROOT, BASE, save, stamp
from .org_msk_passthrough import PUBLIC_REQUEST, ISSUE, _market, _result, _no_secret
from .pinky_integrated import _read_sweep_row
from .service_lifecycle import _local, _http, _ok, _await, _ports, _login
from .resident_paid_service import cleanup_device, wait_for

SCHEMA = 'mcel.slh.live-economy.v2'
UNIT = 10**18
PRICE = UNIT // 20
ASSESSMENT = UNIT // 10  # 20% of the explicitly offered 0.5-credit private job.
POLICY = '/v1/org/admin/marketplace/requester-policy'
LANES = {'reserve-sweep': 'testnet', 'resident-requester': 'mainnet'}
CHECKS = {
    'reserve-sweep': {'fresh_org', 'funded', 'production_policy', 'private_result', 'private_replay',
                      'obligation', 'sweep', 'hub_replay', 'no_second_payment', 'durable_batch', 'ledger_debit',
                      'org_msk_revoked', 'funding_msk_revoked', 'service_stopped', 'reserve_credit'},
    'resident-requester': {'resident_binding', 'requester_enrolled', 'policy_authorized', 'independent_worker',
                           'result_verified', 'exact_debit', 'replay', 'policy_unchanged',
                           'remote_not_shipped', 'worker_closed', 'worker_msk_revoked',
                           'requester_revoked', 'admin_logged_out'},
}


def check(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def fingerprint(root):
    # Bind the actual live driver and production interfaces, not unrelated FA05 tests.
    paths = set((root/'main_computer').rglob('*.py'))
    paths.update(root/'tools/slh_seh_lab'/p for p in (
        'live_economy.py','org_msk_passthrough.py','pinky_integrated.py','service_lifecycle.py','resident_paid_service.py'))
    paths.update(root/'tools'/p for p in ('mcel_worker_employment_acceptance.py','worker_captain_reserve_siphon.py'))
    paths.add(root/'tests/test_seh_remote_admin_backend.py')
    paths.update((root/'main_computer/config').glob('*_contracts.json'))
    paths.add(root/'main_computer/config/hub_networks.json')
    h = hashlib.sha256()
    for p in sorted(paths):
        h.update(p.relative_to(root).as_posix().encode()+b'\0'+hashlib.sha256(p.read_bytes()).digest())
    return h.hexdigest()


def debit(before, after, amount):
    return (all(type(d.get(k)) is int and d[k] >= 0 for d in (before,after)
                for k in ('available_credit_wei','held_credit_wei','spent_credit_wei'))
            and before['held_credit_wei'] == after['held_credit_wei'] == 0
            and before['available_credit_wei']-after['available_credit_wei'] == amount
            and after['spent_credit_wei']-before['spent_credit_wei'] == amount)


def reserve_credit(row, receipt):
    """The authoritative Hub receipt commits both sides of one atomic transfer.

    Correlate the payer's independently read debit, exact recipient, amount,
    scope and replay. No recipient signing credential is required. The actual
    paired credit record and balance are checked in the isolated backend test.
    This is receipt-based proof, not an independent live recipient balance read.
    """
    intent=row['sweep_intent']; tx=row['ledger_transaction']
    return (row['reserve_credit_evidence']=='atomic_hub_receipt_and_payer_ledger'
            and receipt.get('ok') is True and receipt.get('status')=='confirmed'
            and receipt.get('settlement_rail')=='hub_internal_credit_transfer'
            and bool(receipt.get('receipt_id'))
            and all(receipt[k]==intent[k] for k in ('sweep_id','wallet_address','reserve_wallet_address','credit_wei','chain_id','cluster_id'))
            and intent['reserve_wallet_address']==row['reserve_wallet']
            and intent['wallet_address']==row['wallet_address']!=row['reserve_wallet']
            and intent['credit_wei']==str(ASSESSMENT)
            and tx['transaction_id']==receipt['receipt_id']+':debit'
            and tx['transaction_type']=='pinky_reserve_out'
            and tx['credit_wei']==str(ASSESSMENT)
            and row['replay_receipt']==receipt
            and debit(row['before'],row['after'],ASSESSMENT)
            and row['after_replay']==row['after'])


def quantities(view, profile, address):
    from main_computer.hub_credit_indexer import wallet_account_id
    binding = view.get('binding') or {}
    check(view.get('state') == 'CURRENT' and binding.get('wallet_address') == address
          and binding.get('account_id') == wallet_account_id(address)
          and str(binding.get('chain_id')) == str(profile.chain_id)
          and binding.get('cluster_id') == 'main-computer-'+profile.network_key+'-hubs'
          and binding.get('hub_url') == profile.hub_url and binding.get('trust_mode') == 'SYSTEM_TLS', 'ORG_BINDING_UNVERIFIED')
    result = {k:int(view['balance'][k]) for k in ('available_credit_wei','held_credit_wei','spent_credit_wei')}
    check(all(v>=0 for v in result.values()), 'INVALID_ORG_BALANCE')
    return result


def valid(root, lane, row, *, historical=False):
    """Strict by default; historical validation proves a completed event only."""
    from tools.fa10_receipts import original_run_valid
    try:
        if not (row['schema']==SCHEMA and row['lane']==lane and row['status']=='PASS'
                and row['network']==LANES[lane] and row['authorized'] is True
                and (original_run_valid(row) if historical else row['source_fingerprint']==fingerprint(root))
                and set(row['checks'])==CHECKS[lane] and all(v is True for v in row['checks'].values())):
            return False
        if lane=='reserve-sweep':
            receipt=row['receipt']; intent=row['sweep_intent']; batch=row['batch']; f=row['funding_receipt']
            preflight=row['reserve_preflight']
            return (preflight['source']=='network-contract-registry' and row['reserve_wallet']==canonical_reserve(root) and preflight['wallet_address']==row['reserve_wallet']
                    and reserve_address(row['reserve_wallet'])==row['reserve_wallet']
                    and reserve_address(f['wallet_address'])==f['wallet_address']
                    and f['wallet_address']!=row['wallet_address']
                    and f['wallet_address']==row['funding_intent']['wallet_address']
                    and all(f[k]==v for k,v in row['funding_intent'].items())
                    and preflight['chain_id']==42424241
                    and preflight['member_probes']==dict.fromkeys(preflight['hub_ids'],'pinky_reserve_amount_invalid')
                    and preflight['hub_ids']==sorted(r03.MEMBERS['testnet']) and preflight['ingress_hub_id'] in preflight['hub_ids']
                    and preflight['runtime_refusal']=='pinky_reserve_amount_invalid'
                    and row['assessment_wei']==ASSESSMENT and row['policy']['enabled'] is True
                    and row['policy']['policy_id']=='local_reference_20_percent_v2' and row['policy']['assessment_percent']==20
                    and row['policy']['pricing_basis']=='selected_worker_market_price'
                    and row['private_request_id'] and row['result_hash']
                    and f['status']=='confirmed' and f['credit_wei']==str(ASSESSMENT)
                    and f['recipient_wallet_address']==row['wallet_address'] and f['chain_id']=='42424241'
                    and f['cluster_id']=='main-computer-testnet-hubs' and f['receipt_id']
                    and receipt['ok'] is True and receipt['status']=='confirmed'
                    and receipt['settlement_rail']=='hub_internal_credit_transfer'
                    and all(receipt[k]==intent[k] for k in ('sweep_id','wallet_address','reserve_wallet_address','credit_wei','chain_id','cluster_id'))
                    and intent['wallet_address']==row['wallet_address'] and intent['reserve_wallet_address']==row['reserve_wallet']
                    and intent['chain_id']=='42424241' and intent['cluster_id']=='main-computer-testnet-hubs'
                    and intent['credit_wei']==str(ASSESSMENT) and receipt['receipt_id']==batch['receipt_id']
                    and batch['status']=='CONFIRMED'
                    and all(batch[k]==intent[k] for k in ('sweep_id','wallet_address','reserve_wallet_address','credit_wei','chain_id','cluster_id'))
                    and row['ledger_transaction']['transaction_id']==receipt['receipt_id']+':debit'
                    and row['ledger_transaction']['transaction_type']=='pinky_reserve_out'
                    and row['ledger_transaction']['credit_wei']==str(ASSESSMENT)
                    and row['obligation_record']['request_id']==row['private_request_id']
                    and row['obligation_record']['result_hash']==row['result_hash']
                    and row['obligation_record']['policy_id']==row['policy']['policy_id']
                    and row['obligation_record']['policy_revision']==row['policy']['revision']
                    and row['obligation_record']['amount_credit_wei']==str(ASSESSMENT)
                    and row['obligation_record']['reference_credit_wei']==str(UNIT//2)
                    and row['replay_receipt']==receipt and debit(row['before'],row['after'],ASSESSMENT)
                    and row['after']==row['after_replay']
                    and reserve_credit(row, receipt))
        return (row['request_id'] and row['session_id'] and row['worker_wallet']!=row['wallet_address']
                and row['result_hash']==row['expected_hash'] and row['replay_session_id']==row['session_id']
                and row['before_policy']['enabled'] is True and row['after_policy']['revision']==row['before_policy']['revision']
                and int(row['after_policy']['reserved_ceiling_credit_wei'])-int(row['before_policy']['reserved_ceiling_credit_wei'])==PRICE
                and debit(row['before'],row['after'],PRICE) and row['after']==row['after_replay'])
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RuntimeError):
        return False


def pinned(client, method, path, token='', body=None):
    # Internal test driver, same pin-checked transport as the resident test.
    return client._pinned_request(method,path,token,body,authentication=not token)


def enroll(client, admin, directory, device, role):
    from tools.slh_authenticator_cli import save_identity, load_identity
    from main_computer.slh.authenticator import sign_object
    policies=client.request('GET','/v1/admin/policies',admin)
    check(policies.get('physical_inspection_required') is False,'PHYSICAL_INSPECTION_REQUIRED')
    owner=client.request('GET','/v1/auth/session',admin)
    ident=client.request('GET','/v1/org/identity',admin)
    check(owner.get('active') is True and owner.get('role')=='admin' and owner.get('user_id'),'ADMIN_UNVERIFIED')
    saved=save_identity(directory,device); key,public=load_identity(directory,device)
    req={'selected_admin':owner['user_id'],'device_id':device,'public_key':public,'kind':role,
         'device_name':device,'claimed_user':'Live economy acceptance','requested_role':role,'client_nonce':secrets.token_urlsafe(24)}
    req['proof']=sign_object(key,{**req,'version':1,'action':'slh.device.enrollment.request','audience':'slh://'+ident['service_fingerprint']})
    pending=pinned(client,'POST','/v1/enrollment/requests',body=req)
    check(pending.get('status')=='PENDING_ADMIN','ENROLLMENT_NOT_PENDING')
    approved=client.request('POST','/v1/enrollment/approvals',admin,{'request_id':pending['request_id']})
    check(approved.get('status')=='APPROVED' and approved.get('device_id')==device and
          any(x['id']==device and x['status']=='active' and x['role']==role and x['fingerprint']==saved['fingerprint']
              for x in client.request('GET','/v1/admin/devices',admin)['devices']),'ENROLLMENT_UNVERIFIED')
    return key,ident


def login(client, device, key, role):
    from main_computer.slh.authenticator import sign_object
    c=client.request('POST','/v1/auth/challenge','',{'device_id':device})
    result=client.request('POST','/v1/auth/verify','',{'device_id':device,'challenge_id':c['challenge_id'],'signature':sign_object(key,c)})
    check(result.get('role')==role and result.get('access_token'),'ROLE_LOGIN_UNVERIFIED')
    return result['access_token']


def cleanup(row, name, action):
    try:
        action(); row['checks'][name]=True
    except Exception as exc:
        row['checks'][name]=False; row.setdefault('cleanup_errors',{})[name]=type(exc).__name__


def reserve_sweep(row, state, profile, hub, reader, checkpoint, reserve):
    from main_computer.slh.storage import secure_machine_state_dir
    from main_computer.slh.organization_wallet import OrganizationWallet
    from main_computer.slh.organization_signer import resolve_organization_signer, SIGNER_ENV
    from main_computer.slh.marketplace_auto import load_authorization
    from main_computer.slh.authenticator import sign_object
    from main_computer.mcel_slh_worker_bridge import OrganizationWorkerClient
    from main_computer.slh.managed_client import ManagedSLHWorkerClient
    from main_computer.hub_cli_live_session import issue_cli_multisession_authorization
    from main_computer.org_credit_transfer import SCHEMA as TRANSFER, canonical_transfer_intent
    from main_computer.pinky_reserve_transfer import SWEEP_SCHEMA, canonical_sweep_intent
    from main_computer.multisession_key_signing import sign_personal_message
    from tools.worker_captain_reserve_siphon import _runtime, run as replenish
    g=row['checks']; orgstate=secure_machine_state_dir(state/'org'); keys=secure_machine_state_dir(state/'devices')
    with patch.dict(os.environ,{SIGNER_ENV:''}):
        address=secret=None
        orgkey=None; fundingkey=None; captain=None
        try:
            with _local(orgstate,state/'identities') as local:
                lp=local.server_port
                address,secret=resolve_organization_signer(OrganizationWallet(orgstate),provision=True)
                check(address!=reserve,'RESERVE_SELF_PAYMENT'); row['wallet_address']=address
                created=_ok(_http(lp,'POST','/v1/local/authenticator/identities',{'device_id':'lab-owner-device','label':'Lab Owner'}),201)
                boot=(orgstate/'bootstrap.secret').read_text(encoding='utf-8').strip()
                begun=_ok(_http(lp,'POST','/v1/bootstrap/begin',{'bootstrap_secret':boot}),201); tx=begun['transaction_id']
                statement={**begun['proof_context'],'admin_id':'lab-owner','device_id':'lab-owner-device','public_key':created['public_key']}
                sig=_ok(_http(lp,'POST','/v1/local/authenticator/identities/lab-owner-device/sign',{'challenge':statement}))['signature']
                _ok(_http(lp,'PUT',f'/v1/bootstrap/{tx}/administrator',{'bootstrap_secret':boot,'admin_id':'lab-owner','admin_name':'Lab Owner','device_id':'lab-owner-device','public_key':created['public_key'],'proof':sig}))
                _ok(_http(lp,'POST',f'/v1/bootstrap/{tx}/activate-p256',{'bootstrap_secret':boot,'defer_totp':True}))
                local_token=_login(lp,local_sign_port=lp); ap,wp=_ports()
                _ok(_http(lp,'PATCH','/v1/local/organization/config',{'host':'127.0.0.1','api_port':ap,'worker_port':wp,'workers_enabled':True,'seh_enabled':False},bearer=local_token))
                _ok(_http(lp,'POST','/v1/local/organization/enable',{},bearer=local_token))
                try:
                    _await(lambda:local.organization_controller.status()['listening'],'ORG listening',timeout=30)
                    client=OrganizationWorkerClient(state_dir=orgstate,timeout=60)
                    admin=client.login_with_signer('lab-owner-device',lambda c:_ok(_http(lp,'POST','/v1/local/authenticator/identities/lab-owner-device/sign',{'challenge':c}))['signature'])['access_token']
                    def call(method,path,body=None,token=admin): return pinned(client,method,path,token,body)
                    cfg=call('GET','/v1/org/admin/marketplace/config')['configuration']
                    call('PATCH','/v1/org/admin/marketplace/config',{'expected_revision':cfg['revision'],'changes':{'hub_url':profile.hub_url,'enabled':False,'interval_seconds':1}})
                    call('POST',ISSUE,{'issue':True})
                    orgkey=load_authorization(orgstate)['multisession_key_id']
                    bound=call('POST','/v1/org/admin/marketplace/wallet/bind',{'expected_revision':0,'expected_hub_id':hub['hub_id'],'expected_cluster_id':hub['cluster_id'],'expected_chain_id':str(profile.chain_id)})
                    zero=quantities(bound,profile,address); check(all(v==0 for v in zero.values()),'ORG_NOT_FRESH'); g['fresh_org']=True
                    # Fund exactly one production-priced assessment from the Testnet Captain.
                    captain=_runtime(ROOT).wallet
                    check(captain.address.lower()!=address,'FUNDING_SELF_PAYMENT')
                    auth=issue_cli_multisession_authorization(profile.hub_url,wallet=captain,stable_identity=hub,post_json=lambda p,b:reader.request('POST',p,b),origin='fa09-pinky-funding')
                    fundingkey=auth['multisession_key_id']; source=auth['wallet_address']
                    cb=r03.balance(reader,source,fundingkey)
                    check(cb['held_credit_wei']==0,'CAPTAIN_HAS_HOLDS')
                    if cb['available_credit_wei']<ASSESSMENT:
                        checkpoint('captain-replenishment-pending')
                        result=replenish(root=ROOT,required_wei=ASSESSMENT,execute=True,expected_wallet_address=source)
                        check(result.get('ok') is True and result.get('status') in ('funded','already_funded'),'CAPTAIN_REPLENISHMENT_UNVERIFIED')
                    intent={'schema':TRANSFER,'transfer_id':'fa09-fund-'+row['run_id'],'cluster_id':hub['cluster_id'],'chain_id':str(profile.chain_id),'wallet_address':source,'recipient_wallet_address':address,'credit_wei':str(ASSESSMENT),'expires_at':int(time.time())+300}
                    row['funding_intent']=intent; checkpoint('funding-transfer-pending')
                    proof=sign_personal_message(canonical_transfer_intent(intent),captain.private_key)
                    receipt=reader.request('POST','/api/hub/v1/credits/org-transfers',{'intent':intent,'signature':proof})
                    check(receipt.get('ok') is True and receipt.get('status')=='confirmed' and receipt.get('receipt_id') and all(receipt.get(k)==v for k,v in intent.items()),'FUNDING_RECEIPT_UNVERIFIED')
                    row['funding_receipt']=receipt
                    before=quantities(call('POST','/v1/accounting/reconcile',{}),profile,address)
                    check(before=={'available_credit_wei':ASSESSMENT,'held_credit_wei':0,'spent_credit_wei':0},'FUNDING_BALANCE_MISMATCH'); g['funded']=True; row['before']=before
                    policy=call('GET','/v1/admin/pinky-promise/policy'); row['policy']=policy
                    check(policy.get('enabled') is True and policy.get('assessment_percent')==20 and policy.get('pricing_basis')=='selected_worker_market_price','PRODUCTION_POLICY_UNVERIFIED'); g['production_policy']=True
                    rid='fa09-private-'+row['run_id']; req='req-'+row['run_id']; wid='worker-'+row['run_id']
                    key,ident=enroll(client,admin,keys,req,'requester'); token=login(client,req,key,'requester')
                    enroll(client,admin,keys,wid,'worker')
                    executed=[]
                    def compute(offer):
                        executed.append(offer.get('request_id')); return {'status':'success','response':{'model':'mock-model','content':'fa09-verified:'+rid}}
                    market=_market('fa09.private.'+row['run_id']); market['price']['amount']='0.5'
                    worker=ManagedSLHWorkerClient(device_id=wid,identity_dir=keys,tls_fingerprint=ident['tls_sha256'],hub_url=f'https://127.0.0.1:{wp}',worker_id=wid,auth_message={'type':'worker.auth','device_id':wid,'market':market},work_executor=compute)
                    try:
                        worker.start(); _await(lambda:any(x['device_id']==wid for x in call('GET','/v1/org/admin/marketplace/status')['workers']),'private worker',timeout=20)
                        row['private_request_id']=rid; checkpoint('private-work-pending')
                        payload={'request_id':rid,'model':'mock-model','work':{'model':'mock-model','input':{'kind':'chat','prompt':'FA09 '+rid}}}
                        answer=call('POST','/v1/work',payload,token); row['result_hash']=answer.get('result_hash')
                        check(answer.get('status')=='SUCCEEDED' and row['result_hash'] and executed==[rid] and answer.get('result',{}).get('response',{}).get('content')=='fa09-verified:'+rid,'PRIVATE_RESULT_UNVERIFIED'); g['private_result']=True
                        replay=call('POST','/v1/work',payload,token); check(replay.get('status')=='SUCCEEDED' and replay.get('result_hash')==row['result_hash'] and 'result' not in replay and len(executed)==1,'PRIVATE_REPLAY_UNVERIFIED'); g['private_replay']=True
                        obligations=call('GET','/v1/accounting/obligations')
                        check(obligations['count']==1 and obligations['paid_count']==0 and int(obligations['outstanding_credit_wei'])==ASSESSMENT,'OBLIGATION_MISMATCH'); g['obligation']=True
                        obligation=obligations['obligations'][0]; row['obligation_record']={k:obligation[k] for k in ('request_id','result_hash','amount_credit_wei','reference_credit_wei','policy_id','policy_revision')}
                        check(obligation['request_id']==rid and obligation['result_hash']==row['result_hash'] and obligation['amount_credit_wei']==str(ASSESSMENT) and obligation['reference_credit_wei']==str(UNIT//2),'OBLIGATION_IDENTITY_MISMATCH')
                        row['assessment_wei']=ASSESSMENT; checkpoint('reserve-sweep-pending')
                        swept=call('POST','/v1/accounting/sweep',{})
                        check(swept.get('status')=='CONFIRMED' and swept.get('credit_wei')==str(ASSESSMENT),'SWEEP_NOT_CONFIRMED')
                        status=call('GET','/v1/accounting/sweeps'); after=quantities(call('POST','/v1/accounting/reconcile',{}),profile,address)
                        check(status['paid_count']==1 and status['pending_sweeps']==0 and int(status['outstanding_credit_wei'])==0 and debit(before,after,ASSESSMENT),'SWEEP_ACCOUNTING_MISMATCH'); row['after']=after; g['sweep']=True
                        batch=_read_sweep_row(orgstate,swept['sweep_id']); row['batch']=batch
                        check(batch['status']=='CONFIRMED' and batch['receipt_id']==swept['receipt_id'],'DURABLE_BATCH_MISMATCH'); g['durable_batch']=True
                        sweep_intent={'schema':SWEEP_SCHEMA,**{k:batch[k] for k in ('sweep_id','cluster_id','chain_id','wallet_address','reserve_wallet_address','credit_wei')}}; row['sweep_intent']=sweep_intent
                        signed={'intent':sweep_intent,'signature':sign_personal_message(canonical_sweep_intent(sweep_intent),secret)}
                        original=reader.request('POST','/api/hub/v1/credits/pinky-reserve/sweep',signed)
                        again=reader.request('POST','/api/hub/v1/credits/pinky-reserve/sweep',signed)
                        row['receipt']=original; row['replay_receipt']=again
                        row['after_replay']=quantities(call('POST','/v1/accounting/reconcile',{}),profile,address)
                        check(original==again and original.get('receipt_id')==swept['receipt_id'] and row['after_replay']==after,'HUB_REPLAY_MISMATCH'); g['hub_replay']=True
                        check(call('POST','/v1/accounting/sweep',{}).get('status')=='NOTHING_DUE','DUPLICATE_SWEEP'); g['no_second_payment']=True
                        history=reader.request('POST','/api/hub/v1/credits/wallet-portfolio',{'wallet_address':address,'limit':100,'before':''},bearer_token=orgkey)
                        matches=[t for t in history['transactions'] if t.get('transaction_id')==original['receipt_id']+':debit']
                        check(history.get('wallet_address')==address and history.get('cluster_id')==hub['cluster_id'] and str(history.get('chain_id'))==str(profile.chain_id) and len(matches)==1 and matches[0]['transaction_type']=='pinky_reserve_out' and matches[0]['credit_wei']==str(ASSESSMENT),'RESERVE_LEDGER_DEBIT_UNVERIFIED')
                        row['ledger_transaction']=matches[0]; g['ledger_debit']=True
                        row['reserve_credit_evidence']='atomic_hub_receipt_and_payer_ledger'
                        check(reserve_credit(row,original),'RESERVE_RECEIPT_OR_REPLAY_MISMATCH'); g['reserve_credit']=True
                    finally:
                        worker.close(reason='fa09-private-done')
                        client.logout(token); client.logout(admin)
                finally:
                    _ok(_http(lp,'POST','/v1/local/organization/disable',{},bearer=local_token)); g['service_stopped']=not local.organization_controller.status()['listening']
        finally:
            # Read saved key even when the issue response was lost. Never remove protected state.
            auth=load_authorization(orgstate)
            if auth and address and secret: cleanup(row,'org_msk_revoked',lambda:r03.revoke(reader,address,secret,auth['multisession_key_id'],hub))
            if fundingkey: cleanup(row,'funding_msk_revoked',lambda:r03.revoke(reader,captain.address.lower(),captain.private_key,fundingkey,hub))


def resident_requester(row,state,profile,hub,reader,checkpoint):
    from main_computer.mcel_slh_application import observe_lms_slh_identities, IDENTITIES_SCHEMA
    from main_computer.mcel_slh_first_run import SlhFirstRunController
    from main_computer.mcel_slh_worker_bridge import OrganizationWorkerClient
    from main_computer.slh.storage import secure_machine_state_dir
    from main_computer.slh.organization_wallet import OrganizationWallet
    from main_computer.slh.organization_signer import resolve_organization_signer, SIGNER_ENV
    from main_computer.slh.organization_service import seh_identity_operation_allowed
    from main_computer.worker_live_session import _WorkerHubLiveSessionClient
    from main_computer.hub_credit_indexer import wallet_account_id
    from main_computer.hub_cli_live_session import issue_cli_multisession_authorization
    g=row['checks']; controller=SlhFirstRunController(); admin=None; token=None; device='fa09-req-'+row['run_id']; attempted=False
    worker=None; workerkey=None; signer=None
    org=OrganizationWorkerClient(state_dir=controller.state_dir,timeout=60)
    try:
        inventory=observe_lms_slh_identities(port=controller.local_port); did=inventory.get('defaultDeviceId')
        check(inventory.get('schema')==IDENTITIES_SCHEMA and inventory.get('state')=='AVAILABLE' and did and sum(isinstance(x,dict) and x.get('deviceId')==did and x.get('defaultStatus')=='DEFAULT' for x in inventory.get('identities',[]))==1,'LMS_ADMIN_UNAVAILABLE')
        session=controller.login(device_id=did); admin=session['access_token']; check(session.get('role')=='admin','ADMIN_UNVERIFIED')
        status=org.request('GET','/v1/org/admin/marketplace/status',admin)['automatic']; cfg=status['configuration']
        check(cfg.get('enabled') is True and cfg.get('hub_url')==profile.hub_url and status.get('financial_readiness',{}).get('state')=='READY' and status.get('authorization_present') is True,'RESIDENT_MARKETPLACE_NOT_READY')
        view=org.request('POST','/v1/accounting/reconcile',admin,{})
        address=view['binding']['wallet_address']; before=quantities(view,profile,address)
        row['wallet_address']=address; row['before']=before; g['resident_binding']=True
        check(before['held_credit_wei']==0 and before['available_credit_wei']>=PRICE,'RESIDENT_ORG_INSUFFICIENT_UNENCUMBERED_CREDITS')
        policy=org.request('GET',POLICY,admin); row['before_policy']=policy
        check(policy.get('enabled') is True and int(policy['max_request_credit_wei'])>=PRICE and int(policy['budget_credit_wei'])-int(policy['reserved_ceiling_credit_wei'])>=PRICE,'RESIDENT_POLICY_DOES_NOT_AUTHORIZE_0_05_CREDIT')
        g['policy_authorized']=True
        # Source-level scope proof: the actual SEH ingress listener admits neither
        # submission nor result retrieval. Do not enlarge the allowlist.
        rid='fa09-outbound-'+row['run_id']; row['request_id']=rid
        g['remote_not_shipped']=not seh_identity_operation_allowed('POST',PUBLIC_REQUEST) and not seh_identity_operation_allowed('GET',PUBLIC_REQUEST+'/'+rid)
        check(g['remote_not_shipped'],'REMOTE_REQUESTER_PATH_REQUIRES_LIVE_PROOF')
        keys=secure_machine_state_dir(state/'requester'); row['device_id']=device; attempted=True; checkpoint('resident-enrollment-pending')
        key,_=enroll(org,admin,keys,device,'requester'); token=login(org,device,key,'requester'); g['requester_enrolled']=True
        # Independent actual public Worker; protect and retain its earned wallet.
        with patch.dict(os.environ,{SIGNER_ENV:''}):
            signer=resolve_organization_signer(OrganizationWallet(secure_machine_state_dir(state/'external-worker')),provision=True)
        workeraddress,secret=signer; row['worker_wallet']=workeraddress
        check(workeraddress!=address,'SELF_BUYING_FORBIDDEN')
        auth=issue_cli_multisession_authorization(profile.hub_url,wallet=SimpleNamespace(address=workeraddress,private_key=secret),stable_identity=hub,post_json=lambda p,b:reader.request('POST',p,b),origin='fa09-resident-outbound-worker')
        workerkey=auth['multisession_key_id']; cap='fa09.resident.'+row['run_id']; marker=secrets.token_hex(20); executed=[]
        def execute(offer):
            executed.append(offer.get('request_id')); return _result(offer)
        market=_market(cap); market['price']['amount']='0.05'; market['models']=['fa09-model-'+row['run_id']]
        # Use the existing deterministic result helper, but correlate the model
        # to the unique advertised model as well as the unique capability.
        model=market['models'][0]
        def perform(offer):
            result=execute(offer); result['response']['model']=model; return result
        worker=_WorkerHubLiveSessionClient(hub_url=profile.hub_url,worker_id='fa09-external-'+row['run_id'],auth_message={'type':'worker.auth','multisession_authorization':{'kind':'multisession_key','multisession_key_id':workerkey},'market':market},work_executor=perform,timeout_s=15)
        worker.start(); check(worker.accepted.get('ok') is True and worker.accepted.get('connection_id') and worker.accepted.get('account_id')==wallet_account_id(workeraddress) and worker.accepted.get('cluster_id')==hub['cluster_id'] and cap in (worker.accepted.get('market') or {}).get('capabilities',[]),'EXTERNAL_WORKER_NOT_ADMITTED'); g['independent_worker']=True
        payload={'request_id':rid,'work':{'ring':'ring-2','max_price':{'amount':'0.05','unit':'compute_credit'},'capabilities':['chat.completions',cap],'model':model,'input':{'kind':'chat','value':marker}}}
        expected=hashlib.sha256(marker.encode()).hexdigest(); row['expected_hash']=expected
        check(quantities(org.request('POST','/v1/accounting/reconcile',admin,{}),profile,address)==before and org.request('GET',POLICY,admin)==policy,'RESIDENT_ACCOUNT_OR_POLICY_CHANGED')
        checkpoint('resident-paid-submission-pending')
        accepted=pinned(org,'POST',PUBLIC_REQUEST,token,payload); sid=accepted.get('session_id'); row['session_id']=sid; checkpoint('resident-paid-submission-accepted')
        check(accepted.get('request_id')==rid and accepted.get('status')=='accepted' and sid,'RESIDENT_REQUEST_NOT_ACCEPTED')
        def poll():
            result=pinned(org,'GET',PUBLIC_REQUEST+'/'+rid,token)
            if result.get('status') in ('failed','cancelled','canceled','expired','outcome_unknown'): raise RuntimeError('RESIDENT_REQUEST_NOT_SUCCESSFUL')
            return result if result.get('status')=='succeeded' else None
        result=wait_for(poll,120,'RESIDENT_REQUEST_TIMEOUT'); response=result.get('result',{}).get('response',{}); row['result_hash']=response.get('content')
        check(result.get('request_id')==rid and result.get('session_id')==sid and executed==[rid] and response.get('model')==model and response.get('content')==expected and _no_secret([accepted,result],workerkey,token,admin,secret),'RESIDENT_RESULT_UNVERIFIED'); g['result_verified']=True
        after=quantities(org.request('POST','/v1/accounting/reconcile',admin,{}),profile,address); row['after']=after
        check(debit(before,after,PRICE),'RESIDENT_DEBIT_MISMATCH'); g['exact_debit']=True
        replay=pinned(org,'POST',PUBLIC_REQUEST,token,payload); row['replay_session_id']=replay.get('session_id')
        row['after_replay']=quantities(org.request('POST','/v1/accounting/reconcile',admin,{}),profile,address)
        check(replay.get('idempotent') is True and replay.get('session_id')==sid and row['after_replay']==after and executed==[rid],'RESIDENT_REPLAY_MISMATCH'); g['replay']=True
        final=org.request('GET',POLICY,admin); row['after_policy']=final
        check(all(final[k]==policy[k] for k in ('revision','enabled','max_request_credit_wei','budget_credit_wei')) and int(final['reserved_ceiling_credit_wei'])-int(policy['reserved_ceiling_credit_wei'])==PRICE and org.request('GET','/v1/org/admin/marketplace/status',admin)['automatic']['configuration']==cfg,'RESIDENT_POLICY_CHANGED'); g['policy_unchanged']=True
    finally:
        if worker is not None: cleanup(row,'worker_closed',lambda:worker.close(reason='fa09-outbound-done'))
        if signer and workerkey: cleanup(row,'worker_msk_revoked',lambda:r03.revoke(reader,signer[0],signer[1],workerkey,hub))
        if admin:
            if token:
                try: org.logout(token)
                except Exception: pass  # device revocation below remains mandatory
            if attempted: cleanup(row,'requester_revoked',lambda:cleanup_device(org,admin,device))
            cleanup(row,'admin_logged_out',lambda:org.logout(admin))


def reserve_address(value):
    from main_computer.org_credit_transfer import ADDRESS
    if not isinstance(value, str) or not ADDRESS.fullmatch(value.strip().lower()) or value.strip().lower() == '0x'+'0'*40:
        raise RuntimeError('INVALID_TESTNET_RESERVE_ADDRESS')
    return value.strip().lower()


def canonical_reserve(root):
    from main_computer.contract_config import load_contract_config, get_contract_address
    _, config = load_contract_config('testnet', repo_root=root, required=True)
    return reserve_address(get_contract_address(config, 'xlag-bridge-reserve'))


def probe_reserve(url, hub, address):
    """A fresh unfunded signer and invalid 1-wei amount cannot move credits.

    The production handler verifies signature, chain, cluster and recipient
    before rejecting amounts not divisible by 10**17, before ledger access.
    Require that precise refusal; neither a generic error nor a 200 is proof.
    """
    from main_computer.pinky_reserve_transfer import SWEEP_SCHEMA, canonical_sweep_intent
    from main_computer.multisession_key_signing import sign_personal_message
    from .org_msk_passthrough import _wallet
    wallet = _wallet()
    check(wallet.address.lower()!=address, 'RESERVE_PROBE_SIGNER_COLLISION')
    intent = {'schema':SWEEP_SCHEMA, 'sweep_id':'fa09-preflight-'+secrets.token_hex(16),
              'cluster_id':hub['cluster_id'], 'chain_id':str(hub['network']['chain_id']),
              'wallet_address':wallet.address.lower(), 'reserve_wallet_address':address,
              'credit_wei':'1'}
    body = {'intent':intent,'signature':sign_personal_message(canonical_sweep_intent(intent),wallet.private_key)}
    parsed = urlsplit(url)
    check(parsed.scheme=='https' and parsed.hostname and not parsed.username and not parsed.password
          and parsed.path in ('','/') and not parsed.query and not parsed.fragment, 'RESERVE_PROBE_UNTRUSTED_ORIGIN')
    conn = http.client.HTTPSConnection(parsed.hostname, parsed.port or 443, timeout=15, context=ssl.create_default_context())
    try:
        conn.request('POST','/api/hub/v1/credits/pinky-reserve/sweep',body=json.dumps(body),
                     headers={'Content-Type':'application/json','Accept':'application/json','Connection':'close'})
        response = conn.getresponse(); raw=response.read(65537)
        check(len(raw)<=65536,'RESERVE_PROBE_RESPONSE_TOO_LARGE')
        result=json.loads(raw)
        check(isinstance(result,dict),'RESERVE_PROBE_INVALID_RESPONSE')
        if response.status==503 and result.get('error') in ('reserve_wallet_not_configured','reserve_contract_identity_unavailable'):
            raise RuntimeError('TESTNET_RESERVE_NOT_DEPLOYED')
        if result.get('error')=='pinky_reserve_identity_mismatch':
            raise RuntimeError('TESTNET_RESERVE_RUNTIME_MISMATCH')
        check(response.status==400 and result.get('ok') is False
              and result.get('error')=='pinky_reserve_amount_invalid'
              and result.get('hub_id')==hub['hub_id'] and result.get('cluster_id')==hub['cluster_id'],
              'TESTNET_RESERVE_RUNTIME_UNVERIFIED')
    finally:
        conn.close()


def discover_reserve(root, profile, hub, expected=None):
    """Use the canonical contract registry and check every running Hub."""
    from tools.hub_topology_check import observe_topology
    from tools.hub_control.common.models import HubContext
    address=canonical_reserve(root)
    if expected is not None:
        check(reserve_address(expected)==address,'TESTNET_RESERVE_OVERRIDE_MISMATCH')
    # Reuse trusted network RPC checks from the native Reserve implementation.
    from main_computer.worker_earnings_settlement import ReserveChain
    from main_computer.hub_credit_bridge_completion import JsonRpcClient
    try:
        ReserveChain(JsonRpcClient(profile.chain_rpc_url), address, profile.chain_id)
    except (OSError, ValueError, RuntimeError) as exc:
        raise RuntimeError('TESTNET_RESERVE_CONTRACT_UNVERIFIED') from exc
    print('FA09 reserve-sweep RESERVE_CONTRACT PASS address='+address,flush=True)
    ctx=HubContext.from_repo(root)
    topo=observe_topology(ctx,'testnet',membership_only=True)
    check(topo.get('status')=='PASS' and not topo.get('errors')
          and topo.get('accepted_projection',{}).get('status')=='current', 'TESTNET_HUB_TOPOLOGY_UNVERIFIED')
    members=topo.get('state_hubs_active',[]); observed=topo.get('observed_hubs',[])
    check(bool(members) and set(members)==set(r03.MEMBERS['testnet'])
          and len(observed)==len(members) and {r['hub_id'] for r in observed}==set(members)
          and hub['hub_id'] in members,'TESTNET_HUB_MEMBERSHIP_MISMATCH')
    targets=[]
    for entry in observed:
        check(entry.get('coolify_identity_verified') is True,'TESTNET_HUB_PLACEMENT_UNVERIFIED')
        url=entry['public_url']; identity=r03.identity(r03.reader(url),profile,expected_id=entry['hub_id'])
        targets.append((url,identity,entry['hub_id']))
    source='network-contract-registry'
    probe_address=address
    results={}
    def verify(url,identity,label):
        try:
            probe_reserve(url,identity,probe_address)
        except Exception as exc:
            code=str(exc) if type(exc) is RuntimeError and str(exc).startswith(('TESTNET_', 'RESERVE_PROBE_')) else 'TESTNET_RESERVE_RUNTIME_UNAVAILABLE'
            print('FA09 reserve-sweep RESERVE_HUB BLOCKED hub='+label+' reason='+code,flush=True)
            return code
        print('FA09 reserve-sweep RESERVE_HUB PASS hub='+label,flush=True)
        return 'pinky_reserve_amount_invalid'
    for url,identity,label in targets:
        results[label]=verify(url,identity,label)
    ingress=verify(profile.hub_url,hub,'ingress:'+hub['hub_id'])
    for outcome in [*results.values(),ingress]:
        check(outcome=='pinky_reserve_amount_invalid',outcome)
    return address, {'source':source,'wallet_address':address,'chain_id':int(profile.chain_id),
                     'hub_ids':sorted(results),'member_probes':results,'ingress_hub_id':hub['hub_id'],
                     'runtime_refusal':ingress}


def _run(lane,*,authorized=False,reserve=None):
    from main_computer.hub_networks import load_hub_network_registry
    from main_computer.slh.storage import secure_machine_state_dir
    path=ROOT/BASE/(lane+'.json')
    if path.exists():
        try:
            prior=json.loads(path.read_text(encoding='utf-8'))
            if valid(ROOT,lane,prior): print('FA09',lane,'REUSED',flush=True); return True
            if valid(ROOT,lane,prior,historical=True):
                print('FA09',lane,'REUSED_HISTORICAL_COMPLETED_RECEIPT (not current-source)',flush=True); return True
        except (OSError,ValueError): pass
        print('FA09',lane,'BLOCKED prior journal retained; reconcile before any new financial operation',flush=True); return False
    if not authorized:
        print('FA09',lane,'NOT_RUN explicit authorization required',flush=True); return False
    path.parent.mkdir(parents=True,exist_ok=True)
    if lane=='reserve-sweep' and reserve is not None:
        reserve=reserve_address(reserve)
    network=LANES[lane]; profile=load_hub_network_registry().networks[network]; reader=r03.reader(profile.hub_url); hub=r03.identity(reader,profile)
    preflight=None
    if lane=='reserve-sweep':
        reserve,preflight=discover_reserve(ROOT,profile,hub,expected=reserve)
        print('FA09 reserve-sweep RESERVE_PREFLIGHT PASS address='+reserve,flush=True)
    runid=secrets.token_hex(12)
    state=ROOT/'runtime/state'/('mc-slh-two-service-lab-fa09-'+runid)
    row={'schema':SCHEMA,'lane':lane,'network':network,'authorized':True,'status':'BLOCKED','run_id':runid,'source_fingerprint':fingerprint(ROOT),'checks':{},'state_dir':state.relative_to(ROOT).as_posix(),'started_at':stamp()}
    if reserve: row['reserve_wallet']=reserve
    if preflight: row['reserve_preflight']=preflight
    # Exclusive claim before any issuance or financial operation. Never overwrite
    # an earlier attempt even if another process launched concurrently.
    with path.open('x',encoding='utf-8') as f:
        json.dump(row,f); f.flush(); os.fsync(f.fileno())
    def checkpoint(stage):
        row['stage']=stage; save(path,row); print('FA09',lane,stage,flush=True)
    try:
        state.mkdir(parents=True,exist_ok=False); secure_machine_state_dir(state)
        checkpoint('start')
        if lane=='reserve-sweep': reserve_sweep(row,state,profile,hub,reader,checkpoint,reserve)
        else: resident_requester(row,state,profile,hub,reader,checkpoint)
        row['status']='PASS'
        if not valid(ROOT,lane,row): row['status']='BLOCKED'
    except Exception as exc:
        row['status']='BLOCKED'; row['error_class']=type(exc).__name__
        code=getattr(exc,'code',None) or (str(exc) if type(exc) in (RuntimeError,r03.GateError) else None)
        if isinstance(code,str) and len(code)<100 and code.isascii() and code.replace('_','').isalnum(): row['reason']=code
    finally:
        row['finished_at']=stamp(); save(path,row)
    print('FA09',lane,row['status'],row.get('reason',''), 'report='+str(path),flush=True)
    return row['status']=='PASS'


def run(lane,*,authorized=False,reserve=None):
    from tools.worker_consolidated_acceptance import exclusive
    if not authorized: return _run(lane,authorized=False,reserve=reserve)
    try:
        with exclusive(ROOT/BASE/'live-economy.lock'):
            return _run(lane,authorized=True,reserve=reserve)
    except Exception as exc:
        code=str(exc) if type(exc) is RuntimeError else ''
        if not (code.startswith(('TESTNET_', 'INVALID_TESTNET_', 'RESERVE_PROBE_')) and code.replace('_','').isalnum() and len(code)<100): code=type(exc).__name__
        print('FA09',lane,'BLOCKED',code,flush=True); return False


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--lane',choices=tuple(LANES),required=True)
    p.add_argument('--authorize-testnet-reserve-sweep',action='store_true',help='Authorize Captain funding and one 0.1-credit Testnet Reserve payment')
    p.add_argument('--reserve-wallet',default=None,help='Optional assertion of the registry Reserve address; never overrides it')
    p.add_argument('--authorize-resident-requester',action='store_true',help='Authorize one 0.05-credit Mainnet ORG request and disposable enrollment/offer')
    a=p.parse_args(argv)
    authorized=a.authorize_testnet_reserve_sweep if a.lane=='reserve-sweep' else a.authorize_resident_requester
    return 0 if run(a.lane,authorized=authorized,reserve=a.reserve_wallet) else 2

if __name__=='__main__': raise SystemExit(main())
