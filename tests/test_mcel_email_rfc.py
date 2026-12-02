from pathlib import Path
import json
import subprocess
import pytest
from main_computer import mcel_email_rfc as r
from tools import mcel_email_rfc_functional as h
from email.message import EmailMessage

T=r.Target('example.test','mail.example.test')
A='a@example.test'; B='b@example.test'; C='c@example.test'

@pytest.mark.parametrize('domain,host',[('x','mail.example.test'),('example.test','http://mail.example.test'),('example.test','mail.example.test;id'),('Example.test','mail.example.test')])
def test_invalid_targets(domain,host):
    with pytest.raises(r.RFCError):r.Target(domain,host)

@pytest.mark.parametrize('mail',['a@wrong.test','a@example.test\n','a;id@example.test','a|b@example.test'])
def test_exact_domain_and_address(mail):
    with pytest.raises(r.RFCError):T.enrollment(mail,'password')

@pytest.mark.parametrize('mode,port',[('tls',465),('starttls',587)])
def test_enrollment_mapping(mode,port):
    fields=r.g.enrollment_fields(r.Target(T.domain,T.host,smtp_port=port,smtp_mode=mode).enrollment(A,'pw'))
    assert fields['provider']=='imap' and fields['smtp_tls_mode']==mode and fields['smtp_port']==port
    assert fields['imap_host']==T.host and fields['username']==A

def test_password_hash_known_vector():
    expected='$6$rounds=5000$saltstring$adDbXsJjcDlq2662QPgd.tkSOVmnG9Tt3oXl4HR60SusC3AGjirnDenVZp3DGwLwqy6iYKCzannhaX9DR72nN1'
    # Check against a separate openssl implementation when available; the
    # standard default-rounds representation omits the rounds=5000 prefix.
    import shutil
    if shutil.which('openssl'):
        result=subprocess.check_output(['openssl','passwd','-6','-salt','saltstring','password'],text=True).strip()
        expected=result.replace('$6$','$6$rounds=5000$',1)
    else:
        # Static independent vector generated with OpenSSL SHA512-CRYPT.
        expected='$6$rounds=5000$saltstring$adDbXsJjcDlq2662QPgd.tkSOVmnG9Tt3oXl4HR60SusC3AGjirnDenVZp3DGwLwqy6iYKCzannhaX9DR72nN1'
    assert r.password_hash('password','saltstring',5000)=='{SHA512-CRYPT}'+expected

@pytest.mark.parametrize('local',[True,False])
def test_compose_identity_tls_and_bootstrap(local,tmp_path):
    spec=r.compose(T,'mc-rfc-123',local=local,cert_dir=tmp_path,initial_email=A,initial_hash=r.password_hash('secret-original'))
    svc=spec['services']['mailserver']; assert svc['image']==r.IMAGE and svc['labels'][r.LABEL]=='mc-rfc-123'
    assert svc['environment']['PERMIT_DOCKER']=='none' and svc['environment']['SPOOF_PROTECTION']=='1'
    assert svc['environment']['SSL_TYPE']==('manual' if local else 'letsencrypt')
    assert all(x.startswith('127.0.0.1:') for x in svc['ports']) if local else '25:25' in svc['ports']
    assert 'secret-original' not in json.dumps(spec) and '$$6$$' in json.dumps(spec)
    assert spec['services']['mailserver']['depends_on']['bootstrap']['condition']=='service_completed_successfully'
    assert all(x['labels'][r.LABEL]=='mc-rfc-123' for x in spec['volumes'].values())

@pytest.mark.parametrize('url',['http://example.test','https://user:pw@example.test','https://example.test/path','https://example.test?token=x'])
def test_coolify_rejects_unsafe_url(url):
    with pytest.raises(r.RFCError):r.Coolify(url,'x'*20,'server-123')

def test_coolify_probes_permission_and_response(monkeypatch):
    c=r.Coolify('https://example.test','x'*20,'server-123')
    import shlex
    monkeypatch.setattr(c,'request',lambda m,p,b:{'exit_code':0,'output':shlex.split(b['command'])[-1]})
    c.probe()
    monkeypatch.setattr(c,'request',lambda *a:{'exit_code':1,'output':'bad'})
    with pytest.raises(r.RFCError):c.probe()
    monkeypatch.setattr(c,'request',lambda *a:{'output':'unverified'})
    with pytest.raises(r.RFCError):c.probe()

def test_remote_deploy_journals_before_start_and_refuses_occupied_ports():
    class C:
        server='server-123'
        busy=False
        def probe(self):pass
        def services(self):return []
        def terminal(self,argv):return 'LISTEN' if self.busy else ''
        def request(self,method,path,body=None):
            calls.append((method,path));return {'uuid':'resource-123'}
    calls=[];c=C()
    assert r.remote_deploy(c,T,'mc-rfc-123','project-123','environment-123',A,'pw',lambda rid:calls.append(('journal',rid)))=='resource-123'
    assert calls==[('POST','/services'),('journal','resource-123'),('POST','/services/resource-123/start')]
    c.busy=True;calls.clear()
    with pytest.raises(r.RFCError,match='PORTS_ALREADY'):r.remote_deploy(c,T,'mc-rfc-123','project-123','environment-123',A,'pw',lambda rid:None)
    assert not calls

@pytest.mark.skipif(__import__('os').name=='nt',reason='Linux DMS shell mutation fixture')
def test_actual_shell_admin_reset_preserves_other_identity_and_fields(tmp_path):
    p=tmp_path/'postfix-accounts.cf'; p.write_text(A+'|oldA|extra\n'+B+'|oldB\n');p.chmod(0o600)
    def execute(argv):
        argv=list(argv);argv[2]=argv[2].replace('/tmp/docker-mailserver',str(tmp_path))
        return subprocess.check_output(argv,text=True)
    admin=r.MailAdmin(T,execute); assert admin.identities()=={A,B}
    admin.reset(A,'newA');lines=p.read_text().splitlines();assert lines[0].endswith('|extra') and 'oldA' not in lines[0] and lines[1]==B+'|oldB'
    admin.add(C,'newC');assert admin.identities()=={A,B,C}
    with pytest.raises(r.RFCError):admin.add(A,'bad')
    with pytest.raises(r.RFCError):admin.reset('x@example.test','bad')
    with pytest.raises(r.RFCError):admin.reset('a@else.test','bad')
    assert p.stat().st_mode&0o777==0o600

