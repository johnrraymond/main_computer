"""CM02 lifecycle: no live mutations; emulate documented service endpoints."""
import base64
import json
from pathlib import Path
from unittest.mock import Mock
import pytest
from main_computer import mcel_email_coolify_deployment as d
from main_computer import mcel_email_rfc as r
from tools import mcel_email_coolify_deployment as h

OP='a'*24
SID='server-123'; PID='project-123'; EID='environment-123'; RID='service-123'
PLACE={'server_uuid':SID,'project_uuid':PID,'environment_uuid':EID,'environment_name':'mail','environment_id':7}
URL='http://controller.internal:8000'
TOKEN='opaque-private-token-012345'

class Client:
    token=TOKEN
    server=None
    url=URL
    management_transport='OPERATOR_ACCEPTED_HTTP'
    def __init__(self):self.calls=[];self.service=None;self.on_create=None;self.on_start=None;self.on_delete=None
    def services(self):self.calls.append(('GET','/services'));return [dict(self.service)] if self.service else []
    def request(self,method,path,body=None,*,missing=False):
        self.calls.append((method,path))
        if method=='POST' and path=='/services':
            self.service={'name':body['name'],'description':body['description'],'uuid':RID,'environment_id':7}
            if self.on_create:self.on_create()
            return {'uuid':RID}
        if method=='POST' and path=='/services/'+RID+'/start':
            if self.on_start:self.on_start()
            return {'message':'Service starting request queued.'}
        if method=='DELETE' and path.startswith('/services/'+RID+'?'):
            if self.on_delete:self.on_delete()
            self.service=None;return {'message':'queued'}
        assert method=='GET',path
        if path=='/servers':return [{'uuid':SID,'name':'localhost','is_reachable':True,'is_usable':True}]
        if path=='/projects':return [{'uuid':PID,'name':'My first project'}]
        if path=='/projects/'+PID:return {'uuid':PID,'name':'My first project'}
        if path=='/servers/'+SID:return {'uuid':SID,'name':'localhost'}
        if path=='/projects/'+PID+'/environments':return [{'uuid':EID,'name':'mail'},{'uuid':'environment-hub','name':'testnet-hubs'}]
        if path=='/projects/'+PID+'/'+EID:return {'uuid':EID,'name':'mail','id':7}
        if path=='/services/'+RID:return dict(self.service) if self.service else None
        if path=='/servers/'+SID+'/resources':return [{'uuid':RID}] if self.service else []
        raise AssertionError(path)

@pytest.fixture
def journal(tmp_path,monkeypatch):
    monkeypatch.setattr(d.g,'private_state',lambda root:tmp_path/'private'/'service.json')
    j=d.Journal(tmp_path,OP);j.create(d.make_plan(OP,'coolify-b','testnet',33,URL,PLACE,'fixture.example.dev','mail.fixture.example.dev','192.0.2.5',d.DEFAULT_PORTS));return j

@pytest.fixture
def ready_env(monkeypatch):
    monkeypatch.setattr(d,'dns_preflight',lambda p:None)
    monkeypatch.setattr(d,'external_ports_free',lambda p:None)
    monkeypatch.setattr(d,'login',lambda *a:True)
    monkeypatch.setattr(d,'send_fixture',Mock())
    monkeypatch.setattr(d,'mail_witness',lambda *a:True)


def test_placement_uses_mail_not_seh_hints():
    c=Client();assert d.placement(c,{'environment_name':'testnet-hubs'},{})==PLACE
    assert all(m=='GET' and '/exec' not in p for m,p in c.calls)


def test_exact_placement_mismatch_refuses():
    c=Client()
    with pytest.raises(r.RFCError,match='ENVIRONMENT_MISSING_OR_AMBIGUOUS'):d.placement(c,{}, {'environment_name':'missing'})


def test_prepared_journal_no_secrets_projected(journal):
    j=journal;assert j.data['state']=='PREPARED';assert j.data['password'] not in json.dumps(j.public());assert TOKEN not in json.dumps(j.public())
    assert j.path.stat().st_mode&0o777==0o600
    payload=d.payload_for(j);spec=json.loads(base64.b64decode(payload['docker_compose_raw']))
    assert payload['instant_deploy'] is False and payload['connect_to_docker_network'] is False
    assert payload['environment_name']=='mail'
    assert spec['services']['mailserver']['image']==r.IMAGE
    assert spec['services']['mailserver']['ports']==['19465:465','19587:587','19993:993']
    assert j.data['password'] not in json.dumps(spec)
    assert '/etc/letsencrypt:/etc/letsencrypt:ro' not in json.dumps(spec)
    assert all(x['labels'][r.LABEL]==j.data['plan']['marker'] for x in spec['volumes'].values())


