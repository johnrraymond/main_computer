from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import json
import pytest
from main_computer import gofer_service as g
from tools import mcel_email_provider_battery as t
from tools import mcel_email_provider_bakein as b
from tools import mcel_email_signup_bakein as s


def client():
    return g.Client({'installation':'a'*20,'port':18090})


def test_compact_inventory_identity_inside_template():
    html=b'''<div data-account-id="evil" data-account-email="evil@example.test"></div>
    <template id="compose-account-data"><div data-account-id="a" data-account-email="a@example.test" data-account-name="A" data-account-default-identity=""></div>
    <div data-account-id="a" data-identity-id="alias" data-identity-email="alias@example.test"></div>
    <div data-compose-account-id="b" data-compose-account-email="b@example.test" data-compose-account-default-identity="alias"></div></template>'''
    c=client(); c.page=lambda _: setattr(c,'forms',g.Forms(html)); rows=c.sending_accounts()
    assert set(rows)=={'a','b'} and rows['b']['default_identity']=='alias'


def test_unrecognized_and_conflicting_inventory_fail_closed():
    c=client()
    for html in (b'<template id="compose-account-data"><div data-unknown-account="a"></div></template>',
                 b'<template id="compose-account-data"><div data-account-id="a" data-account-email="a@example.test"></div><div data-account-id="a" data-account-email="b@example.test"></div></template>'):
        c.page=lambda _: setattr(c,'forms',g.Forms(html))
        with pytest.raises(g.GoferError,match='INVENTORY_UNAVAILABLE'): c.sending_accounts()


def test_inbox_query_never_counts_sent_copy_or_other_account():
    c=client(); c.ungroup=Mock()
    c.obj=Mock(side_effect=[{'ids':[{'id':'1','account':'a'},{'id':'2','account':'a'},{'id':'3','account':'b'}],'total':3},
                            {'ids':[{'id':'2','account':'a'},{'id':'3','account':'b'}],'total':2}])
    assert c.ids('inbox','unique marker','a')==([{'id':'2','account':'a'}],1,False)
    assert c.obj.call_args_list[-1].args[0]=='/mail/folder/inbox/ids'


def test_enrollment_commit_after_failed_wizard_reconciles_without_second_write(monkeypatch):
    monkeypatch.setattr(g.time,'sleep',lambda _:None)
    c=Mock(); rows={'a':{'email':'a@example.test','name':'A','default_identity':''}}
    c.sending_accounts.side_effect=[{},g.GoferError('GOFER_ACCOUNT_INVENTORY_UNAVAILABLE'),{},rows]
    c.call.side_effect=[(200,{'X-Gofer-Connection-Test':'ok'},b''),OSError('response failed')]
    assert g.enroll_account(c,{'provider':'gmail','email':'a@example.test','password':'secret'})['account']=='a'
    assert [a.args[0] for a in c.call.call_args_list]==['/api/accounts/test','/api/accounts']


def test_separate_smtp_credentials_preserved_and_validated():
    fields=s.profile('a@ethereal.email','imap-user','imap-secret','imap.ethereal.email',993,'smtp.ethereal.email',587,'starttls')
    fields.update(smtp_username='smtp-user',smtp_password='smtp-secret')
    row=g.enrollment_fields(fields)
    assert (row['username'],row['password'],row['smtp_username'],row['smtp_password'])==('imap-user','imap-secret','smtp-user','smtp-secret')
    with pytest.raises(ValueError): g.enrollment_fields({**fields,'smtp_password':'x\n'})


class Fixture:
    def __init__(self): self.accounts={}; self.messages=[]; self.creates=0; self.sends=0; self.fail=False
    def __call__(self,p):
        action=p['action']
        if action=='status': return {'senders':self.accounts}
        if action=='enroll':
            self.creates+=1; self.accounts[str(self.creates)]={'email':p['email']}
            if self.fail: raise b.Blocked('GOFER_ENROLLMENT_UNCERTAIN_REFRESH_HTTP_503')
            return {'account':str(self.creates)}
        if action=='send':
            self.sends+=1; aid=next(k for k,v in self.accounts.items() if v['email']==p['to'])
            self.messages.append({'id':str(self.sends),'account':aid,'sender':p['from_email'],'to':p['to'],'subject':p['subject'],'body':p['body'],'message_id':f'<{self.sends}@fixture.test>'})
            if self.fail: raise b.Blocked('EMAIL_RESPONSE_NOT_JSON')
            return {'state':'submitted_unverified'}
        if action=='list':
            assert p['folder']=='inbox'
            return {'messages':[m for m in self.messages if m['account']==p['account']]}
        if action=='detail': return next(m for m in self.messages if m['id']==p['id'])
        raise AssertionError(action)


