"""R03 live employment diagnostics, with no earnings settlement.

Default: read-only preflight (plus revocable local admin/browser sessions).
Explicit offer/paid flags normally use a fresh protected ORG and an isolated
SEH channel; authorized Testnet paid runs may replenish the Captain through
the bounded reserve policy. --resident-org instead uses the existing Mainnet
ORG and primary SEH with one disposable Known Device and existing requester
credits. The resident earnings lane uses a deterministic test executor, not
Ollama. The disposable managed lane retains real inference unless --cross-hub
selects the deterministic R04 Mainnet handoff and accounting lane.
"""
from __future__ import annotations

import argparse
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from http.client import HTTPConnection, HTTPSConnection
import json
import os
import re
from pathlib import Path
import secrets
import threading
import sys
import time
from urllib.parse import quote

# The resident lane imports these shared helpers. Keep a single module identity
# when invoked with python -m so GateError and report roots remain identical.
if __name__ == '__main__':
    sys.modules['tools.mcel_worker_employment_acceptance'] = sys.modules[__name__]

ROOT = Path(__file__).resolve().parents[1]
UNIT = 10**18
PRICE = '0.05'
AMOUNT = UNIT // 20
MEMBERS = {'mainnet': ('mainneta-hub1', 'mainnetc-hub1'), 'testnet': ('testnetb-hub1',)}
GATES = ('canonical_mcel_surface', 'resident_org_preflight', 'public_hub_identity',
         'deployed_seh_preflight', 'local_model_available', 'org_wallet_and_msk',
         'worker_enrollment', 'seh_worker_connection', 'public_marketplace_registration',
         'requester_funding', 'paid_request_accepted', 'execution_owner',
         'actual_model_result', 'requester_charge_and_hold', 'idempotent_replay',
         'org_earning_claim', 'cross_hub_execution', 'worker_withdrawal',
         'disposable_worker_revocation', 'disposable_msk_revocation', 'primary_seh_preserved',
         'canonical_mcel_paid_execution', 'resident_org_paid_execution')


FA02_FAILURE_GATES = ('canonical_mcel_surface','resident_org_preflight','public_hub_identity','deployed_seh_preflight',
    'org_wallet_and_msk','requester_funding','worker_enrollment','seh_worker_connection','public_marketplace_registration',
    'paid_request_accepted','execution_owner','fa02_failed_accounting','fa02_failure_replay',
    'worker_withdrawal','disposable_worker_revocation','disposable_msk_revocation','primary_seh_preserved')

FA02_CANCEL_GATES = tuple(k for k in FA02_FAILURE_GATES if k not in
    ('paid_request_accepted','execution_owner','fa02_failed_accounting','fa02_failure_replay')) + ('fa02_cancelled_offer',)


class GateError(RuntimeError):
    def __init__(self, reason, status='FAIL'):
        super().__init__(reason)
        self.status = status


def require(condition, reason, status='FAIL'):
    if not condition:
        raise GateError(reason, status)


def save_report(report):
    # Checkpoint before any paid POST. If the process is interrupted, the
    # request ID and attempted-submission flag survive for reconciliation.
    if report.get('schema') != 'mcel.worker.employment.acceptance.v1':
        return None
    path = ROOT/'runtime'/'reports'/'mcel_worker_employment_acceptance'/report['run_id']/'report.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.partial')
    tmp.write_text(json.dumps(report, indent=2, sort_keys=True)+'\n', encoding='utf-8')
    for attempt in range(8):
        try:
            tmp.replace(path)
            break
        except PermissionError:
            if attempt == 7:
                raise
            time.sleep(0.1 * (attempt + 1))
    return path


def cancellation_checkpoint(report, value):
    report['cancellation_checkpoint']=value
    save_report(report)


def gate(report, name, fn, *, checkpoint_before=True):
    report['stage'] = name
    if checkpoint_before:
        save_report(report)
    print('R03', name, 'BEGIN', flush=True)
    try:
        evidence = fn()
    except GateError as exc:
        report['checks'][name] = {'status': exc.status, 'reason': str(exc)}
    except Exception as exc:
        # Exception strings can include credentials, remote responses or paths.
        code = getattr(exc, 'code', None)
        detail = {'status': 'FAIL', 'error_class': type(exc).__name__}
        if exc.__cause__ is not None:
            detail['cause_class'] = type(exc.__cause__).__name__
        if isinstance(code, str) and code.isascii() and code.replace('_', '').isalnum() and code.isupper() and len(code) < 100:
            detail['reason'] = code
        report['checks'][name] = detail
    else:
        report['checks'][name] = {'status': 'PASS', **(evidence or {})}
    row = report['checks'][name]
    save_report(report)
    print('R03', name, row['status'], row.get('reason', row.get('error_class', '')), flush=True)
    return row['status'] == 'PASS'


def needed(report, name, fn):
    if not gate(report, name, fn):
        raise GateError(name, report['checks'][name]['status'])


def reader(url):
    from main_computer.slh.organization_wallet import HubCreditReader
    require(url.startswith('https://'), 'PUBLIC_HTTPS_REQUIRED')
    return HubCreditReader(url)


def identity(client, profile, expected_id=None):
    row = client.request('GET', '/api/hub/v1/hub-identity')
    net = row.get('network') or {}
    key = profile.network_key
    require(row.get('ok') is True and row.get('service') == 'main_computer.stable_hub'
            and row.get('cluster_id') == f'main-computer-{key}-hubs'
            and net.get('network_key') == net.get('network_kind') == key
            and str(net.get('chain_id')) == str(profile.chain_id)
            and row.get('hub_id') in MEMBERS[key]
            and (expected_id is None or row.get('hub_id') == expected_id), 'HUB_IDENTITY_MISMATCH')
    return row


def hub_url(hub_id, network):
    require(hub_id in MEMBERS[network], 'UNEXPECTED_EXECUTION_HUB')
    return f'https://{hub_id}.greatlibrary.io'


def balance(client, wallet, key):
    from main_computer.hub_credit_indexer import wallet_account_id
    account = wallet_account_id(wallet)
    row = client.request('GET', '/api/hub/v1/credits/balance?wallet_address=' + quote(wallet, safe=''), bearer_token=key)
    body = row.get('account') or {}
    require(row.get('ok') is True and row.get('unit') == 'compute_credit'
            and row.get('account_id') == body.get('account_id') == account
            and row.get('wallet_address') == body.get('wallet_address') == wallet, 'BALANCE_IDENTITY_MISMATCH')
    out = {}
    for k in ('available_credit_wei', 'held_credit_wei', 'spent_credit_wei'):
        v = body.get(k)
        require(type(v) in (int, str) and str(v).isascii() and str(v).isdigit(), 'INVALID_BALANCE')
        out[k] = int(v)
    return out


def ensure_requester_funded(args, report, wallet, read_balance):
    """Authorize at most one bounded Testnet Captain replenishment per paid run."""
    before = read_balance()
    require(before['held_credit_wei'] == 0, 'REQUESTER_HAS_EXISTING_HOLDS', 'BLOCKED')
    if before['available_credit_wei'] >= AMOUNT:
        report['requester_replenishment'] = {'status': 'NOT_NEEDED'}
        return before
    require(args.authorize_paid_work and args.network == 'testnet'
            and args.requester_officer.lower() in ('o0', 'captain'),
            'INSUFFICIENT_EXISTING_CREDITS_NO_AUTHORIZED_RESERVE', 'BLOCKED')
    from tools import worker_captain_reserve_siphon as reserve
    from main_computer.captain_cli import CaptainCliError
    from tools.worker_captain_funding_preflight import FundingEvidenceError
    report['requester_replenishment'] = {'status': 'ATTEMPTING',
        'required_credit_wei': str(AMOUNT), 'initial_credit_wei': str(before['available_credit_wei'])}
    save_report(report)
    try:
        result = reserve.run(root=ROOT, required_wei=AMOUNT, execute=True,
                             expected_wallet_address=wallet)
    except (reserve.SiphonRefused, CaptainCliError, FundingEvidenceError) as exc:
        reason = str(exc) if isinstance(exc, reserve.SiphonRefused) else 'reserve_funding_unavailable'
        report['requester_replenishment'].update(status='BLOCKED', reason=reason)
        raise GateError(reason, 'BLOCKED') from exc
    except Exception as exc:
        report['requester_replenishment'].update(status='UNVERIFIED', error_class=type(exc).__name__)
        raise GateError('RESERVE_OUTCOME_UNVERIFIED_NO_RETRY', 'BLOCKED') from exc
    require(result.get('ok') is True and result.get('status') in ('funded', 'already_funded'),
            'RESERVE_FUNDING_NOT_CONFIRMED', 'BLOCKED')
    report['requester_replenishment'].update({k: result[k] for k in
        ('status', 'topUpCreditWei', 'reservePayoutWei', 'proposalId', 'depositId') if k in result})
    save_report(report)
    after = read_balance()
    require(after['held_credit_wei'] == 0, 'REQUESTER_HAS_EXISTING_HOLDS', 'BLOCKED')
    require(after['available_credit_wei'] >= AMOUNT, 'REQUESTER_STILL_UNDERFUNDED', 'BLOCKED')
    return after