def test_authority_withdrawn_and_restore(tmp_path,monkeypatch):
    marker='mc-rfc-123'; path=tmp_path/'registry.json'; entry={'domain':T.domain,'host':T.host,'state':'connected','marker':marker,'resource':'resource-123','url':'https://example.test','server':'server-123','token':'x'*20}; servers={marker:entry}
    monkeypatch.setattr(r,'registry',lambda *_:(path,servers)); monkeypatch.setattr(r,'save_registry',lambda *_:None)
    monkeypatch.setattr(r,'bind_remote',lambda *_:object())
    with pytest.raises(r.RFCError):r.operation(tmp_path,{'action':'rfc-managed-forget-authority','server_id':marker,'confirmation':'wrong'},'owner')
    r.operation(tmp_path,{'action':'rfc-managed-forget-authority','server_id':marker,'confirmation':marker},'owner')
    assert 'token' not in entry
    with pytest.raises(r.RFCError,match='AUTHORITY_REQUIRED'):r.operation(tmp_path,{'action':'rfc-managed-identities','server_id':marker},'owner')
    r.operation(tmp_path,{'action':'rfc-managed-restore-authority','server_id':marker,'password':'y'*20},'owner')
    assert entry['token']=='y'*20
    assert 'token' not in json.dumps(r.operation(tmp_path,{'action':'rfc-managed-list'},'owner'))

def test_reset_requires_exact_confirmation_and_refuses_enrolled(tmp_path,monkeypatch):
    marker='mc-rfc-123';entry={'domain':T.domain,'host':T.host,'marker':marker,'resource':'resource-123','url':'https://example.test','server':'server-123','token':'x'*20};servers={marker:entry};changes=[]
    class Admin:
        target=T
        def change(self,*args):changes.append(args)
    monkeypatch.setattr(r,'registry',lambda *_:(tmp_path/'registry.json',servers));monkeypatch.setattr(r,'save_registry',lambda *_:None);monkeypatch.setattr(r,'bind_remote',lambda *_:Admin())
    payload={'action':'rfc-managed-reset','server_id':marker,'email':A,'confirmation':B}
    monkeypatch.setattr(r.g,'operation',lambda *_a,**_k:{'senders':{}})
    with pytest.raises(r.RFCError,match='CONFIRMATION'):r.operation(tmp_path,payload,'owner')
    payload['confirmation']=A
    monkeypatch.setattr(r.g,'operation',lambda *_a,**_k:{'senders':{'existing':{'email':A}}})
    with pytest.raises(r.RFCError,match='ENROLLMENT_UPDATE'):r.operation(tmp_path,payload,'owner')
    assert not changes
    def operation(root,payload,**kwargs):
        if payload['action']=='status':return {'senders':{}}
        raise r.RFCError('TEST_ENROLLMENT_FAILED')
    monkeypatch.setattr(r.g,'operation',operation)
    with pytest.raises(r.RFCError,match='TEST_ENROLLMENT_FAILED'):r.operation(tmp_path,payload,'owner')
    assert len(changes)==1 and entry['pending']['email']==A
    with pytest.raises(r.RFCError,match='PENDING'):r.operation(tmp_path,payload,'owner')
    assert len(changes)==1

@pytest.mark.parametrize('change',[None,'subject','recipient','body'])
def test_cleanup_matches_only_exact_test_messages(change):
    tag='a'*24;msg=EmailMessage();msg['From']=A;msg['To']=B;msg['Subject']='MCEL functional '+tag;msg.set_content('MCEL disposable '+tag+' forward')
    if change=='subject':msg.replace_header('Subject','Unrelated '+tag)
    if change=='recipient':msg.replace_header('To',C)
    if change=='body':msg.set_content('Unrelated '+tag)
    assert h.run_message(msg,tag,[A,B]) is (change is None)

def test_certificate_has_constrained_ca_and_host(tmp_path):
    from cryptography import x509
    from cryptography.x509.oid import ExtensionOID
    h.certificate(tmp_path,T.host)
    ca=x509.load_pem_x509_certificate((tmp_path/'ca.crt').read_bytes());leaf=x509.load_pem_x509_certificate((tmp_path/'cert.pem').read_bytes())
    assert ca.extensions.get_extension_for_oid(ExtensionOID.NAME_CONSTRAINTS).critical
    assert T.host in leaf.extensions.get_extension_for_oid(ExtensionOID.SUBJECT_ALTERNATIVE_NAME).value.get_values_for_type(x509.DNSName)

def test_cleanup_never_passes_when_provider_fails(tmp_path,monkeypatch):
    class Journal:
        data={'suite':'docker'}
        def set(self,**kw):self.data.update(kw)
    class Adapter:
        def cleanup(self):raise r.RFCError('FIXTURE_CLEANUP_FAILED')
    monkeypatch.setattr(h,'remove_accounts',lambda *_:None)
    monkeypatch.setattr(h.g,'recover_published_endpoint',lambda *_:'HEALTHY')
    j=Journal();report=h.Report(tmp_path,'docker');h.cleanup(tmp_path,report,j,Adapter(),None,{})
    assert not j.data['cleanup_verified'] and report.finish()==1

def test_semantic_app_compiles():
    from main_computer.mcel_email_application import compile_email_application
    ir,comp=compile_email_application(); assert 'rfc-managed-reset' in json.dumps(ir)


def test_enrollment_response_keeps_only_safe_evidence():
    from types import SimpleNamespace
    payload=T.enrollment(A,'SECRET')
    response=SimpleNamespace(url='https://mc.test/api/applications/email',status=503,
        request=SimpleNamespace(method='POST',post_data_json=payload),
        json=lambda:{'ok':False,'error':'GOFER_PROVIDER_CONNECTION_REFUSED','secret':'SECRET'})
    assert h.enrollment_response(response,payload)=={'http':503,'payload_matches':True,'ok':False,'error':'GOFER_PROVIDER_CONNECTION_REFUSED'}
    response.request.post_data_json={**payload,'smtp_port':'465'}
    response.json=lambda:{'ok':False,'error':'SECRET'}
    assert h.enrollment_response(response,payload)=={'http':503,'payload_matches':False,'ok':False,'error':'OTHER_BACKEND_ERROR'}
    response.request.post_data_json={**payload,'email':B}
    assert h.enrollment_response(response,payload) is None