def test_mutation_requires_confirmed_host(journal,ready_env):
    c=Client()
    with pytest.raises(r.RFCError,match='PREREQUISITES|CONFIRMATION_REQUIRED'):d.deploy(c,journal,5)
    assert not journal.data['create_intent'] and not any(m!='GET' for m,_ in c.calls)


def test_full_lifecycle_and_roundtrips(journal,ready_env):
    j=journal;c=Client()
    c.on_create=lambda:assert_intent(j,'create_intent')
    c.on_start=lambda:assert_intent(j,'start_intent')
    c.on_delete=lambda:assert_intent(j,'delete_intent')
    d.deploy(c,j,5,host_prerequisites_confirmed=True);d.roundtrip(j,5)
    assert j.data['state']=='READY' and j.data['resource']==RID
    assert j.public()['roundtrip']=={'tls':'PASS','starttls':'PASS'}
    assert d.send_fixture.call_count==2
    d.roundtrip(j,5);assert d.send_fixture.call_count==2
    d.undeploy(c,j,5);assert j.data['state']=='REMOVED' and j.data['password'] is None
    assert j.public()['docker_cleanup_witness']=='NOT_CERTIFIED'
    mut=[x for x in c.calls if x[0]!='GET'];assert len(mut)==3
    assert 'docker_cleanup=false' in mut[-1][1] and 'delete_connected_networks=false' in mut[-1][1]


def assert_intent(j,key):
    assert json.loads(j.path.read_text())[key] is True


def test_ambiguous_create_never_replayed(journal,ready_env):
    j=journal;c=Client();c.on_create=lambda:(_ for _ in ()).throw(OSError('response lost'))
    with pytest.raises(OSError):d.deploy(c,j,5,host_prerequisites_confirmed=True)
    assert j.data['create_intent'] and not j.data['start_intent'] and not j.data['resource']
    with pytest.raises(r.RFCError,match='CREATE_ALREADY'):d.deploy(c,j,5,host_prerequisites_confirmed=True)
    d.status(c,j,5);assert j.data['resource']==RID and j.data['state']=='CREATED_NOT_STARTED'
    d.start(c,j,5);assert j.data['state']=='READY'
    assert c.calls.count(('POST','/services'))==1


def test_uncertain_start_observed_not_replayed(journal,ready_env):
    j=journal;c=Client();c.on_start=lambda:(_ for _ in ()).throw(OSError('lost'))
    with pytest.raises(OSError):d.deploy(c,j,5,host_prerequisites_confirmed=True)
    assert j.data['start_intent']
    with pytest.raises(r.RFCError,match='START_ALREADY'):d.start(c,j,5)
    d.status(c,j,5,wait_ready=True);assert j.data['state']=='READY'
    assert c.calls.count(('POST','/services/'+RID+'/start'))==1


def test_delete_requires_exact_identity(journal,ready_env):
    j=journal;c=Client();d.deploy(c,j,5,host_prerequisites_confirmed=True)
    c.service['description']='unrelated service'
    with pytest.raises(r.RFCError,match='OWNERSHIP_UNVERIFIED'):d.undeploy(c,j,5)
    assert not j.data['delete_intent'] and not any(m=='DELETE' for m,_ in c.calls)


@pytest.mark.parametrize('field,value',[('environment_id',8),('uuid','another-service'),('server_uuid','other-server')])
def test_placement_or_identity_drift_blocks_deletion(journal,ready_env,field,value):
    c=Client();d.deploy(c,journal,5,host_prerequisites_confirmed=True);c.service[field]=value
    with pytest.raises(r.RFCError):d.undeploy(c,journal,5)
    assert not any(m=='DELETE' for m,_ in c.calls)


def test_controller_generation_drift(journal):
    with pytest.raises(r.RFCError,match='GENERATION_CHANGED'):d.check_binding(journal,'coolify-b','testnet',34,URL,PLACE)
    d.check_binding(journal,'coolify-b','testnet',34,URL,PLACE,cleanup=True)
    with pytest.raises(r.RFCError,match='PLACEMENT_CHANGED'):d.check_binding(journal,'coolify-a','testnet',33,URL,PLACE,cleanup=True)