def verify_charge(before, after):
    require(before['available_credit_wei'] - after['available_credit_wei'] == AMOUNT
            and after['spent_credit_wei'] - before['spent_credit_wei'] == AMOUNT
            and before['held_credit_wei'] == after['held_credit_wei'], 'REQUESTER_ACCOUNTING_MISMATCH')
    return {'charged_credit_wei': str(AMOUNT), 'before': before, 'after': after}


def earning_id(org_account, requester_account, request_id):
    from main_computer.hub_credit_models import stable_id
    return stable_id('earn', {'worker_account_id': org_account, 'requester_account_id': requester_account,
                               'request_id': request_id, 'earned_credit_wei': str(AMOUNT)})


def validate_claim(claim, account, eid):
    require(claim.get('worker_id') == account and claim.get('earning_ids') == [eid]
            and str(claim.get('claimed_credit_wei')) == str(AMOUNT)
            and claim.get('status') == 'claimed' and bool(claim.get('claim_id')), 'ORG_EARNING_NOT_PROVEN')
    return {'claim_id': claim['claim_id'], 'earning_id': eid, 'claimed_credit_wei': str(AMOUNT),
            'settlement_status': 'NOT_SETTLED'}


def revoke(client, wallet, secret, key, hub):
    from main_computer.multisession_key_signing import build_personal_sign_blob
    now = datetime.now(timezone.utc)
    chain = str(hub['network']['chain_id'])
    msg = {'purpose': 'request_multi_session_key', 'action': 'revoke_multisession_key',
           'key_id': key, 'wallet_address': wallet, 'cluster_id': hub['cluster_id'], 'chain_id': chain,
           'request_id': 'r03-revoke-' + secrets.token_hex(16), 'issued_at': now.isoformat(),
           'expires_at': (now + timedelta(minutes=5)).isoformat()}
    signed = build_personal_sign_blob(message=msg, private_key=secret, wallet_address=wallet, chain_id=chain)
    result = client.request('POST', '/api/hub/v1/credits/multisession-keys/revoke', {'signed_request': signed})
    require(result.get('revoked') is True, 'MSK_REVOCATION_FAILED')
    result = client.request('POST', '/api/hub/v1/credits/multisession-keys/validate',
                            {'multisession_authorization': {'kind': 'multisession_key', 'multisession_key_id': key}})
    require(result.get('valid') is False, 'MSK_REVOCATION_UNVERIFIED')


def continuation(accepted, network, owner, rid):
    sid = accepted.get('session_id')
    from main_computer.stable_hub_worker_sessions import normalize_session_id
    require(isinstance(sid, str) and normalize_session_id(sid) == sid, 'SESSION_ID_INVALID')
    url = hub_url(owner, network)
    path = f'/api/hub/v1/work/sessions/{sid}/stream'
    require(accepted.get('ok') is True and accepted.get('accepted') is True
            and accepted.get('request_id') == rid and accepted.get('execution_hub') == {'hub_id': owner, 'hub_url': url}
            and accepted.get('continuation_url') == url + path
            and isinstance(accepted.get('continuation_token'), str) and bool(accepted['continuation_token']),
            'CONTINUATION_AUTHORITY_MISMATCH')
    return sid, path


def verify_handoff(accepted, entry, owner):
    handoff = accepted.get('handoff') or {}
    require(entry != owner and accepted.get('hub_id') == accepted.get('entry_hub_id') == entry
            and accepted.get('accepted_by_hub_id') == owner and accepted.get('idempotent') is False
            and handoff.get('routed') is True and handoff.get('from_hub_id') == entry
            and handoff.get('to_hub_id') == owner and handoff.get('to_hub_url') == hub_url(owner, 'mainnet'),
            'R04_HANDOFF_NOT_PROVEN')


def model_preflight(model):
    from main_computer.model_execution_contract import model_id
    model_id(model)
    conn = HTTPConnection('127.0.0.1', 11434, timeout=8)
    try:
        conn.request('GET', '/api/tags')
        response = conn.getresponse()
        require(response.status == 200, 'OLLAMA_INVENTORY_UNAVAILABLE', 'BLOCKED')
        raw = response.read(2**20 + 1)
        require(len(raw) <= 2**20, 'OLLAMA_INVENTORY_OVERSIZED', 'BLOCKED')
        data = json.loads(raw)
        require(any(row.get('name') == model or row.get('model') == model for row in data.get('models', [])),
                'REQUESTED_MODEL_NOT_INSTALLED', 'BLOCKED')
    except (OSError, ValueError) as exc:
        raise GateError('OLLAMA_INVENTORY_UNAVAILABLE', 'BLOCKED') from exc
    finally:
        conn.close()
    return {'model': model}



# Production server factory uses a fixed ten-second default; no deployed
# configuration overrides it. For an ambiguous proxy response, wait beyond
# that interval from receipt of the offer, then demand the actual Hub fence.
CANCEL_OFFER_TIMEOUT_SECONDS = 10.0
CANCEL_EXPIRY_MARGIN_SECONDS = 5.0