def test_enrollment_preflight_only_tests_connection_and_sanitizes(monkeypatch):
    calls=[]
    class Client:
        def page(self,path):calls.append(path)
        def call(self,path,method,**kwargs):
            calls.append((path,method));return 200,{'X-Gofer-Connection-Test':'failed'},b'IMAP connection: x509: certificate signed by unknown authority SECRET'
    monkeypatch.setattr(h,'client',lambda root:Client())
    got=h.enrollment_preflight_diagnostic(None,T.enrollment(A,'SECRET'))
    assert got['verdict']=='failed' and set(got['categories'])=={'TLS_TRUST','TLS_OTHER','IMAP'}
    assert calls==['/settings/accounts',('/api/accounts/test','POST')]
    assert 'SECRET' not in json.dumps(got)


class PrivateJournal:
    def __init__(self):
        tag='a'*24
        self.data={'suite':'docker','tag':tag,'marker':'mc-rfc-'+tag,'host':'mail.rfc-'+tag+'.test'}
    def set(self,**kw):
        # Model persisted journal without retaining live mutable references.
        self.data.update(json.loads(json.dumps(kw)))


class PrivateSecurityClient:
    def __init__(self):
        self.records={'unrelated':('smtp','other.test',465)}
        self.serial=0;self.deleted=[];self.calls=[];self.forms=None
        self.refuse_delete=False
    def call(self,path,method='GET',form=None,**kw):
        self.calls.append((path,method))
        if path==h._SECURITY and method=='GET':
            raw='<form method="post" action="'+h._PRIVATE+'"><input type="hidden" name="csrf_token" value="secret"></form>'
            for key,(proto,host,port) in self.records.items():
                raw+=f'<tr><td>Private address {proto} {host}:{port}</td><td><form method="post" action="{h._SECURITY}/mail/exceptions/{key}/delete"><input type="hidden" name="csrf_token" value="secret"></form></td></tr>'
            return 200,{},raw.encode()
        if path==h._PRIVATE and method=='POST':
            assert form['acknowledge']=='yes'
            self.serial+=1;self.records['run'+str(self.serial)]=(form['protocol'],form['host'],form['port'])
        else:
            key=path.split('/')[-2];assert key in self.records and key!='unrelated'
            assert form['csrf_token']=='secret'
            if not self.refuse_delete:del self.records[key];self.deleted.append(key)
        return 303,{'Location':h._SECURITY+'?mail_notice=ok'},b''


def test_native_private_target_approval_and_exact_cleanup():
    j=PrivateJournal();c=PrivateSecurityClient()
    h.approve_private_targets(c,j)
    assert set(c.records.values())=={('smtp','other.test',465),*((p,j.data['host'],n) for p,n in [('imap',993),('smtp',465),('smtp',587)])}
    assert len(j.data['private_grants'])==3 and 'secret' not in json.dumps(j.data)
    h.revoke_private_targets(c,j)
    assert c.deleted==['run3','run2','run1'] and set(c.records)=={'unrelated'}
    assert j.data['private_grants']==[]


@pytest.mark.parametrize('field,value',[('suite','coolify'),('host','other.test'),('marker','wrong')])
def test_native_private_target_foreign_scope_refused(field,value):
    j=PrivateJournal();c=PrivateSecurityClient();j.data[field]=value
    with pytest.raises(Exception,match='NOT_RUN_OWNED'):h.approve_private_targets(c,j)
    assert not c.calls


def test_native_private_cleanup_recovers_write_before_journal_ack():
    j=PrivateJournal();c=PrivateSecurityClient()
    before=h.private_removals(h.security_forms(c))
    j.set(private_grants=[{'protocol':'imap','port':993,'before':sorted(before)}])
    c.records['committed']=('imap',j.data['host'],993)
    h.revoke_private_targets(c,j)
    assert c.deleted==['committed'] and j.data['private_grants']==[]


def test_native_private_cleanup_refuses_unverified_deletion():
    j=PrivateJournal();c=PrivateSecurityClient();h.approve_private_targets(c,j)
    c.refuse_delete=True
    with pytest.raises(Exception,match='REVOCATION_NOT_VERIFIED'):h.revoke_private_targets(c,j)
    assert len(j.data['private_grants'])==3 and 'unrelated' in c.records


def test_native_private_cleanup_never_removes_changed_target():
    j=PrivateJournal();c=PrivateSecurityClient();h.approve_private_targets(c,j)
    c.records['run3']=('smtp','not-owned.test',587)
    with pytest.raises(Exception,match='NOT_RUN_OWNED'):h.revoke_private_targets(c,j)
    assert not c.deleted


@pytest.mark.parametrize('location',['https://evil.test/settings/security?mail_notice=ok','/settings/security?mail_error=bad','/settings/security?other=ok'])
def test_native_private_write_requires_same_origin_confirmation(location):
    with pytest.raises(Exception,match='WRITE_UNVERIFIED'):h.verify_security_redirect(303,{'Location':location})


def test_missing_private_target_form_does_not_attempt_step_up():
    class Restricted(PrivateSecurityClient):
        def call(self,path,method='GET',**kwargs):
            self.calls.append((path,method))
            return 200,{},b'<form action="/settings/security/step-up" method="post"></form>'
    c=Restricted();j=PrivateJournal()
    with pytest.raises(Exception,match='PRIVATE_APPROVAL_UNAVAILABLE'):
        h.approve_private_targets(c,j)
    assert c.calls==[(h._SECURITY,'GET')] and 'private_grants' not in j.data


@pytest.mark.parametrize('frames',[
    [({},False),({'new-id':A},False),({'new-id':A},True)],
    [({},True),({'new-id':A},True)],
    [({'new-id':A},True)],
])
def test_enrollment_projection_waits_for_independent_ui_witness(monkeypatch,frames):
    from types import SimpleNamespace
    ticks=[0.0]; index=[0]; facts={}
    monkeypatch.setattr(h.time,'monotonic',lambda:ticks[0])
    class UI:
        @property
        def inventory(self):return frames[index[0]][0]
        def nav(self,key):
            assert key=='account:new-id'
            return SimpleNamespace(is_visible=lambda:frames[index[0]][1])
        @property
        def page(self):return SimpleNamespace(wait_for_timeout=self.wait)
        def wait(self,ms):
            ticks[0]+=ms/1000;index[0]=min(index[0]+1,len(frames)-1)
    assert h.wait_enrollment_projection(UI(),A,'new-id',evidence=facts)=='new-id'
    assert index[0]==len(frames)-1
    assert facts=={'ui_exact_match_count':1,'ui_expected_id_observed':True,'ui_expected_nav_visible':True}


