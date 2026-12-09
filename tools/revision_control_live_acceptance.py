"""Development checkout HTTPS revision acceptance. Default read-only, explicit fixture writes.
Retains disposable fixture evidence; never modifies incumbent repositories.
"""
from __future__ import annotations
import argparse, http.client, json, os, socket, ssl, time, uuid, subprocess
from pathlib import Path
from urllib.parse import urlencode
from main_computer.auth_bootstrap import proof_file_path
from main_computer.gateway_domains import base_state
from main_computer.revision_service.group_runtime import atomic_json
from tools.mcel_functional_auth import ORIGIN, proof_signature
from urllib.parse import urlsplit
ROOT=Path(__file__).resolve().parents[1]
API='/api/revision'


def require(ok,code,**evidence):
    if not ok:raise RuntimeError(json.dumps({'code':code,**evidence},default=str))


# The established development origin is fixed. No deployment registry, installer
# context, mode selection, alternate ports, or fallback discovery is consulted.
HOST = urlsplit(ORIGIN).hostname
PORT = urlsplit(ORIGIN).port
BACKEND = 8765
AUTH = '/api/auth/bootstrap/'
IDENTITY = API + '/runtime-identity'


def same_root(observed, expected):
    return (isinstance(observed, str) and Path(observed).is_absolute()
            and os.path.normcase(os.path.normpath(observed)) == os.path.normcase(str(expected.resolve())))


def managed_tree(root):
    return (any(part.casefold()=='.main-computer-tools' for part in root.parts)
            or any((root/name).exists() for name in ('main-computer-install.json', 'runtime/main-computer-install.json')))


def verify_checkout(root):
    require(root.is_dir() and (root/'main_computer').is_dir(), 'DEVELOPMENT_CHECKOUT_REQUIRED', expected=str(root))
    require(not managed_tree(root), 'MANAGED_INSTALLATION_REFUSED', root=str(root))
    require(same_root(str(Path.cwd()), root), 'WORKING_ROOT_MISMATCH', expected=str(root), observed=str(Path.cwd()))


class DevelopmentEndpoint:
    """TLS pinned to the primary development authority, on loopback only."""
    def __init__(self):
        state = base_state()
        self.cert = state/'tls-cert-localhost.pem'
        self.proof = proof_file_path(state)
        require(self.cert.is_file() and self.proof.is_file(), 'DEVELOPMENT_AUTH_FILES_MISSING', certificate=str(self.cert), proof=str(self.proof))
        self.context = ssl.create_default_context(cafile=str(self.cert))

    def req(self, path, *, method='GET', body=None, cookie=None):
        parsed = urlsplit(path)
        require(path.startswith('/') and not path.startswith('//') and not parsed.scheme and not parsed.netloc and not parsed.fragment, 'INVALID_LOCAL_REQUEST_PATH')
        class LocalTLS(http.client.HTTPSConnection):
            def connect(self):
                raw = socket.create_connection(('127.0.0.1', PORT), timeout=self.timeout)
                try:
                    self.sock = self._context.wrap_socket(raw, server_hostname=HOST)
                except BaseException:
                    raw.close()
                    raise
        conn = LocalTLS(HOST, PORT, context=self.context, timeout=getattr(self,'request_timeout',90))
        headers = {'Host': f'{HOST}:{PORT}'}
        if cookie: headers['Cookie'] = cookie
        if body is not None: headers.update({'Origin': ORIGIN, 'Content-Type': 'application/json'})
        try:
            conn.request(method, path, body=json.dumps(body).encode() if body is not None else None, headers=headers)
            response = conn.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            conn.close()

    def login(self):
        status, _, raw = self.req(AUTH+'challenge')
        require(status == 200, 'DEVELOPMENT_CHALLENGE_UNAVAILABLE', status=status)
        status, headers, raw = self.req(AUTH+'verify', method='POST', body=proof_signature(self.proof, json.loads(raw)))
        require(status == 200 and json.loads(raw).get('authenticated') is True and 'Set-Cookie' in headers, 'DEVELOPMENT_LOGIN_FAILED', status=status)
        return headers['Set-Cookie'].split(';', 1)[0]

    def revoke(self, cookie):
        status, _, _ = self.req(AUTH+'logout', method='POST', body={}, cookie=cookie)
        require(status == 200, 'SESSION_LOGOUT_FAILED', status=status)
        status, _, raw = self.req(AUTH+'session', cookie=cookie)
        require(status == 200 and json.loads(raw).get('authenticated') is False, 'SESSION_REVOCATION_FAILED', status=status)

    def direct_denied(self, path):
        conn = http.client.HTTPConnection('127.0.0.1', BACKEND, timeout=10)
        try:
            conn.request('GET', path)
            return conn.getresponse().status in (401, 403)
        finally:
            conn.close()


