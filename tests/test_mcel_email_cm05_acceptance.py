"""Isolated CM05 evidence, fixture admission and independent flag witness."""
from contextlib import contextmanager, nullcontext
from email.message import EmailMessage
from types import SimpleNamespace
from unittest.mock import Mock
import json
import pytest
from tools import mcel_email_cm05_acceptance as c
from tools.mcel_email_full_functional_acceptance import Blocked

TAG='a'*24; REPORT='b'*24; OLD='c'*24; DOMAIN='cm02-'+TAG+'.test'
SENDER='seed@'+DOMAIN; RECEIVER='b-'+TAG+'@'+DOMAIN
BASE={'incumbent':'other@example.org'}

def pass_checks(names):return {n:{'status':'PASS'} for n in names}

def live():
    return {'schema':'mcel.email.managed-acceptance.v1','run_id':REPORT,'source_run':TAG,'resumed_fixture':TAG,
            'suite':'live-update-only','status':'PASS','checks':pass_checks(c.LIVE),'manual_sync':False,'manual_prefetch':False,
            'controller':'coolify-b','network':'testnet','domain':DOMAIN,'remote_service':'mc-rfc-'+TAG,
            'remote_resource':'resource','connection_endpoint':'144.126.212.9','ports':c.h.PORTS,
            'live_update_open_seconds':61.031,'live_update_delivery_witness':{'status':'VERIFIED','scope':'independent recipient IMAP BODY.PEEK','exact_subject_count':1,'exact_envelope_body_count':1}}


def test_source_report_requires_exact_scope_and_unique_witness():
    data=live();assert c.live_evidence(data,TAG)
    data['live_update_delivery_witness']['exact_envelope_body_count']=2
    assert not c.live_evidence(data,TAG)
    data=live();data['checks']['open-inbox-autonomous-ui-update']['status']='FAIL'
    assert not c.live_evidence(data,TAG)
    data=live();data['live_update_open_seconds']=60.99
    assert not c.live_evidence(data,TAG)


def test_source_file_hash_and_identity(tmp_path):
    p=tmp_path/'runtime'/'reports'/'mcel_email_managed_acceptance'/REPORT/'report.json';p.parent.mkdir(parents=True)
    p.write_text(json.dumps(live()));data,sha=c.load_evidence(tmp_path,REPORT)
    assert data['run_id']==REPORT and len(sha)==64
    data['manual_sync']=True;p.write_text(json.dumps(data))
    with pytest.raises(Blocked,match='AUTONOMY'):c.load_evidence(tmp_path,REPORT)


def test_prior_partial_run_only_inherits_exact_passed_lanes():
    d={'run_id':OLD,'source_run':OLD,'status':'INCOMPLETE','controller':'coolify-b','network':'testnet',
       'domain':'cm02-'+OLD+'.test','remote_service':'mc-rfc-'+OLD,'checks':pass_checks((*c.CLEAN,*c.FOLDER,*c.CORE))}
    d['checks']['open-inbox-autonomous-ui-update']={'status':'FAIL'}
    assert c.prior_coverage(d,'coolify-b','testnet')=={'folder-and-read-unread':True,'core-and-attachments':True}
    d['checks']['rfc-folder-0-inbox-spam-autonomous-ui']={'status':'FAIL'}
    assert not c.prior_coverage(d,'coolify-b','testnet')['folder-and-read-unread']
    assert c.prior_coverage(d,'coolify-b','testnet')['core-and-attachments']
    d['checks'][c.CLEAN[0]]={'status':'FAIL'}
    assert not any(c.prior_coverage(d,'coolify-b','testnet').values())