@pytest.mark.parametrize('inventory,visible,code',[
    ({},True,'RFC_NATIVE_ACCOUNT_PROJECTION_TIMEOUT'),
    ({'new-id':A},False,'RFC_NATIVE_ACCOUNT_PROJECTION_TIMEOUT'),
    ({'wrong-id':A},True,'RFC_NATIVE_ACCOUNT_PROJECTION_ID_MISMATCH'),
    ({'new-id':A,'wrong-id':A},True,'RFC_NATIVE_ACCOUNT_PROJECTION_AMBIGUOUS'),
])
def test_enrollment_projection_does_not_certify_incomplete_or_wrong_inventory(monkeypatch,inventory,visible,code):
    from types import SimpleNamespace
    ticks=[0.0]; facts={}
    monkeypatch.setattr(h.time,'monotonic',lambda:ticks[0])
    def wait(ms):ticks[0]+=ms/1000
    ui=SimpleNamespace(inventory=inventory,nav=lambda key:SimpleNamespace(is_visible=lambda:visible),page=SimpleNamespace(wait_for_timeout=wait))
    with pytest.raises(RuntimeError,match=code):h.wait_enrollment_projection(ui,A,'new-id',timeout=.5,evidence=facts)
    assert facts['ui_exact_match_count']==len(inventory)

@pytest.mark.parametrize('kind,expected', [('verified','VERIFIED'),('missing','ABSENT'),('wrong','AMBIGUOUS_OR_MISMATCH'),('duplicate','AMBIGUOUS_OR_MISMATCH'),('unavailable','UNAVAILABLE')])
def test_forward_failure_witness_is_exact_and_read_only(tmp_path,kind,expected):
    tag='a'*24
    report=h.Report(tmp_path,'docker',tag)
    report.confirmed('forward')
    report.check('automatic-forward-delivery-and-hydration','FAIL',error='AUTOMATIC_ORIGINAL_HYDRATION_NOT_OBSERVED')
    msg=EmailMessage();msg['From']=A;msg['To']=B;msg['Subject']='MCEL functional '+tag
    msg.set_content('wrong' if kind=='wrong' else 'MCEL disposable '+tag+' forward')
    row=('inbox',b'INBOX',b'1',msg,False)
    class W:
        def matches(self,email,pw,observed_tag,*,subject):
            assert (email,pw,observed_tag,subject)==(B,'secret',tag,'MCEL functional '+tag)
            if kind=='unavailable':raise OSError('secret')
            return [] if kind=='missing' else ([row,row] if kind=='duplicate' else [row])
    h.record_forward_delivery_on_failure(report,W(),{B:'secret'},A,B)
    assert report.data['forward_delivery_failure_witness']['status']==expected
    assert report.data['checks']['automatic-forward-delivery-and-hydration']['status']=='FAIL'
    assert 'secret' not in report.path.read_text()

def test_no_forward_witness_before_ack(tmp_path):
    report=h.Report(tmp_path,'docker','b'*24)
    h.record_forward_delivery_on_failure(report,None,{},A,B)
    assert 'forward_delivery_failure_witness' not in report.data


@pytest.mark.parametrize('cli_requested,gofer_requested,cli_authorized',[(False,False,False),(False,False,True),(True,False,True),(False,True,False),(True,True,True)])
def test_rfc_persistence_restarts_only_when_requested(tmp_path,monkeypatch,cli_requested,gofer_requested,cli_authorized):
    from types import SimpleNamespace
    from contextlib import nullcontext
    from tools import mcel_email_gofer_functional as f
    events=[]
    monkeypatch.setattr(h,'native',lambda *a:(events.append('browser') or nullcontext()))
    monkeypatch.setattr(h,'client',lambda *a:None)
    monkeypatch.setattr(f,'local_observation',lambda *a:{'match':True})
    monkeypatch.setattr(h,'restart_cli',lambda *a:events.append('cli'))
    monkeypatch.setattr(h,'restart_gofer',lambda *a:events.append('gofer'))
    args=SimpleNamespace(test_cli_restart_persistence=cli_requested,test_gofer_restart_persistence=gofer_requested,authorize_cli_restart=cli_authorized,authorize_gofer_restart=True,timeout=10)
    report=h.Report(tmp_path,'docker');h.persistence_checks(args,tmp_path,report,None,{},[('a',A,None),('b',B,None)],[A,B])
    assert events==['browser']+(['cli','browser'] if cli_requested else [])+(['gofer','browser'] if gofer_requested else [])
    assert report.finish()==0
    assert report.data['coverage_limits']['rfc-cli-restart-persistence']==('PASS_TESTED_FIXTURE' if cli_requested else 'NOT_REQUESTED')
    assert report.data['coverage_limits']['rfc-gofer-restart-persistence']==('PASS_TESTED_FIXTURE' if gofer_requested else 'NOT_REQUESTED')


def test_rfc_persistence_cli_request_without_authority_refused_before_restart(tmp_path,monkeypatch):
    with pytest.raises(SystemExit) as exc:
        h.main(['--suite','docker','--authorize-disposable-writes','--authorize-gofer-restart','--test-cli-restart-persistence'])
    assert exc.value.code==2


def test_rfc_main_default_does_not_require_cli_restart_authority(tmp_path,monkeypatch):
    from contextlib import nullcontext
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(h.g,'private_state',lambda root:root/'state.json')
    monkeypatch.setattr(h,'_private_folder',lambda path:path)
    monkeypatch.setattr(h.g,'_auth_lock',lambda *a:nullcontext())
    def run(args,*_):
        assert not args.authorize_cli_restart and not args.test_cli_restart_persistence and not args.test_gofer_restart_persistence
        return 0
    monkeypatch.setattr(h,'run',run)
    assert h.main(['--suite','docker','--authorize-disposable-writes','--authorize-gofer-restart'])==0


