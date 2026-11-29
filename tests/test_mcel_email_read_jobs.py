"""Job protocol and native renderer regression tests; no provider/network mutations."""
import threading
import time
from pathlib import Path
import pytest
from main_computer import gofer_service as g, mcel_email_read_jobs as j, mcel_email_public_accounts as public
from test_mcel_email_native import browser, page, nav, wait_view
from main_computer.mcel_email_application import render_email_page


def result(aid, mid, date):
    return {'ok':True,'messages':[{'id':mid,'account':aid,'date':date}],
            'total':1,'available':1,'offset':0,'page_size':20,'truncated':False}


def begin(root, account='', owner='one'):
    return j.operation(root,{'action':'read-start','request':{'action':'list','folder':'inbox','query':'','account':account,'offset':0}},owner=owner)


def poll(root, job, condition, owner='one'):
    end=time.monotonic()+3
    while time.monotonic()<end:
        snapshot=j.operation(root,{'action':'read-poll','job':job},owner=owner)
        if condition(snapshot): return snapshot
        time.sleep(.01)
    pytest.fail('job did not produce expected snapshot')


def test_unified_partial_atomic_isolated_from_stalled_gofer(tmp_path, monkeypatch):
    gate=threading.Event(); started=threading.Event()
    atomic='atomic:testagent'
    monkeypatch.setattr(public,'atomic_inventory',lambda root:{atomic:{'email':'testagent@atomicmail.ai'}})
    def gofer(root,payload,**kwargs):
        started.set(); assert gate.wait(5)
        return result('g','1','2026-11-28T12:00:00Z')
    def native(root,aid,payload):
        assert aid==atomic
        return result(aid,aid+':M1','2026-11-28T11:00:00Z')
    monkeypatch.setattr(g,'operation',gofer);monkeypatch.setattr(public,'atomic_operation',native)
    try:
        start=begin(tmp_path); assert started.wait(2)
        partial=poll(tmp_path,start['job'],lambda x:x['result'] is not None)
        assert not partial['done'] and partial['pending']==['gofer']
        assert [r['id'] for r in partial['result']['messages']]==[atomic+':M1']
        # Identical in-flight reads share a job, not a duplicate provider call.
        assert begin(tmp_path)['job']==start['job']
        independent=begin(tmp_path,atomic)
        final=poll(tmp_path,independent['job'],lambda x:x['done'])
        assert final['result']['messages'][0]['id']==atomic+':M1'
        with pytest.raises(g.GoferError,match='EMAIL_READ_JOB_EXPIRED'):
            j.operation(tmp_path,{'action':'read-poll','job':start['job']},owner='two')
    finally: gate.set()
    final=poll(tmp_path,start['job'],lambda x:x['done'])
    assert [r['id'] for r in final['result']['messages']]==['1',atomic+':M1']


def test_partial_status_and_failure_are_not_empty_inventory(tmp_path,monkeypatch):
    gate=threading.Event()
    atomic='atomic:testagent'
    monkeypatch.setattr(public,'atomic_inventory',lambda root:{atomic:{'email':'testagent@atomicmail.ai'}})
    def fail(*a,**k):
        assert gate.wait(5);raise g.GoferError('GOFER_SERVICE_UNAVAILABLE')
    monkeypatch.setattr(g,'operation',fail)
    job=j.operation(tmp_path,{'action':'read-start','request':{'action':'status'}},owner='one')['job']
    try:
        partial=poll(tmp_path,job,lambda x:x['result'] is not None)
        assert partial['result']['observed_sources']==['atomic'] and not partial['done']
    finally: gate.set()
    final=poll(tmp_path,job,lambda x:x['done'])
    assert final['errors']=={'gofer':'GOFER_SERVICE_UNAVAILABLE'}
    assert set(final['result']['senders'])=={atomic}
    monkeypatch.setattr(public,'atomic_inventory',lambda root:{})
    empty=j.operation(tmp_path,{'action':'read-start','request':{'action':'status'}},owner='one')['job']
    final=poll(tmp_path,empty,lambda x:x['done'])
    assert final['result'] is None and final['errors']


def test_route_refuses_read_jobs_without_verified_session(monkeypatch):
    from test_email_app import fake_handler
    from main_computer import mcel_email_route as route
    monkeypatch.setattr(route,'enabled',lambda:True)
    h=fake_handler();h._read_json.return_value={'action':'read-poll','job':'x'}
    route.handle_email(h)
    assert h._send_json.call_args.args[1]==403