def probe_cancelled_offer(slot, entry_client, *, payload, owner, cluster, before, read_balance,
                          read_claim, execution_count, timeout, submit_checkpoint,
                          evidence_checkpoint=lambda evidence: None):
    """One POST; no execution ACK until correlated expiry evidence or safe wait.

    The disposable slot remains suppressed on failure until withdrawal, so a
    delayed offer cannot fall through to the production auto-ACK handler.
    """
    import hashlib
    from http.client import HTTPException
    from main_computer.stable_hub_worker_sessions import normalize_session_id
    from main_computer.model_execution_contract import request_contract
    rid=payload['request_id']; original=slot._handle_work_offer; original_message=slot._handle_hub_message
    lock=threading.RLock(); ready=threading.Event(); refused=threading.Event(); observed=[]
    ack_sent=False; session_reads=[]
    evidence={'request_id':rid,'owner_hub':owner,'cluster_id':cluster,'before':dict(before),
              'offer':None,'submission_response':None,'stage':'before_submission'}
    finished=False; success=False
    def checkpoint(**fields):
        with lock:
            evidence.update(fields)
            evidence_checkpoint(json.loads(json.dumps(evidence)))
    def suppress(offer):
        with lock:
            if finished:
                return
            try:
                require(not observed and offer.get('request_id')==rid and
                        offer.get('execution_authorization_required') is True and
                        offer.get('work',{}).get('execution_authorization_pending') is True and
                        request_contract(offer['work'])==request_contract(payload['work']),
                        'FA02_CANCEL_UNEXPECTED_OFFER')
                sid=offer['session_id']
                require(normalize_session_id(sid)==sid and isinstance(offer.get('run_id'),str) and offer['run_id'],
                        'FA02_CANCEL_OFFER_IDENTITY')
                item={k:offer[k] for k in ('session_id','request_id','run_id')}
                observed.append((item,time.monotonic()))
                checkpoint(offer=item,offer_observed_at=datetime.now(timezone.utc).isoformat())
            except Exception as exc:
                # Never acknowledge an offer whose checkpoint failed.
                evidence['offer_error']=type(exc).__name__
            finally:
                ready.set()
    def observe_message(message):
        # The server's ACK error lacks an offer ID. This is the same dedicated
        # socket, with exactly one deliberately sent ACK and no other pending work.
        if (ack_sent and message.get('type')=='hub.error' and message.get('ok') is False
                and message.get('received_type')=='worker.work.accepted'
                and message.get('error')=='worker.work.accepted does not match a pending offer.'):
            refused.set()
        return original_message(message)
    def http(method,path,body=None):
        conn=HTTPSConnection(entry_client.host,entry_client.port,timeout=max(30,timeout) if method=='POST' else 5)
        started=time.monotonic(); raw=None; row=None
        meta={'status':None,'content_type':None,'body_bytes':None,'body_sha256':None,'kind':'transport_error'}
        try:
            conn.request(method,path,json.dumps(body) if body is not None else None,
                         {'Content-Type':'application/json','Accept':'application/json','Connection':'close'})
            response=conn.getresponse(); meta['status']=response.status
            header=response.getheader('Content-Type') or ''
            # Only retain a media type, never arbitrary headers, raw response or credentials.
            media=header.split(';',1)[0].strip().lower()
            meta['content_type']=media if re.fullmatch(r'[a-z0-9.+-]+/[a-z0-9.+-]+',media) else None
            raw=response.read(1024*1024+1)
            meta.update(body_bytes=len(raw),body_sha256=hashlib.sha256(raw).hexdigest())
            if len(raw)>1024*1024:
                meta['kind']='oversized'
            elif not raw:
                meta['kind']='empty'
            else:
                try:
                    value=json.loads(raw)
                    if isinstance(value,dict): row=value; meta['kind']='json_object'
                    else: meta['kind']='non_object_json'
                except (ValueError,UnicodeError):
                    meta['kind']='non_json'
        except (OSError,HTTPException) as exc:
            meta['error_class']=type(exc).__name__
        finally:
            conn.close()
            meta['elapsed_ms']=int((time.monotonic()-started)*1000)
        return meta,row
    def absent(sid, phase):
        for attempt in range(3):
            meta,body=http('GET',f'/api/hub/v1/work/sessions/{sid}/stream')
            verified=(meta['status']==404 and isinstance(body,dict) and body.get('ok') is False
                    and body.get('error')=='work_session_not_found' and body.get('session_id')==sid
                    and body.get('hub_id')==owner and body.get('cluster_id')==cluster)
            read={'phase':phase,'response':meta,'verified':verified}
            if verified: read['identity']={k:body[k] for k in ('error','session_id','hub_id','cluster_id')}
            session_reads.append(read)
            checkpoint(session_reads=session_reads)
            if verified: return True
            # A real session yields 403 (no continuation token), never retry it.
            require(meta['status'] not in (200,403), 'FA02_CANCEL_SESSION_EXISTS')
            if attempt<2: time.sleep(.25)
        raise GateError('FA02_CANCEL_SESSION_ABSENCE_UNVERIFIED')
    slot._handle_work_offer=suppress
    slot._handle_hub_message=observe_message
    try:
        checkpoint(stage='submission_attempting')
        submit_checkpoint()
        meta,row=http('POST','/api/hub/v1/work/requests',payload)
        authoritative=(meta['status']==504 and isinstance(row,dict) and row.get('ok') is False
            and row.get('error')=='worker_offer_timeout' and row.get('request_id')==rid
            and row.get('hub_id')==owner and row.get('cluster_id')==cluster
            and not row.get('session_id') and not row.get('continuation_token'))
        # Only ambiguous transport/gateway failures may fall back to the fence.
        # Never reinterpret an accepted response or another authoritative Hub error.
        ambiguous=(meta['status'] in (None,408,502,503,504) and meta['kind']!='oversized'
            and (row is None or not any(k in row for k in ('hub_id','cluster_id','request_id','session_id','continuation_token','accepted'))))
        if authoritative:
            meta['hub_timeout']={k:row[k] for k in ('error','request_id','hub_id','cluster_id')}
        checkpoint(stage='submission_returned',submission_response=meta)
        require(authoritative or ambiguous,'FA02_CANCEL_EXPIRY_UNVERIFIED')
        ready.wait(timeout=min(15,max(1,timeout)))
        with lock:
            require(len(observed)==1 and not evidence.get('offer_error'),'FA02_CANCEL_OFFER_UNVERIFIED')
            item,observed_at=observed[0]
        sid=item['session_id']
        if not authoritative:
            wait_until=observed_at+CANCEL_OFFER_TIMEOUT_SECONDS+CANCEL_EXPIRY_MARGIN_SECONDS
            time.sleep(max(0,wait_until-time.monotonic()))
        age_ms=int((time.monotonic()-observed_at)*1000)
        absent(sid,'before_ack')
        require(read_balance()==before and execution_count()==0 and slot.is_alive and not slot.has_active_work,
                'FA02_CANCEL_EXPIRY_ACCOUNTING_CHANGED')
        checkpoint(stage='late_ack_attempting',expiry_basis='hub_timeout_response' if authoritative else 'elapsed_timeout_and_hub_fence',
                   offer_age_ms=age_ms,session_absent_before_ack=True)
        with slot._state_lock:
            slot.last_error=None
        ack_sent=True
        slot._send_json({'type':'worker.work.accepted',**item})
        require(refused.wait(timeout=15),'FA02_CANCEL_LATE_ACK_NOT_REFUSED')
        checkpoint(stage='late_ack_refused',late_ack_refused=True,late_ack_refusal={
            'received_type':'worker.work.accepted','error':'worker.work.accepted does not match a pending offer.'})
        absent(sid,'after_ack'); after=read_balance(); empty=read_claim()
        require(after==before and execution_count()==0 and not slot.has_active_work and slot.is_alive and empty and not evidence.get('offer_error'),
                'FA02_CANCEL_LATE_ACK_ACCOUNTING_CHANGED')
        checkpoint(stage='verified',after=after,session_absent_after_ack=True,empty_claim=True)
        success=True
        return {'offer_id':sid,'http_status':meta['status'],'reason':'worker_offer_timeout','offer_expired':True,
                'no_accepted_session':True,'late_ack_refused':True,'no_charge':True,'no_earning':True,
                'empty_claim':True,'execution_count':0,'before':before,'after':after,
                'scope':'preacceptance-offer-expiry','ai_inference_performed':False,
                'expiry_basis':evidence['expiry_basis'],'offer_age_ms':age_ms,'offer_identity':item,
                'submission_response':meta,'session_absent_before_ack':True,'session_absent_after_ack':True}
    finally:
        with lock:
            finished=True
            slot._handle_hub_message=original_message
            if success:
                slot._handle_work_offer=original


class RunExecutor:
    """One correlated inference only. Other marketplace offers are refused."""
    def __init__(self, rid, model, capability, prompt, expected, provider, *, deterministic=False):
        self.rid, self.model, self.capability = rid, model, capability
        self.prompt, self.expected, self.provider = prompt, expected, provider
        self.deterministic = deterministic
        self.lock = threading.Lock()
        self.armed = False
        self.calls = 0
        self.observed = None
        self.stage = "awaiting_offer"
        self.failure = None

    def __call__(self, offer):
        from main_computer.hub_cli_live_session import _chat_result
        from main_computer.model_execution_contract import request_contract
        work = offer.get('work') or {}
        # Do not let unrelated or replayed offers overwrite the evidence for
        # our single authorized execution.
        with self.lock:
            require(self.armed and self.calls == 0 and offer.get('request_id') == self.rid,
                    'UNRELATED_OR_DUPLICATE_WORK_REFUSED')
            self.calls += 1
            self.stage = 'validate_offer'
        try:
            model, op, caps = request_contract(work)
            require(model == self.model and op == 'chat.completions' and self.capability in caps
                    and work.get('messages') == [{'role': 'user', 'content': self.prompt}], 'UNEXPECTED_WORK_PAYLOAD')
            self.stage = 'deterministic_execution' if self.deterministic else 'inference'
            result = _chat_result(self.provider.chat, offer, configured_model=self.model)
            self.stage = 'validate_answer'
            content = result['response']['content']
            require(isinstance(content, str) and content.strip() == self.expected, 'MODEL_ANSWER_INCORRECT')
            self.observed = {'request_id': self.rid, 'session_id': offer.get('session_id'),
                             'model': result['response']['model'], 'content': content.strip()}
            self.stage = 'result_ready'
            return result
        except Exception as exc:
            self.failure = {'stage': self.stage, 'error_class': type(exc).__name__}
            if isinstance(exc, GateError):
                self.failure['reason'] = str(exc)
            elif isinstance(exc, TimeoutError):
                self.failure['reason'] = 'TEST_EXECUTOR_TIMEOUT' if self.deterministic else 'INFERENCE_TIMEOUT'
            raise

    def diagnostics(self):
        return {'stage': self.stage,
                **({'execution_mode': 'deterministic_test_executor', 'test_offer_count': self.calls,
                    'ai_inference_performed': False} if self.deterministic else {'inference_offer_count': self.calls}),
                'failure': self.failure, 'result_ready': self.observed is not None}


class IntentionalFailureProvider:
    def chat(self, messages):
        raise GateError("FA02_INTENTIONAL_EXECUTION_FAILURE")


def terminal_diagnostics(terminal, executor):
    reason = (terminal.get('worker_failure') or {}).get('reason_code')
    payout = terminal.get('payout') or {}
    return {'status': terminal.get('status'),
            'hub_failure_code': reason if isinstance(reason, str) and re.fullmatch(r'[a-z0-9_]{1,64}', reason) else None,
            'executor': executor.diagnostics(),
            'payout': {key: payout[key] for key in ('payment_status', 'hold_status', 'settlement_status',
                        'charged_credits', 'released_credits') if key in payout}}


def model_probe(args):
    from main_computer.providers.ollama import OllamaProvider
    report = {'schema': 'mcel.worker.employment.acceptance.v1', 'run_id': secrets.token_hex(12),
              'scope': 'local-inference-only', 'checks': {}, 'paid_submission_attempted': False,
              'r03_complete': False}
    def probe():
        model_preflight(args.model)
        rid = 'r03-local-' + report['run_id']
        n = 11 + secrets.randbelow(80)
        prompt = f'Calculate {n} + 17. Reply with only the decimal integer, no punctuation.'
        cap = 'r03.acceptance.' + report['run_id']
        executor = RunExecutor(rid, args.model, cap, prompt, str(n + 17),
                               OllamaProvider(model=args.model, base_url='http://127.0.0.1:11434',
                                              timeout_s=args.model_timeout, think=False, fallback=False))
        executor.armed = True
        started = time.monotonic()
        try:
            executor({'request_id': rid, 'session_id': 'local-probe',
                      'work': {'model': args.model, 'capabilities': ['chat.completions', cap],
                               'messages': [{'role': 'user', 'content': prompt}]}})
        finally:
            report['local_execution'] = {**executor.diagnostics(), 'elapsed_seconds': round(time.monotonic()-started, 2)}
        return {'model': args.model, 'result_verified': True}
    passed = gate(report, 'local_model_inference', probe)
    report['status'] = 'PASS_LOCAL_INFERENCE_ONLY' if passed else report['checks']['local_model_inference']['status']
    save_report(report)
    return report


