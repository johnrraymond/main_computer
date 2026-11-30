"""R03C: the actual resident Organization Service, through its primary SEH.

Use its existing marketplace controller, policies and wallet authorization.
No new SLH process, relay tunnel or resident signer. An authorized paid run
may temporarily enable a disabled marketplace, using revision-checked writes.
Only the unique test Worker and requester MSK are created/revoked. Mainnet reserves
are never touched; the Testnet-only replenishment guard is reused unchanged.
"""
from __future__ import annotations

from decimal import Decimal
import secrets
import json
import re
import time

from tools import mcel_worker_employment_acceptance as r03
from tools.slh_seh_lab import resident_restart as restart


class DeterministicClaimProvider:
    """Acceptance-only provider, never advertised as an installed AI model."""
    def __init__(self, model, prompt, expected):
        self.model, self.prompt, self.expected = model, prompt, expected

    def chat(self, messages):
        from main_computer.models import ChatResponse
        r03.require(len(messages) == 1 and messages[0].role == 'user'
                    and messages[0].content == self.prompt, 'UNEXPECTED_TEST_PAYLOAD')
        return ChatResponse(content=self.expected, provider='r03c-deterministic-test',
                            model=self.model, metadata={'ai_inference_performed': False})


def snapshot(client, token, state):
    status = client.request('GET', '/v1/org/admin/marketplace/status', token)
    automatic = status['automatic']
    wallet = automatic['organization_wallet']
    cfg = automatic['configuration']
    policy = client.request('GET', restart.POLICY_PATH, token)
    relay = client.request('GET', '/v1/org/admin/seh/connection', token)
    scheduler = client._pinned_request('GET', '/v1/admin/scheduler/policy', token)
    r03.require(status.get('schema') == 'main-computer.slh-org-marketplace.v1'
                and wallet.get('state') == 'CURRENT'
                and automatic.get('authorization_present') is True
                and automatic.get('financial_readiness', {}).get('state') == 'READY'
                and relay.get('connected') is True and relay.get('resident_gateway_ready') is True,
                'RESIDENT_SERVICE_NOT_READY', 'BLOCKED')
    return status, {'process': restart.process_identity(state),
                    'binding': restart.binding_evidence(wallet['binding']),
                    'policy': restart.policy_evidence(cfg, policy),
                    'scheduler_policy': {'revision':scheduler['revision'], 'policy':scheduler['policy']}}



MARKETPLACE_STATUS = '/v1/org/admin/marketplace/status'
MARKETPLACE_CONFIG = '/v1/org/admin/marketplace/config'


def market_config(value):
    return {k: value[k] for k in ('enabled', 'revision', 'hub_url', 'interval_seconds')}