def test_navigation_escapes_unfinished_job_and_late_result(page):
    page.evaluate('''()=>{window.testMail.senders={alpha:{email:'alpha@example.test',default_identity:''},beta:{email:'beta@example.test',default_identity:''}};
      const original=window.fetch;window.stalled=false;window.polls=0;
      const pending={ok:true,job:'blocked',done:false,pending:['gofer'],errors:{},result:null};
      window.fetch=async(url,options)=>{const q=JSON.parse(options.body);
       if(q.action==='read-start'&&q.request.action==='list'&&!q.request.account){window.stalled=true;return {ok:true,json:async()=>pending};}
       if(q.action==='read-poll'&&q.job==='blocked'){window.polls++;await new Promise(resolve=>window.releaseBlocked=resolve);return {ok:true,json:async()=>({...pending,done:true,pending:[],result:{messages:[{id:'obsolete',sender:'Obsolete',account:'alpha'}],available:1,total:1,page_size:20,truncated:false}})};}
       return original(url,options);};}''')
    page.set_content(render_email_page());page.wait_for_function('window.stalled&&window.polls>0')
    page.locator('[data-select-key="add"]').click();wait_view(page,'add')
    assert page.locator('form[data-intent="intent:create-atomic"]').is_visible()
    page.locator('[data-select-key="account:beta"]').click();wait_view(page,'mail')
    assert 'Inbox' in nav(page)
    page.evaluate('window.releaseBlocked()')
    page.wait_for_timeout(150)
    assert page.evaluate("window.__mcelEmail.app.readState('state:messages').map(x=>x.id)")==['1']


def test_unified_progressively_publishes_results(page):
    page.evaluate('''()=>{window.testMail.senders={alpha:{email:'alpha@example.test',default_identity:''},beta:{email:'beta@example.test',default_identity:''}};
      const original=window.fetch;window.complete=false;
      const row=(id,account)=>({id,account,sender:'Team',subject:id,date:'2026-11-28',snippet:'preview'});
      function answer(){const messages=window.complete?[row('second','beta'),row('first','alpha')]:[row('first','alpha')];return {ok:true,job:'progress',done:window.complete,pending:window.complete?[]:['gofer'],errors:{},result:{messages,available:messages.length,total:messages.length,page_size:20,truncated:false}};}
      window.fetch=async(url,options)=>{const q=JSON.parse(options.body);
       if(q.action==='read-start'&&q.request.action==='list'&&!q.request.account||q.action==='read-poll'&&q.job==='progress')return {ok:true,json:async()=>answer()};
       return original(url,options);};}''')
    page.set_content(render_email_page());wait_view(page,'mail')
    assert page.evaluate("window.__mcelEmail.app.readState('state:messages').map(x=>x.id)")==['first']
    page.wait_for_function("document.getElementById('mcel-workbench-status').textContent.includes('Loading remaining sources')")
    page.evaluate('window.complete=true')
    page.wait_for_function("window.__mcelEmail.app.readState('state:messages').length===2")
    assert page.evaluate("window.__mcelEmail.app.readState('state:messages').map(x=>x.id)")==['second','first']


def test_pending_mailbox_keeps_workspace_operable(page):
    page.evaluate('''()=>{window.testMail.senders={alpha:{email:'alpha@example.test',default_identity:''},beta:{email:'beta@example.test',default_identity:''}};
      const original=window.fetch;window.releaseMail=false;window.pendingPolls=0;
      window.fetch=async(url,options)=>{const q=JSON.parse(options.body);
       if(q.request?.action==='list'&&q.request.account==='alpha'||q.job==='cold-alpha'){
        if(q.job)window.pendingPolls++;
        return {ok:true,json:async()=>({ok:true,job:'cold-alpha',done:window.releaseMail,pending:window.releaseMail?[]:['alpha'],errors:{},result:window.releaseMail?{messages:[{id:'alpha-new',account:'alpha',sender:'Team',subject:'New mail'}],available:1,total:1,page_size:20,truncated:false}:null})};
       }return original(url,options);};}''')
    page.set_content(render_email_page());wait_view(page,'mail')
    page.locator('[data-select-key="account:alpha"]').click()
    page.wait_for_function("window.__mcelEmail.app.readState('state:mail-page')==='Loading messages…'",timeout=3000)
    assert page.get_by_role('button',name='Search mail',exact=True).is_visible()
    assert page.get_by_role('button',name='Compose',exact=True).is_visible()
    assert page.get_by_role('button',name='Refresh',exact=True).is_visible()
    assert page.evaluate("window.__mcelEmail.app.readState('state:messages')")==[]
    page.get_by_role('button',name='Compose',exact=True).click();wait_view(page,'compose')
    page.get_by_role('button',name='Back',exact=True).click();wait_view(page,'mail')
    page.evaluate('window.releaseMail=true')
    page.wait_for_function("window.__mcelEmail.app.readState('state:messages').some(x=>x.id==='alpha-new')",timeout=5000)
    assert page.evaluate('window.pendingPolls')>0