def live_lane(args, report, profile, hub, relay):
    from main_computer.slh.authority import SLHAuthority
    from main_computer.slh.api import SLHAPI
    from main_computer.slh.authenticator import generate_identity, sign_object
    from main_computer.slh.authenticator_store import save_identity, load_identity
    from main_computer.slh.storage import secure_machine_state_dir
    from main_computer.slh.managed_gateway import SLHManagedGateway, SLHMarketplaceProxy
    from main_computer.slh.managed_client import ManagedSLHWorkerClient
    from main_computer.slh.seh_transport import SLHSEHConnector, SEHLocalClientAdapter
    from main_computer.slh.scheduler_policy import SchedulerPolicyStore
    from main_computer.slh.marketplace_auto import AutomaticMarketplace, load_authorization, read_settings
    from main_computer.slh.organization_wallet import OrganizationWallet
    from main_computer.slh.organization_signer import resolve_organization_signer, SIGNER_ENV
    from main_computer.hub_cli_live_session import issue_cli_multisession_authorization
    from main_computer.hub_credit_indexer import wallet_account_id
    from tools.slh_seh_lab.run_lab import _wait
    from tools.slh_seh_lab.dual_employment import relay_observation
    from tools.slh_seh_connector import service_identity
    from main_computer.captain_cli import resolve_captain_wallet

    # Never import a resident legacy signer into the disposable ORG.
    require(not os.environ.get(SIGNER_ENV), 'LEGACY_SIGNER_OVERRIDE_PRESENT', 'BLOCKED')
    uri, relay_key = relay
    client = reader(profile.hub_url)
    cross = getattr(args, 'cross_hub', False)
    rid = ('r04-' if cross else 'r03-') + report['run_id']
    report['request_id'] = rid
    cap = 'r03.acceptance.' + report['run_id']
    n = 11 + secrets.randbelow(80)
    prompt = f'Calculate {n} + 17. Reply with only the decimal integer, no punctuation.'
    model = args.model
    negative = getattr(args, "fa02_failed_work", False)
    cancelled = getattr(args, "fa02_cancelled_offer", False)
    if negative or cancelled:
        model = ("fa02-cancel-" if cancelled else "fa02-failure-") + report["run_id"]
        prompt = "FA02 intentional execution failure: " + rid
        executor = RunExecutor(rid, model, cap, prompt, "", IntentionalFailureProvider(), deterministic=True)
        report.update(execution_mode="deterministic_test_executor", test_model=model)
    elif cross:
        from tools.slh_seh_lab.resident_paid_service import DeterministicClaimProvider
        model = 'r04-claim-fixture-' + report['run_id']
        prompt, expected = 'R04 deterministic paid work: ' + rid, 'r04-verified:' + rid
        report.update(execution_mode='deterministic_test_executor', test_model=model)
        executor = RunExecutor(rid, model, cap, prompt, expected,
                               DeterministicClaimProvider(model, prompt, expected), deterministic=True)
    else:
        from main_computer.providers.ollama import OllamaProvider
        executor = RunExecutor(rid, model, cap, prompt, str(n + 17),
                               OllamaProvider(model=model, base_url='http://127.0.0.1:11434',
                                              timeout_s=args.model_timeout, think=False, fallback=False))
    # Separate from public evidence; keep signer for any real earnings and future payout.
    root = ROOT / 'runtime' / 'state' / 'r03-employment' / report['run_id']
    root.mkdir(parents=True, exist_ok=False, mode=0o700)
    secure_machine_state_dir(root)
    report['protected_state'] = str(root.relative_to(ROOT))
    state = secure_machine_state_dir(root / 'org')
    keys = secure_machine_state_dir(root / 'worker')
    device = 'r03-worker-' + report['run_id']
    report['worker_device_id'] = device
    signer = auth = requester = requester_auth = None
    proxy = worker = authority = admin = controller = adapter = gateway = None
    enrollment_approved = False
    entry_client = client
    if cross:
        # Canonical wallet bootstrap stays on the configured network route.
        # Only the disposable upstream marketplace socket is pinned to C.
        entry_id, target_id = MEMBERS['mainnet']
        entry_client = reader(hub_url(entry_id, 'mainnet'))
        target_client = reader(hub_url(target_id, 'mainnet'))
        identity(entry_client, profile, entry_id)
        identity(target_client, profile, target_id)
        report['cross_hub_route'] = {'entry_hub': entry_id, 'execution_hub': target_id}
    report['paid_outcome'] = 'NOT_ATTEMPTED'
    try:
        with ExitStack() as stack:
            service_identity(state, create=True)
            authority = SLHAuthority(state)
            owner_key, public = generate_identity()
            statement = {'version': 1, 'action': 'slh.admin.bootstrap', 'admin_id': 'r03-owner',
                         'device_id': 'r03-admin', 'public_key': public}
            authority.bootstrap({**statement, 'proof': sign_object(owner_key, statement), 'admin_name': 'R03 Disposable Owner',
                                 'bootstrap_secret': (state / 'bootstrap.secret').read_text().strip()}, loopback=True)
            api = SLHAPI(authority)
            def call(method, path, body=None, token='', expected=200):
                status, result = api.call(method, path, body, token=token, loopback=True)
                require(status == expected, f'ORG_HTTP_{status}')
                return result
            c = call('POST', '/v1/auth/challenge', {'device_id': 'r03-admin'})
            admin = call('POST', '/v1/auth/verify', {'device_id': 'r03-admin', 'challenge_id': c['challenge_id'],
                         'signature': sign_object(owner_key, c)})['access_token']
            stack.callback(authority.logout, admin)
            gateway = SLHManagedGateway(authority, host='127.0.0.1', port=0, allow_seh=False)
            stack.callback(gateway.stop)
            gateway.start_background()
            require(_wait(lambda: gateway._server is not None, seconds=10), 'ORG_LISTENER_NOT_READY')
            proxy = SLHMarketplaceProxy(gateway)
            stack.callback(proxy.close)
            wallet = OrganizationWallet(state)
            controller = AutomaticMarketplace(proxy, state, wallet_service=wallet, financial_startup=True, provision_wallet=True)
            stack.callback(controller.stop)
            # No background renewal/advertisement while the one-shot test runs.
            controller.configure({'hub_url': profile.hub_url, 'enabled': False}, expected_revision=0)
            def org_ready():
                nonlocal signer, auth
                signer = resolve_organization_signer(wallet, provision=True)
                controller.reconcile()
                auth = load_authorization(state)
                status = controller.status()
                binding = status['organization_wallet'].get('binding') or {}
                require(status['financial_readiness'].get('state') == 'READY' and auth is not None
                        and binding.get('wallet_address') == signer[0]
                        and binding.get('chain_id') == str(profile.chain_id)
                        and binding.get('cluster_id') == hub['cluster_id']
                        and binding.get('hub_url') == profile.hub_url, 'ORG_FINANCIAL_READINESS_FAILED')
                return {'wallet_address': signer[0], 'hub_id': binding['hub_id']}
            needed(report, 'org_wallet_and_msk', org_ready)
            org_account = wallet_account_id(signer[0])
            if args.authorize_paid_work:
                def funding():
                    nonlocal requester, requester_auth
                    requester = resolve_captain_wallet(args.requester_officer, deployment={},
                        deployment_path=ROOT/'runtime'/'deployments'/args.network/'latest.json', network=args.network)
                    require(requester.address.lower() != signer[0], 'REQUESTER_EMPLOYER_WALLET_COLLISION')
                    requester_auth = issue_cli_multisession_authorization(profile.hub_url, wallet=requester, stable_identity=hub,
                        post_json=lambda path, body: client.request('POST', path, body), origin='r03-functional-acceptance')
                    prior = getattr(args,'previous_cancellation_reconciliation',None)
                    def read_funding_balance():
                        value=balance(entry_client, requester_auth['wallet_address'], requester_auth['multisession_key_id'])
                        if prior:
                            require(requester_auth['wallet_address']==prior['wallet_address'] and value==prior['after'],
                                    'FA02_CANCELLATION_BALANCE_CHANGED_SINCE_RECONCILIATION','BLOCKED')
                        return value
                    funded = ensure_requester_funded(args, report, requester_auth['wallet_address'],read_funding_balance)
                    if cross:
                        require(balance(target_client, requester_auth['wallet_address'], requester_auth['multisession_key_id']) == funded,
                                'CROSS_HUB_FUNDING_MISMATCH', 'BLOCKED')
                    return {'wallet_address': requester_auth['wallet_address'], 'available_credit_wei': str(funded['available_credit_wei'])}
                needed(report, 'requester_funding', funding)
            def enroll():
                nonlocal enrollment_approved
                save_identity(keys, device)
                key, public = load_identity(keys, device)
                req = {'selected_admin':'r03-owner','device_id':device,'public_key':public,'kind':'worker',
                       'device_name':device,'claimed_user':'R03 Disposable Owner','requested_role':'worker',
                       'client_nonce':secrets.token_urlsafe(24)}
                proof = sign_object(key, {**req,'version':1,'action':'slh.device.enrollment.request',
                                         'audience':'slh://'+authority.service_fingerprint()})
                pending = call('POST','/v1/enrollment/requests',{**req,'proof':proof},expected=201)
                require(pending.get('status') == 'PENDING_ADMIN' and
                        api.call('POST','/v1/auth/challenge',{'device_id':device})[0] == 403, 'ENROLLMENT_NOT_FAIL_CLOSED')
                approved = call('POST','/v1/enrollment/approvals',{'request_id':pending['request_id']},token=admin,expected=201)
                enrollment_approved = approved.get('device_id') == device and approved.get('status') == 'APPROVED'
                require(enrollment_approved, 'WORKER_APPROVAL_FAILED')
                return {'pending_denied': True}
            needed(report, 'worker_enrollment', enroll)
            lab_id = secrets.token_hex(16)
            def connect():
                nonlocal adapter, worker
                tunnel = SLHSEHConnector(seh_url=uri, identity_private_key=relay_key, gateway_port=gateway.port, lab_id=lab_id).connect()
                gateway.seh_connection = tunnel
                require(tunnel._running.is_set(), 'SEH_TUNNEL_NOT_RUNNING')
                adapter = SEHLocalClientAdapter(uri, lab_id=lab_id)
                stack.callback(adapter.stop)
                market = {'rings':['ring-2'], 'capabilities':['chat.completions',cap], 'models':[model],
                          'price':{'amount':PRICE,'unit':'compute_credit'}, 'max_concurrency':1}
                worker = ManagedSLHWorkerClient(device_id=device, identity_dir=keys, tls_fingerprint=gateway.fingerprint,
                    hub_url=f'https://127.0.0.1:{adapter.server_address[1]}', worker_id=device,
                    auth_message={'type':'worker.auth','device_id':device,'market':market}, work_executor=executor)
                stack.callback(worker.close, reason='r03-cleanup')
                worker.start()
                require(_wait(lambda: any(row['device_id']==device for row in gateway.scheduler.snapshot()), seconds=15)
                        and adapter.bytes_forwarded > 0, 'SEH_WORKER_NOT_REGISTERED')
                return {'transport': 'deployed-SEH-isolated-channel'}
            needed(report, 'seh_worker_connection', connect)
            SchedulerPolicyStore(authority).update({'max_public_percent':100, 'min_organization_percent':0,
                 'min_private_idle_percent':0}, expected_revision=0, actor='r03-owner')
            # Arm only after funding proof; public jobs other than the test are refused.
            # Use the same controller and scheduler admission as the resident
            # organization, without a background loop that can reopen a slot.
            def advertise():
                if cross:
                    # Use the production scheduler/proxy admission path without
                    # migrating the canonical disposable wallet binding.
                    result = proxy.reconcile(hub_url=hub_url(target_id, 'mainnet'), auth=auth, enabled=True)
                    require(device in result['live_public_sessions'], 'R04_TARGET_SLOT_NOT_REGISTERED')
                else:
                    controller.configure({'enabled':True}, read_settings(state)['revision'])
                    controller.reconcile()
                slot = proxy.sessions[device]
                accepted = slot.accepted
                owner = accepted.get('hub_id')
                require(slot.is_alive and accepted.get('account_id') == org_account and bool(accepted.get('connection_id'))
                        and accepted.get('cluster_id') == hub['cluster_id'] and owner in MEMBERS[args.network]
                        and cap in (accepted.get('market') or {}).get('capabilities', []), 'PUBLIC_SLOT_MISMATCH')
                if cross:
                    require(owner == target_id, 'R04_WRONG_WORKER_HUB')
                return {'owner_hub': owner, 'connection_id': accepted['connection_id']}
            # Register cleanup before opening an upstream slot. Never infer
            # durable retirement merely from the disappearance of a socket.
            def withdraw():
                if not cross:
                    controller.configure({'enabled':False}, read_settings(state)['revision'])
                require(device in proxy.sessions, 'UPSTREAM_SLOT_CLEANUP_UNVERIFIED', 'BLOCKED')
                require(_wait(lambda: not proxy.sessions[device].has_active_work, seconds=15), 'WORK_STILL_ACTIVE', 'BLOCKED')
                require(proxy.disconnect_device(device, timeout=15) and not proxy.sessions, 'HUB_CLOSE_UNCONFIRMED')
            stack.callback(lambda: gate(report, 'worker_withdrawal', withdraw))
            needed(report, 'public_marketplace_registration', advertise)
            slot = proxy.sessions[device]
            owner = slot.accepted['hub_id']
            if not args.authorize_paid_work:
                return
            other = next((member for member in MEMBERS[args.network] if member != owner), owner)
            entry_client = reader(hub_url(other, args.network))
            identity(entry_client, profile, other)
            if cross:
                require((other, owner) == (entry_id, target_id), 'R04_WRONG_ROUTE', 'BLOCKED')
            # Re-read the actual entry Hub after marketplace ownership is known.
            # No second replenishment: a changed balance or hold fails closed.
            before = balance(entry_client, requester_auth['wallet_address'], requester_auth['multisession_key_id'])
            require(before['held_credit_wei'] == 0, 'REQUESTER_HAS_EXISTING_HOLDS', 'BLOCKED')
            require(before['available_credit_wei'] >= AMOUNT, 'REQUESTER_BALANCE_CHANGED_BEFORE_SUBMIT', 'BLOCKED')
            if cross:
                require(balance(target_client, requester_auth['wallet_address'], requester_auth['multisession_key_id']) == before,
                        'CROSS_HUB_BALANCE_MISMATCH_BEFORE_SUBMIT', 'BLOCKED')
            payload = {'request_id':rid, 'multisession_authorization':{'kind':'multisession_key',
                        'multisession_key_id':requester_auth['multisession_key_id']},
                       'work':{'model':model,'ring':'ring-2','capabilities':['chat.completions',cap],
                               'messages':[{'role':'user','content':prompt}], 'max_price':{'amount':PRICE,'unit':'compute_credit'}}}
            if cancelled:
                prior=getattr(args,'previous_cancellation_reconciliation',None)
                if prior:
                    require(before==prior['after'],'FA02_CANCELLATION_BALANCE_CHANGED_BEFORE_SUBMIT','BLOCKED')
                def checkpoint():
                    report['paid_submission_attempted']=True
                    report['paid_outcome']='SUBMISSION_UNCERTAIN'
                    save_report(report)
                def empty_claim():
                    result=client.request('POST',f'/api/hub/v1/workers/{org_account}/payout/claim',
                        {'multisession_authorization':auth,'idempotency_key':rid+'-cancelled-empty-claim'})
                    empty=result.get('claim') or {}
                    return (result.get('ok') is True and empty.get('worker_id')==org_account and
                            empty.get('status')=='empty' and empty.get('earning_ids')==[] and
                            str(empty.get('claimed_credit_wei'))=='0')
                def cancel():
                    report['execution_diagnostics']={'executor':executor.diagnostics()}
                    evidence=probe_cancelled_offer(slot,entry_client,payload=payload,owner=owner,cluster=hub['cluster_id'],
                        before=before,read_balance=lambda:balance(entry_client,requester_auth['wallet_address'],requester_auth['multisession_key_id']),
                        read_claim=empty_claim,execution_count=lambda:executor.calls,timeout=args.timeout,submit_checkpoint=checkpoint,
                        evidence_checkpoint=lambda value: cancellation_checkpoint(report,value))
                    report['paid_outcome']='OFFER_CANCELLED'
                    report['execution_diagnostics']={'executor':executor.diagnostics()}
                    return evidence
                try:
                    needed(report,'fa02_cancelled_offer',cancel)
                finally:
                    report['execution_diagnostics']={'executor':executor.diagnostics()}
                    save_report(report)
                return
            accepted = None
            started_bytes = adapter.bytes_forwarded
            def submit():
                nonlocal accepted
                executor.armed = True
                report['paid_submission_attempted'] = True
                report['paid_outcome'] = 'SUBMISSION_UNCERTAIN'
                save_report(report)
                # Exactly one initial POST. Never retry an ambiguous transport failure.
                accepted = entry_client.request('POST','/api/hub/v1/work/requests',payload)
                sid, _ = continuation(accepted, args.network, owner, rid)
                report['session_id'] = sid
                report['paid_outcome'] = 'ACCEPTED'
                require(accepted.get('cluster_id') == hub['cluster_id'], 'REQUEST_CLUSTER_MISMATCH')
                if cross:
                    verify_handoff(accepted, other, owner)
                return {'session_id':sid, 'entry_hub':other}
            needed(report, 'paid_request_accepted', submit)
            sid, path = continuation(accepted, args.network, owner, rid)
            owner_client = reader(hub_url(owner,args.network))
            needed(report, 'execution_owner', lambda: {'hub_id':identity(owner_client,profile,owner)['hub_id']})
            terminal = None
            def result_check():
                nonlocal terminal
                deadline = time.monotonic()+args.timeout
                while time.monotonic() < deadline:
                    row = owner_client.request('GET',path,bearer_token=accepted['continuation_token'])
                    require(row.get('session_id') == sid and row.get('request_id') == rid and row.get('hub_id') == owner,
                            'TERMINAL_IDENTITY_MISMATCH')
                    if row.get('status') in ('succeeded','failed','cancelled'):
                        terminal = row['accepted_session']; break
                    time.sleep(1)
                report['execution_diagnostics'] = {'executor': executor.diagnostics(),
                    'transport': worker.transport_diagnostics()}
                require(terminal is not None, 'PAID_TERMINAL_TIMEOUT', 'BLOCKED')
                report['paid_outcome'] = 'TERMINAL_' + terminal['status'].upper()
                report['execution_diagnostics'].update(terminal_diagnostics(terminal, executor))
                if terminal.get('status') != 'succeeded':
                    # Inspect the account while the original requester MSK is still valid.
                    try:
                        failed_after = balance(entry_client, requester_auth['wallet_address'], requester_auth['multisession_key_id'])
                        payout = terminal.get('payout') or {}
                        released = (failed_after == before and payout.get('hold_status') == 'released'
                                    and payout.get('payment_status') == 'released'
                                    and payout.get('settlement_status') == 'not_earned'
                                    and Decimal(str(payout.get('charged_credits'))) == 0
                                    and Decimal(str(payout.get('released_credits'))) * UNIT == AMOUNT)
                        report['failed_job_accounting'] = {'status': 'PASS' if released else 'UNVERIFIED',
                                                           'before': before, 'after': failed_after}
                    except Exception as exc:
                        report['failed_job_accounting'] = {'status': 'UNVERIFIED', 'error_class': type(exc).__name__}
                    if negative:
                        require(terminal.get('status') == 'failed' and executor.calls == 1
                                and executor.failure == {'stage':'deterministic_execution','error_class':'GateError',
                                                         'reason':'FA02_INTENTIONAL_EXECUTION_FAILURE'}
                                and report['failed_job_accounting']['status'] == 'PASS'
                                and adapter.bytes_forwarded > started_bytes, 'FA02_EXPECTED_FAILURE_NOT_PROVEN')
                        require(not payout.get('charge_id') and not payout.get('worker_earning_id'), 'FA02_FAILURE_CREATED_ENTITLEMENT')
                        return {'terminal_status':'failed','intentional_failure':True,'hold_released':True,
                                'no_charge':True,'no_earning':True,'before':before,'after':failed_after}
                    raise GateError('PAID_EXECUTION_FAILED')
                require(not negative, 'FA02_INTENTIONAL_FAILURE_UNEXPECTEDLY_SUCCEEDED')
                response = ((terminal.get('worker_result') or {}).get('result') or {}).get('response') or {}
                require(executor.calls == 1 and executor.observed == {'request_id':rid,'session_id':sid,'model':model,'content':executor.expected}
                        and response.get('model') == model and str(response.get('content','')).strip() == executor.expected
                        and adapter.bytes_forwarded > started_bytes, 'WORKER_RESULT_CORRELATION_FAILED')
                if cross:
                    require(response.get('provider') == 'r03c-deterministic-test', 'R04_FIXTURE_PROVIDER_MISMATCH')
                    return {'test_model':model,'test_execution_calls':1,'result_verified':True,'ai_inference_performed':False}
                return {'model':model,'inference_calls':1,'result_verified':True}
            needed(report, 'fa02_failed_accounting' if negative else 'deterministic_paid_result' if cross else 'actual_model_result', result_check)
            if negative:
                def negative_replay():
                    duplicate = entry_client.request('POST','/api/hub/v1/work/requests',payload)
                    require(continuation(duplicate,args.network,owner,rid)[0] == sid and duplicate.get('idempotent') is True,
                            'FA02_FAILURE_REPLAY_SESSION_CHANGED')
                    require(balance(entry_client,requester_auth['wallet_address'],requester_auth['multisession_key_id']) == before
                            and executor.calls == 1, 'FA02_FAILURE_REPLAY_ACCOUNTING_CHANGED')
                    result = client.request('POST',f'/api/hub/v1/workers/{org_account}/payout/claim',
                        {'multisession_authorization':auth,'idempotency_key':rid+'-empty-claim'})
                    empty = result.get('claim') or {}
                    require(result.get('ok') is True and empty.get('worker_id') == org_account
                            and empty.get('status') == 'empty' and empty.get('earning_ids') == []
                            and str(empty.get('claimed_credit_wei')) == '0', 'FA02_FAILURE_EARNING_NOT_EMPTY')
                    return {'same_session':True,'balance_unchanged':True,'execution_count':1,'empty_claim':True}
                needed(report, 'fa02_failure_replay', negative_replay)
                return
            after = None
            def accounting():
                nonlocal after
                payout = terminal.get('payout') or {}
                require(payout.get('payment_status') == 'charged' and payout.get('settlement_status') == 'earned'
                        and payout.get('hold_status') == 'charged' and bool(payout.get('charge_id'))
                        and Decimal(str(payout.get('charged_credits'))) * UNIT == AMOUNT, 'TERMINAL_PAYOUT_MISMATCH')
                after = balance(entry_client, requester_auth['wallet_address'], requester_auth['multisession_key_id'])
                evidence = verify_charge(before, after)
                if cross:
                    require(balance(owner_client, requester_auth['wallet_address'], requester_auth['multisession_key_id']) == after,
                            'CROSS_HUB_CHARGE_MISMATCH')
                    evidence['both_hubs_agree'] = True
                    evidence['charge_id'] = payout['charge_id']
                report['paid_outcome'] = 'ACCOUNTED'
                return evidence
            needed(report, 'requester_charge_and_hold', accounting)
            def replay():
                duplicate = entry_client.request('POST','/api/hub/v1/work/requests',payload)
                require(continuation(duplicate,args.network,owner,rid)[0] == sid and duplicate.get('idempotent') is True,
                        'REPLAY_CREATED_NEW_SESSION')
                require(balance(entry_client,requester_auth['wallet_address'],requester_auth['multisession_key_id']) == after
                        and executor.calls == 1, 'REPLAY_CHANGED_ACCOUNTING')
                if cross:
                    require(duplicate.get('hub_id') == other and duplicate.get('cluster_id') == hub['cluster_id'],
                            'R04_REPLAY_ENTRY_HUB_MISMATCH')
                    duplicate = owner_client.request('POST','/api/hub/v1/work/requests',payload)
                    require(duplicate.get('hub_id') == owner and duplicate.get('cluster_id') == hub['cluster_id']
                            and continuation(duplicate,args.network,owner,rid)[0] == sid and duplicate.get('idempotent') is True,
                            'CROSS_HUB_REPLAY_CREATED_NEW_SESSION')
                    require(balance(owner_client,requester_auth['wallet_address'],requester_auth['multisession_key_id']) == after
                            and balance(entry_client,requester_auth['wallet_address'],requester_auth['multisession_key_id']) == after
                            and executor.calls == 1, 'CROSS_HUB_REPLAY_CHANGED_ACCOUNTING')
                    return {'same_session_on_both_hubs':True,'execution_count':1}
            needed(report, 'idempotent_replay', replay)
            def claim():
                eid = earning_id(org_account, wallet_account_id(requester_auth['wallet_address']), rid)
                claim_path = f'/api/hub/v1/workers/{org_account}/payout/claim'
                claim_body = {'multisession_authorization':auth,'earning_ids':[eid],'idempotency_key':rid+'-claim'}
                result = (owner_client if cross else client).request('POST',claim_path,claim_body)
                require(result.get('ok') is True, 'ORG_CLAIM_REFUSED')
                evidence = validate_claim(result.get('claim') or {}, org_account, eid)
                if cross:
                    require(result.get('hub_id') == owner and result.get('cluster_id') == hub['cluster_id'], 'R04_CLAIM_HUB_MISMATCH')
                    report['claimed_earning_checkpoint'] = evidence
                    save_report(report)
                    replay_claim = entry_client.request('POST',claim_path,claim_body)
                    require(replay_claim.get('ok') is True and replay_claim.get('hub_id') == other
                            and replay_claim.get('cluster_id') == hub['cluster_id']
                            and validate_claim(replay_claim.get('claim') or {},org_account,eid) == evidence,
                            'CROSS_HUB_CLAIM_REPLAY_MISMATCH')
                    duplicate = entry_client.request('POST',claim_path,{**claim_body,'idempotency_key':rid+'-duplicate-claim'})
                    empty = duplicate.get('claim') or {}
                    require(duplicate.get('ok') is True and duplicate.get('hub_id') == other
                            and duplicate.get('cluster_id') == hub['cluster_id']
                            and empty.get('worker_id') == org_account and empty.get('status') == 'empty'
                            and empty.get('earning_ids') == [] and str(empty.get('claimed_credit_wei')) == '0',
                            'CROSS_HUB_DUPLICATE_EARNING_CLAIM')
                    require(balance(entry_client,requester_auth['wallet_address'],requester_auth['multisession_key_id']) == after
                            and balance(owner_client,requester_auth['wallet_address'],requester_auth['multisession_key_id']) == after
                            and executor.calls == 1, 'CROSS_HUB_CLAIM_CHANGED_ACCOUNTING')
                    evidence.update(claim_hub=owner, replay_hub=other, duplicate_claim_zero=True, wallet_address=signer[0])
                report['paid_outcome'] = 'CLAIMED'
                return evidence
            needed(report, 'org_earning_claim', claim)
            if args.network == 'mainnet':
                def cross_hub():
                    require(other != owner, 'CROSS_HUB_NOT_OBSERVED')
                    return {'entry_hub':other,'execution_hub':owner, **({'handoff_verified':True,'both_hubs_accounting_verified':True,
                            'cross_hub_claim_replay_verified':True} if cross else {})}
                needed(report, 'cross_hub_execution', cross_hub)
    finally:
        if enrollment_approved and authority is not None:
            def revoke_device():
                authority.revoke_device(device, 'r03-owner')
                require(any(row['id']==device and row['status']=='revoked' for row in authority.devices()), 'WORKER_REVOCATION_UNVERIFIED')
            gate(report, 'disposable_worker_revocation', revoke_device)
        def revoke_all():
            # Attempt both independently even if one fails. If the issuing
            # response was lost before persistence, do not certify cleanup.
            known = auth or load_authorization(state)
            results = {}
            if requester_auth:
                try:
                    revoke(client,requester_auth['wallet_address'],requester.private_key,requester_auth['multisession_key_id'],hub)
                    results['requester'] = 'PASS'
                except Exception:
                    results['requester'] = 'FAIL'
            elif args.authorize_paid_work and report['checks']['requester_funding']['status'] != 'NOT_RUN':
                results['requester'] = 'UNVERIFIED'
            if known and signer:
                try:
                    revoke(client,signer[0],signer[1],known['multisession_key_id'],hub)
                    results['org'] = 'PASS'
                except Exception:
                    results['org'] = 'FAIL'
            else:
                results['org'] = 'UNVERIFIED'
            report['msk_cleanup'] = results
            require(all(v=='PASS' for v in results.values()), 'MSK_CLEANUP_UNVERIFIED', 'BLOCKED')
        gate(report, 'disposable_msk_revocation', revoke_all)
        gate(report, 'primary_seh_preserved', lambda: require(relay_observation(uri,'/readyz').get('slh_connected') is True,'PRIMARY_SEH_NOT_READY'))