def verify_runtime(ep, cookie, root, expected_pid=None):
    status, _, raw = ep.req(IDENTITY, cookie=cookie)
    require(status == 200, 'DEVELOPMENT_IDENTITY_UNAVAILABLE', status=status,
            action='Restart the development Viewport from the patched checkout; no installed instance is selected.')
    value = json.loads(raw)
    require(isinstance(value, dict) and value.get('ok') is True and value.get('schema') == 'revctrl.development-runtime.v1', 'DEVELOPMENT_IDENTITY_INVALID')
    for field in ('source_root', 'runtime_root'):
        require(same_root(value.get(field), root), 'SOURCE_ROOT_MISMATCH', field=field, expected=str(root), observed=value.get(field))
    pid = value.get('pid')
    require(type(pid) is int and pid > 0, 'DEVELOPMENT_PROCESS_ID_INVALID')
    require(expected_pid is None or pid == expected_pid, 'DEVELOPMENT_PROCESS_CHANGED', expected=expected_pid, observed=pid)
    return value


def require_scheduler(call,report,pid,*,startup_timeout=60):
    # A newly started thread can report starting while its first observation is
    # in progress. Never wait on a blocked, stale or unconfigured runtime.
    deadline=time.monotonic()+startup_timeout
    while True:
        scheduler=report['scheduler'];status=scheduler.get('status',{})
        if not (scheduler.get('configured') and status.get('state')=='starting' and status.get('pid')==pid and time.monotonic()<deadline):break
        time.sleep(.25);report['scheduler']=call('GET',API+'/group-scheduler')
    require(scheduler.get('configured') and status.get('state')=='running' and status.get('pid')==pid,
            'LIVE_GROUP_SCHEDULER_REQUIRED',expected_pid=pid,observed=scheduler)


def fixture(ep,call,args,report):
    """Cleanup is attempted on success and failure, including a lost create response."""
    try:
        _fixture(ep,call,args,report)
    finally:
        import sys
        failed=sys.exc_info()[0] is not None
        errors=[];pid=report.get('fixture_project_id');gid=report.get('fixture_group_id')
        if pid and report.get('fixture_grant_requested'):
            try:
                result=call('POST',API+'/repositories/'+pid+'/live-fixture/revoke',{'confirm':True})
                require(result.get('authorization_revoked') is True,'FIXTURE_REVOCATION_UNVERIFIED',observed=result)
                report['fixture_authorization_cleanup']=result
            except Exception as e:errors.append({'stage':'revoke','error':str(e)[:4000],'action':'No new writes after the recorded lease expiration; inspect original project and retained remote before retrying.'})
        if gid:
            try:
                g=call('GET',API+'/revision-groups/'+gid)['group']
                if not g['paused'] and not g['archived']:
                    g=call('POST',API+'/revision-groups/'+gid+'/pause',{'expected_version':g['version'],'paused':True})['group']
                require(g['paused'] or g['archived'],'FIXTURE_GROUP_PAUSE_UNVERIFIED')
                report['fixture_group_cleanup']='paused' if g['paused'] else 'archived'
            except Exception as e:errors.append({'stage':'pause_group','error':str(e)[:4000]})
        if errors:
            report['fixture_cleanup_errors']=errors
            report['checks']['fixture_cleanup']='FAIL'
            if not failed:require(False,'FIXTURE_CLEANUP_FAILED',errors=errors)
        elif pid:report['checks']['fixture_cleanup']='PASS'