class TemporaryMarketplace:
    """Revision-checked activation; never blindly overwrite another admin's policy."""
    def __init__(self, client, token, baseline, report, device):
        self.client, self.token, self.report, self.device = client, token, report, device
        self.original = dict(baseline)
        self.active = {**baseline, 'enabled': True, 'revision': baseline['revision'] + 1}
        self.restored = {**baseline, 'revision': baseline['revision'] + 2}
        self.attempted = False
        self.conflict = False
        self.restoration_verified = False
        self.evidence = {'original': self.original, 'status': 'NOT_ATTEMPTED'}
        report['resident_marketplace_transition'] = self.evidence

    def status(self):
        return self.client.request('GET', MARKETPLACE_STATUS, self.token)

    def restoration_status(self):
        # A reconciliation holds the controller lock across upstream I/O.
        # Only retry reads; a write with a lost response is reconciled by CAS.
        for attempt in range(3):
            try:
                return self.status()
            except Exception as exc:
                if getattr(exc, 'code', None) != 'ORG_TRANSPORT_UNAVAILABLE' or attempt == 2:
                    raise
                time.sleep(1)

    def observed(self, status):
        return market_config(status['automatic']['configuration'])

    def patch(self, enabled, revision):
        return market_config(self.client._pinned_request('PATCH', MARKETPLACE_CONFIG, self.token,
                             {'changes': {'enabled': enabled}, 'expected_revision': revision}))

    def isolated(self, status):
        # The setting is organization-wide. Never deliberately expose another
        # connected Worker when opening the temporary test window.
        others = set(status['sessions']) | {w['device_id'] for w in status['workers']}
        r03.require(not (others - {self.device}), 'RESIDENT_OTHER_WORKERS_PRESENT', 'BLOCKED')

    def enable(self):
        status = self.status()
        r03.require(self.observed(status) == self.original, 'RESIDENT_MARKETPLACE_REVISION_CHANGED', 'BLOCKED')
        if self.original['enabled']:
            self.evidence['status'] = 'ALREADY_ENABLED'
            return {'temporary': False}
        self.isolated(status)
        # Checkpoint the exact revision and intended mutation before the write.
        self.evidence.update(status='ACTIVATION_PENDING', expected_active=self.active,
                             expected_restored=self.restored)
        r03.save_report(self.report)
        self.attempted = True
        try:
            result = self.patch(True, self.original['revision'])
        except Exception as exc:
            self.conflict = getattr(exc, 'code', None) == 'MARKETPLACE_REVISION_CONFLICT'
            self.evidence['status'] = 'ACTIVATION_CONFLICT' if self.conflict else 'ACTIVATION_UNCERTAIN'
            raise
        r03.require(result == self.active, 'RESIDENT_MARKETPLACE_ACTIVATION_UNVERIFIED', 'BLOCKED')
        self.assert_active(self.status())
        self.evidence['status'] = 'TEMPORARILY_ENABLED'
        return {'temporary': True, 'revision': self.active['revision']}

    def assert_active(self, status):
        expected = self.original if self.original['enabled'] else self.active
        r03.require(self.observed(status) == expected, 'RESIDENT_MARKETPLACE_POLICY_CHANGED', 'BLOCKED')
        if not self.original['enabled']:
            self.isolated(status)
        return status

    def restore(self):
        if not self.attempted:
            return {'temporary': False, 'restored': False, 'reason': 'NO_WRITE_ATTEMPTED'}
        self.evidence['status'] = 'RESTORATION_PENDING'
        # An explicit CAS conflict proves our activation did not occur.
        # Do not undo a different administrator's successful write.
        if self.conflict:
            self.evidence['status'] = 'CONCURRENT_CHANGE_NOT_OVERWRITTEN'
            raise r03.GateError('RESIDENT_MARKETPLACE_ACTIVATION_CONFLICT', 'BLOCKED')
        try:
            status = self.restoration_status()
            current = self.observed(status)
            if current == self.original:
                self.evidence['status'] = 'ACTIVATION_NOT_APPLIED'
                return {'temporary': True, 'restored': False, 'reason': 'ORIGINAL_UNCHANGED'}
            if current == self.restored:
                self.restoration_verified = True
                self.evidence.update(status='RESTORED', final=current)
                return {'temporary': True, 'restored': True, 'revision': current['revision']}
            r03.require(current == self.active, 'RESIDENT_MARKETPLACE_RESTORE_CONFLICT', 'BLOCKED')
            try:
                self.patch(False, self.active['revision'])
            except Exception as exc:
                # A lost acknowledgement is not a reason to issue a second write.
                # Verify the exact expected restored revision by reading it back.
                if getattr(exc, 'code', None) == 'MARKETPLACE_REVISION_CONFLICT':
                    raise r03.GateError('RESIDENT_MARKETPLACE_RESTORE_CONFLICT', 'BLOCKED') from exc
            current = self.observed(self.restoration_status())
            r03.require(current == self.restored, 'RESIDENT_MARKETPLACE_RESTORE_UNVERIFIED', 'BLOCKED')
        except BaseException:
            self.evidence['status'] = 'RESTORATION_UNVERIFIED'
            raise
        self.restoration_verified = True
        self.evidence.update(status='RESTORED', final=current)
        self.isolated(status)
        return {'temporary': True, 'restored': True, 'revision': current['revision']}

    def expected_policy(self, policy):
        if self.restoration_verified:
            return {**policy, 'marketplace': self.restored}
        return policy

def public_slot(status, device, account):
    slot = status['sessions'].get(device) or {}
    workers = [w for w in status['workers'] if w.get('device_id') == device]
    if (slot.get('connected') is True and slot.get('account_id') == account
            and slot.get('connection_id') and len(workers) == 1
            and workers[0].get('public_advertised') is True):
        return {'connection_id': slot['connection_id'], 'account_id': account,
                'generation': workers[0]['generation']}
    return None