@pytest.fixture
def fixture(tmp_path,monkeypatch):
    q={'tag':TAG,'controller':'coolify-b','network':'testnet','server_id':TAG,'cleanup_verified':True,
       'prepare_intent':True,'deploy_intent':True,'baseline':BASE,'gofer_identity':{'id':'gofer'},
       'emails':['a-'+TAG+'@'+DOMAIN,RECEIVER,'reset-'+TAG+'@'+DOMAIN]}
    j=SimpleNamespace(data=q); p={'initial_email':SENDER,'domain':DOMAIN,'marker':'mc-rfc-'+TAG,'target_ip':'144.126.212.9'}
    remote=SimpleNamespace(data={'plan':p,'state':'READY','cm03_task':{'action':'create-mailbox','state':'PASS'},
       'create_intent':True,'start_intent':True,'resource':'resource','admin_token':'private','password':'private-a',
       'managed_mailboxes':{RECEIVER:{'state':'READY','password':'private-b'}},
       'checks':{k:'PASS' for k in ('smtp-imap-tls-readiness','roundtrip-tls','roundtrip-starttls','mailbox-administration-ready')}})
    monkeypatch.setattr(c.h.g,'private_state',lambda _:tmp_path/'private'/'service.json')
    monkeypatch.setattr(c.h,'_private_folder',lambda p:p)
    monkeypatch.setattr(c.h.g,'_auth_lock',lambda p:nullcontext())
    monkeypatch.setattr(c.h,'gofer_identity',lambda _:q['gofer_identity'])
    monkeypatch.setattr(c.h.m,'journal',lambda *_:remote)
    monkeypatch.setattr(c.h,'owned_fixture',lambda *_:p)
    monkeypatch.setattr(c.h,'trust_target',lambda *_:({},'container','cert'))
    monkeypatch.setattr(c.h,'trust_absent',lambda *_:True)
    monkeypatch.setattr(c.h.m,'binding',lambda *_:object())
    monkeypatch.setattr(c.h.d,'matching',lambda *_:{'uuid':'resource'})
    monkeypatch.setattr(c.h.m,'admin',lambda *_:SimpleNamespace(identities=lambda:{SENDER,RECEIVER}))
    monkeypatch.setattr(c.h.d,'login',lambda *_:True)
    return tmp_path,j,remote


def test_admit_existing_post_enrollment_fixture(fixture):
    root,j,remote=fixture
    r,pws=c.admit(root,j,live(),'coolify-b','testnet',BASE)
    assert r is remote and list(pws)==[SENDER,RECEIVER] and j.data['cleanup_verified'] is True

@pytest.mark.parametrize('change,reason',[
    ('cleanup','PRIOR_CLEANUP'),('resource','RESOURCE_MISMATCH'),('pending','MAILBOX_INVENTORY'),('task','FIXTURE_NOT_READY'),('extra','MAILBOX_INVENTORY')])
def test_admission_refuses_unsafe_fixture(fixture,change,reason):
    root,j,remote=fixture;source=live()
    if change=='cleanup':j.data['cleanup_verified']=False
    elif change=='resource':source['remote_resource']='different'
    elif change=='pending':remote.data['managed_mailboxes'][RECEIVER]['state']='PENDING'
    elif change=='task':remote.data['cm03_task']['state']='RUNNING'
    else:remote.data['managed_mailboxes']['unrelated@'+DOMAIN]={'state':'READY'}
    with pytest.raises(Blocked,match=reason):c.admit(root,j,source,'coolify-b','testnet',BASE)


def test_flag_witness_exact_message_and_flags():
    msg=EmailMessage();msg['From']=SENDER;msg['To']=RECEIVER;msg['Subject']='test '+REPORT;msg['Message-ID']='<id@test>';msg.set_content('body')
    conn=Mock();conn.select.return_value=('OK',[])
    @contextmanager
    def imap(*_):yield conn
    w=SimpleNamespace(matches=lambda *a,**kw:[('inbox',b'INBOX',b'12',msg,False)],imap=imap)
    args=(w,RECEIVER,'secret',REPORT,'test '+REPORT,'id@test',SENDER,'body')
    conn.uid.return_value=('OK',[(b'1 (UID 12 FLAGS (\\Seen \\Flagged) BODY[] {100}',msg.as_bytes()),b')'])
    assert c.flagged(*args) is True
    conn.uid.return_value=('OK',[(b'1 (UID 12 FLAGS (\\Seen) BODY[] {100}',msg.as_bytes()),b')'])
    assert c.flagged(*args) is False
    assert conn.select.call_args.kwargs=={'readonly':True}
    assert conn.uid.call_args.args==('FETCH',b'12','(BODY.PEEK[] FLAGS)')
    with pytest.raises(Blocked,match='MESSAGE_MISMATCH'):c.flagged(*args[:5],'wrong@test',*args[6:])
    w.matches=lambda *a,**kw:[]
    assert c.flagged(*args) is None


def test_cli_requires_authorization_before_mutation():
    with pytest.raises(SystemExit) as exc:c.main(['--host','coolify-b','--fixture',TAG,'--live-report',REPORT])
    assert exc.value.code==2