def test_ambiguous_mail_send_never_resubmitted(journal,ready_env,monkeypatch):
    j=journal;c=Client();d.deploy(c,j,5,host_prerequisites_confirmed=True)
    sender=Mock(side_effect=OSError('after send'));monkeypatch.setattr(d,'send_fixture',sender)
    with pytest.raises(OSError):d.roundtrip(j,5)
    assert j.data['roundtrip-tls-intent'] and sender.call_count==1
    sender.side_effect=None;d.roundtrip(j,5);assert sender.call_count==2 # only STARTTLS added


def test_cli_no_unregistered_credentials_or_implicit_mutation():
    with pytest.raises(SystemExit):h.main(['deploy','--host','coolify-b','--operation-id',OP])
    with pytest.raises(SystemExit):h.main(['prepare','--host','coolify-b'])
    with pytest.raises(SystemExit):h.main(['prepare','--host','coolify-b','--domain','test.foo.dev','--mail-host','mail.test.foo.dev','--target-ip','192.0.2.5','--execute'])


def test_invalid_plan_refuses_standard_ports_and_example_domain():
    with pytest.raises(r.RFCError,match='HIGH_PORTS'):d.make_plan(OP,'coolify-b','testnet',33,URL,PLACE,'fixture.foo.dev','mail.fixture.foo.dev','192.0.2.5',{'imap':993,'tls':465,'starttls':587})
    with pytest.raises(r.RFCError,match='REAL_DOMAIN_REQUIRED'):d.make_plan(OP,'coolify-b','testnet',33,URL,PLACE,'example.com','mail.example.com','192.0.2.5',d.DEFAULT_PORTS)


def test_ssh_host_key_strict_and_no_shell(monkeypatch):
    run=Mock(return_value=type('R',(),{'returncode':0,'stdout':'hello'})());monkeypatch.setattr(d.subprocess,'run',run)
    assert d.SSHAdmin('coolify-b').execute(['printf','%s','hello'])=='hello'
    argv=run.call_args.args[0];assert 'StrictHostKeyChecking=yes' in argv and 'BatchMode=yes' in argv
    assert run.call_args.kwargs['stdin']==d.subprocess.DEVNULL
    with pytest.raises(r.RFCError):d.SSHAdmin('-oProxyCommand=bad')


def test_compose_drift_blocks_create(journal,ready_env,monkeypatch):
    c=Client();original=d.spec_for
    def changed(j):
        spec=original(j);spec['services']['mailserver']['image']='unexpected:latest';return spec
    monkeypatch.setattr(d,'spec_for',changed)
    with pytest.raises(r.RFCError,match='PREPARED_COMPOSE_CHANGED'):d.deploy(c,journal,5,host_prerequisites_confirmed=True)
    assert not journal.data['create_intent']


def test_ambiguous_delete_never_repeated(journal,ready_env):
    j=journal;c=Client();d.deploy(c,j,5,host_prerequisites_confirmed=True)
    def lost():
        c.service=None
        raise OSError('lost delete response')
    c.on_delete=lost
    with pytest.raises(OSError):d.undeploy(c,j,5)
    assert j.data['delete_intent']
    d.undeploy(c,j,5);assert j.data['state']=='REMOVED'
    assert sum(m=='DELETE' for m,p in c.calls)==1


def test_prepare_and_deploy_cli_no_prompts(tmp_path,monkeypatch,ready_env):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(d.g,'private_state',lambda root:tmp_path/'private'/'service.json')
    monkeypatch.setattr(h,'registered_controller',lambda *a:(URL,TOKEN,{},33,'testnet'))
    c=Client();monkeypatch.setattr(h.r,'Coolify',lambda *a,**kw:c)
    assert h.main(['prepare','--host','coolify-b','--operation-id',OP,'--domain','fixture.example.dev','--mail-host','mail.fixture.example.dev','--target-ip','192.0.2.5'])==0
    assert not any(m!='GET' for m,p in c.calls)
    assert h.main(['deploy','--host','coolify-b','--operation-id',OP,'--execute','--confirm-host-prerequisites','--timeout','5'])==0
    reports=[json.loads(x.read_text()) for x in (tmp_path/'runtime'/'reports').rglob('report.json')]
    assert len(reports)==2 and all(x['status']=='PASS' for x in reports)
    assert all(TOKEN not in json.dumps(x) for x in reports)
    assert h.main(['undeploy','--host','coolify-b','--operation-id',OP,'--execute','--timeout','5'])==0