def run(args):
    from main_computer.hub_networks import load_hub_network_registry
    from tools.slh_seh_lab.dual_employment import canonical_relay, Refused
    from tools.slh_seh_lab.org_msk_passthrough import resident
    from tools.mcel_worker_identity_live_acceptance import run as ui_run
    report = {'schema':'mcel.worker.employment.acceptance.v1','run_id':secrets.token_hex(12),
              'network':args.network,'status':'BLOCKED','scope':'deployed-hub-and-SEH-disposable-ORG-managed-worker',
              'checks':{k:{'status':'NOT_RUN'} for k in GATES}, 'paid_submission_attempted':False,
              'limitations':['Paid execution uses the production managed Worker transport, not the MCEL browser runtime.',
                  'Disposable ORG wallet receives earnings; resident ORG paid employment is not exercised.',
                  'Claim proves wallet-owned earnings; bridge payout and spendable settlement are R05.',
                  'Authorized Testnet Captain runs may replenish from the bounded reserve; no Mainnet reserve payout or earnings settlement.']}
    resident_lane = getattr(args, 'resident_org', False)
    cross = getattr(args, 'cross_hub', False)
    negative = getattr(args, 'fa02_failed_work', False)
    cancelled = getattr(args, 'fa02_cancelled_offer', False)
    if cancelled:
        if getattr(args,'previous_cancellation_reconciliation',None):
            report['previous_cancellation_reconciliation']=args.previous_cancellation_reconciliation
        report['scope']='deployed-testnet-preacceptance-offer-cancellation'
        report['checks']['fa02_cancelled_offer']={'status':'NOT_RUN'}
        report['limitations'].append('Supported preacceptance offer expiry only; no postacceptance requester-cancel API exercised or introduced.')
    if negative:
        report['scope'] = 'deployed-testnet-intentional-worker-failure'
        report['checks'].update({k:{'status':'NOT_RUN'} for k in ('fa02_failed_accounting','fa02_failure_replay')})
    if cross:
        report['scope'] = 'deployed-mainnet-cross-hub-deterministic-earnings'
        report['checks']['deterministic_paid_result'] = {'status':'NOT_RUN'}
        for name in ('local_model_available','actual_model_result'):
            report['checks'][name] = {'status':'NOT_RUN','reason':'DETERMINISTIC_EARNINGS_TEST_NO_AI_INFERENCE'}
        report['limitations'].append('Deterministic test result only; no AI inference. Disposable wallet remains bound to canonical Hub; upstream socket pinned to mainnetc-hub1.')
    if resident_lane:
        report['checks'].update({name:{'status':'NOT_RUN'} for name in ('resident_marketplace_activation','resident_marketplace_restoration','deterministic_paid_result')})
        for name in ('local_model_available','actual_model_result'):
            report['checks'][name] = {'status':'NOT_RUN','reason':'DETERMINISTIC_EARNINGS_TEST_NO_AI_INFERENCE'}
        report['execution_mode'] = 'deterministic_test_executor'
        report['scope'] = 'deployed-resident-ORG-SLH-primary-SEH-managed-worker'
        report['limitations'] = [
            'Resident Mainnet binding is preserved; only existing requester credits are used.',
            'One disposable Known Device; temporary marketplace enablement if disabled, restored by revision-checked writes. No wallet, MSK, requester policy, scheduler or tunnel changes.',
            'Temporary enablement is organization-wide; requires no other connected Workers. Run without concurrent Worker joins or policy edits. Hard interruption can prevent restoration.',
            'Deterministic test result only; AI inference is not exercised or certified.',
            'Earnings claim is not settlement; cross-Hub certification is separate.']
    profile = load_hub_network_registry().get(args.network)
    save_report(report)
    hub = relay = None
    def ui():
        value = ui_run()
        report['mcel_surface_observation'] = {k:value[k] for k in ('status','stage','errorClass','errorReason') if k in value}
        require(value.get('status') == 'PASS','MCEL_SURFACE_UNVERIFIED','BLOCKED')
        return {'scope':'canonical identity surface only'}
    def resident_check():
        value = resident()
        report['resident_preflight_observation'] = {k:value[k] for k in ('status','stage','error_code','missing','blockers') if k in value}
        require(value.get('status') == 'PASS_PREFLIGHT_ONLY','RESIDENT_ORG_UNVERIFIED','BLOCKED')
        return {'scope':'resident Mainnet read-only readiness'}
    def hub_check():
        nonlocal hub
        require(profile.hub_url == f'https://{args.network}-hub.greatlibrary.io', 'CANONICAL_PUBLIC_ROUTE_MISMATCH')
        hub = identity(reader(profile.hub_url),profile)
        for member in MEMBERS[args.network]:
            identity(reader(hub_url(member,args.network)),profile,member)
        return {'chain_id':profile.chain_id,'members':list(MEMBERS[args.network])}
    def seh():
        nonlocal relay
        observation = {}
        try:
            relay = canonical_relay(observation)
        except Refused as exc:
            raise GateError('DEPLOYED_SEH_PREREQUISITE_UNVERIFIED', 'BLOCKED') from exc
        finally:
            report['relay_preflight'] = observation.get('relay_preflight', {})
        return {'scope':'canonical relay and isolated channel capability'}
    outcomes = [gate(report,'canonical_mcel_surface',ui),gate(report,'resident_org_preflight',resident_check),
                gate(report,'public_hub_identity',hub_check),gate(report,'deployed_seh_preflight',seh)]
    if not resident_lane and not cross and not negative and not cancelled:
        outcomes.append(gate(report,'local_model_available',lambda:model_preflight(args.model)))
    if all(outcomes) and (args.authorize_worker_offer or args.authorize_paid_work):
        try:
            if resident_lane:
                from tools.slh_seh_lab.resident_paid_service import exercise
                exercise(args, report, profile, hub, relay[0])
            else:
                live_lane(args,report,profile,hub,relay)
        except GateError as exc:
            report['lane_error'] = {'status':exc.status,'reason':str(exc)}
        except Exception as exc:
            report['lane_error'] = {'status':'FAIL','error_class':type(exc).__name__}
    statuses = {row['status'] for row in report['checks'].values()}
    lane_error = (report.get('lane_error') or {}).get('status')
    if 'FAIL' in statuses or lane_error == 'FAIL': report['status'] = 'FAIL'
    elif 'BLOCKED' in statuses or lane_error == 'BLOCKED': report['status'] = 'BLOCKED'
    elif cancelled:
        report['status']='PASS_FA02_CANCELLED_OFFER_ONLY' if all(report['checks'][name]['status']=='PASS' for name in FA02_CANCEL_GATES) else 'BLOCKED'
    elif negative:
        report['status'] = 'PASS_FA02_FAILED_WORK_ONLY' if all(report['checks'][name]['status']=='PASS' for name in FA02_FAILURE_GATES) else 'BLOCKED'
    elif resident_lane:
        report['status'] = ('PASS_RESIDENT_EARNINGS_ONLY' if
            report['checks']['resident_org_paid_execution']['status']=='PASS' and
            all(report['checks'][name]['status']=='PASS' for name in
                ('deterministic_paid_result','requester_charge_and_hold','idempotent_replay','org_earning_claim',
                 'worker_withdrawal','disposable_worker_revocation','disposable_msk_revocation','primary_seh_preserved','resident_test_session_revoked','resident_marketplace_activation','resident_marketplace_restoration'))
            else 'BLOCKED')
    elif cross:
        report['status'] = 'PASS_CROSS_HUB_EARNINGS_ONLY' if all(report['checks'][name]['status']=='PASS' for name in
            ('org_wallet_and_msk','requester_funding','worker_enrollment','seh_worker_connection','public_marketplace_registration',
             'paid_request_accepted','execution_owner','deterministic_paid_result','requester_charge_and_hold','idempotent_replay',
             'org_earning_claim','cross_hub_execution','worker_withdrawal','disposable_worker_revocation','disposable_msk_revocation',
             'primary_seh_preserved')) else 'BLOCKED'
    elif args.authorize_paid_work and report['checks']['org_earning_claim']['status']=='PASS': report['status'] = 'PASS_MANAGED_LANE_ONLY'
    elif args.authorize_worker_offer: report['status'] = 'PASS_OFFER_ONLY'
    else: report['status'] = 'PASS_PREFLIGHT_ONLY'
    report['checks']['canonical_mcel_paid_execution']['reason'] = 'MANAGED_CLIENT_LANE_NOT_BROWSER_EXECUTION'
    if not resident_lane:
        report['checks']['resident_org_paid_execution']['reason'] = 'DISPOSABLE_ORG_ONLY'
    else:
        report['checks']['cross_hub_execution']['reason'] = 'SEPARATE_R04_CERTIFICATION'
    if args.network == 'testnet':
        report['checks']['cross_hub_execution']['reason'] = 'SINGLE_DEPLOYED_HUB'
    report['r03_complete'] = False
    save_report(report)
    return report


