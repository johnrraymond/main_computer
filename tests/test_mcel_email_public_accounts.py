"""Production public-account contract tests; no live provider mutations."""
import json
from pathlib import Path
from types import SimpleNamespace
import pytest
from main_computer import mcel_email_public_accounts as p
from main_computer import gofer_service as g

@pytest.fixture
def root(tmp_path,monkeypatch):
    monkeypatch.setattr(g,'private_state',lambda root: tmp_path/'service.json')
    return tmp_path


def test_creation_consent_and_stable_generated_username(root,monkeypatch):
    calls=[]
    monkeypatch.setattr(p.subprocess,'Popen',lambda *a,**k:calls.append(a))
    with pytest.raises(ValueError): p.operation(root,{'action':'create-account','provider':'atomicmail'})
    data={'action':'create-account','provider':'atomicmail','agent_mailbox_consent':True}
    a=p.operation(root,data); b=p.operation(root,data)
    assert a['state']==b['state']=='running' and a['username']==b['username'] and len(calls)==1
    assert p.operation(root,{'action':'provision-status','provider':'atomicmail','username':a['username']})['state']=='running'
    assert not p.atomic_inventory(root)


def test_atomic_worker_reuses_identity_and_refuses_uncertain_signup(root,monkeypatch):
    folder=p.slot(root,'atomicmail','testagent'); path=folder/'job.json'; p.save(path,{'state':'running','registration':'ATTEMPTED'})
    class Atomic:
        def __init__(self,*a): pass
        def existing(self): return 'testagent@atomicmail.ai'
        def provision(self): raise AssertionError('duplicate registration')
    monkeypatch.setattr(p,'Atomic',Atomic)
    p.worker(root,'atomicmail','testagent')
    assert p.read(path)['state']=='ready'
    assert p.atomic_inventory(root)['atomic:testagent']['email']=='testagent@atomicmail.ai'
    p.save(path,{'state':'running','registration':'ATTEMPTED'})
    monkeypatch.setattr(Atomic,'existing',lambda self:None)
    p.worker(root,'atomicmail','testagent')
    assert p.read(path)['error']=='EMAIL_REGISTRATION_UNCERTAIN_NO_RETRY'


def test_mailpal_existing_gofer_binding_reconciles(root,monkeypatch):
    path=p.slot(root,'mailpal')/'job.json';p.save(path,{'state':'running','enrollment':'ATTEMPTED'})
    monkeypatch.setattr(p,'MailPal',lambda *a:SimpleNamespace(existing=lambda:{'email':'a@mailpal.com','password':'secret'}))
    def gofer(root,payload):
        assert payload['action']=='status'
        return {'ok':True,'senders':{'a':{'email':'a@mailpal.com','default_identity':''}}}
    monkeypatch.setattr(g,'operation',gofer)
    p.worker(root,'mailpal','')
    assert p.read(path)['state']=='ready'
    assert 'secret' not in path.read_text()


def test_advanced_enrollment_preserves_rfc_payload(root,monkeypatch):
    calls=[]
    monkeypatch.setattr(g,'operation',lambda root,payload:(calls.append(payload) or {'ok':True,'senders':{}}))
    payload={'action':'enroll','provider':'other','email':'a@example.test','password':'secret','imap_host':'imap.example.test','imap_port':993,'imap_tls_mode':'tls','smtp_host':'smtp.example.test','smtp_port':587,'smtp_tls_mode':'starttls'}
    assert p.operation(root,payload)['ok'] and calls==[payload]
    assert g.enrollment_fields(payload)['smtp_port']==587