def test_admin_reset_witness_order(journal,ready_env,monkeypatch):
    j=journal;j.set(state='READY');j.data['plan']['ssh_target']='coolify-b'
    p=j.data['plan']; email='cm02-reset-'+OP+'@'+p['domain'];initial=p['initial_email']
    # This is a control-flow fixture, not a real protocol or SSH witness.
    events=[]; identities={initial}; accepted={initial:j.data['password']}
    class Admin:
        def identities(self):return set(identities)
        def add(self,who,pw):
            assert json.loads(j.path.read_text())['admin_phase']=='CREATE_INTENT'
            identities.add(who);accepted[who]=pw;events.append('add')
        def reset(self,who,pw):
            assert json.loads(j.path.read_text())['admin_phase']=='RESET_INTENT'
            accepted[who]=pw;events.append('reset')
    class Conn:
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def login(self,who,pw):
            if accepted[who]!=pw:
                if self.imap:raise d.imaplib.IMAP4.error('[AUTHENTICATIONFAILED]')
                raise d.smtplib.SMTPAuthenticationError(535,b'Authentication failed')
        def ehlo(self):pass
        def starttls(self,**kw):pass
    class IMAP(Conn):imap=True
    class SMTP(Conn):imap=False
    monkeypatch.setattr(d.SSHAdmin,'mail_admin',lambda *_:Admin())
    monkeypatch.setattr(d,'login',lambda p,who,pw:accepted[who]==pw)
    monkeypatch.setattr(d.imaplib,'IMAP4_SSL',lambda *a,**kw:IMAP())
    monkeypatch.setattr(d.smtplib,'SMTP_SSL',lambda *a,**kw:SMTP())
    monkeypatch.setattr(d.smtplib,'SMTP',lambda *a,**kw:SMTP())
    monkeypatch.setattr(d,'send_fixture',lambda *a:events.append('send'))
    def witness(p,who,pw,*rest):
        assert who==email and accepted[who]==pw;events.append('witness');return True
    monkeypatch.setattr(d,'mail_witness',witness)
    d.admin_check(j,5)
    assert events==['add','send','witness','reset','witness']
    assert j.data['mailbox_administration']=='PASS_TESTED_IDENTITIES'
    assert j.data['admin_old'] is None and j.data['admin_new'] is None
    with pytest.raises(r.RFCError,match='ADMIN_ALREADY'):d.admin_check(j,5)


def campaign_env(tmp_path,monkeypatch,ready_env):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(d.g,'private_state',lambda root:tmp_path/'private'/'service.json')
    monkeypatch.setattr(h,'registered_controller',lambda *a:(URL,TOKEN,{},33,'testnet'))
    monkeypatch.setattr(d,'resolved_ipv4',lambda endpoint:'192.0.2.5')
    c=Client();monkeypatch.setattr(h.r,'Coolify',lambda *a,**kw:c)
    return c


def test_host_only_campaign_automates_prepare_deploy_and_cleanup(tmp_path,monkeypatch,ready_env):
    c=campaign_env(tmp_path,monkeypatch,ready_env)
    def admin(j,timeout):
        assert j.data['plan']['admin_port']==d.ADMIN_PORT
        j.set(mailbox_administration='PASS_TESTED_IDENTITIES',admin_authority_withdrawal='PASS_TESTED_MAILBOX_ADMIN_TOKEN')
    monkeypatch.setattr(d,'admin_check',admin)
    assert h.main(['--host','coolify-b','--authorize-disposable-writes','--timeout','5'])==0
    report=json.loads(next((tmp_path/'runtime'/'reports').rglob('report.json')).read_text())
    assert report['status']=='PASS' and report['cleanup']=='PASS' and report['state']=='REMOVED'
    assert report['plan']['host'].endswith('.test') and report['plan']['target_ip']=='192.0.2.5'
    assert report['roundtrip']=={'tls':'PASS','starttls':'PASS'}
    assert report['mailbox_administration']=='PASS_TESTED_IDENTITIES'
    assert report['admin_authority_withdrawal']=='PASS_TESTED_MAILBOX_ADMIN_TOKEN'
    assert report['docker_cleanup_witness']=='NOT_CERTIFIED'
    assert 'PRIVATE KEY' not in json.dumps(report) and TOKEN not in json.dumps(report)
    assert sum(m=='POST' and p=='/services' for m,p in c.calls)==1
    assert sum(m=='DELETE' for m,p in c.calls)==1
    j=d.Journal(tmp_path,report['operation_id']);assert j.data['fixture_tls'] is None