@pytest.mark.parametrize('recovery', ['HEALTHY', 'TRANSIENT_RECOVERED', 'RESTARTED'])
def test_rfc_preflight_calls_recovery_before_owner_auth(tmp_path, monkeypatch, recovery):
    events=[]; record=object(); owner=object()
    monkeypatch.setattr(h.g,'local_store_mode',lambda root:events.append('cutover') or True)
    monkeypatch.setattr(h.g,'recover_published_endpoint',lambda root:events.append('recovery') or recovery)
    monkeypatch.setattr(h.g,'state',lambda root:(None,record))
    monkeypatch.setattr(h,'gofer_witness',lambda root:events.append('health'))
    monkeypatch.setattr(h,'client',lambda root:events.append('owner') or owner)
    monkeypatch.setattr(h,'restart_cli',lambda *a:pytest.fail('unexpected CLI restart'))
    report=h.Report(tmp_path,'docker')
    assert h.preflight(tmp_path,report)==(record,owner)
    assert events==['cutover','recovery','health','owner']
    assert report.data['gofer_preflight_recovery']==recovery
    assert report.finish()==0


def test_rfc_preflight_missing_recovery_dependency_is_explicit(tmp_path, monkeypatch):
    monkeypatch.setattr(h.g,'local_store_mode',lambda root:True)
    monkeypatch.delattr(h.g,'recover_published_endpoint')
    monkeypatch.setattr(h,'client',lambda root:pytest.fail('unexpected auth'))
    report=h.Report(tmp_path,'docker')
    with pytest.raises(Exception,match='RFC_GOFER_RECOVERY_PATCH_REQUIRED'):
        h.run(None,tmp_path,report)
    assert report.data['checks']['rfc-preflight-published-endpoint']['error']=='RFC_GOFER_RECOVERY_PATCH_REQUIRED'
    assert not report.data['mutations']
    assert report.finish()==1


@pytest.mark.parametrize('step,expected', [('recovery','published-endpoint'),('health','container-health'),('owner','owner-session')])
def test_rfc_preflight_reports_exact_failing_phase(tmp_path,monkeypatch,step,expected):
    def fail(*a):raise AttributeError('not printed: secret value')
    monkeypatch.setattr(h.g,'local_store_mode',lambda root:True)
    monkeypatch.setattr(h.g,'recover_published_endpoint',fail if step=='recovery' else lambda root:'HEALTHY')
    monkeypatch.setattr(h.g,'state',lambda root:(None,{}))
    monkeypatch.setattr(h,'gofer_witness',fail if step=='health' else lambda root:None)
    monkeypatch.setattr(h,'client',fail if step=='owner' else lambda root:object())
    report=h.Report(tmp_path,'docker')
    with pytest.raises(AttributeError):h.preflight(tmp_path,report)
    assert report.data['checks']['rfc-preflight-'+expected]['error']=='AttributeError'
    assert 'secret value' not in report.path.read_text()
    assert report.finish()==1


@pytest.mark.parametrize('committed',[False,True])
def test_private_write_reconciles_with_one_fresh_session(monkeypatch,committed):
    from contextlib import contextmanager
    j=PrivateJournal()
    class Intermittent(PrivateSecurityClient):
        def __init__(self):
            super().__init__(); self.post_ports=[]; self.failed_once=False
        def call(self,path,method='GET',form=None,**kw):
            if path==h._PRIVATE and method=='POST':
                assert kw['page']==h._SECURITY
                self.post_ports.append(form['port'])
                if form['port']==465 and not self.failed_once:
                    self.failed_once=True
                    if committed:super().call(path,method,form,**kw)
                    return 303,{'Location':h._SECURITY+'?verify=1'},b'private secret'
            return super().call(path,method,form,**kw)
    c=Intermittent(); sessions=[]
    @contextmanager
    def fresh(root):
        sessions.append('new');yield c
    monkeypatch.setattr(h.g,'fresh_private_target_admin',fresh)
    class Report:
        data={}
        def save(self):pass
    report=Report()
    h.approve_private_targets_fresh(None,j,report)
    assert len(sessions)==2
    assert c.post_ports==([993,465,587] if committed else [993,465,465,587])
    assert len(j.data['private_grants'])==3
    assert len(c.records)==4 and 'secret' not in json.dumps(report.data)
    assert any(x['verification'] for x in report.data['gofer_private_target_writes'])
    h.revoke_private_targets(c,j)
    assert set(c.records)=={'unrelated'}


@pytest.mark.parametrize('status,location',[(429,''),(500,''),(303,'https://foreign.test/settings/security?mail_notice=ok')])
def test_private_write_never_retries_rate_limit_server_error_or_foreign_redirect(monkeypatch,status,location):
    from contextlib import contextmanager
    class Refused(PrivateSecurityClient):
        def call(self,path,method='GET',form=None,**kw):
            if path==h._PRIVATE and method=='POST':return status,{'Location':location},b'secret'
            return super().call(path,method,form,**kw)
    c=Refused();j=PrivateJournal();sessions=[]
    @contextmanager
    def fresh(root):sessions.append(1);yield c
    monkeypatch.setattr(h.g,'fresh_private_target_admin',fresh)
    with pytest.raises(Exception,match='WRITE_UNVERIFIED'):h.approve_private_targets_fresh(None,j,None)
    assert len(sessions)==1
    assert set(c.records)=={'unrelated'}
    h.revoke_private_targets(c,j)
    assert not j.data['private_grants']


def test_private_write_refuses_retry_if_unrelated_inventory_changes(monkeypatch):
    from contextlib import contextmanager
    class Refused(PrivateSecurityClient):
        def call(self,path,method='GET',form=None,**kw):
            if path==h._PRIVATE and method=='POST':
                self.records['unexpected']=('imap','unrelated.test',993)
                return 403,{},b''
            return super().call(path,method,form,**kw)
    c=Refused();j=PrivateJournal();sessions=[]
    @contextmanager
    def fresh(root):sessions.append(1);yield c
    monkeypatch.setattr(h.g,'fresh_private_target_admin',fresh)
    with pytest.raises(Exception,match='NOT_INDEPENDENTLY_OBSERVED'):h.approve_private_targets_fresh(None,j,None)
    assert len(sessions)==2
    assert set(c.records)=={'unrelated','unexpected'}
    assert not c.deleted


