"""FA09F: resident outbound acceptance with bounded temporary spending policy.

The FA09D reserve driver is intentionally unchanged so its completed public
Testnet payment remains source-bound. This replaces only the resident lane.
Revision-checked temporary requester policy; no Mainnet Reserve withdrawals.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
import secrets
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from tools.slh_seh_lab import live_economy as base
from tools.slh_seh_lab.resident_paid_service import TemporaryMarketplace, market_config
from tools.slh_seh_lab.live_economy import (
    ROOT, BASE, PRICE, POLICY, PUBLIC_REQUEST, CHECKS as OLD_CHECKS,
    check, quantities, debit, pinned, enroll, login, cleanup, r03,
    _market, _result, _no_secret, wait_for, cleanup_device, save, stamp,
)

SCHEMA = 'mcel.slh.resident-requester.v1'
CHECKS = OLD_CHECKS['resident-requester'] | {'marketplace_activation','marketplace_restoration','funding_verified','requester_policy_restoration'}

class JournaledMarketplace(TemporaryMarketplace):
    def __init__(self, client, token, baseline, report, device, checkpoint):
        super().__init__(client, token, baseline, report, device)
        self.checkpoint = checkpoint

    def patch(self, enabled, revision):
        # R03C's save_report accepts only its own schema. Persist FA09's own
        # exact CAS intent before either mutation, using the same R03C logic.
        self.checkpoint('resident-activation-pending' if enabled else 'resident-restoration-pending')
        return super().patch(enabled, revision)



POLICY_CONFIG = ('revision', 'enabled', 'max_request_credit_wei', 'budget_credit_wei')


def policy_config(value):
    return {k: value[k] for k in POLICY_CONFIG}


def bounded_policy(original):
    # The budget is cumulative, not an allowance that resets after a purchase.
    used = int(original['reserved_ceiling_credit_wei'])
    return {**policy_config(original), 'enabled': True,
            'max_request_credit_wei': str(PRICE), 'budget_credit_wei': str(used + PRICE)}


class TemporaryRequesterPolicy:
    """Use the production admin CAS endpoint; never reset durable admissions."""
    def __init__(self, client, token, original, row, checkpoint):
        self.client, self.token, self.checkpoint = client, token, checkpoint
        self.original = dict(original)
        self.target = bounded_policy(original)
        self.changed = self.target != policy_config(original)
        self.active = {**self.target, 'revision': original['revision'] + int(self.changed)}
        self.restored = {**policy_config(original), 'revision': original['revision'] + 2*int(self.changed)}
        self.attempted = False
        self.conflict = False
        self.evidence = {'original': self.original, 'expected_active': self.active,
                         'expected_restored': self.restored, 'status': 'NOT_ATTEMPTED'}
        row['requester_policy_transition'] = self.evidence

    def read(self):
        return self.client.request('GET', POLICY, self.token)

    def write(self, target, revision, stage):
        self.checkpoint(stage)
        return pinned(self.client, 'PATCH', POLICY, self.token, {
            'expected_revision': revision, **{k: target[k] for k in POLICY_CONFIG if k != 'revision'}})

    def enable(self):
        check(self.read() == self.original, 'RESIDENT_REQUESTER_POLICY_CHANGED_BEFORE_GRANT')
        if self.changed:
            self.evidence['status'] = 'ACTIVATION_PENDING'
            self.attempted = True
            try:
                result = self.write(self.active, self.original['revision'], 'resident-requester-policy-activation-pending')
            except Exception as exc:
                self.conflict = getattr(exc, 'code', None) == 'PUBLIC_SPENDING_REVISION_CONFLICT'
                self.evidence['status'] = 'ACTIVATION_CONFLICT' if self.conflict else 'ACTIVATION_UNCERTAIN'
                raise
            check(policy_config(result) == self.active, 'RESIDENT_REQUESTER_POLICY_GRANT_UNVERIFIED')
        current = self.read()
        check(policy_config(current) == self.active and current['reserved_ceiling_credit_wei'] == self.original['reserved_ceiling_credit_wei'],
              'RESIDENT_REQUESTER_POLICY_GRANT_UNVERIFIED')
        self.evidence.update(status='TEMPORARILY_ENABLED' if self.changed else 'ALREADY_BOUNDED', active=current)
        return current

    def restore(self):
        if self.conflict:
            self.evidence['status'] = 'CONCURRENT_CHANGE_NOT_OVERWRITTEN'
            raise RuntimeError('RESIDENT_REQUESTER_POLICY_ACTIVATION_CONFLICT')
        try:
            current = self.read()
            if not self.attempted:
                check(policy_config(current) == policy_config(self.original), 'RESIDENT_REQUESTER_POLICY_RESTORE_CONFLICT')
                self.evidence.update(status='ALREADY_BOUNDED' if not self.changed else 'NOT_APPLIED', final=current)
                return
            if policy_config(current) == policy_config(self.original):
                self.evidence.update(status='NOT_APPLIED', final=current)
                return
            check(policy_config(current) == self.active, 'RESIDENT_REQUESTER_POLICY_RESTORE_CONFLICT')
            self.evidence['status'] = 'RESTORATION_PENDING'
            self.evidence['before_restore'] = current
            try:
                self.write(self.restored, self.active['revision'], 'resident-requester-policy-restoration-pending')
            except Exception as exc:
                if getattr(exc, 'code', None) == 'PUBLIC_SPENDING_REVISION_CONFLICT':
                    raise RuntimeError('RESIDENT_REQUESTER_POLICY_RESTORE_CONFLICT') from exc
                # Never blindly retry a possibly applied write.
            final = self.read()
            check(policy_config(final) == self.restored, 'RESIDENT_REQUESTER_POLICY_RESTORE_UNVERIFIED')
            check(int(final['reserved_ceiling_credit_wei']) >= int(current['reserved_ceiling_credit_wei']),
                  'RESIDENT_REQUESTER_ADMISSION_HISTORY_LOST')
            self.evidence.update(status='RESTORED', final=final)
        except BaseException:
            self.evidence['status'] = 'RESTORATION_UNVERIFIED'
            raise


def policy_transition_valid(row):
    try:
        t = row['requester_policy_transition']; original = t['original']; active = t['active']; final = t['final']
        target = bounded_policy(original); changed = target != policy_config(original)
        expected_active = {**target, 'revision': original['revision'] + int(changed)}
        expected_restored = {**policy_config(original), 'revision': original['revision'] + 2*int(changed)}
        used = int(original['reserved_ceiling_credit_wei'])
        return (row['policy_change_authorized'] is True and row['before_policy'] == original and
                t['status'] == ('RESTORED' if changed else 'ALREADY_BOUNDED') and
                t['expected_active'] == expected_active and t['expected_restored'] == expected_restored and
                policy_config(active) == expected_active and active['reserved_ceiling_credit_wei'] == str(used) and
                row['active_policy'] == active and policy_config(row['after_policy']) == expected_active and
                int(row['after_policy']['reserved_ceiling_credit_wei']) == used + PRICE and
                policy_config(final) == expected_restored and int(final['reserved_ceiling_credit_wei']) == used + PRICE)
    except (KeyError, TypeError, ValueError):
        return False

def funding_valid(row):
    try:
        pre, post = row['before_funding'], row['before']
        amount = max(0, PRICE-pre['available_credit_wei'])
        if (pre['held_credit_wei'] != 0 or post['held_credit_wei'] != 0 or
                pre['spent_credit_wei'] != post['spent_credit_wei'] or
                post['available_credit_wei'] != pre['available_credit_wei']+amount):
            return False
        if amount == 0:
            return row['funding_status']=='NOT_NEEDED' and 'funding_intent' not in row
        intent, receipt = row['funding_intent'], row['funding_receipt']
        source_before, source_after = row['funding_source_before'], row['funding_source_after']
        return (row['funding_authorized'] is True and row['funding_status']=='CONFIRMED' and
                row['funding_msk_revoked'] is True and 0<amount<=PRICE and
                receipt.get('ok') is True and receipt.get('status')=='confirmed' and
                receipt.get('settlement_rail')=='hub_internal_credit_transfer' and bool(receipt.get('receipt_id')) and
                all(receipt.get(k)==v for k,v in intent.items()) and
                intent['wallet_address']!=row['wallet_address'] and intent['recipient_wallet_address']==row['wallet_address'] and
                intent['credit_wei']==str(amount) and intent['cluster_id']=='main-computer-mainnet-hubs' and
                intent['chain_id']==row['chain_id'] and
                source_before['available_credit_wei']-source_after['available_credit_wei']==amount and
                source_before['held_credit_wei']==source_after['held_credit_wei']==0 and
                source_before['spent_credit_wei']==source_after['spent_credit_wei'])
    except (KeyError,TypeError,ValueError):
        return False


def fund_resident(row, profile, hub, reader, address, before, read_org, checkpoint):
    from main_computer.captain_cli import resolve_captain_wallet
    from main_computer.hub_cli_live_session import issue_cli_multisession_authorization
    from main_computer.org_credit_transfer import SCHEMA as TRANSFER, canonical_transfer_intent
    from main_computer.multisession_key_signing import sign_personal_message
    row['before_funding']=before
    check(profile.network_key=='mainnet' and hub['cluster_id']=='main-computer-mainnet-hubs' and
          str(hub['network']['chain_id'])==str(profile.chain_id),'RESIDENT_FUNDING_SCOPE_MISMATCH')
    check(before['held_credit_wei']==0,'RESIDENT_ORG_HAS_EXISTING_HOLDS')
    amount=max(0,PRICE-before['available_credit_wei'])
    if not amount:
        row['funding_status']='NOT_NEEDED'; row['before']=before
        return before
    check(row['funding_authorized'] is True,'RESIDENT_FUNDING_AUTHORIZATION_REQUIRED')
    captain=resolve_captain_wallet('captain',deployment={},deployment_path=ROOT/'runtime'/'deployments'/'mainnet'/'latest.json',network='mainnet')
    source=captain.address.lower(); check(source!=address,'RESIDENT_FUNDING_SELF_TRANSFER')
    key=None
    try:
        checkpoint('resident-funding-msk-issuance-pending')
        auth=issue_cli_multisession_authorization(profile.hub_url,wallet=captain,stable_identity=hub,
            post_json=lambda p,b:reader.request('POST',p,b),origin='fa09e-mainnet-funding')
        key=auth['multisession_key_id']; check(auth['wallet_address']==source,'RESIDENT_FUNDING_IDENTITY_MISMATCH')
        cb=r03.balance(reader,source,key); row['funding_source_before']=cb
        check(cb['held_credit_wei']==0,'MAINNET_CAPTAIN_HAS_HOLDS')
        check(cb['available_credit_wei']>=amount,'MAINNET_CAPTAIN_INSUFFICIENT_EXISTING_CREDITS')
        check(read_org()==before,'RESIDENT_BALANCE_CHANGED_BEFORE_FUNDING')
        intent={'schema':TRANSFER,'transfer_id':'fa09e-fund-'+row['run_id'],'cluster_id':hub['cluster_id'],
                'chain_id':str(profile.chain_id),'wallet_address':source,'recipient_wallet_address':address,
                'credit_wei':str(amount),'expires_at':int(time.time())+300}
        row['funding_intent']=intent
        proof=sign_personal_message(canonical_transfer_intent(intent),captain.private_key)
        checkpoint('resident-funding-transfer-pending')
        receipt=reader.request('POST','/api/hub/v1/credits/org-transfers',{'intent':intent,'signature':proof})
        row['funding_receipt']=receipt; checkpoint('resident-funding-transfer-returned')
        check(receipt.get('ok') is True and receipt.get('status')=='confirmed' and receipt.get('receipt_id') and
              receipt.get('settlement_rail')=='hub_internal_credit_transfer' and all(receipt.get(k)==v for k,v in intent.items()),'RESIDENT_FUNDING_RECEIPT_UNVERIFIED')
        row['funding_source_after']=r03.balance(reader,source,key)
        row['before']=read_org(); row['funding_status']='CONFIRMED'
    finally:
        if key:
            try:
                r03.revoke(reader,source,captain.private_key,key,hub)
                row['funding_msk_revoked']=True
            except Exception:
                row['funding_msk_revoked']=False
            checkpoint('resident-funding-cleanup')
    check(funding_valid(row),'RESIDENT_FUNDING_RECONCILIATION_UNVERIFIED')
    return row['before']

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
    worker=None; workerkey=None; signer=None; window=None; policy_window=None
    org=OrganizationWorkerClient(state_dir=controller.state_dir,timeout=60)
    try:
        inventory=observe_lms_slh_identities(port=controller.local_port); did=inventory.get('defaultDeviceId')
        check(inventory.get('schema')==IDENTITIES_SCHEMA and inventory.get('state')=='AVAILABLE' and did and sum(isinstance(x,dict) and x.get('deviceId')==did and x.get('defaultStatus')=='DEFAULT' for x in inventory.get('identities',[]))==1,'LMS_ADMIN_UNAVAILABLE')
        session=controller.login(device_id=did); admin=session['access_token']; check(session.get('role')=='admin','ADMIN_UNVERIFIED')
        full=org.request('GET','/v1/org/admin/marketplace/status',admin)
        status=full['automatic']; cfg=market_config(status['configuration'])
        check(cfg['hub_url']==profile.hub_url,'RESIDENT_MAINNET_HUB_MISMATCH')
        check(status.get('financial_readiness',{}).get('state')=='READY','RESIDENT_FINANCIAL_NOT_READY')
        check(status.get('authorization_present') is True,'RESIDENT_MSK_NOT_AVAILABLE')
        view=org.request('POST','/v1/accounting/reconcile',admin,{})
        address=view['binding']['wallet_address']; before=quantities(view,profile,address)
        row['wallet_address']=address; row['chain_id']=str(profile.chain_id); g['resident_binding']=True
        row['preflight']={'marketplace':cfg,'balance':before}
        check(before['held_credit_wei']==0,'RESIDENT_ORG_HAS_EXISTING_HOLDS')
        policy=org.request('GET',POLICY,admin); row['before_policy']=policy
        print('FA09F resident-requester PREFLIGHT',
              'marketplace_enabled='+str(cfg['enabled']).lower(),
              'available_credit_wei='+str(before['available_credit_wei']),
              'requester_policy_enabled='+str(policy.get('enabled') is True).lower(),
              'per_request_wei='+str(int(policy['max_request_credit_wei'])),
              'budget_remaining_wei='+str(int(policy['budget_credit_wei'])-int(policy['reserved_ceiling_credit_wei'])),flush=True)
        check(row['policy_change_authorized'] is True,'RESIDENT_REQUESTER_POLICY_CHANGE_AUTHORIZATION_REQUIRED')
        check(before['available_credit_wei']>=PRICE or row['funding_authorized'],'RESIDENT_FUNDING_AUTHORIZATION_REQUIRED')
        # Check remote scope before opening an organization-wide test window.
        rid='fa09-outbound-'+row['run_id']; row['request_id']=rid
        g['remote_not_shipped']=not seh_identity_operation_allowed('POST',PUBLIC_REQUEST) and not seh_identity_operation_allowed('GET',PUBLIC_REQUEST+'/'+rid)
        check(g['remote_not_shipped'],'REMOTE_REQUESTER_PATH_REQUIRES_LIVE_PROOF')
        policy_window=TemporaryRequesterPolicy(org,admin,policy,row,checkpoint)
        # Narrow an existing enabled policy before activating the marketplace.
        # For the default disabled policy, defer the grant until the Worker
        # is ready, so funding and enrollment cannot open a spending window.
        if policy['enabled']:
            policy=policy_window.enable(); row['active_policy']=policy; g['policy_authorized']=True
            checkpoint('resident-requester-policy-ready')
        window=JournaledMarketplace(org,admin,cfg,row,device,checkpoint)
        window.enable(); g['marketplace_activation']=True
        checkpoint('resident-marketplace-ready')
        def read_org(): return quantities(org.request('POST','/v1/accounting/reconcile',admin,{}),profile,address)
        check(org.request('GET',POLICY,admin)==policy and read_org()==before,'RESIDENT_ACCOUNT_OR_POLICY_CHANGED')
        before=fund_resident(row,profile,hub,reader,address,before,read_org,checkpoint)
        g['funding_verified']=True
        checkpoint('resident-funded')
        keys=secure_machine_state_dir(state/'requester'); row['device_id']=device; attempted=True; checkpoint('resident-enrollment-pending')
        key,_=enroll(org,admin,keys,device,'requester'); token=login(org,device,key,'requester'); g['requester_enrolled']=True
        # Independent actual public Worker; protect and retain its earned wallet.
        with patch.dict(os.environ,{SIGNER_ENV:''}):
            signer=resolve_organization_signer(OrganizationWallet(secure_machine_state_dir(state/'external-worker')),provision=True)
        workeraddress,secret=signer; row['worker_wallet']=workeraddress
        check(workeraddress!=address,'SELF_BUYING_FORBIDDEN')
        checkpoint('resident-worker-msk-issuance-pending')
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
        window.assert_active(window.status())
        check(quantities(org.request('POST','/v1/accounting/reconcile',admin,{}),profile,address)==before and org.request('GET',POLICY,admin)==policy,'RESIDENT_ACCOUNT_OR_POLICY_CHANGED')
        if not policy_window.original['enabled']:
            policy=policy_window.enable(); row['active_policy']=policy; g['policy_authorized']=True
            checkpoint('resident-requester-policy-ready')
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
        check(all(final[k]==policy[k] for k in ('revision','enabled','max_request_credit_wei','budget_credit_wei')) and int(final['reserved_ceiling_credit_wei'])-int(policy['reserved_ceiling_credit_wei'])==PRICE  ,'RESIDENT_POLICY_CHANGED'); g['policy_unchanged']=True
        window.assert_active(window.status())
    finally:
        def restore_policy():
            if policy_window is not None:
                cleanup(row,'requester_policy_restoration',policy_window.restore)
                checkpoint('resident-requester-policy-cleanup')
        if admin and policy_window is not None and not policy_window.original['enabled']:
            restore_policy()
        if worker is not None: cleanup(row,'worker_closed',lambda:worker.close(reason='fa09-outbound-done'))
        if signer and workerkey: cleanup(row,'worker_msk_revoked',lambda:r03.revoke(reader,signer[0],signer[1],workerkey,hub))
        if admin:
            if token:
                try: org.logout(token)
                except Exception: pass  # device revocation below remains mandatory
            if attempted: cleanup(row,'requester_revoked',lambda:cleanup_device(org,admin,device))
            if window is not None:
                def restore():
                    if window.attempted:
                        window.restore()
                        check(window.restoration_verified or window.observed(window.restoration_status())==window.original,'RESIDENT_MARKETPLACE_RESTORE_UNVERIFIED')
                    else:
                        check(window.observed(window.restoration_status())==window.original,'RESIDENT_MARKETPLACE_CHANGED')
                    window.evidence['final']=window.observed(window.restoration_status())
                cleanup(row,'marketplace_restoration',restore)
                checkpoint('resident-marketplace-cleanup')
            if policy_window is not None and policy_window.original['enabled']:
                # Do not reopen a wider policy if temporary marketplace rollback failed.
                if window is not None and not cfg['enabled'] and not g.get('marketplace_restoration'):
                    g['requester_policy_restoration']=False
                    row.setdefault('cleanup_errors',{})['requester_policy_restoration']='MARKETPLACE_RESTORATION_UNVERIFIED'
                else:
                    restore_policy()
            cleanup(row,'admin_logged_out',lambda:org.logout(admin))



def fingerprint(root):
    h=hashlib.sha256(base.fingerprint(root).encode('ascii'))
    h.update((root/'tools/slh_seh_lab/resident_requester_live.py').read_bytes())
    return h.hexdigest()


def transition_valid(row):
    try:
        t=row['resident_marketplace_transition']; original=t['original']; final=t['final']
        if original['enabled'] is True:
            return t['status']=='ALREADY_ENABLED' and final==original
        return (original['enabled'] is False and t['status']=='RESTORED' and
                t['expected_active']=={**original,'enabled':True,'revision':original['revision']+1} and
                final==t['expected_restored']=={**original,'revision':original['revision']+2})
    except (KeyError,TypeError):
        return False


def valid(root, row, *, historical=False):
    from tools.fa10_receipts import original_run_valid
    try:
        return (row['schema']==SCHEMA and row['lane']=='resident-requester' and row['network']=='mainnet' and
                row['status']=='PASS' and row['authorized'] is True and (original_run_valid(row) if historical else row['source_fingerprint']==fingerprint(root)) and
                set(row['checks'])==CHECKS and all(v is True for v in row['checks'].values()) and
                transition_valid(row) and funding_valid(row) and
                row['request_id'] and row['session_id'] and row['worker_wallet']!=row['wallet_address'] and
                row['result_hash']==row['expected_hash'] and row['replay_session_id']==row['session_id'] and
                policy_transition_valid(row) and
                debit(row['before'],row['after'],PRICE) and row['after']==row['after_replay'])
    except (OSError,ValueError,KeyError,TypeError,AttributeError,RuntimeError):
        return False


READ_ONLY_FAILURES={'RESIDENT_MAINNET_HUB_MISMATCH','RESIDENT_FINANCIAL_NOT_READY','RESIDENT_MSK_NOT_AVAILABLE',
                    'RESIDENT_ORG_HAS_EXISTING_HOLDS','RESIDENT_REQUESTER_POLICY_DISABLED','RESIDENT_REQUESTER_PER_REQUEST_LIMIT_TOO_LOW',
                    'RESIDENT_REQUESTER_BUDGET_TOO_LOW','RESIDENT_REQUESTER_POLICY_CHANGE_AUTHORIZATION_REQUIRED','RESIDENT_FUNDING_AUTHORIZATION_REQUIRED','REMOTE_REQUESTER_PATH_REQUIRES_LIVE_PROOF'}


def retryable(row):
    # Exact FA09D failure before any identity issuance, activation or payment.
    if not (row.get('lane')=='resident-requester' and row.get('network')=='mainnet' and row.get('status')=='BLOCKED' and
            row.get('authorized') is True and row.get('stage')=='start' and row.get('finished_at') and
            row.get('checks',{}).get('admin_logged_out') is True):
        return False
    if any(k in row for k in ('funding_intent','session_id','device_id','resident_marketplace_transition','requester_policy_transition')): return False
    if row.get('schema')==base.SCHEMA:
        return row.get('reason')=='RESIDENT_MARKETPLACE_NOT_READY' and row['checks']=={'admin_logged_out':True}
    return row.get('schema')==SCHEMA and row.get('reason') in READ_ONLY_FAILURES and set(row['checks'])<={'admin_logged_out','resident_binding','policy_authorized','remote_not_shipped'}


def run(*, authorized=False, funding_authorized=False, policy_change_authorized=False):
    from tools.worker_consolidated_acceptance import exclusive
    from main_computer.hub_networks import load_hub_network_registry
    from main_computer.slh.storage import secure_machine_state_dir
    if not authorized:
        print('FA09F resident-requester NOT_RUN explicit authorization required',flush=True); return False
    path=ROOT/BASE/'resident-requester.json'
    try:
        with exclusive(ROOT/BASE/'live-economy.lock'):
            if path.exists():
                prior=json.loads(path.read_text(encoding='utf-8'))
                if valid(ROOT,prior) or base.valid(ROOT,'resident-requester',prior):
                    print('FA09F resident-requester REUSED',flush=True); return True
                if valid(ROOT,prior,historical=True) or base.valid(ROOT,'resident-requester',prior,historical=True):
                    print('FA09F resident-requester REUSED_HISTORICAL_COMPLETED_RECEIPT (not current-source)',flush=True); return True
                if not retryable(prior):
                    print('FA09F resident-requester BLOCKED prior journal retained; reconcile before any new financial operation',flush=True); return False
                archive=path.with_name('resident-requester-preflight-'+secrets.token_hex(12)+'.json')
                os.replace(path,archive)
                print('FA09F archived read-only preflight '+str(archive),flush=True)
            profile=load_hub_network_registry().networks['mainnet']; reader=r03.reader(profile.hub_url); hub=r03.identity(reader,profile)
            runid=secrets.token_hex(12); state=ROOT/'runtime/state'/('mc-slh-two-service-lab-fa09-'+runid)
            row={'schema':SCHEMA,'lane':'resident-requester','network':'mainnet','authorized':True,'funding_authorized':funding_authorized,'policy_change_authorized':policy_change_authorized,
                 'status':'BLOCKED','run_id':runid,'source_fingerprint':fingerprint(ROOT),'checks':{},'state_dir':state.relative_to(ROOT).as_posix(),'started_at':stamp()}
            with path.open('x',encoding='utf-8') as f:
                json.dump(row,f); f.flush(); os.fsync(f.fileno())
            def checkpoint(stage):
                # Keep a monotonic log of mutation stages, including cleanup.
                row['stage']=stage; row.setdefault('stages',[]).append(stage); save(path,row)
                print('FA09F resident-requester',stage,flush=True)
            try:
                state.mkdir(parents=True,exist_ok=False); secure_machine_state_dir(state)
                checkpoint('start'); resident_requester(row,state,profile,hub,reader,checkpoint)
                row['status']='PASS'
                if not valid(ROOT,row): row.update(status='BLOCKED',reason='RESIDENT_EVIDENCE_UNVERIFIED')
            except Exception as exc:
                row.update(status='BLOCKED',error_class=type(exc).__name__)
                code=getattr(exc,'code',None) or (str(exc) if type(exc) in (RuntimeError,r03.GateError) else '')
                if isinstance(code,str) and code.isascii() and len(code)<100 and code.replace('_','').isalnum(): row['reason']=code
            finally:
                row['finished_at']=stamp(); save(path,row)
            print('FA09F resident-requester',row['status'],row.get('reason',''),'report='+str(path),flush=True)
            return row['status']=='PASS'
    except Exception as exc:
        print('FA09F resident-requester BLOCKED',type(exc).__name__,flush=True); return False


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--authorize-resident-requester',action='store_true',help='Authorize a single 0.05-credit Mainnet request and temporary marketplace activation/restoration')
    parser.add_argument('--authorize-resident-funding',action='store_true',help='Authorize up to 0.05 existing Mainnet Captain Hub credits to the resident ORG; never withdraw the Reserve')
    parser.add_argument('--authorize-resident-policy-change',action='store_true',help='Authorize a temporary organization-wide spending policy with 0.05 additional credits of cumulative liability and restore original settings')
    a=parser.parse_args(argv)
    return 0 if run(authorized=a.authorize_resident_requester,funding_authorized=a.authorize_resident_funding,policy_change_authorized=a.authorize_resident_policy_change) else 2

if __name__=='__main__': raise SystemExit(main())