def test_campaign_requires_explicit_authorization():
    with pytest.raises(SystemExit):h.main(['--host','coolify-b'])


def test_campaign_preserves_primary_error_and_cleans_up(tmp_path,monkeypatch,ready_env):
    c=campaign_env(tmp_path,monkeypatch,ready_env)
    monkeypatch.setattr(d,'roundtrip',Mock(side_effect=r.RFCError('EMAIL_RFC_CM02_TEST_FAILURE')))
    assert h.main(['--host','coolify-b','--authorize-disposable-writes','--timeout','5'])==1
    report=json.loads(next((tmp_path/'runtime'/'reports').rglob('report.json')).read_text())
    assert report['status']=='INCOMPLETE' and report['cleanup']=='PASS'
    assert report['primary_failure']['stage']=='roundtrip' and report['error']=='EMAIL_RFC_CM02_TEST_FAILURE'
    assert c.service is None and report['state']=='REMOVED'


def test_campaign_ambiguous_create_cleanup_never_resubmits(tmp_path,monkeypatch,ready_env):
    c=campaign_env(tmp_path,monkeypatch,ready_env)
    def lost():raise OSError('lost create response')
    c.on_create=lost
    assert h.main(['--host','coolify-b','--authorize-disposable-writes','--timeout','5'])==1
    report=json.loads(next((tmp_path/'runtime'/'reports').rglob('report.json')).read_text())
    assert report['cleanup']=='PASS' and report['error']=='OSError'
    assert sum(m=='POST' and p=='/services' for m,p in c.calls)==1 and c.service is None


def test_fixture_rejects_nonlocal_server(monkeypatch):
    c=Client();request=c.request
    def other(method,path,*a,**kw):
        if path=='/servers/'+SID:return {'uuid':SID,'name':'localhost','ip':'other.internal'}
        return request(method,path,*a,**kw)
    c.request=other
    with pytest.raises(r.RFCError,match='LOCAL_CONTROLLER_SERVER_REQUIRED'):
        d.make_fixture_plan(c,OP,'coolify-b','testnet',33,PLACE,d.DEFAULT_PORTS)


def test_fixture_certificate_and_compose_bootstrap(tmp_path,monkeypatch):
    import socket,ssl,threading,subprocess
    monkeypatch.setattr(d.g,'private_state',lambda root:tmp_path/'private'/'service.json')
    monkeypatch.setattr(d,'resolved_ipv4',lambda endpoint:'192.0.2.5')
    j=d.Journal(tmp_path,OP);j.create(d.make_fixture_plan(Client(),OP,'coolify-b','testnet',33,PLACE,d.DEFAULT_PORTS))
    p=j.data['plan']; tls=j.data['fixture_tls']; spec=d.spec_for(j)
    assert p['domain']=='cm02-'+OP+'.test' and d.connection_host(p)=='192.0.2.5'
    assert spec['services']['mailserver']['environment']['SSL_TYPE']=='manual'
    assert '/etc/letsencrypt' not in json.dumps(spec)
    assert spec['services']['mailserver']['volumes'][-1]=='fixture-tls:/mc-tls:ro'
    bootstrap=spec['services']['bootstrap']['entrypoint']
    assert base64.b64decode(bootstrap[-2]).decode()==tls['cert']
    assert base64.b64decode(bootstrap[-1]).decode()==tls['key']
    assert 'PRIVATE KEY' not in json.dumps(j.public())
    # Exercise shell script with Compose's dollar escaping resolved, in a
    # temporary directory rather than modifying any host paths.
    cfg=tmp_path/'config';cfg.mkdir();certdir=tmp_path/'tls';certdir.mkdir()
    script=bootstrap[2].replace('$$','$').replace('/tmp/docker-mailserver',str(cfg)).replace('/mc-tls',str(certdir))
    subprocess.run(['bash','-c',script,bootstrap[3],bootstrap[4].replace('$$','$'),*bootstrap[5:]],check=True)
    assert (certdir/'cert.pem').read_text()==tls['cert'] and (certdir/'key.pem').read_text()==tls['key']
    assert (certdir/'key.pem').stat().st_mode&0o777==0o600
    server=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);server.load_cert_chain(certdir/'cert.pem',certdir/'key.pem')
    def handshake(ctx,hostname):
        a,b=socket.socketpair();a.settimeout(3);b.settimeout(3)
        def serve():
            try:
                with server.wrap_socket(a,server_side=True) as s:s.sendall(b'ok')
            except OSError:a.close()
        t=threading.Thread(target=serve);t.start()
        try:
            with ctx.wrap_socket(b,server_hostname=hostname) as s:assert s.recv(2)==b'ok'
        finally:
            b.close();t.join(timeout=5)
    handshake(d.tls_context(p),p['target_ip'])
    with pytest.raises(ssl.SSLCertVerificationError):handshake(d.tls_context(p),'192.0.2.6')
    with pytest.raises(ssl.SSLCertVerificationError):handshake(ssl.create_default_context(),p['target_ip'])