def test_dispatch_atomic_isolation_and_unified_order(root,monkeypatch):
    path=p.slot(root,'atomicmail','testagent')/'job.json';p.save(path,{'state':'ready','email':'testagent@atomicmail.ai'})
    def result(aid,mid,date):
        return {'ok':True,'messages':[{'id':mid,'account':aid,'date':date}],'available':1,'total':1,'page_size':20,'truncated':False,'senders':{'g':{'email':'a@mailpal.com','default_identity':''}}}
    monkeypatch.setattr(g,'operation',lambda root,payload:result('g','1','Fri, 27 Nov 2026 15:00:00 +0000'))
    calls=[]
    def atomic(root,aid,payload):
        calls.append((aid,payload['action']))
        return result(aid,'atomic:testagent:M2','2026-11-27T16:00:00Z')
    monkeypatch.setattr(p,'atomic_operation',atomic)
    data=p.operation(root,{'action':'list','folder':'inbox','account':'','offset':0})
    assert [r['id'] for r in data['messages']]==['atomic:testagent:M2','1']
    assert set(data['senders'])=={'g','atomic:testagent'} and data['total']==2
    p.operation(root,{'action':'detail','id':'atomic:testagent:M2'})
    assert calls[-1]==('atomic:testagent','detail')


def test_atomic_submit_requires_exact_sender_and_preserves_reply_reference():
    class Atomic:
        username='testagent'
        def inbox(self): return 'i',None
        def response(self,rows,tag,method): return rows[tag]
        def jmap(self,calls,submission=False):
            if calls[0][0]=='Mailbox/get': return {'r':{'list':[{'id':'s','role':'sent'}]}}
            self.calls=calls
            return {'e':{'created':{'d':{'id':'m'}}},'s':{'created':{'s':{'id':'sub'}}}}
    at=Atomic(); data={'action':'send','from_email':'wrong@atomicmail.ai','to':'a@mailpal.com','subject':'Re: hello','body':'reply','in_reply_to':'<original>','references':'<original>'}
    with pytest.raises(ValueError):p._atomic_operation(at,'atomic:testagent',data)
    data['from_email']='testagent@atomicmail.ai'
    assert p._atomic_operation(at,'atomic:testagent',data)['state']=='submitted_unverified'
    assert at.calls[0][1]['create']['d']['inReplyTo']==['original']
    assert at.calls[1][1]['create']['s']['envelope']['rcptTo']==[{'email':'a@mailpal.com'}]


def test_atomic_list_uses_inbox_and_namespace():
    class Atomic:
        username='testagent'
        def response(self,rows,tag,method):return rows[tag]
        def jmap(self,calls,submission=False):
            if calls[0][0]=='Mailbox/get': return {'r':{'list':[{'id':'i','role':'inbox'}]}}
            assert calls[0][1]['filter']=={'inMailbox':'i','text':'needle'}
            return {'q':{'ids':['M1'],'total':1},'g':{'list':[{'id':'M1','subject':'Hello','from':[{'email':'a@mailpal.com'}]}]}}
    d=p._atomic_operation(Atomic(),'atomic:testagent',{'action':'list','folder':'inbox','query':'needle'})
    assert d['messages'][0]['id']=='atomic:testagent:M1'


def test_atomic_attachment_is_account_scoped_and_bounded(root):
    class Atomic:
        username='testagent'
        directory=root
        def response(self,rows,tag,method):return rows[tag]
        def jmap(self,calls,submission=False):
            return {'r':{'list':[{'id':'M1','attachments':[{'blobId':'B1','size':3,'name':'note.txt'}]}]}}
        def cli(self,*args):
            req=json.loads(Path(args[-1]).read_text())
            assert req['methodCalls'][0][1]['ids']==['B1']
            return {'methodResponses':[['Blob/get',{'list':[{'id':'B1','size':3,'data:asBase64':'YWJj'}]},'b']]}
    result=p._atomic_operation(Atomic(),'atomic:testagent',{'action':'attachment','id':'atomic:testagent:M1','index':0})
    assert result=={'ok':True,'name':'note.txt','data':'YWJj'}
    with pytest.raises(g.GoferError):p._atomic_operation(Atomic(),'atomic:testagent',{'action':'attachment','id':'atomic:anotheragent:M1','index':0})


def test_provisioning_error_preserves_safe_class_and_status():
    class ProviderException(Exception):
        response=SimpleNamespace(status_code=429)
    code=p.provisioning_error(ProviderException('secret token'))
    assert code=='EMAIL_PUBLIC_PROVIDEREXCEPTION_HTTP_429'
    assert 'secret' not in code
    assert p.provisioning_error(g.GoferError('EMAIL_ENROLLMENT_UNCERTAIN_NO_RETRY'))=='EMAIL_ENROLLMENT_UNCERTAIN_NO_RETRY'