def wait_for(fn, timeout, reason):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = fn()
        if value:
            return value
        time.sleep(.5)
    raise r03.GateError(reason, 'BLOCKED')


def cleanup_device(client, token, device):
    """Find only this run's unique ID, including a lost enrollment response."""
    devices = lambda: client.request('GET', '/v1/admin/devices', token)['devices']
    queue = lambda: client.request('GET', '/v1/admin/enrollments', token)['enrollments']
    for row in devices():
        if row['id'] == device and row['status'] == 'active':
            client.request('POST', f'/v1/admin/devices/{device}/revoke', token, {})
    for row in queue():
        if row['device_id'] == device and row['status'] == 'pending':
            client.request('POST', f"/v1/admin/enrollments/{row['id']}/deny", token, {})
    r03.require(not any(x['id'] == device and x['status'] != 'revoked' for x in devices())
                and not any(x['device_id'] == device and x['status'] == 'pending' for x in queue()),
                'DISPOSABLE_DEVICE_CLEANUP_UNVERIFIED', 'BLOCKED')



def cleanup_gate(report, name, fn):
    """A transient report write error must not skip the remaining cleanup."""
    try:
        return r03.gate(report, name, fn, checkpoint_before=False)
    except OSError as exc:
        report.setdefault('cleanup_report_errors', []).append({'gate': name, 'error_class': type(exc).__name__})
        return report['checks'].get(name, {}).get('status') == 'PASS'

