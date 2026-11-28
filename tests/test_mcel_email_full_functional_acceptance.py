"""Offline tests for the acceptance harness; fixture delivery is never live evidence."""
import json
from pathlib import Path
import pytest
from main_computer import gofer_service as g, mcel_email_public_accounts as accounts
from main_computer.mcel_email_application import render_email_page
from tools import mcel_email_full_functional_acceptance as a
from test_mcel_email_native import browser

@pytest.fixture
def root(tmp_path,monkeypatch):
    monkeypatch.setattr(g,'private_state',lambda root:tmp_path/'service.json')
    return tmp_path


def test_private_journal_ownership_and_mutation_reconciliation(root):
    j=a.Journal(root); folder,owned=j.reserve('atomic-a'); assert not owned['creation_attempted']
    j.attempt('forward'); prior=j.row['run_id']; again=a.Journal(root)
    assert again.row['run_id']==prior
    with pytest.raises(a.Blocked,match='PRIOR_MUTATION'): again.attempt('forward')
    with pytest.raises(a.Blocked,match='PREVIOUS_ROUNDTRIP'): a.Journal(root,True)
    again.confirmed('forward'); again.row['complete']=True; again.save()
    fresh=a.Journal(root); assert fresh.row['run_id']!=prior and fresh.row['owned']==again.row['owned'] and not fresh.row['attempts']


def test_refuses_adopting_existing_production_atomic(root):
    j=a.Journal(root); username=j.row['username']+'a'
    folder=accounts.slot(root,'atomicmail',username); accounts.save(folder/'job.json',{'state':'ready','email':username+'@atomicmail.ai'})
    with pytest.raises(a.Blocked,match='NOT_TEST_OWNED'): j.reserve('atomic-a')


@pytest.mark.parametrize('body,expected',[('token',True),('token\r\nquoted original',True),('prefix token',False),('quoted\ntoken',False),('token extra',False)])
def test_message_match_requires_complete_first_line(body,expected):
    row={'from':'Agent <a@mailpal.com>','to':'b@atomicmail.ai','subject':'test','body':body}
    assert a.message_matches(row,'a@mailpal.com','b@atomicmail.ai','test','token')==expected
    assert not a.message_matches(row,'other@mailpal.com','b@atomicmail.ai','test','token')
    assert not a.message_matches(row,'a@mailpal.com','wrong@atomicmail.ai','test','token')


def test_gofer_migrates_restart_policy_without_recreating_data(root,monkeypatch):
    record={'installation':'test','port':18090}; obj={'State':{'Running':False},'HostConfig':{'RestartPolicy':{'Name':'no'}}}
    calls=[]
    monkeypatch.setattr(g,'state',lambda *args,**kw:(root/'service.json',record))
    monkeypatch.setattr(g,'inspect',lambda *args,**kw:obj)
    def docker(*args,**kw):
        calls.append(args)
        if args[0]=='update': obj['HostConfig']['RestartPolicy']['Name']='unless-stopped'
        if args[0]=='start': obj['State']['Running']=True
    monkeypatch.setattr(g,'docker',docker); monkeypatch.setattr(g.Client,'call',lambda *args,**kw:(200,{},b'')); monkeypatch.setattr(g,'authenticated',lambda *args:None)
    g.start(root)
    assert [x[0] for x in calls]==['update','start']
    calls.clear(); g.start(root); assert calls==[]


def test_gofer_witness_never_repairs_service(root,monkeypatch):
    monkeypatch.setattr(g,'state',lambda *a:(root/'service.json',{}))
    monkeypatch.setattr(g,'inspect',lambda *a,**kw:{'Id':'test','HostConfig':{'RestartPolicy':{'Name':'no'}}})
    monkeypatch.setattr(g,'start',lambda *a:pytest.fail('must not start service in acceptance'))
    with pytest.raises(a.Blocked,match='RESTART_POLICY_MISSING'): a.gofer_witness(root)


def test_secure_startup_wiring():
    text=(Path(__file__).resolve().parents[1]/'scripts/main-computer-start-stop.ps1').read_text(encoding='utf-8-sig')
    helper=text.split('function Invoke-MainComputerStartupAppDiagnostic',1)[1].split('function Get-PidFromPayload',1)[0]
    assert 'if ($RestartCli -and (Test-MainComputerHardenedContext $launchContext))' in helper
    assert helper.index('refusing CLI-only downgrade')<helper.index('main_computer.gofer_service start')<helper.index('Start-Process -FilePath $pythonCommand')
    assert 'if ($hardened) {\n    Write-Host "Starting managed Gofer email engine' in text