def test_revisited_folder_reuses_only_its_own_cached_page(page):
    page.evaluate('''()=>{window.testMail.senders={alpha:{email:'alpha@example.test',default_identity:''},beta:{email:'beta@example.test',default_identity:''}};
      const original=window.fetch;window.delayAlpha=false;
      window.fetch=async(url,options)=>{const q=JSON.parse(options.body),r=q.request;
       if(r?.action==='list'&&r.account||q.job==='revisit'){
        const account=r?.account||'alpha',folder=r?.folder||'inbox';
        const pending=account==='alpha'&&folder==='inbox'&&window.delayAlpha;
        return {ok:true,json:async()=>({ok:true,job:pending?'revisit':'done',done:!pending,pending:pending?['alpha']:[],errors:{},result:pending?null:{messages:[{id:account+'-'+folder,account,sender:'Team'}],available:1,total:1,page_size:20,truncated:false}})};
       }return original(url,options);};}''')
    page.set_content(render_email_page());wait_view(page,'mail')
    page.locator('[data-select-key="account:alpha"]').click()
    page.wait_for_function("window.__mcelEmail.app.readState('state:messages').some(x=>x.id==='alpha-inbox')")
    page.get_by_role('button',name='Sent',exact=True).click()
    page.wait_for_function("window.__mcelEmail.app.readState('state:messages').some(x=>x.id==='alpha-sent')")
    page.evaluate('window.delayAlpha=true')
    page.get_by_role('button',name='Inbox',exact=True).click()
    page.wait_for_function("window.__mcelEmail.app.readState('state:mail-page')==='Last loaded mailbox · Refreshing'",timeout=3000)
    assert page.evaluate("window.__mcelEmail.app.readState('state:messages').map(x=>x.id)")==['alpha-inbox']
    page.locator('[data-select-key="account:beta"]').click()
    page.wait_for_function("window.__mcelEmail.app.readState('state:messages').some(x=>x.id==='beta-inbox')")
    assert page.evaluate("window.__mcelEmail.app.readState('state:messages').map(x=>x.id)")==['beta-inbox']


def test_unified_and_selected_atomic_share_inflight_page(tmp_path,monkeypatch):
    gate=threading.Event(); entered=threading.Event(); follower=threading.Event(); calls=[]
    atomic='atomic:testagent'
    monkeypatch.setattr(public,'atomic_inventory',lambda root:{atomic:{'email':'testagent@atomicmail.ai'}})
    monkeypatch.setattr(g,'operation',lambda *a,**k:result('gofer','g1','2026-11-28'))
    def native(root,aid,payload):
        calls.append((aid,payload['offset']));entered.set();assert gate.wait(5)
        return result(aid,aid+':M1','2026-11-28')
    monkeypatch.setattr(public,'atomic_operation',native)
    original=j.Future.result
    def observed(self,*a,**k):
        follower.set();return original(self,*a,**k)
    monkeypatch.setattr(j.Future,'result',observed)
    try:
        unified=begin(tmp_path);assert entered.wait(2)
        selected=begin(tmp_path,atomic);assert follower.wait(2)
        assert len(calls)==1
    finally:gate.set()
    assert poll(tmp_path,unified['job'],lambda x:x['done'])['result']
    assert poll(tmp_path,selected['job'],lambda x:x['done'])['result']['messages'][0]['id']==atomic+':M1'
    assert len(calls)==1