def exercise(args, report, profile, hub, uri):
    from main_computer.mcel_slh_application import observe_lms_slh_identities, IDENTITIES_SCHEMA
    from main_computer.mcel_slh_first_run import SlhFirstRunController
    from main_computer.mcel_slh_worker_bridge import OrganizationWorkerClient, WorkerBridgeError
    from main_computer.slh.marketplace_auto import load_authorization
    from main_computer.slh.authenticator import sign_object
    from main_computer.slh.authenticator_store import save_identity, load_identity
    from main_computer.slh.storage import secure_machine_state_dir
    from main_computer.slh.managed_client import ManagedSLHWorkerClient
    from main_computer.slh.seh_transport import SEHLocalClientAdapter
    from main_computer.captain_cli import resolve_captain_wallet
    from main_computer.hub_cli_live_session import issue_cli_multisession_authorization
    from main_computer.hub_credit_indexer import wallet_account_id
    from tools.slh_seh_lab.dual_employment import relay_observation

    r03.require(args.network == 'mainnet' and args.authorize_paid_work,
                'RESIDENT_MAINNET_AUTHORIZATION_REQUIRED', 'BLOCKED')
    rid = 'r03c-' + report['run_id']; device = 'r03c-worker-' + report['run_id']
    cap = 'r03.acceptance.' + report['run_id']
    report.update(request_id=rid, worker_device_id=device, paid_outcome='NOT_ATTEMPTED')
    local = SlhFirstRunController(); state = local.state_dir
    org = OrganizationWorkerClient(state_dir=state, timeout=60)
    inv = observe_lms_slh_identities(port=local.local_port)
    did = inv.get('defaultDeviceId')
    r03.require(inv.get('schema') == IDENTITIES_SCHEMA and inv.get('state') == 'AVAILABLE'
                and isinstance(did, str) and sum(x.get('deviceId') == did and x.get('defaultStatus') == 'DEFAULT'
                    for x in inv.get('identities', [])) == 1, 'RESIDENT_IDENTITY_UNVERIFIED', 'BLOCKED')
    requester = req_auth = auth = baseline = worker = adapter = temporary = None
    enrollment_attempted = False
    hub_client = r03.reader(profile.hub_url)
    model = 'r03c-claim-fixture-' + report['run_id']
    prompt = 'R03C deterministic earnings acceptance: ' + rid
    expected = 'r03c-verified:' + rid
    report['execution_mode'] = 'deterministic_test_executor'
    report['test_model'] = model
    for name in ('local_model_available','actual_model_result'):
        report['checks'][name] = {'status':'NOT_RUN','reason':'DETERMINISTIC_EARNINGS_TEST_NO_AI_INFERENCE'}
    executor = r03.RunExecutor(rid, model, cap, prompt, expected,
        DeterministicClaimProvider(model, prompt, expected), deterministic=True)
    session = local.login(device_id=did); token = session['access_token']
    try:
        def org_ready():
            nonlocal baseline, auth
            r03.require(session.get('role') == 'admin' and session.get('device_id') == did,
                        'RESIDENT_ADMIN_UNVERIFIED', 'BLOCKED')
            # Capture authorization before evaluating readiness, so a blocked
            # gate does not compare the actual MSK with an uninitialized value.
            _, observed = snapshot(org, token, state)
            auth = load_authorization(state)
            baseline = observed
            report['resident_baseline'] = baseline
            b = baseline['binding']
            checks = {
                'hub_url_matches': b['hub_url'].rstrip('/') == profile.hub_url.rstrip('/'),
                'marketplace_hub_url_matches': baseline['policy']['marketplace']['hub_url'].rstrip('/') == profile.hub_url.rstrip('/'),
                'cluster_matches': b['cluster_id'] == hub['cluster_id'],
                'chain_matches': str(b['chain_id']) == str(profile.chain_id),
                'wallet_account_matches': b['account_id'] == wallet_account_id(b['wallet_address']),
                'trusted_tls': b['trust_mode'] in ('SYSTEM_TLS','TLS_PINNED'),
                'marketplace_enabled': baseline['policy']['marketplace']['enabled'] is True,
                'resident_msk_present': bool(auth),
            }
            report['resident_marketplace_readiness'] = {'checks': checks,
                'failed_checks': [k for k,v in checks.items() if not v and k != 'marketplace_enabled'],
                'activation_required': not checks['marketplace_enabled']}
            r03.require(all(checks[k] for k in ('hub_url_matches','marketplace_hub_url_matches','cluster_matches',
                        'chain_matches','wallet_account_matches','trusted_tls')),
                        'RESIDENT_MAINNET_BINDING_MISMATCH', 'BLOCKED')
            r03.require(checks['resident_msk_present'], 'RESIDENT_MSK_NOT_AVAILABLE', 'BLOCKED')
            r03.balance(hub_client, b['wallet_address'], auth['multisession_key_id'])
            return {'wallet_address': b['wallet_address'], 'account_id': b['account_id'], 'existing_msk': True}
        r03.needed(report, 'org_wallet_and_msk', org_ready)
        account = baseline['binding']['account_id']; wallet = baseline['binding']['wallet_address']
        def funding():
            nonlocal requester, req_auth
            requester = resolve_captain_wallet(args.requester_officer, deployment={},
                deployment_path=r03.ROOT/'runtime'/'deployments'/args.network/'latest.json', network=args.network)
            r03.require(requester.address.lower() != wallet.lower(), 'REQUESTER_EMPLOYER_WALLET_COLLISION', 'BLOCKED')
            req_auth = issue_cli_multisession_authorization(profile.hub_url, wallet=requester, stable_identity=hub,
                post_json=lambda path, body: hub_client.request('POST', path, body), origin='r03c-resident-acceptance')
            funded = r03.ensure_requester_funded(args, report, req_auth['wallet_address'],
                lambda: r03.balance(hub_client, req_auth['wallet_address'], req_auth['multisession_key_id']))
            return {'wallet_address': req_auth['wallet_address'], 'available_credit_wei': str(funded['available_credit_wei'])}
        r03.needed(report, 'requester_funding', funding)
        def enroll():
            nonlocal enrollment_attempted
            policies = org.request('GET','/v1/admin/policies',token)
            r03.require(policies.get('physical_inspection_required') is False, 'PHYSICAL_INSPECTION_REQUIRED', 'BLOCKED')
            admin = org.request('GET','/v1/auth/session',token)
            r03.require(admin.get('active') is True and admin.get('role') == 'admin'
                        and admin.get('device_id') == did and bool(admin.get('user_id')), 'RESIDENT_ADMIN_UNVERIFIED')
            ident = org.request('GET','/v1/org/identity',token)
            keys = secure_machine_state_dir(r03.ROOT/'runtime'/'state'/'r03-employment'/report['run_id']/'worker')
            report['protected_state'] = str(keys.parent.relative_to(r03.ROOT))
            saved = save_identity(keys, device); key, public = load_identity(keys, device)
            req = {'selected_admin':admin['user_id'],'device_id':device,'public_key':public,'kind':'worker',
                   'device_name':device,'claimed_user':'R03C Functional Test','requested_role':'worker',
                   'client_nonce':secrets.token_urlsafe(24)}
            req['proof'] = sign_object(key,{**req,'version':1,'action':'slh.device.enrollment.request',
                                            'audience':'slh://'+ident['service_fingerprint']})
            enrollment_attempted = True
            r03.save_report(report)
            pending = org._pinned_request('POST','/v1/enrollment/requests','',req,authentication=True)
            r03.require(pending.get('status') == 'PENDING_ADMIN','ENROLLMENT_NOT_PENDING')
            try:
                org.request('POST','/v1/auth/challenge','',{'device_id':device})
            except WorkerBridgeError as exc:
                r03.require(exc.status == 403, 'PENDING_DENIAL_UNVERIFIED')
            else:
                raise r03.GateError('PENDING_DEVICE_AUTHORIZED')
            approved = org.request('POST','/v1/enrollment/approvals',token,{'request_id':pending['request_id']})
            r03.require(approved.get('device_id') == device and approved.get('status') == 'APPROVED', 'WORKER_APPROVAL_FAILED')
            r03.require(any(x['id']==device and x['status']=='active' and x['fingerprint']==saved['fingerprint']
                            for x in org.request('GET','/v1/admin/devices',token)['devices']), 'WORKER_IDENTITY_MISMATCH')
            return {'pending_denied':True,'tls_fingerprint':ident['tls_sha256']}
        r03.needed(report,'worker_enrollment',enroll)
        temporary = TemporaryMarketplace(org, token, baseline['policy']['marketplace'], report, device)
        r03.needed(report,'resident_marketplace_activation',temporary.enable)
        def connect():
            nonlocal adapter, worker
            temporary.assert_active(temporary.status())
            adapter = SEHLocalClientAdapter(uri)  # deliberately primary, no lab channel or new tunnel
            market = {'rings':['ring-2'],'capabilities':['chat.completions',cap],'models':[model],
                      'price':{'amount':r03.PRICE,'unit':'compute_credit'},'max_concurrency':1}
            worker = ManagedSLHWorkerClient(device_id=device,
                identity_dir=r03.ROOT/'runtime'/'state'/'r03-employment'/report['run_id']/'worker',
                tls_fingerprint=report['checks']['worker_enrollment']['tls_fingerprint'],
                hub_url=f'https://127.0.0.1:{adapter.server_address[1]}',worker_id=device,
                auth_message={'type':'worker.auth','device_id':device,'market':market},work_executor=executor)
            worker.start()
            wait_for(lambda: any(w['device_id']==device for w in org.request('GET','/v1/org/admin/marketplace/status',token)['workers'])
                     and adapter.bytes_forwarded>0, min(args.timeout, 90), 'RESIDENT_WORKER_NOT_REGISTERED')
            return {'transport':'deployed-SEH-primary-tunnel'}
        r03.needed(report,'seh_worker_connection',connect)
        def status(): return temporary.assert_active(temporary.status())
        r03.needed(report,'public_marketplace_registration',lambda:wait_for(
            lambda:public_slot(status(),device,account),min(args.timeout,90),'RESIDENT_PUBLIC_POLICY_NO_SLOT'))
        before = r03.balance(hub_client,req_auth['wallet_address'],req_auth['multisession_key_id'])
        r03.require(before['held_credit_wei']==0 and before['available_credit_wei']>=r03.AMOUNT,
                    'REQUESTER_BALANCE_CHANGED_BEFORE_SUBMIT','BLOCKED')
        r03.require(public_slot(status(),device,account)=={k:v for k,v in report['checks']['public_marketplace_registration'].items() if k!='status'},
                    'RESIDENT_SLOT_CHANGED_BEFORE_SUBMIT','BLOCKED')
        payload = {'request_id':rid,'multisession_authorization':{'kind':'multisession_key','multisession_key_id':req_auth['multisession_key_id']},
                   'work':{'model':model,'ring':'ring-2','capabilities':['chat.completions',cap],
                           'messages':[{'role':'user','content':prompt}], 'max_price':{'amount':r03.PRICE,'unit':'compute_credit'}}}
        accepted = None; owner = None; sid = path = None
        started_bytes = adapter.bytes_forwarded
        def submit():
            nonlocal accepted, owner, sid, path
            executor.armed = True
            report.update(paid_submission_attempted=True,paid_outcome='SUBMISSION_UNCERTAIN'); r03.save_report(report)
            accepted = hub_client.request('POST','/api/hub/v1/work/requests',payload)
            owner = (accepted.get('execution_hub') or {}).get('hub_id')
            sid,path = r03.continuation(accepted,args.network,owner,rid)
            r03.require(accepted.get('cluster_id') == hub['cluster_id'],'REQUEST_CLUSTER_MISMATCH')
            report.update(session_id=sid,paid_outcome='ACCEPTED')
            return {'session_id':sid,'entry_hub':accepted.get('hub_id')}
        r03.needed(report,'paid_request_accepted',submit)
        owner_client = r03.reader(r03.hub_url(owner,args.network))
        r03.needed(report,'execution_owner',lambda:{'hub_id':r03.identity(owner_client,profile,owner)['hub_id']})
        terminal = None
        def result_check():
            nonlocal terminal
            def observe():
                row = owner_client.request('GET',path,bearer_token=accepted['continuation_token'])
                r03.require(row.get('session_id')==sid and row.get('request_id')==rid and row.get('hub_id')==owner,'TERMINAL_IDENTITY_MISMATCH')
                return row['accepted_session'] if row.get('status') in ('succeeded','failed','cancelled') else None
            try:
                terminal=wait_for(observe,args.timeout,'PAID_TERMINAL_TIMEOUT')
            finally:
                report['execution_diagnostics']={'executor':executor.diagnostics(),'transport':worker.transport_diagnostics()}
            report['execution_diagnostics'].update(r03.terminal_diagnostics(terminal,executor))
            report['paid_outcome']='TERMINAL_'+terminal['status'].upper()
            if terminal['status']!='succeeded':
                after=r03.balance(hub_client,req_auth['wallet_address'],req_auth['multisession_key_id'])
                report['failed_job_accounting']={'before':before,'after':after,'status':'PASS' if before==after and terminal.get('payout',{}).get('hold_status')=='released' else 'UNVERIFIED'}
                raise r03.GateError('PAID_EXECUTION_FAILED')
            response=terminal.get('worker_result',{}).get('result',{}).get('response',{})
            r03.require(executor.calls==1 and executor.observed=={'request_id':rid,'session_id':sid,'model':model,'content':executor.expected}
                        and response.get('model')==model and str(response.get('content','')).strip()==executor.expected
                        and response.get('provider')=='r03c-deterministic-test'
                        and adapter.bytes_forwarded>started_bytes,'WORKER_RESULT_CORRELATION_FAILED')
            return {'test_model':model,'test_execution_calls':1,'result_verified':True,'ai_inference_performed':False}
        r03.needed(report,'deterministic_paid_result',result_check)
        after = None
        def accounting():
            nonlocal after
            payout=terminal.get('payout') or {}
            r03.require(payout.get('payment_status')=='charged' and payout.get('hold_status')=='charged'
                        and payout.get('settlement_status')=='earned' and bool(payout.get('charge_id'))
                        and Decimal(str(payout.get('charged_credits')))*r03.UNIT==r03.AMOUNT,'TERMINAL_PAYOUT_MISMATCH')
            after=r03.balance(hub_client,req_auth['wallet_address'],req_auth['multisession_key_id'])
            return r03.verify_charge(before,after)
        r03.needed(report,'requester_charge_and_hold',accounting)
        def replay():
            duplicate=hub_client.request('POST','/api/hub/v1/work/requests',payload)
            r03.require(r03.continuation(duplicate,args.network,owner,rid)[0]==sid and duplicate.get('idempotent') is True
                        and executor.calls==1 and r03.balance(hub_client,req_auth['wallet_address'],req_auth['multisession_key_id'])==after,
                        'REPLAY_CHANGED_EXECUTION_OR_ACCOUNTING')
        r03.needed(report,'idempotent_replay',replay)
        def claim():
            r03.require(load_authorization(state)==auth,'RESIDENT_MSK_CHANGED','BLOCKED')
            eid=r03.earning_id(account,wallet_account_id(req_auth['wallet_address']),rid)
            result=hub_client.request('POST',f'/api/hub/v1/workers/{account}/payout/claim',
                {'multisession_authorization':auth,'earning_ids':[eid],'idempotency_key':rid+'-claim'})
            r03.require(result.get('ok') is True,'RESIDENT_CLAIM_REFUSED')
            evidence=r03.validate_claim(result.get('claim') or {},account,eid)
            report['paid_outcome']='CLAIMED'
            return evidence
        r03.needed(report,'org_earning_claim',claim)
        r03.needed(report,'resident_org_paid_execution',lambda:{'wallet_address':wallet,'account_id':account,
                  'device_id':device,'transport':'primary-SEH','resident_process':baseline['process']})
    finally:
        try:
            def preserved():
                _, current=snapshot(org,token,state)
                checks = {k: current.get(k) == baseline.get(k) for k in
                          ('process','binding','scheduler_policy')}
                expected_policy = temporary.expected_policy(baseline['policy']) if temporary else baseline['policy']
                checks['policy'] = current['policy'] == expected_policy
                checks['resident_msk'] = load_authorization(state) == auth
                checks['primary_seh_connected'] = relay_observation(uri,'/readyz').get('slh_connected') is True
                report['resident_preservation'] = {'checks': checks,
                    'failed_checks': [k for k,v in checks.items() if not v]}
                r03.require(all(checks.values()),'RESIDENT_STATE_CHANGED','BLOCKED')
                return {'binding_policy_process_unchanged':True,'resident_msk_unchanged':True,
                        'marketplace_revision_advanced': current['policy']['marketplace']['revision'] != baseline['policy']['marketplace']['revision']}
            try:
                try:
                    # Cleanup is independent of all earlier gates, including ambiguous enrollment.
                    if worker is not None or adapter is not None:
                        def close():
                            try:
                                if worker is not None: worker.close(reason='r03c-cleanup')
                            finally:
                                if adapter is not None: adapter.stop()
                        cleanup_gate(report,'worker_transport_closed',close)
                    if enrollment_attempted:
                        cleanup_gate(report,'disposable_worker_revocation',lambda:cleanup_device(org,token,device))
                        def withdrawn():
                            def gone():
                                s=org.request('GET','/v1/org/admin/marketplace/status',token)
                                return device not in s['sessions'] and not any(w['device_id']==device for w in s['workers'])
                            wait_for(gone,60,'RESIDENT_WORKER_WITHDRAWAL_UNVERIFIED')
                        if report['checks'].get('worker_transport_closed',{}).get('status')=='PASS':
                            cleanup_gate(report,'worker_withdrawal',withdrawn)
                finally:
                    try:
                        if temporary is not None:
                            cleanup_gate(report,'resident_marketplace_restoration',temporary.restore)
                    finally:
                        if req_auth is not None:
                            cleanup_gate(report,'disposable_msk_revocation',lambda:r03.revoke(hub_client,req_auth['wallet_address'],requester.private_key,
                                     req_auth['multisession_key_id'],hub))
            finally:
                if baseline is not None:
                    cleanup_gate(report,'primary_seh_preserved',preserved)
        finally:
            cleanup_gate(report,'resident_test_session_revoked',lambda:org.logout(token) and {})