def empty(): return {'profiles':{},'mailboxes':{},'accounts':{},'stages':{}}


def provision(side,record):
    address=side+'@ethereal.email'; record(side,{'address':address})
    return s.profile(address,address,'fixture-secret','imap.ethereal.email',993,'smtp.ethereal.email',587,'starttls')


def test_resume_reconciles_committed_writes_without_repeating():
    f=Fixture(); f.fail=True; j=empty(); report={'service':'fixture','run_id':'run'}
    t.exercise(f,provision,j,lambda:None,30,False,report)
    assert f.creates==f.sends==2
    assert j['stages']['receive-a']==j['stages']['receive-b']=='PASS'
    t.exercise(f,lambda *args: pytest.fail('re-provisioned'),j,lambda:None,30,False,report)
    assert f.creates==f.sends==2


def test_uncertain_provision_never_repeated():
    j=empty(); j['stages']['provision-a']='ATTEMPTED'
    with pytest.raises(b.Blocked,match='PROVISION_UNCERTAIN_NO_RETRY'):
        t.exercise(Fixture(),lambda *args: pytest.fail('re-provisioned'),j,lambda:None,30,False,{'service':'fixture','run_id':'run'})


def test_uncertain_enroll_never_repeated():
    j=empty(); j['profiles']={side:provision(side,lambda *a:None) for side in ('a','b')}; j['stages']['enroll-a']='ATTEMPTED'; f=Fixture()
    with pytest.raises(b.Blocked,match='ENROLLMENT_UNCERTAIN_NO_RETRY'):
        t.exercise(f,provision,j,lambda:None,30,False,{'service':'fixture','run_id':'run'})
    assert f.creates==0


def test_uncertain_send_observed_but_never_repeated(monkeypatch):
    f=Fixture(); j=empty(); j['stages']['submit-a']='ATTEMPTED'; calls=[]
    def wait(*args):
        calls.append(args); raise b.Blocked('DELIVERY_NOT_OBSERVED_BEFORE_DEADLINE')
    monkeypatch.setattr(b,'wait_received',wait)
    with pytest.raises(b.Blocked,match='DELIVERY_NOT_OBSERVED'):
        t.exercise(f,provision,j,lambda:None,30,False,{'service':'fixture','run_id':'run'})
    assert f.sends==0 and len(calls)==1


def test_provider_failure_does_not_abort_catalog(tmp_path):
    seen=[]
    def runner(service,*args):
        seen.append(service)
        if service=='ethereal': raise RuntimeError('fixture secret')
        return {'status':'REGISTRATION_BLOCKED','consumer_promotion':'NOT_CERTIFIED'}
    results=t.run_catalog(['ethereal','gmx','aol'],None,'run',tmp_path,tmp_path,runner)
    assert seen==['ethereal','gmx','aol'] and results['ethereal']['status']=='BLOCKED'
    assert 'fixture secret' not in repr(results)


def test_all_consumer_lanes_probed_without_signup(tmp_path):
    args=SimpleNamespace(no_tls_probe=False)
    calls=[]
    for name in ('gmx','aol','icloud','webde','gmail','yahoo','outlook','vivaldi','disroot'):
        r=t.run_one(name,args,'a'*24,tmp_path,tmp_path,lambda p:(calls.append(p) or {'imap_tls':'PASS','smtp_tls':'PASS'}))
        assert r['status']=='REGISTRATION_BLOCKED' and r['consumer_promotion']=='NOT_CERTIFIED'
    assert len(calls)==9