def test_private_write_retry_is_bounded(monkeypatch):
    from contextlib import contextmanager
    class Refused(PrivateSecurityClient):
        attempts=0
        def call(self,path,method='GET',form=None,**kw):
            if path==h._PRIVATE and method=='POST':
                self.attempts+=1
                return 403,{},b''
            return super().call(path,method,form,**kw)
    c=Refused();j=PrivateJournal()
    @contextmanager
    def fresh(root):yield c
    monkeypatch.setattr(h.g,'fresh_private_target_admin',fresh)
    with pytest.raises(Exception,match='WRITE_UNVERIFIED'):h.approve_private_targets_fresh(None,j,None)
    assert c.attempts==2
    h.revoke_private_targets(c,j)
    assert not j.data['private_grants']


@pytest.mark.parametrize('attempted',[False,True])
def test_live_update_witness_observes_only_attempted_exact_message(tmp_path,attempted):
    tag='c'*24;report=h.Report(tmp_path,'docker',tag);calls=[]
    if attempted:report.attempt('live-update')
    msg=EmailMessage();msg['From']=A;msg['To']=B;msg['Subject']='MCEL live update '+tag
    msg.set_content('MCEL disposable '+tag+' update')
    class W:
        def matches(self,email,pw,observed_tag,*,subject):
            calls.append((email,observed_tag,subject))
            return [('inbox',b'INBOX',b'1',msg,False)]
    h.record_live_update_delivery_witness(report,W(),{B:'secret'},A,B)
    assert calls==([(B,tag,'MCEL live update '+tag)] if attempted else [])
    if attempted:assert report.data['live_update_delivery_witness']['status']=='VERIFIED'
    else:assert 'live_update_delivery_witness' not in report.data
    assert 'secret' not in report.path.read_text()


# RFC11: a completed folder snapshot is required; an optimistic empty UI or
# a snapshot for another account, folder, filter or page is not evidence.
@pytest.mark.parametrize('query,rows,expected',[
    ('fixture',[],[]),
    ('',[{'id':'other','account':'b','subject':'unrelated'}],['other']),
    ('fixture',[{'id':'other','account':'b','subject':'unrelated'}],['other']),
    ('',[{'id':'old','account':'b','subject':'unrelated'}],None),
    ('',[{'id':'new','account':'b','subject':'fixture subject'}],None),
    ('',[{'id':'other','account':'a','subject':'unrelated'}],None),
    ('',[{'id':'other','account':'b','subject':'unrelated','unavailable':True}],None),
    ('',[{'id':'other','account':'b','subject':'unrelated'}]*2,None),
    ('other',[],None),
])
def test_rfc_folder_snapshot_exact_scope(query,rows,expected):
    q={'account':'b','folder':'inbox','query':query,'offset':0}
    result={'messages':rows,'total':len(rows),'available':len(rows),'truncated':False}
    assert h.folder_snapshot_ids(q,result,'b','inbox','fixture','fixture subject','old')==expected

@pytest.mark.parametrize('where,override',[
    ('q',{'account':'other'}),('q',{'folder':'trash'}),('q',{'offset':20}),
    ('r',{'truncated':True}),('r',{'truncated':None}),('r',{'total':1}),('r',{'available':1}),
])
def test_rfc_folder_snapshot_rejects_incomplete_or_wrong_scope(where,override):
    q={'account':'b','folder':'inbox','query':'fixture'}
    r={'messages':[],'total':0,'available':0,'truncated':False}
    (q if where=='q' else r).update(override)
    assert h.folder_snapshot_ids(q,r,'b','inbox','fixture','fixture subject','old') is None

@pytest.mark.parametrize('defect',[None,'no-response','stale-latest','no-refresh','hidden','wrong-folder','state','dom'])
def test_rfc_folder_autonomous_witness(tmp_path,defect):
    from types import SimpleNamespace
    report=h.Report(tmp_path,'docker');tag=report.run_id
    q={'account':'b','folder':'inbox','query':tag}
    empty={'messages':[],'total':0,'available':0,'truncated':False}
    b={'visible_document':True,'mail_view':True,'expected_account':True,'expected_folder':True,'list_visible':True,
       'state_matches_snapshot':True,'dom_matches_snapshot':True,'state_fixture_present':False,'dom_fixture_present':False,
       'completed_refresh_receipts':1}
    rows=[(q,empty)]
    if defect=='no-response':rows=[]
    if defect=='stale-latest':rows.append((q,{'messages':[{'id':'old','subject':'fixture subject','account':'b'}],'total':1,'available':1,'truncated':False}))
    if defect=='no-refresh':b['completed_refresh_receipts']=0
    if defect=='hidden':b['visible_document']=False
    if defect=='wrong-folder':b['expected_folder']=False
    if defect=='state':b['state_matches_snapshot']=False
    if defect=='dom':b['dom_matches_snapshot']=False
    def evaluate(js,args):
        assert args[-1]==123
        return b
    ui=SimpleNamespace(completed_searches=rows,frame=SimpleNamespace(evaluate=evaluate))
    call=lambda:h.observe_folder_ui(report,'move',ui,'b','inbox','fixture subject',tag,'old',123,timeout=0)
    if defect is None:call()
    else:
        with pytest.raises(h.Blocked,match='FOLDER_AUTONOMOUS_UI_REFRESH_NOT_OBSERVED'):call()
    assert report.data['folder_ui_observations']['move']['status']==('VERIFIED' if defect is None else 'UNVERIFIED')


def test_rfc_folder_only_rejects_disruptive_restart_request():
    with pytest.raises(SystemExit):h.main(['--suite','docker','--only-folders','--authorize-disposable-writes','--authorize-gofer-restart','--test-gofer-restart-persistence'])