def recover_checkpoint(client, token, old, state, report):
    """Restore only the exact policy revision opened by a failed R03C run."""
    r03.require(old.get('schema') == 'mcel.worker.employment.acceptance.v1'
                and old.get('network') == 'mainnet'
                and old.get('scope') == 'deployed-resident-ORG-SLH-primary-SEH-managed-worker'
                and old.get('paid_submission_attempted') is False
                and old.get('checks', {}).get('disposable_worker_revocation', {}).get('status') == 'PASS'
                and old.get('checks', {}).get('resident_marketplace_activation', {}).get('status') == 'PASS',
                'RECOVERY_CHECKPOINT_NOT_ELIGIBLE', 'BLOCKED')
    baseline = old['resident_baseline']
    original = baseline['policy']['marketplace']
    window = TemporaryMarketplace(client, token, original, report, old['worker_device_id'])
    checkpoint = old['resident_marketplace_transition']
    r03.require(original['enabled'] is False and checkpoint.get('status') == 'RESTORATION_UNVERIFIED'
                and checkpoint.get('original') == original
                and checkpoint.get('expected_active') == window.active
                and checkpoint.get('expected_restored') == window.restored,
                'RECOVERY_TRANSITION_MISMATCH', 'BLOCKED')
    status = window.restoration_status()
    binding = restart.binding_evidence(status['automatic']['organization_wallet']['binding'])
    r03.require(binding == baseline['binding'], 'RECOVERY_RESIDENT_BINDING_CHANGED', 'BLOCKED')
    current = window.observed(status)
    r03.require(current in (window.original, window.active, window.restored),
                'RESIDENT_MARKETPLACE_RESTORE_CONFLICT', 'BLOCKED')
    if current == window.active:
        # Recovery must not disrupt any newly connected Worker.
        r03.require(not status['sessions'] and not status['workers'],
                    'RECOVERY_WORKERS_PRESENT', 'BLOCKED')
    window.attempted = True
    result = window.restore()
    r03.require(window.observed(window.restoration_status()) in (window.original, window.restored),
                'RESIDENT_MARKETPLACE_RESTORE_UNVERIFIED', 'BLOCKED')
    return {**result, 'marketplace_enabled': False, 'source_run_id': old['run_id']}