def test_private_journal_outside_report_tree(tmp_path,monkeypatch):
    monkeypatch.setattr(g,'private_state',lambda root:tmp_path/'protected'/'service.json')
    path=t.journal_path(tmp_path,'a'*24,'ethereal'); t._replace_private(path,json.dumps({'password':'secret'}).encode())
    assert path.parent.parent.name=='provider-battery' and path.parent.parent.parent.name=='protected'
    if t.os.name!='nt': assert path.stat().st_mode&0o777==0o600
    assert t.load_journal(path)['password']=='secret'


def test_greenmail_isolated_engine_evidence_not_consumer_promotion(tmp_path,monkeypatch):
    from tools import email_engine_bakeoff as lab
    monkeypatch.setattr(lab,'command',lambda *a,**k:'ok')
    called=[]
    def run(candidate,project,args,path):
        called.append((candidate,project,args.messages,path))
        keys=('headless_auth','imap_two_accounts','smtp_delivery','send_reply','account_scope','accounts_recreate','fresh_delivery_recreate')
        return {'checks':{k:{'status':'PASS'} for k in keys},'cleanup':'PASS'}
    monkeypatch.setattr(lab,'run_candidate',run)
    args=SimpleNamespace(no_tls_probe=True,authorize_engine_lab=True,timeout=30)
    r=t.run_one('greenmail',args,'a'*24,tmp_path,tmp_path)
    assert called[0][0]=='gofer' and called[0][2]==2 and r['status']=='ISOLATED_ENGINE_PASS'
    assert r['consumer_promotion']=='NOT_CERTIFIED'


def test_mailslurp_requires_free_plan_before_any_provision(tmp_path,monkeypatch):
    monkeypatch.delenv('MAILSLURP_API_KEY',raising=False)
    r=t.run_one('mailslurp',SimpleNamespace(no_tls_probe=True,confirm_free_plan=False),'a'*24,tmp_path,tmp_path)
    assert r['status']=='PREREQUISITE_REQUIRED'


def test_safe_error_preserves_network_code_without_sensitive_details():
    from tools.mcel_functional_auth import SmokeFailure
    assert t.safe_error(SmokeFailure('trusted-https-failed'))=='trusted-https-failed'
    assert t.safe_error(RuntimeError('secret https://test.invalid net::ERR_CONNECTION_REFUSED'))=='RuntimeError:ERR_CONNECTION_REFUSED'
    assert t.safe_error(RuntimeError('fixture secret'))=='RuntimeError'


def test_focused_resume_preserves_other_provider_results(tmp_path,monkeypatch):
    monkeypatch.chdir(tmp_path)
    run='a'*24
    folder=tmp_path/'runtime/reports/mcel_email_provider_battery'/run
    folder.mkdir(parents=True)
    green={'status':'ISOLATED_ENGINE_PASS','checks':{'smtp_delivery':'PASS'}}
    (folder/'summary.json').write_text(json.dumps({'schema':'mcel.email.provider-battery.v1','run_id':run,'results':{'greenmail':green,'ethereal':{'status':'BLOCKED'}}}))
    def runner(services,*args):
        assert services==['ethereal']
        return {'ethereal':{'status':'CAPTURE_ONLY_PASS'}}
    monkeypatch.setattr(t,'run_catalog',runner)
    assert t.main(['--service','ethereal','--resume',run])==0
    result=json.loads((folder/'summary.json').read_text())['results']
    assert result['greenmail']==green and result['ethereal']['status']=='CAPTURE_ONLY_PASS'


def test_gateway_failure_reports_stage_without_exposing_secret(tmp_path,monkeypatch):
    from contextlib import contextmanager
    from tools import mcel_functional_auth as auth
    @contextmanager
    def unavailable(origin):
        raise RuntimeError('secret net::ERR_CONNECTION_REFUSED')
        yield
    monkeypatch.setattr(auth,'authenticated_request',unavailable)
    monkeypatch.setattr(g,'private_state',lambda root:tmp_path/'protected'/'service.json')
    args=SimpleNamespace(no_tls_probe=True,authorize_provision=True,authorize_enrollment=True,authorize_test_mail=True)
    result=t.run_one('ethereal',args,'a'*24,tmp_path,tmp_path)
    assert result['stage']=='gateway-authentication'
    assert result['error']=='RuntimeError:ERR_CONNECTION_REFUSED'
    assert 'secret' not in repr(result)