@pytest.mark.parametrize('fail_local',[False,True])
def test_rfc_folder_ui_failure_does_not_skip_safe_independent_checks(tmp_path,monkeypatch,fail_local):
    pytest.importorskip('playwright.sync_api')
    from types import SimpleNamespace
    from contextlib import nullcontext
    from tools import mcel_email_gofer_functional as f
    report=h.Report(tmp_path,'docker');tag=report.run_id
    subject='MCEL RFC folder '+tag
    remote={'role':'inbox','seen':False};events=[];id_now=['old']
    msg=EmailMessage();msg['Message-ID']='<one@test>';msg['Subject']=subject
    class Locator:
        def locator(self,*a):return self
        def select_option(self,*a):self.dest=a[0]
        def fill(self,*a):pass
        def click(self):pass
    class UI:
        def __init__(self):
            self.frame=Locator();self.page=SimpleNamespace(bring_to_front=lambda:None)
            self.search_jobs={};self.completed_searches=[];self.fields=Locator()
        def send(self,*a):pass
        def find(self,*a):remote['seen']=True;return {'id':id_now[0]}
        def search(self,*a):return []
        def form(self,*a):return self.fields
        def sequence(self):return 1
        def act(self,intent,click,**kw):
            events.append(intent)
            if intent=='flag':remote['seen']=False
            elif intent=='move-message':remote['role']={'spam':'junk','inbox':'inbox'}[self.fields.dest]
            else:remote['role']={'trash-message':'trash','restore-message':'inbox','permanent-delete':None}[intent]
    class W:
        def matches(self,*a,**kw):
            events.append('provider');return [(remote['role'],None,None,msg,remote['seen'])] if remote['role'] else []
    monkeypatch.setattr(h,'native',lambda *a:nullcontext(UI()))
    monkeypatch.setattr(h,'outgoing_snapshot',lambda *a:{})
    monkeypatch.setattr(h,'outgoing_observer',lambda *a:None)
    monkeypatch.setattr(h,'observe_delivery',lambda *a,**kw:('old','one@test'))
    monkeypatch.setattr(h,'eventually',lambda fn,*a:h.require(fn(),'RFC_PROVIDER_FOLDER_OR_FLAG_NOT_OBSERVED'))
    def observe(report,lane,*a):
        if lane.startswith('rfc-folder-0-'):raise h.Blocked('FOLDER_AUTONOMOUS_UI_REFRESH_NOT_OBSERVED')
    def local(*a,**kw):
        events.append('local')
        if fail_local:raise h.Blocked('LOCAL_FOLDER_MEMBERSHIP_NOT_OBSERVED')
        id_now[0]+='x';return id_now[0] if remote['role'] else True
    monkeypatch.setattr(h,'observe_folder_ui',observe)
    monkeypatch.setattr(h,'wait_local',local)
    monkeypatch.setattr(f,'local_observation',lambda *a:{'match':True})
    invoke=lambda:h.folder_flags(report,None,None,[('a',A,None),('b',B,None)],W(),{B:'pw'},1)
    if fail_local:
        with pytest.raises(h.Blocked,match='LOCAL_FOLDER_MEMBERSHIP_NOT_OBSERVED'):invoke()
        assert events.count('move-message')==1 and 'permanent-delete' not in events
    else:
        invoke()
        assert events.count('move-message')==2 and events.count('permanent-delete')==1
        assert report.data['coverage_limits']['rfc-folder-provider-and-local']=='PASS_TESTED_FIXTURE'
        assert report.data['coverage_limits']['move-delete-native-mcel']=='INCOMPLETE_UI_PROJECTION'
        assert report.finish()==1
    if fail_local:
        assert 'rfc-folder-0-inbox-spam-autonomous-ui' not in report.data['checks']
    else:
        assert report.data['checks']['rfc-folder-0-inbox-spam-autonomous-ui']['status']=='FAIL'
    assert report.data['mutations']['rfc-folder-0-inbox-spam']=='UI_ACKNOWLEDGED'


# RFC12: no production Gofer network connect or run-owned network dependency.
def test_rfc12_fixture_uses_existing_bridge(tmp_path):
    spec=h.isolated_fixture_compose(r.compose(T,'mc-rfc-123',local=True,cert_dir=tmp_path,initial_email=A,initial_hash=r.password_hash('secret')))
    svc=spec['services']['mailserver']
    assert svc['network_mode']=='bridge' and 'networks' not in svc
    assert all(x.startswith('127.0.0.1:') for x in svc['ports'])
    assert 'bridge' not in spec['networks']
    assert spec['networks']['default']['labels'][r.LABEL]=='mc-rfc-123'

@pytest.mark.parametrize('value',['127.0.0.1','169.254.1.2','8.8.8.8','::1','mail.example.test',None])
def test_rfc12_bridge_address_scope(value):
    with pytest.raises(Exception):h.private_bridge_ip(value)

def test_rfc12_ip_certificate_is_exactly_constrained(tmp_path):
    from cryptography import x509
    from cryptography.x509.oid import ExtensionOID
    import ipaddress
    h.certificate(tmp_path,T.host,'172.17.0.9')
    ca=x509.load_pem_x509_certificate((tmp_path/'ca.crt').read_bytes())
    leaf=x509.load_pem_x509_certificate((tmp_path/'cert.pem').read_bytes())
    assert ipaddress.ip_address('172.17.0.9') in leaf.extensions.get_extension_for_oid(ExtensionOID.SUBJECT_ALTERNATIVE_NAME).value.get_values_for_type(x509.IPAddress)
    networks=[x.value for x in ca.extensions.get_extension_for_oid(ExtensionOID.NAME_CONSTRAINTS).value.permitted_subtrees if isinstance(x,x509.IPAddress)]
    assert set(networks)=={ipaddress.ip_network('172.17.0.9/32'),ipaddress.ip_network('127.0.0.1/32')}

def test_rfc12_private_approval_uses_bound_fixture_address():
    j=PrivateJournal();j.set(transport='existing-bridge-v1',fixture_id='fixture',bridge_id='bridge',gofer_id='gofer',fixture_ip='172.17.0.9')
    c=PrivateSecurityClient();h.approve_private_targets(c,j)
    assert set(c.records.values())=={('smtp','other.test',465),*((p,'172.17.0.9',n) for p,n in [('imap',993),('smtp',465),('smtp',587)])}
    h.revoke_private_targets(c,j);assert set(c.records)=={'unrelated'}
    p=h.enrollment_payload(r.Target('example.test','mail.example.test'),A,'pw',j)
    assert p['imap_host']==p['smtp_host']=='172.17.0.9'