def recover_run(run_id):
    from main_computer.mcel_slh_application import observe_lms_slh_identities, IDENTITIES_SCHEMA
    from main_computer.mcel_slh_first_run import SlhFirstRunController
    from main_computer.mcel_slh_worker_bridge import OrganizationWorkerClient
    r03.require(re.fullmatch(r'[0-9a-f]{24}', run_id), 'INVALID_RECOVERY_RUN_ID', 'BLOCKED')
    report = {'schema':'mcel.worker.employment.acceptance.v1','run_id':secrets.token_hex(12),
              'network':'mainnet','scope':'resident-marketplace-recovery-only', 'source_run_id':run_id,
              'status':'BLOCKED','checks':{},'paid_submission_attempted':False,'r03_complete':False}
    def recover():
        path = r03.ROOT/'runtime'/'reports'/'mcel_worker_employment_acceptance'/run_id/'report.json'
        old = json.loads(path.read_text(encoding='utf-8'))
        r03.require(old.get('run_id') == run_id, 'RECOVERY_RUN_ID_MISMATCH', 'BLOCKED')
        local = SlhFirstRunController()
        inv = observe_lms_slh_identities(port=local.local_port)
        did = inv.get('defaultDeviceId')
        r03.require(inv.get('schema') == IDENTITIES_SCHEMA and inv.get('state') == 'AVAILABLE'
                    and isinstance(did, str) and sum(x.get('deviceId') == did and x.get('defaultStatus') == 'DEFAULT'
                    for x in inv.get('identities', [])) == 1, 'RESIDENT_IDENTITY_UNVERIFIED', 'BLOCKED')
        org = OrganizationWorkerClient(state_dir=local.state_dir, timeout=60)
        session = local.login(device_id=did); token = session['access_token']
        try:
            r03.require(session.get('role') == 'admin' and session.get('device_id') == did,
                        'RESIDENT_ADMIN_UNVERIFIED', 'BLOCKED')
            return recover_checkpoint(org, token, old, local.state_dir, report)
        finally:
            cleanup_gate(report,'resident_test_session_revoked',lambda:org.logout(token) and {})
    ok = r03.gate(report, 'resident_marketplace_recovery', recover)
    if ok and report['checks'].get('resident_test_session_revoked',{}).get('status') == 'PASS':
        report['status'] = 'PASS_RESIDENT_MARKETPLACE_RECOVERY_ONLY'
    elif any(x['status']=='FAIL' for x in report['checks'].values()):
        report['status'] = 'FAIL'
    return report