def test_cm02b_admin_phase_requires_real_witnesses(tmp_path,monkeypatch,ready_env):
    c=campaign_env(tmp_path,monkeypatch,ready_env)
    monkeypatch.setattr(d,'admin_check',Mock(side_effect=r.RFCError('EMAIL_RFC_CM02_ADMIN_TEST_FAILURE')))
    assert h.main(['--host','coolify-b','--authorize-disposable-writes','--timeout','5'])==1
    report=json.loads(next((tmp_path/'runtime'/'reports').rglob('report.json')).read_text())
    assert report['primary_failure']['stage']=='admin-check'
    assert report['mailbox_administration']=='NOT_CERTIFIED' and report['cleanup']=='PASS'


def test_cm02b_full_administration_sequence(tmp_path,monkeypatch,ready_env):
    campaign_env(tmp_path,monkeypatch,ready_env)
    j=d.Journal(tmp_path,OP);j.create(d.make_fixture_plan(Client(),OP,'coolify-b','testnet',33,PLACE,d.DEFAULT_PORTS));j.set(state='READY')
    p=j.data['plan'];initial=p['initial_email'];external,created=d.admin_addresses(p)
    old=j.data['external_old']; token=j.data['admin_token']; credentials={initial:j.data['password'],external:old};events=[]; revoked=False
    class Admin:
        def __init__(self,p,t):self.token=t
        def identities(self):assert self.token==token and not revoked;return set(credentials)
        def add(self,who,pw):
            assert self.token==token and not revoked and who==created and j.data['admin_phase']=='CREATE_INTENT'
            credentials[who]=pw;events.append('add')
        def reset(self,who,pw):
            assert self.token==token and not revoked and who==external and j.data['admin_phase']=='RESET_INTENT'
            assert credentials[who]==old and pw!=old
            credentials[who]=pw;events.append('reset')
        def revoke(self):
            nonlocal revoked
            assert self.token==token and j.data['admin_phase']=='REVOKE_INTENT'
            revoked=True;events.append('revoke')
        def rejected(self):assert revoked or self.token!=token
    monkeypatch.setattr(d,'FixtureAdmin',Admin)
    monkeypatch.setattr(d,'login',lambda p,who,pw:credentials[who]==pw)
    def negative(p,who,pw):assert who==external and credentials[who]!=pw and pw==old
    monkeypatch.setattr(d,'old_credential_rejected',negative)
    def send(p,who,pw,recipient,mode,mid,body):
        assert credentials[who]==pw and recipient in credentials
        if 'after-revoke' in mid:assert revoked
        events.append('send-'+mode)
    def witness(p,who,pw,mid,body):assert credentials[who]==pw;events.append('witness');return True
    monkeypatch.setattr(d,'send_fixture',send);monkeypatch.setattr(d,'mail_witness',witness)
    d.admin_check(j,5)
    assert events==['add','send-tls','witness','reset','witness','revoke','send-tls','witness','send-starttls','witness']
    assert j.public()['mailbox_administration']=='PASS_TESTED_IDENTITIES'
    assert j.public()['admin_authority_withdrawal']=='PASS_TESTED_MAILBOX_ADMIN_TOKEN'
    assert all(j.data[k] is None for k in ('admin_token','external_old','created_password','admin_new'))
    assert token not in json.dumps(j.public()) and old not in json.dumps(j.public())
    with pytest.raises(r.RFCError,match='ADMIN_ALREADY'):d.admin_check(j,5)