def test_stalled_snapshot_transport_releases_mailbox_controls(page):
    page.evaluate('''()=>{window.testMail.senders={alpha:{email:'alpha@example.test',default_identity:''},beta:{email:'beta@example.test',default_identity:''}};
      const original=window.fetch;window.stallAlpha=true;window.abortedAlpha=false;
      window.fetch=async(url,options)=>{const q=JSON.parse(options.body);
       if(window.stallAlpha&&q.request?.action==='list'&&q.request.account==='alpha'){
        options.signal.addEventListener('abort',()=>window.abortedAlpha=true,{once:true});return new Promise(()=>{});
       }return original(url,options);};}''')
    page.set_content(render_email_page());wait_view(page,'mail')
    page.locator('[data-select-key="account:alpha"]').click()
    page.wait_for_function("document.getElementById('mcel-workbench-status').textContent.includes('Retrying')",timeout=5000)
    assert page.evaluate('window.abortedAlpha')
    assert page.get_by_role('button',name='Compose',exact=True).is_visible()
    assert page.get_by_role('button',name='Refresh',exact=True).is_visible()
    assert page.evaluate("window.__mcelEmail.app.readState('state:messages')")==[]
    page.evaluate('window.stallAlpha=false')
    assert 'No messages to display' not in page.locator('#mcel-workbench').inner_text()
    page.wait_for_function("window.__mcelEmail.app.readState('state:messages').some(x=>x.id==='1')",timeout=8000)


def test_slow_atomic_discovery_does_not_block_admission_or_poll(tmp_path, monkeypatch):
    entered=threading.Event(); release=threading.Event(); started=threading.Event()
    atomic='atomic:testagent'
    def inventory(root):
        entered.set(); assert release.wait(10)
        return {atomic:{'email':'testagent@atomicmail.ai'}}
    monkeypatch.setattr(public,'atomic_inventory',inventory)
    monkeypatch.setattr(public,'atomic_operation',lambda *a:result(atomic,atomic+':M1','2026-11-28'))
    monkeypatch.setattr(g,'operation',lambda *a,**k:result('gofer','g1','2026-11-28'))
    try:
        # A blocked inventory must not delay the start response or Gofer results.
        before=time.monotonic(); unified=begin(tmp_path); assert time.monotonic()-before<1
        assert entered.wait(2)
        partial=poll(tmp_path,unified['job'],lambda x:x['result'] is not None)
        assert partial['pending']==['atomic-discovery']
        assert partial['result']['messages'][0]['id']=='g1'
        before=time.monotonic(); selected=begin(tmp_path,atomic); assert time.monotonic()-before<1
        assert poll(tmp_path,selected['job'],lambda x:x['done'])['result']['messages'][0]['id']==atomic+':M1'
    finally: release.set()
    assert poll(tmp_path,unified['job'],lambda x:x['done'])['result']['available']==2


def test_poll_timeout_retries_existing_job(page):
    page.evaluate('''()=>{window.testMail.senders={alpha:{email:'alpha@example.test',default_identity:''},beta:{email:'beta@example.test',default_identity:''}};
      const original=window.fetch;window.starts=0;window.polls=0;
      window.fetch=async(url,options)=>{const q=JSON.parse(options.body);
       if(q.request?.action==='list'&&q.request.account==='alpha'){
        window.starts++;return {ok:true,json:async()=>({ok:true,job:'retry-token',done:false,pending:['alpha'],errors:{},result:null})};}
       if(q.job==='retry-token'){
        window.polls++;if(window.polls===1)return new Promise(()=>{});
        return {ok:true,json:async()=>({ok:true,job:'retry-token',done:true,pending:[],errors:{},result:{messages:[{id:'recovered',account:'alpha',sender:'Team'}],available:1,total:1,page_size:20,truncated:false}})};}
       return original(url,options);};} ''')
    page.set_content(render_email_page());wait_view(page,'mail')
    page.locator('[data-select-key="account:alpha"]').click()
    page.wait_for_function("window.__mcelEmail.app.readState('state:messages').some(x=>x.id==='recovered')",timeout=10000)
    assert page.evaluate('window.starts')==1
    assert page.evaluate('window.polls')==2


def test_completed_job_reports_source_timings(tmp_path,monkeypatch):
    monkeypatch.setattr(g,'operation',lambda *a,**k:result('g','one','2026-11-28'))
    snap=begin(tmp_path,'g')
    done=poll(tmp_path,snap['job'],lambda x:x['done'])
    assert done['elapsed_ms']>=0
    assert set(done['source_timings_ms'])=={'g'}
    assert 0<=done['source_timings_ms']['g']<=done['elapsed_ms']+1