@pytest.mark.parametrize('source',[
    {'rows':1,'uncached':0,'match':None},
    {'rows':1,'uncached':1,'match':None},
    {'rows':1,'uncached':0,'match':('old','mid')},
])
def test_rfc12_exact_local_absence(monkeypatch,source):
    from tools import mcel_email_gofer_functional as f
    monkeypatch.setattr(f,'local_observation',lambda c,a,folder,*rest:source if folder=='inbox' else {'rows':1,'uncached':0,'match':('new','mid')})
    assert h.rfc_local_membership(None,'b',A,B,'fixture','body','tag','mid','spam','inbox')==('new' if not source['uncached'] and not source['match'] else None)

def test_rfc12_deletion_allows_other_cached_run_message(monkeypatch):
    from tools import mcel_email_gofer_functional as f
    monkeypatch.setattr(f,'local_observation',lambda *a:{'rows':1,'uncached':0,'match':None})
    assert h.rfc_local_membership(None,'b',A,B,'fixture','body','tag','mid',None,'trash') is True

def test_rfc12_cleanup_deferred_if_enrollment_cleanup_fails(tmp_path,monkeypatch):
    class J:
        data={'suite':'docker'}
        def set(self,**kw):self.data.update(kw)
    class Adapter:
        def cleanup(self):raise AssertionError('provider cleanup must not run')
    monkeypatch.setattr(h,'recover_gofer',lambda *_: 'HEALTHY')
    def fail(*_):raise h.Blocked('ENROLLMENT_CLEANUP_FAILED')
    monkeypatch.setattr(h,'remove_accounts',fail)
    report=h.Report(tmp_path,'docker');j=J();h.cleanup(tmp_path,report,j,Adapter(),None,{})
    assert not j.data['cleanup_verified']
    assert report.data['checks']['cleanup-provider-resources']['error']=='RFC_PROVIDER_CLEANUP_DEFERRED_GOFER_ENROLLMENTS_UNVERIFIED'

def test_rfc12_local_cleanup_preserves_stack_when_approval_revocation_fails(tmp_path,monkeypatch):
    from contextlib import nullcontext
    j=PrivateJournal();j.path=tmp_path/'journal.json';j.path_root=tmp_path
    j.set(gofer_id='gofer',local_attempted=True,ca_attempted=True,private_grants=[{'action':'test'}])
    monkeypatch.setattr(h.g,'container_name',lambda _: 'gofer')
    monkeypatch.setattr(h.g,'inspect',lambda *a,**k:{'Id':'gofer'})
    monkeypatch.setattr(h.g,'fresh_private_target_admin',lambda *_:nullcontext(None))
    def fail(*_):raise h.Blocked('REVOCATION_FAILED')
    monkeypatch.setattr(h,'revoke_private_targets',fail)
    adapter=h.Local(j,{})
    monkeypatch.setattr(adapter,'command',lambda *_:pytest.fail('compose down must not run'))
    with pytest.raises(h.Blocked,match='REVOCATION_FAILED'):adapter.cleanup()
    assert j.data['local_attempted'] and j.data['ca_attempted']

def test_rfc12_binding_rejects_changed_endpoint(tmp_path,monkeypatch):
    j=PrivateJournal();j.path=tmp_path/'journal.json';j.set(gofer_id='gofer',bridge_id='bridge',fixture_id='fixture',fixture_ip='172.17.0.9')
    monkeypatch.setattr(h.g,'container_name',lambda _: 'gofer')
    adapter=h.Local(j,{})
    obj={'Id':'gofer','NetworkSettings':{'Networks':{'bridge':{'NetworkID':'bridge','IPAddress':'172.17.0.2'}}}}
    monkeypatch.setattr(adapter,'gofer_bridge',lambda:(obj,'bridge'))
    monkeypatch.setattr(adapter,'fixture_endpoint',lambda:('fixture','172.17.0.10'))
    with pytest.raises(h.Blocked,match='RFC_FIXTURE_ENDPOINT_CHANGED'):adapter.verify_binding()


def test_rfc12_setup_does_not_attach_gofer_to_fixture_network(tmp_path,monkeypatch):
    j=PrivateJournal();j.path=tmp_path/'journal.json';j.path_root=tmp_path
    events=[]
    monkeypatch.setattr(h.g,'container_name',lambda _: 'gofer')
    monkeypatch.setattr(h,'_private_folder',lambda p:(p.mkdir(parents=True,exist_ok=True),p)[1])
    monkeypatch.setattr(h,'_replace_private',lambda p,b:p.write_bytes(b))
    adapter=h.Local(j,{})
    obj={'Id':'gofer','NetworkSettings':{'Networks':{'bridge':{'NetworkID':'bridge','IPAddress':'172.17.0.2'}}}}
    monkeypatch.setattr(adapter,'gofer_bridge',lambda:(obj,'bridge'))
    monkeypatch.setattr(adapter,'fixture_endpoint',lambda:('fixture','172.17.0.9'))
    def compose(*args):
        events.append(('compose',)+args)
        if args[0]=='port':return '127.0.0.1:'+str(20000+int(args[-1]))
        return ''
    monkeypatch.setattr(adapter,'command',compose)
    def docker(*args,**kw):
        events.append(('docker',)+args)
        assert args[0] in ('cp','exec')
        return ''
    monkeypatch.setattr(h.g,'docker',docker)
    monkeypatch.setattr(h,'restart_gofer',lambda *a:events.append(('gofer-restart',)))
    w=adapter.setup(T,A,'secret')
    assert w.ip==20993 and j.data['fixture_ip']=='172.17.0.9'
    assert ('compose','restart','mailserver') in events
    assert ('gofer-restart',) in events and not j.data.get('network_attempted')
    assert json.loads(adapter.file.read_text())['services']['mailserver']['network_mode']=='bridge'


def test_rfc12_membership_recovery_only_retries_observation(tmp_path,monkeypatch):
    from http.client import RemoteDisconnected
    report=h.Report(tmp_path,'docker');calls=[]
    def wait(c,*args,timeout):
        calls.append(c)
        if c=='old':raise RemoteDisconnected()
        return 'new-row'
    monkeypatch.setattr(h,'wait_local',wait)
    monkeypatch.setattr(h,'recover_gofer',lambda root:'RESTARTED')
    monkeypatch.setattr(h,'client',lambda root:'new')
    assert h.observe_membership_with_recovery(report,'move','old',(),30,tmp_path)==('new','new-row')
    assert calls==['old','new'] and report.data['folder_read_recovery']=={'move':'RESTARTED'}