def test_cm02b_sidecar_real_tls_and_file_mutations(tmp_path,monkeypatch):
    pytest.importorskip('fcntl')  # Actual service runs in Linux, not Windows.
    import hashlib,ssl,threading,subprocess
    from main_computer import mcel_email_mailbox_admin_service as svc
    monkeypatch.setattr(d.g,'private_state',lambda root:tmp_path/'private'/'service.json')
    monkeypatch.setattr(d,'resolved_ipv4',lambda endpoint:'192.0.2.5')
    j=d.Journal(tmp_path,OP);j.create(d.make_fixture_plan(Client(),OP,'coolify-b','testnet',33,PLACE,d.DEFAULT_PORTS))
    p=j.data['plan'];spec=d.spec_for(j);sidecar=spec['services']['mail-admin'];initial=p['initial_email'];external,created=d.admin_addresses(p);token=j.data['admin_token'];old=j.data['external_old']
    assert sidecar['environment']['MC_TOKEN_SHA256']==hashlib.sha256(token.encode()).hexdigest()
    assert sidecar['volumes']==['config:/tmp/docker-mailserver','fixture-tls:/mc-tls:ro'] and sidecar['cap_drop']==['ALL']
    assert sidecar['read_only'] and 'privileged' not in sidecar and token not in json.dumps(spec) and old not in json.dumps(spec)
    # Exercise the exact generated bootstrap before using the API.
    cfg=tmp_path/'config';cfg.mkdir();certdir=tmp_path/'tls';certdir.mkdir();boot=spec['services']['bootstrap']['entrypoint']
    script=boot[2].replace('$$','$').replace('/tmp/docker-mailserver',str(cfg)).replace('/mc-tls',str(certdir))
    subprocess.run(['bash','-c',script,boot[3],boot[4].replace('$$','$'),*boot[5:]],check=True)
    f=cfg/'postfix-accounts.cf'; original=f.read_text().splitlines()
    assert len(original)==2 and original[1].startswith(external+'|')
    # Include Dovecot extra fields and confirm they survive reset.
    f.write_text(original[0]+'\n'+original[1]+'|userdb_quota_rule=*:storage=1G\n')
    # Fresh loopback certificate for a real HTTPS transport test, using the
    # exact service handler and the production client (no mocked response).
    p=dict(p,target_ip='127.0.0.1');ca,tls=d.fixture_tls(p);p['fixture_ca']=ca
    (certdir/'cert.pem').write_text(tls['cert']);(certdir/'key.pem').write_text(tls['key'])
    server=svc.Server(('127.0.0.1',0),svc.Handler);p['admin_port']=server.server_port
    server.store=svc.Store(cfg,initial,external,created,hashlib.sha256(token.encode()).hexdigest())
    server.tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);server.tls.load_cert_chain(certdir/'cert.pem',certdir/'key.pem')
    monkeypatch.setattr(d,'dns_preflight',lambda p:None)
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    try:
        a=d.FixtureAdmin(p,token);bad=d.FixtureAdmin(p,'bad-token')
        bad.rejected();assert a.identities()=={initial,external}
        with pytest.raises(r.RFCError,match='ADMIN_HTTP_409'):a.reset(initial,'new-pw')
        with pytest.raises(r.RFCError,match='ADMIN_HTTP_409'):a.add('unrelated@'+p['domain'],'new-pw')
        a.add(created,'created-pw');assert a.identities()=={initial,external,created}
        with pytest.raises(r.RFCError,match='ADMIN_HTTP_409'):a.add(created,'duplicate')
        a.reset(external,'replacement');rows=f.read_text().splitlines()
        assert rows[0]==original[0] and rows[1]!=original[1] and rows[1].endswith('|userdb_quota_rule=*:storage=1G')
        assert rows[2].startswith(created+'|')
        a.revoke();a.rejected()
        with pytest.raises(r.RFCError,match='ADMIN_HTTP_403'):a.reset(external,'after-revocation')
        assert f.read_text().splitlines()==rows
        recreated=svc.Store(cfg,initial,external,created,hashlib.sha256(token.encode()).hexdigest())
        assert not recreated.authorized(token)
    finally:
        server.shutdown();server.server_close();thread.join(timeout=5)