def _fixture(ep,call,args,report):
    root=Path(args.fixture_root).resolve();require(root.is_dir() and root!=ROOT and root not in ROOT.parents and ROOT not in root.parents and not managed_tree(root),'DISPOSABLE_ROOT_REQUIRED')
    if getattr(args,'auto_gitea',False):
        preflight=call('GET',API+'/live-fixture-capabilities')
        require(preflight.get('account',{}).get('login')=='local' and preflight.get('grant_mode')=='exact-project-private-initial-main','LIVE_FIXTURE_AUTHORITY_UNAVAILABLE',observed=preflight)
        report['gitea_fixture_preflight']=preflight
    run='revctrl-fixture-'+uuid.uuid4().hex[:12];repo=root/run;repo.mkdir();report['fixture_repository']=str(repo)
    def git(*a):
        r=subprocess.run(['git','-C',str(repo),*a],capture_output=True,check=False,text=True)
        require(r.returncode==0,'FIXTURE_GIT_FAILED',arguments=a,exit_status=r.returncode,stderr=r.stderr);return r.stdout.strip()
    git('init','--template=','--initial-branch=main');git('config','user.name','REVCTRL acceptance');git('config','user.email','fixture@example.invalid');git('config','core.autocrlf','false')
    p=call('POST',API+'/projects',{'path':str(repo),'name':run})['project'];pid=p['id'];report['fixture_project_id']=pid
    path='new:'+uuid.uuid4().hex;source='created/'+path[4:]+'.json';report['fixture_document']=path
    body={'path':path,'expected_token':'','html':'<p>REVCTRL development acceptance '+run+'</p>','layout':{'layout':{'mode':'preset','preset':'letter','custom':None,'margins':{'top':96,'right':96,'bottom':96,'left':96}},'view':{'mode':'paged','zoom':1,'showPageBreaks':True}},'metadata':{'name':run}}
    saved=call('POST','/api/applications/docs/candidate-draft/write',body)
    g=call('POST',API+'/revision-groups',{'project_id':pid,'expected_version':p['version'],'name':run,'members':[{'kind':'document','source':source,'path':'document.json'}]})['group'];gid=g['id'];report['fixture_group_id']=gid
    publication=None
    if getattr(args,'auto_gitea',False):
        report['fixture_grant_requested']=True
        report['fixture_remote_expected']='local/'+run
        grant=call('POST',API+'/repositories/'+pid+'/live-fixture',{'expected_version':p['version'],'confirm':True})
        report['fixture_grant']=grant
        binding=grant['binding'];remote=grant['repository']
        require(remote.get('private') is True and remote.get('empty') is True and remote.get('full_name')=='local/'+run and type(remote.get('id')) is int,'EMPTY_PRIVATE_GITEA_FIXTURE_REQUIRED',observed=remote)
        policy=call('GET',API+'/repositories/'+pid+'/publication-policy')['policy']
        publication={'target':binding['target'],'binding_version':binding['version'],'policy_version':policy['version'],'branch':'main'}
    elif args.gitea_target:
        # The backend's approved target list is authoritative; refuse anything
        # not specifically a disposable Gitea fixture owned by incumbent account.
        b=call('GET',API+'/repositories/'+pid+'/remote-binding');target=next((t for t in b['targets'] if t['alias']==args.gitea_target),None)
        require(target and target.get('kind')=='gitea' and target.get('owner')=='local' and target.get('repo','').startswith('revctrl-fixture-'),'DISPOSABLE_GITEA_TARGET_REQUIRED',target=target)
        binding=call('POST',API+'/repositories/'+pid+'/remote-binding',{'target':args.gitea_target,'expected_version':p['version'],'expected_binding_version':0})['binding']
        # Require a new, empty, private target. No modification of existing history.
        remote=call('GET',API+'/repositories/'+pid+'/remote-repository')['repository'];require(remote and remote.get('private') is True and remote.get('empty') is True,'EMPTY_PRIVATE_GITEA_FIXTURE_REQUIRED',observed=remote)
        policy=call('GET',API+'/repositories/'+pid+'/publication-policy')['policy']
        publication={'target':args.gitea_target,'binding_version':binding['version'],'policy_version':policy['version'],'branch':'main'}
    g=call('POST',API+'/revision-groups/'+gid+'/policy',{'expected_version':g['version'],'policy':{'commit':'on_save','quiet_seconds':0,'max_delay_seconds':0,'publication':publication}})['group']
    deadline=time.monotonic()+args.timeout;last=None
    while time.monotonic()<deadline:
        jobs=call('GET',API+'/revision-groups/'+gid+'/jobs')['jobs'];last=jobs[0] if jobs else None
        if last and last['state']=='blocked':require(False,'GROUP_JOB_BLOCKED',job=last)
        if last and last['state']=='succeeded':break
        time.sleep(2)
    require(last and last['state']=='succeeded' and last.get('commit_revision'),'SCHEDULER_JOB_TIMEOUT',job=last,scheduler=call('GET',API+'/group-scheduler'))
    report['fixture_job']=last;head=git('rev-parse','HEAD');require(head==last['commit_revision'],'LOCAL_COMMIT_MISMATCH',expected=last['commit_revision'],observed=head)
    q=urlencode({'kind':'document','path':path});ctx=call('GET',API+'/editor-revisions?'+q);require(ctx['history'] and ctx['history'][0]['sha256']==saved['token'] and ctx['history'][0]['revision']==head,'EDITOR_HISTORY_MISMATCH',observed=ctx)
    report['checks']['scheduler_editor_group']='PASS'
    if publication:
        require(last.get('publication_operation_id'),'GITEA_PUBLICATION_RECEIPT_MISSING',job=last)
        op=call('GET',API+'/operations/'+last['publication_operation_id'])['operation'];receipt=op.get('receipt') or {};require(op['state']=='succeeded' and receipt.get('verified') is True and receipt.get('new_oid')==head,'GITEA_PUBLICATION_UNVERIFIED',operation=op)
        observed=call('GET',API+'/repositories/'+pid+'/remote-status?branch=main')
        require(observed.get('remote_oid')==head and observed.get('local_oid')==head and observed.get('target')==publication['target'],'GITEA_READBACK_MISMATCH',expected=head,observed=observed)
        report['fixture_remote_readback']=observed
        if getattr(args,'auto_gitea',False):
            remote=call('GET',API+'/repositories/'+pid+'/remote-repository')['repository']
            require(remote.get('id')==report['fixture_grant']['repository']['id']==receipt.get('remote_repository_id') and remote.get('private') is True,'GITEA_REPOSITORY_IDENTITY_MISMATCH',observed=remote)
        report['checks']['live_gitea_publication']='PASS'
    else:report['checks']['live_gitea_publication']='NOT_REQUESTED'


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--fixture-root');p.add_argument('--gitea-target',help='Optional explicitly configured legacy fixture target');p.add_argument('--local-only',action='store_true',help='Skip Gitea provisioning and publication');p.add_argument('--confirm-fixture-writes',action='store_true');p.add_argument('--require-retired',action='store_true');p.add_argument('--timeout',type=int,default=240);a=p.parse_args(argv)
    report={'tranche':'REVCTRL-04','status':'FAIL','checks':{},'scope':'development-checkout','origin':ORIGIN,'expected_root':str(ROOT),'report':str(ROOT/'runtime/reports/revision-control/REVCTRL-04-live.json')};cookie=None;ep=None;report_allowed=False
    try:
        verify_checkout(ROOT)
        report_allowed=True
        require(bool(a.fixture_root)==a.confirm_fixture_writes and (not (a.gitea_target or a.local_only) or a.fixture_root) and not (a.local_only and a.gitea_target),'EXPLICIT_FIXTURE_APPROVAL_REQUIRED')
        require(1<=a.timeout<=600,'INVALID_FIXTURE_TIMEOUT',maximum=600)
        a.auto_gitea=bool(a.fixture_root and not a.local_only and not a.gitea_target)
        ep=DevelopmentEndpoint()
        cookie=ep.login()
        identity=verify_runtime(ep,cookie,ROOT)
        report['runtime_identity']=identity;report['checks']['development_root']='PASS'
        for path in (IDENTITY, API+'/version'):
            status,_,_=ep.req(path);require(status in (401,403),'ANONYMOUS_REVISION_ACCEPTED',path=path,observed=status)
            require(ep.direct_denied(path),'DIRECT_BACKEND_REVISION_ACCEPTED',path=path)
        report['checks']['signed_https_admission']='PASS'
        def call(method,path,body=None):
            if method != 'GET':verify_runtime(ep,cookie,ROOT,identity['pid'])
            code,_,raw=ep.req(path,method=method,body=body,cookie=cookie)
            try:v=json.loads(raw)
            except ValueError:raise RuntimeError(f'NON_JSON {method} {path} HTTP {code}')
            require(200<=code<300 and v.get('ok') is True,'HTTP_REQUEST_FAILED',method=method,path=path,status=code,response=v);return v
        v=call('GET',API+'/version');require(v['namespace']==API,'REVISION_NAMESPACE_MISMATCH',observed=v)
        code,_,raw=ep.req('/applications/revision-control?mcel-shell-child=1',cookie=cookie);require(code==200 and b'McelRevisionControlBootstrap' in raw,'NATIVE_ROUTE_NOT_AVAILABLE',status=code)
        report['checks']['native_route']='PASS';report['checks']['gitea_health']=call('GET',API+'/gitea');report['scheduler']=call('GET',API+'/group-scheduler')
        if a.require_retired:
            for method,path,body in [('GET','/applications/git-tools',None),('POST','/api/applications/git/status',{})]:
                verify_runtime(ep,cookie,ROOT,identity['pid'])
                code,_,raw=ep.req(path,method=method,body=body,cookie=cookie)
                require(code==410 and json.loads(raw).get('code')=='GIT_TOOLS_RETIRED','LEGACY_ROUTE_STILL_ADMITTED',path=path,status=code)
            code,_,raw=ep.req('/applications',cookie=cookie);require(code==200,'LAUNCHER_UNAVAILABLE',status=code)
            from html.parser import HTMLParser
            class Launcher(HTMLParser):
                def __init__(self):super().__init__();self.apps=[]
                def handle_starttag(self,tag,attrs):
                    d=dict(attrs)
                    if tag=='a' and 'data-shell-launch' in d:self.apps.append(d['data-shell-launch'])
            launcher=Launcher();launcher.feed(raw.decode('utf-8'));require('git-tools' not in launcher.apps and 'revision-control' in launcher.apps,'LEGACY_LAUNCHER_STILL_PRESENT',apps=launcher.apps)
            report['checks']['legacy_retirement']='PASS'

        if a.fixture_root:
            require_scheduler(call,report,identity['pid'])
            verify_runtime(ep,cookie,ROOT,identity['pid'])
            fixture(ep,call,a,report)
        else:report['checks']['scheduler_editor_group']='NOT_REQUESTED';report['checks']['live_gitea_publication']='NOT_REQUESTED'
        verify_runtime(ep,cookie,ROOT,identity['pid'])
        report['status']='PASS' if report['checks'].get('scheduler_editor_group')=='PASS' and report['checks'].get('live_gitea_publication')=='PASS' and report['checks'].get('fixture_cleanup')=='PASS' else 'PASS_PARTIAL'
    except Exception as e:report['error']=str(e)[:20000];report['error_type']=type(e).__name__
    finally:
        if cookie and ep:
            try:ep.revoke(cookie);report['checks']['session_revocation']='PASS'
            except Exception as e:report['checks']['session_revocation']='FAIL';report['status']='FAIL';report['revocation_error']=str(e)
        if report_allowed:atomic_json(Path(report['report']),report)
        else:report['report']=None
        print(json.dumps(report,indent=2))
    return 0 if report['status']!='FAIL' else 2
if __name__=='__main__':raise SystemExit(main())
