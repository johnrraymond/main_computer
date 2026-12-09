"""Live MAIN02B acceptance via signed Revision Control HTTPS only.
No commit/push. Explicit temporary lock-cycle consent; restore by version CAS.
"""
from __future__ import annotations
import argparse, json, time, uuid, re
from main_computer.revision_publication_diagnostics import traces
from pathlib import Path
from tools.revision_control_live_acceptance import (ROOT, API, DevelopmentEndpoint,
    verify_checkout, verify_runtime, same_root, require)
from main_computer.revision_service.group_runtime import atomic_json

class Refused(RuntimeError):
    def __init__(self, code, status, message=None):
        self.code=code; self.status=status
        # Preserve the bounded repository-admission reason, not arbitrary
        # server text (which may contain transport or credential details).
        reasons={reason+' is not supported for remote operations.' for reason in (
            'Separate common Git directory', 'Alternate Git object store', 'Shallow Git history')}
        detail=(' — '+message) if code=='UNSUPPORTED_REPOSITORY' and isinstance(message,str) and message in reasons else ''
        super().__init__(f'{code} (HTTP {status}){detail}')

def exercise(call, report, root, *, confirm_lock_cycle, remote="origin"):
    checks=report['checks']
    project=call('GET',API+'/projects')['main_project']
    require(project and project['is_main_computer'] and same_root(project['path'],root), 'MAIN_CHECKOUT_MISMATCH')
    pid=project['id']; path=API+'/repositories/'+pid
    def observe():
        x=call('GET',path+'/remotes')
        require(x['project']['id']==pid and same_root(x['project']['path'],root),'CHECKOUT_CHANGED')
        return x
    def payload(x):
        candidates=[r for r in x['remotes'] if r['name']==remote and r['preflight_supported']]
        require(len(candidates)==1 and len(candidates[0]['push'])==1 and x['head']['head_state']=='attached','CONFIGURED_REMOTE_NOT_SUPPORTED',remote=remote,remotes=[{'name':r['name'],'blocker':r.get('preflight_blocker')} for r in x['remotes']])
        return dict(remote=remote,destination=candidates[0]['push'][0]['destination'],branch=x['head']['branch'],revision=x['head']['head_oid'],expected_version=x['project']['version'])
    def plan(x):
        return call('POST',API+'/intents',dict(kind='publish_revision',project_id=pid,**payload(x)))['plan']
    def denied(fn,code):
        try:fn()
        except Refused as e:
            require(e.code==code,'UNEXPECTED_REFUSAL',expected=code,actual=e.code)
        else:require(False,'EXPECTED_REFUSAL_MISSING',expected=code)
    initial=observe(); before=payload(initial); original=initial['project']; current=original
    require(not original['archived'] and (initial['configured_origin_push_enabled'] if remote=='origin' else True),'CONFIGURED_PUBLICATION_UNAVAILABLE')
    report['repository']={'id':pid,'path':original['path'],'origin' if remote=='origin' else 'local_gitea':before['destination'],'branch':before['branch'],'revision':before['revision'],'upstream':initial['upstream'],'initial_locked':original['locked']}
    checks['discovery']='PASS'
    pre=call('POST',path+'/publication-preflight',before)['preflight'];report['preflight']=pre
    require(pre['state']==('PASS_ORIGIN_PUSH_DRY_RUN' if remote=='origin' else 'PASS_GITEA_PUSH_DRY_RUN') and pre['passed'] is True and pre['remote_refs_mutated'] is False,'PUBLICATION_PREFLIGHT_FAILED')
    checks['authentication']='PASS'
    require(confirm_lock_cycle,'EXPLICIT_LOCK_CYCLE_REQUIRED')
    def transition(locked):
        nonlocal current
        latest=observe()['project']
        require(latest['version']==current['version'] and latest['locked']==current['locked'],'CONCURRENT_LOCK_CHANGE')
        if current['locked']==locked:return
        prior=current
        current=call('POST',API+'/projects/'+pid+('/lock' if locked else '/unlock'),{'expected_version':prior['version']})['project']
        require(current['id']==pid and current['locked']==locked and current['version']==prior['version']+1,'LOCK_TRANSITION_UNVERIFIED')
    try:
        transition(True); denied(lambda:plan(observe()),'WRITE_SCOPE_DENIED');checks['locked_publication_refusal']='PASS'
        transition(False); x=observe(); after=payload(x)
        require(all(after[k]==before[k] for k in ('remote','destination','branch','revision')),'REVISION_OR_DESTINATION_CHANGED')
        try: p=plan(x)
        except Refused as e:
            if e.code=='ALREADY_PUBLISHED':
                checks['publication_plan']='NO_OUTGOING_REVISION';checks['revision_control_scanner']='RETIRED';checks['approval_refusal']='NOT_EXERCISED';return 'PASS_NO_OUTGOING'
            raise
        evidence=p['evidence']
        report['plan']={'id':p['id'],'digest':p['digest'],'revision':evidence['new_oid'],'old_oid':evidence['old_oid'],'content_inspection':evidence['content_inspection'],'outgoing_commits':len(evidence['outgoing_commits'])}
        require(p['project_id']==pid and p['expected_version']==current['version'] and p['remote']==remote and p['destination']==before['destination'] and evidence['new_oid']==before['revision'],'PLAN_IDENTITY_MISMATCH')
        if remote=='local-gitea':
            require(evidence['remote_repository_id']==pre['remote_repository_id'] and evidence['gitea_account']==pre['gitea_account'] and type(pre['private']) is bool and evidence['remote_private'] is pre['private'],'GITEA_IDENTITY_CHANGED')
            report['plan']['remote_repository_id']=evidence['remote_repository_id']
            report['plan']['remote_private']=evidence['remote_private']
        checks['publication_plan']='PASS'
        denied(lambda:call('POST',API+'/plans/'+p['id']+'/execute',{'digest':p['digest'],'idempotency_key':uuid.uuid4().hex,'confirm':False}),'APPROVAL_REQUIRED');checks['approval_refusal']='PASS'
        require(evidence['publication_contract']=='incumbent-security-v1' and evidence['content_inspection']=='not_performed_by_revision_control' and 'security' not in evidence,'RETIRED_SCANNER_CONTRACT_MISMATCH');checks['revision_control_scanner']='RETIRED'
        return 'PASS_PLAN_ONLY'
    finally:
        # Never override a concurrent registry modification. A lost transition
        # response is reported as an unverified restore, not silently retried.
        transition(original['locked']); final=observe()
        require(final['project']['version']==current['version'] and final['project']['locked']==original['locked'],'LOCK_RESTORE_UNVERIFIED')
        checks['original_lock_restored']='PASS'
        require(all(payload(final)[k]==before[k] for k in ('remote','destination','branch','revision')) and final['upstream']==initial['upstream'],'CHECKOUT_CHANGED_DURING_ACCEPTANCE')
        checks['checkout_unchanged']='PASS'