def test_authorizations_required():
    with pytest.raises(SystemExit): a.main([])


def test_native_ui_harness_against_disposable_fixture(root,browser,monkeypatch):
    # Test only: actual Chromium/MCEL renderer with deterministic fixture API.
    # The live runner never uses route() or overrides fetch.
    ctx=browser.new_context(viewport={'width':1400,'height':850}); journal=a.Journal(root)
    html=render_email_page(); senders={}; rows=[]; mutations=[]
    ui=a.UI.__new__(a.UI); ui.page=ctx.new_page(); ui.frame=ui.page; ui.inventory=None; ui.lists=[]; ui.confirm=False
    ui.page.set_default_timeout(5000)
    original_receipt=ui.receipt
    ui.receipt=lambda name,after,timeout=180000:original_receipt(name,after,min(timeout,5000))
    ui.page.on('dialog',lambda d:d.accept() if ui.confirm and d.type=='confirm' else d.dismiss())
    def fixture(q):
        action=q['action']; result={'ok':True,'senders':senders}
        if action=='create-account':
            provider=q['provider']; username=q.get('username',''); addr='test@mailpal.com' if provider=='mailpal' else username+'@atomicmail.ai'
            aid='mailpal' if provider=='mailpal' else 'atomic:'+username
            accounts.save(accounts.slot(root,provider,username)/'job.json',{'state':'ready','email':addr})
            senders[aid]={'email':addr,'default_identity':''}; result.update(state='ready',email=addr,username=username); mutations.append(action)
        if action=='list':
            def match(x): return (not q['account'] or x['account']==q['account']) and (q['folder']==x['folder'] or q['folder']=='all' or q['folder']=='starred' and x.get('star')) and (not q['query'] or q['query'] in x['subject'])
            found=[x for x in rows if match(x)]
            result.update(messages=found,available=len(found),total=len(found),page_size=20,truncated=False)
        if action=='send':
            mutations.append(action); dest=next(k for k,v in senders.items() if v['email']==q['to'])
            for folder,aid in [('sent',q['account_id']),('inbox',dest)]:
                rows.append({'id':str(len(rows)+1),'account':aid,'folder':folder,'sender':q['from_email'],'to':q['to'],'subject':q['subject'],'body':q['body'],'snippet':q['body'],'date':'2026-11-27','message_id':'<fixture-'+str(len(rows))+'>','reply_to':q['from_email']})
        if action=='detail': result.update(next(x for x in rows if x['id']==q['id']),files=[])
        if action=='flag':
            mutations.append(action); x=next(x for x in rows if x['id']==q['id']); x['star']=not x.get('star')
        ui.inventory={k:x['email'] for k,x in senders.items()}
        if action=='list': ui.lists.append({**{k:q.get(k) for k in ('account','folder','query')},**{k:result.get(k) for k in ('total','available','truncated')},'count':len(result['messages'])})
        return result
    ui.page.expose_function('fixtureMail',fixture)
    ui.page.evaluate('''()=>{window.fetch=async(url,options)=>{const envelope=JSON.parse(options.body);const result=await window.fixtureMail(envelope.request||envelope);return {ok:true,json:async()=>envelope.action==='read-start'?{ok:true,job:'fixture',done:true,pending:[],errors:{},result:{...result,observed_sources:['gofer','atomic']}}:result};}}''')
    try:
        ui.page.set_content(html); ui.wait_state('mail-view','add'); ma,me=ui.create(journal,'atomic-a'); aa,ae=ui.create(journal,'atomic-b')
        subject='Test '+journal.row['run_id']; body='unique outbound'; reply='unique reply'
        ui.send(journal,'f',ma,me,ae,subject,body)
        assert ui.find(aa,'inbox',me,ae,subject,body,journal.row['run_id'],0)
        ui.send(journal,'r',aa,ae,me,'Re: '+subject,reply,reply=True)
        assert ui.find(ma,'inbox',ae,me,'Re: '+subject,reply,journal.row['run_id'],0); ui.back()
        assert ui.find(aa,'sent',ae,me,'Re: '+subject,reply,journal.row['run_id'],0); ui.back()
        ui.star(journal,'flag',ma,ae,me,'Re: '+subject,reply,journal.row['run_id'],0)
        ui.star(journal,'flag',ma,ae,me,'Re: '+subject,reply,journal.row['run_id'],0)
        assert mutations==['create-account','create-account','send','send','flag']
        assert ui.create(journal,'atomic-a')==(ma,me)
    finally: ctx.close()
