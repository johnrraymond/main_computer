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