def main(argv=None, *, remote="origin", tranche="REVCTRL-MAIN02B1"):
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--confirm-lock-cycle',action='store_true',help='Permit temporary lock/unlock transitions; no commit or push.')
    parser.add_argument('--scan-timeout',type=int,default=900,help='Legacy option name: maximum seconds to await publication planning (no push).')
    args=parser.parse_args(argv)
    if not 90<=args.scan_timeout<=3600:parser.error('--scan-timeout must be between 90 and 3600 seconds')
    report={'tranche':tranche,'status':'FAIL','checks':{},'push_requested':False,'actual_push_verified':False}; ep=cookie=None; allowed=False
    path=ROOT/'runtime/reports/revision-control'/(tranche+'-'+uuid.uuid4().hex+'.json');report['report']=str(path)
    try:
        verify_checkout(ROOT);allowed=True;ep=DevelopmentEndpoint();cookie=ep.login();identity=verify_runtime(ep,cookie,ROOT);report['runtime_identity']=identity
        def call(method,path,body=None):
            if method!='GET':verify_runtime(ep,cookie,ROOT,identity['pid'])
            ep.request_timeout=args.scan_timeout if method=='POST' and path==API+'/intents' else 90
            is_plan=method=='POST' and path==API+'/intents'
            started=time.time(); clock=time.monotonic(); entry=None
            if is_plan:
                entry={'started_at':started,'expected_version':body['expected_version'],'client_timeout_seconds':ep.request_timeout}
                report.setdefault('planning_diagnostics',[]).append(entry)
            try:
                status,headers,raw=ep.req(path,method=method,body=body,cookie=cookie);v=json.loads(raw)
                if entry is not None:
                    entry['http_status']=status
                    h={k.lower():v for k,v in headers.items()}
                    g=h.get('x-mc-revision-gateway','')
                    if re.fullmatch(r'v1;phase=(request_preparation|backend_send|backend_response_headers|backend_response_body|client_response);reason=(timeout|connection_refused|remote_disconnected|connection_reset|http_protocol_error|os_error);elapsed_ms=\d+;timeout_s=\d+(?:\.\d+)?',g):
                        entry['gateway_failure']=g
                    timing=h.get('server-timing','')
                    if re.fullmatch(r'auth;dur=\d+\.\d+, upstream;dur=\d+\.\d+, body;dur=\d+\.\d+, gateway;dur=\d+\.\d+',timing):entry['gateway_timing']=timing
                    code=v.get('code',v.get('error'))
                    if isinstance(code,str) and re.fullmatch('[A-Z_]{1,80}',code):entry['response_code']=code
                    if status==502 and 'gateway_failure' not in entry:entry['gateway_diagnostic_status']='NO_GATEWAY_FAILURE_HEADER'
                code=v.get('code',v.get('error'))
                if not isinstance(code,str) or not re.fullmatch('[A-Z_]{1,80}',code):code='REQUEST_FAILED'
                if not (200<=status<300 and v.get('ok') is True):raise Refused(code,status,v.get('message'))
                return v
            except Exception as exc:
                if entry is not None:entry['client_exception_type']=type(exc).__name__
                raise
            finally:
                if entry is not None:
                    entry['client_elapsed_seconds']=round(time.monotonic()-clock,3)
                    entry['backend_traces']=traces(ROOT/'runtime/revision-service',body,started)
                    if not entry['backend_traces']:entry['trace_status']='NOT_OBSERVED'
        report['status']=exercise(call,report,ROOT,confirm_lock_cycle=args.confirm_lock_cycle,remote=remote);verify_runtime(ep,cookie,ROOT,identity['pid'])
    except Exception as e:report['status']='FAIL';report['error']=str(e)[:1000];report['error_type']=type(e).__name__
    finally:
        if cookie and ep:
            try:ep.revoke(cookie);report['checks']['session_revocation']='PASS'
            except Exception:report['checks']['session_revocation']='FAIL';report['status']='FAIL'
        if allowed:atomic_json(path,report)
        else:report['report']=None
        print(json.dumps(report,indent=2))
    return 2 if report['status']=='FAIL' else 0
if __name__=='__main__':raise SystemExit(main())