def parse(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--network',required=True,choices=tuple(MEMBERS))
    p.add_argument('--model',default='gemma4:26b-a4b-it-q4_K_M')
    p.add_argument('--authorize-worker-offer',action='store_true',help='Authorize disposable ORG MSK/enrollment and temporary public offer; no spending')
    p.add_argument('--authorize-paid-work',action='store_true',help='Authorize one 0.05-credit job and claim; Testnet Captain runs also authorize one bounded reserve replenishment if needed (no earnings settlement)')
    p.add_argument('--requester-officer',help='Mother officer wallet; paid Testnet defaults to O0 (Captain); use exclusively during test')
    p.add_argument('--timeout',type=int,default=120)
    p.add_argument('--model-timeout',type=int,default=90,help='Ollama HTTP timeout in seconds')
    p.add_argument('--cross-hub',action='store_true',help='R04: one authorized Mainnet paid deterministic job entering mainneta-hub1, executed on mainnetc-hub1; existing credits only')
    p.add_argument('--resident-org',action='store_true',help='Verify resident Mainnet ORG earnings with a deterministic non-AI executor via primary SEH, with one disposable Known Device and existing funded requester; with --authorize-paid-work permits temporary marketplace enablement and restoration if disabled')
    p.add_argument('--restore-resident-marketplace', metavar='RUN_ID', help='Recover an exact failed resident marketplace transition; no paid work or funding')
    p.add_argument('--resident-transport-probe-only',action='store_true',help='Compare pinned local and primary SEH Worker TLS; no enrollment or spending')
    p.add_argument('--settlement-preflight', nargs=2, metavar=('RESIDENT_RUN_ID', 'CROSS_HUB_RUN_ID'),
                   help='R05: read-only intake of existing Mainnet earnings and native balance baseline; no settlement mutation')
    p.add_argument('--settle-earnings', nargs=2, metavar=('RESIDENT_RUN_ID','CROSS_HUB_RUN_ID'),
                   help='R05: current officer-authenticated claim/chain preflight; with --authorize-mainnet-settlement pay the two existing claims')
    p.add_argument('--authorize-mainnet-settlement',action='store_true',help='Authorize native reserve payout for the two exact --settle-earnings claims, with Captain/Beta governance')
    p.add_argument('--model-probe-only',action='store_true',help='Local real inference only; no Hub, enrollment or paid work')
    p.add_argument('--fa02-failed-work',action='store_true',help='Testnet only: intentional deterministic Worker failure, no AI inference; bounded existing auto-funding')
    p.add_argument('--fa02-cancelled-offer',action='store_true',help='Testnet only: expire one unacknowledged disposable offer; no inference')
    args = p.parse_args(argv)
    if args.fa02_failed_work and args.fa02_cancelled_offer: p.error('FA02 failure and cancellation lanes are separate')
    if (args.fa02_failed_work or args.fa02_cancelled_offer) and (args.network != 'testnet' or not args.authorize_paid_work or args.authorize_worker_offer or args.cross_hub or args.resident_org or args.model_probe_only or args.resident_transport_probe_only or args.restore_resident_marketplace or args.settle_earnings or args.settlement_preflight):
        p.error('FA02 negative lanes require --network testnet --authorize-paid-work without other lanes')
    if args.authorize_mainnet_settlement and not args.settle_earnings:
        p.error('--authorize-mainnet-settlement requires --settle-earnings')
    if args.settle_earnings and (args.network != 'mainnet' or args.authorize_paid_work or args.authorize_worker_offer
            or args.resident_org or args.cross_hub or args.model_probe_only or args.resident_transport_probe_only
            or args.restore_resident_marketplace or args.requester_officer or args.settlement_preflight):
        p.error('--settle-earnings requires --network mainnet without employment or other probe flags')
    if args.settlement_preflight and (args.network != 'mainnet' or args.authorize_paid_work
            or args.authorize_worker_offer or args.resident_org or args.cross_hub or args.model_probe_only
            or args.resident_transport_probe_only or args.restore_resident_marketplace or args.requester_officer):
        p.error('--settlement-preflight requires --network mainnet and no employment or other probe flags')
    if args.cross_hub and (args.network != 'mainnet' or not args.authorize_paid_work or args.resident_org
            or args.authorize_worker_offer or args.model_probe_only or args.resident_transport_probe_only or args.restore_resident_marketplace):
        p.error('--cross-hub requires --network mainnet --authorize-paid-work without other lanes')
    if args.resident_transport_probe_only and (args.network != 'mainnet' or args.resident_org or args.authorize_paid_work or args.authorize_worker_offer or args.model_probe_only or args.restore_resident_marketplace):
        p.error('--resident-transport-probe-only requires --network mainnet without employment or other probe flags')
    if args.restore_resident_marketplace and (args.network != 'mainnet' or args.resident_org or args.authorize_paid_work or args.authorize_worker_offer or args.model_probe_only):
        p.error('--restore-resident-marketplace requires --network mainnet without employment flags')
    if args.resident_org and (args.network != 'mainnet' or not args.authorize_paid_work or args.model_probe_only or args.authorize_worker_offer):
        p.error('--resident-org requires --network mainnet --authorize-paid-work only')
    if args.model_probe_only and (args.authorize_paid_work or args.authorize_worker_offer):
        p.error('--model-probe-only cannot authorize employment')
    if not 1 <= args.model_timeout <= 300: p.error('--model-timeout must be 1..300 seconds')
    if args.authorize_paid_work and not args.requester_officer:
        if args.network == 'testnet' or args.resident_org or args.cross_hub:
            args.requester_officer = 'o0'
        else:
            p.error('Mainnet --authorize-paid-work requires --requester-officer')
    if not 1 <= args.timeout <= 300: p.error('--timeout must be 1..300 seconds')
    return args


def main(argv=None):
    args = parse(argv)
    if args.settle_earnings:
        from tools.worker_earnings_settlement import run as settle_earnings
        report = settle_earnings(args.settle_earnings,execute=args.authorize_mainnet_settlement,timeout=args.timeout)
    elif args.settlement_preflight:
        from tools.worker_settlement_preflight import run as settlement_preflight
        report = settlement_preflight(args.settlement_preflight)
    elif args.resident_transport_probe_only:
        from tools.slh_seh_lab.resident_transport_probe import run as transport_probe
        report = transport_probe()
    elif args.restore_resident_marketplace:
        from tools.slh_seh_lab.resident_paid_service import recover_run
        report = recover_run(args.restore_resident_marketplace)
    else:
        report = model_probe(args) if args.model_probe_only else run(args)
    path = save_report(report)
    print('R03',report['status'],'report='+str(path),flush=True)
    return 0 if report['status'].startswith('PASS_') else 2


if __name__ == '__main__':
    raise SystemExit(main())