def test_production_worker_authorizes_same_identity_recovery(root,monkeypatch):
    folder=p.slot(root,'mailpal'); path=folder/'job.json'
    p.save(path,{'state':'running','provision_steps':{'identity-enroll':'PASS','mailbox-activate':'ATTEMPTED'}})
    class Provider:
        def __init__(self,*args): pass
        def existing(self): return None
        def preflight(self): pass
        def provision(self,ledger,save,*,recover_activation):
            assert recover_activation and ledger['mailbox-activate']=='ATTEMPTED'
            ledger['mailbox-activate']='PASS'; save()
            return {'email':'a@mailpal.com','password':'secret'}
    monkeypatch.setattr(p,'MailPal',Provider)
    monkeypatch.setattr(g,'operation',lambda *a:{'senders':{'a':{'email':'a@mailpal.com'}}})
    p.worker(root,'mailpal','')
    assert p.read(path)['state']=='ready'


def test_mailpal_creation_disabled_but_existing_accounts_preserved(root, monkeypatch):
    monkeypatch.setattr(p.subprocess,'Popen',lambda *a,**kw: pytest.fail('disabled creation must not spawn worker'))
    with pytest.raises(ValueError,match='EMAIL_PUBLIC_PROVIDER_CREATION_DISABLED'):
        p.operation(root,{'action':'create-account','provider':'mailpal','agent_mailbox_consent':True})
    monkeypatch.setattr(g,'operation',lambda *a: {'ok':True,'senders':{'old':{'email':'existing@mailpal.com'}}})
    assert p.operation(root,{'action':'status'})['senders']['old']['email']=='existing@mailpal.com'


def test_selected_atomic_read_checks_only_its_own_account(root,monkeypatch):
    selected=p.slot(root,'atomicmail','testagent')/'job.json'
    p.save(selected,{'state':'ready','email':'testagent@atomicmail.ai'})
    unrelated=p.slot(root,'atomicmail','otheragent')/'job.json'
    p.save(unrelated,{'state':'ready','email':'otheragent@atomicmail.ai'})
    original=p.read; checked=[]
    def checked_read(path):
        checked.append(path)
        assert path!=unrelated
        return original(path)
    monkeypatch.setattr(p,'read',checked_read)
    monkeypatch.setattr(p,'atomic_inventory',lambda *a:pytest.fail('Selected read scanned entire inventory'))
    monkeypatch.setattr(p,'_atomic_operation',lambda *a:{'ok':True})
    assert p.atomic_operation(root,'atomic:testagent',{'action':'list'})=={'ok':True}
    assert checked==[selected]
    p.save(selected,{'state':'blocked','email':'testagent@atomicmail.ai'})
    with pytest.raises(g.GoferError,match='EMAIL_ATOMIC_ACCOUNT_NOT_FOUND'):
        p.atomic_operation(root,'atomic:testagent',{'action':'list'})


def test_mailbox_role_cache_is_account_scoped_and_expires(root,monkeypatch):
    now=[100.0]; calls=[]
    monkeypatch.setattr(p,'time',SimpleNamespace(monotonic=lambda:now[0]))
    def roles(at):
        calls.append(at.username);return {'inbox':'id-'+at.username}
    monkeypatch.setattr(p,'mailbox_roles',roles)
    a=SimpleNamespace(directory=root/'a',username='testagent')
    b=SimpleNamespace(directory=root/'b',username='otheragent')
    assert p._list_mailbox_roles(a)=={'inbox':'id-testagent'}
    assert p._list_mailbox_roles(a)=={'inbox':'id-testagent'}
    assert p._list_mailbox_roles(b)=={'inbox':'id-otheragent'}
    assert calls==['testagent','otheragent']
    now[0]+=61
    assert p._list_mailbox_roles(a)=={'inbox':'id-testagent'}
    assert calls==['testagent','otheragent','testagent']
