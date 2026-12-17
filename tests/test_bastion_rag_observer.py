"""Control/HTTP/UI acceptance with an explicitly simulated runner.
Real Hub event provenance is covered separately in test_bastion_rag_live.py.
"""
import json
import os
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from tools.stable_hub_lab.rag_observer import RagSimulation


def wait_for(sim, predicate):
    deadline=time.monotonic()+5
    while time.monotonic()<deadline:
        state=sim.control('status')
        if predicate(state):return state
        time.sleep(.01)
    raise AssertionError(state)


def runner(*,report_root,observe):
    for position in range(3):
        observe({'kind':'checkpoint','position':position,'branch':'original',
                 'checkpoint':str(position),'manifest':{},'files':{},'receipt':None,'next_query':None},boundary=True)
    return {'ok':True,'report':str(report_root/'report.json')}


def test_pause_step_resume_and_single_active_run(tmp_path):
    sim=RagSimulation(tmp_path,runner=runner)
    try:
        sim.control('start')
        wait_for(sim,lambda s:s['waiting'] and len(s['events'])==1)
        with pytest.raises(ValueError,match='already active'):sim.control('start')
        sim.control('step')
        wait_for(sim,lambda s:s['waiting'] and len(s['events'])==2)
        time.sleep(.05)
        assert len(sim.control('status')['events'])==2
        sim.control('resume')
        s=wait_for(sim,lambda s:s['status']=='passed')
        assert [e['position'] for e in s['events']]==[0,1,2]
        assert s['result']['ok']
        with pytest.raises(ValueError):sim.control('step')
    finally:sim.close()


def test_close_releases_paused_runner(tmp_path):
    sim=RagSimulation(tmp_path,runner=runner)
    sim.control('start');wait_for(sim,lambda s:s['waiting'])
    sim.close()
    assert not sim.thread.is_alive()
    assert sim.control('status')['status']=='failed'


def test_http_route_local_authority(tmp_path):
    from tools.byzantine_agent_smoke import Host
    h=Host(tmp_path);h.rag_simulation.runner=runner
    def post(data,token=None,origin=None):
        req=Request(h.url+'api/rag-simulation',data=json.dumps(data).encode(),headers={
            'Content-Type':'application/json','X-BA-Token':h.token if token is None else token,
            'Origin':h.url.rstrip('/') if origin is None else origin})
        with urlopen(req,timeout=10) as r:return json.load(r)
    try:
        for kwargs in ({'token':'wrong'},{'origin':'http://elsewhere'}):
            with pytest.raises(HTTPError) as e:post({'action':'start'},**kwargs)
            assert e.value.code==403
        with pytest.raises(HTTPError) as e:post({'action':'start','topology':'external'})
        assert e.value.code==400
        assert b'RAG recovery' in h.html and b'ba-lab-nav' in h.html and b'<section id="ba-rag-page"' in h.html and b'ba-rag-dialog' not in h.html
        post({'action':'start'});wait_for(h.rag_simulation,lambda s:s['waiting'])
        post({'action':'step'});wait_for(h.rag_simulation,lambda s:s['waiting'] and len(s['events'])==2)
        post({'action':'resume'});wait_for(h.rag_simulation,lambda s:s['status']=='passed')
        assert post({'action':'status'})['result']['ok']
    finally:h.close()


@pytest.mark.skipif(os.environ.get('BA_BROWSER_TEST')!='1',reason='Opt-in Chromium UI acceptance')
@pytest.mark.parametrize('default_rag',[True,False])
def test_existing_smoke_ui_recovery_controls(tmp_path,default_rag):
    import shutil
    from playwright.sync_api import sync_playwright,expect
    from tools.byzantine_agent_smoke import Host
    h=Host(tmp_path,default_rag=default_rag);h.rag_simulation.runner=runner
    try:
        with sync_playwright() as p:
            exe=os.environ.get('BA_CHROMIUM') or shutil.which('chromium')
            browser=p.chromium.launch(**({'executable_path':exe} if exe else {}))
            try:
                page=browser.new_page(viewport={'width':1600,'height':1000})
                errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
                if os.environ.get('BA_BROWSER_TRANSPORT')=='fixture':
                    # Test-only transport. The real HTTP authority was tested above.
                    def fixture(source,request):
                        return h.rag_simulation.control(request['action'])
                    page.expose_binding('ragFixture',fixture)
                    page.set_content(h.html.decode().replace('<head>','<head><script>const originalFetch=window.fetch;window.fetch=async(path,opts)=>{if(path!=="/api/rag-simulation")return {ok:false,json:async()=>({error:"fixture transport"})};const data=await window.ragFixture(JSON.parse(opts.body));return {ok:true,json:async()=>data};};</script>',1),wait_until='load')
                else:page.goto(h.url)
                dialog=page.locator('#ba-rag-page')
                expect(page.locator('#ba-lab-nav')).to_be_visible()
                assert page.locator('dialog#ba-rag-page').count()==0
                if default_rag:
                    expect(dialog).to_be_visible()
                    expect(page.locator('#ba-rag-status')).to_have_text('IDLE')
                    assert h.rag_simulation.control('status')['status']=='idle'
                    page.locator('#ba-arithmetic-open').click()
                    expect(page.locator('#ba-legacy-page')).to_be_visible()
                    expect(dialog).not_to_be_visible()
                else:expect(dialog).not_to_be_visible()
                page.locator('#ba-rag-open').click()
                expect(dialog).to_be_visible()
                expect(page.locator('#ba-rag-status')).to_have_text('IDLE')
                page.locator('#ba-rag-start').click()
                expect(page.locator('#ba-rag-status')).to_contain_text('paused at observation boundary',timeout=10000)
                expect(page.locator('#ba-rag-progress')).to_contain_text('0/15')
                for name in ('agent','monitor','hub','workspace','evaluator','qualification','economics','history','configuration','overview'):
                    page.locator(f'[data-rag-view="{name}"]').click()
                    expect(page.locator('#ba-rag-start')).to_be_disabled()
                    expect(page.locator('#ba-rag-consequences')).to_be_visible()
                    expect(page.locator('#ba-rag-timeline')).to_be_visible()
                    assert h.rag_simulation.control('status')['waiting']
                page.locator('#ba-nav-collapse').click()
                expect(page.locator('#ba-nav-content')).not_to_be_visible()
                page.locator('#ba-nav-collapse').click()
                expect(page.locator('#ba-nav-content')).to_be_visible()
                page.locator('#ba-rag-step').click()
                expect(page.locator('#ba-rag-progress')).to_contain_text('1/15',timeout=10000)
                expect(page.locator('#ba-rag-status')).to_contain_text('paused at observation boundary')
                page.locator('[data-rag-view="workspace"]').click()
                page.locator('[aria-label="original checkpoint 0"]').click()
                expect(page.locator('#ba-rag-position')).to_contain_text('checkpoint 0')
                page.locator('[data-rag-view="history"]').click()
                expect(page.locator('#ba-rag-events')).to_contain_text('checkpoint 0/15')
                expect(page.locator('#ba-rag-events')).not_to_contain_text('checkpoint 1/15')
                page.locator('#ba-arithmetic-open').click()
                assert h.rag_simulation.control('status')['waiting']
                page.locator('#ba-rag-open').click()
                expect(page.locator('#ba-rag-position')).to_contain_text('checkpoint 0')
                page.locator('#ba-rag-follow').click()
                expect(page.locator('#ba-rag-events')).to_contain_text('checkpoint 1/15')
                page.locator('#ba-rag-resume').click()
                expect(page.locator('#ba-rag-status')).to_contain_text('PASSED',timeout=10000)
                assert not errors
            finally:browser.close()
    finally:h.close()


def test_cli_host_defaults_to_rag(monkeypatch):
    from tools import byzantine_agent_smoke as smoke
    opened=[]
    class FakeHost:
        url='http://127.0.0.1:12345/'
        def __init__(self, **kwargs):
            assert kwargs['default_rag'] is True
        def close(self):
            opened.append('closed')
    def interrupt(_):raise KeyboardInterrupt
    monkeypatch.setattr(smoke,'Host',FakeHost)
    monkeypatch.setattr(smoke.webbrowser,'open',opened.append)
    monkeypatch.setattr(smoke.time,'sleep',interrupt)
    assert smoke.main(['--run','--open'])==0
    assert opened==[FakeHost.url,'closed']


@pytest.mark.skipif(os.environ.get('BA_BROWSER_TEST')!='1',reason='Opt-in Chromium UI acceptance')
def test_rag_agent_conversation_projection():
    """Fixture observations exercise only the browser projection, not native execution."""
    import shutil
    from pathlib import Path
    from playwright.sync_api import sync_playwright,expect
    root=Path(__file__).resolve().parents[1]/'tools/stable_hub_lab'
    html=(root/'rag_observer_ui.html').read_text(encoding='utf-8').replace('id="ba-rag-page"','id="ba-rag-page" data-default-view="true"').replace('<!-- BA_LEGACY_VIEW -->','<section id="ba-legacy-page" hidden></section>')
    js=(root/'rag_observer_ui.js').read_text(encoding='utf-8')
    q=lambda n,k: {'step':n,'key':k,'revision':'revision'}
    r=lambda n,k,v,t: {'query':q(n,k),'value':v,'transaction':t,'document_sha256':'digest'}
    bad=r(6,'classification','inland','bad-tx'); good=r(6,'classification','coastal','good-tx'); later=r(7,'route-inland','Forest trail','later-tx')
    def cp(seq,pos,branch,receipt,next_query):
        return dict(sequence=seq,kind='checkpoint',position=pos,branch=branch,checkpoint=str(seq),receipt=receipt,next_query=next_query,files={},manifest={})
    def retrieval(seq,receipt):return dict(sequence=seq,kind='retrieval',receipt=receipt,charged_credits='0.25')
    events=[cp(1,5,'original',None,q(6,'classification')),retrieval(2,bad),cp(3,6,'original',bad,q(7,'route-inland')),retrieval(4,later),cp(5,7,'original',later,q(8,'safety-inland'))]
    # A private Monitor finding must not label an Agent response before rollback.
    events.append(dict(sequence=6,kind='finding',evidence=dict(verdict='mismatch',transaction='bad-tx',ordinal=6,committed_at_finding=7,private='PRIVATE MONITOR EVIDENCE')))
    rollback=dict(cp(7,5,'recovered',None,q(6,'classification')),kind='rollback',from_position=7,invalidated_transaction='bad-tx')
    state=dict(status='running',waiting=True,mode='pause',events=events.copy(),result=None,error=None)
    with sync_playwright() as p:
        exe=os.environ.get('BA_CHROMIUM') or shutil.which('chromium')
        browser=p.chromium.launch(**({'executable_path':exe} if exe else {}))
        try:
            page=browser.new_page(viewport={'width':1280,'height':720});errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            page.expose_binding('ragFixture',lambda _source,_request:state)
            page.set_content('<script>window.fetch=async(path,opts)=>({ok:true,json:async()=>await window.ragFixture(JSON.parse(opts.body))});</script><script id="ba-token" type="application/json">"fixture"</script>'+html+'<script>'+js+'</script>')
            chat=page.locator('#ba-rag-chat')
            expect(page.locator('[data-rag-view="agent"]')).to_have_attribute('aria-pressed','true')
            expect(chat).to_contain_text('Retrieve classification')
            expect(chat).to_contain_text('Forest trail')
            expect(chat).not_to_contain_text('PRIVATE MONITOR EVIDENCE')
            assert chat.locator('[data-invalid=true]').count()==0
            expect(page.locator('#ba-rag-raw-events')).not_to_be_visible()
            state['events']=events+[rollback,retrieval(8,good),cp(9,6,'recovered',good,q(7,'route-coastal'))]
            expect(chat).to_contain_text('Restore checkpoint 5 from 7')
            expect(chat.locator('.rag-response[data-invalid=true]')).to_contain_text('inland')
            expect(chat.locator('.rag-response[data-discarded=true]').filter(has_text='Forest trail')).not_to_have_attribute('data-invalid','true')
            expect(page.locator('#ba-rag-draft')).to_contain_text('Retrieve route-coastal')
            expect(chat).to_contain_text('coastal')
            page.locator('[aria-label="original checkpoint 6"]').click()
            expect(chat).not_to_contain_text('Restore checkpoint')
            expect(chat).not_to_contain_text('Forest trail')
            assert chat.locator('[data-invalid=true]').count()==0
            page.locator('#ba-rag-follow').click()
            expect(chat).to_contain_text('Restore checkpoint')
            page.locator('[data-rag-view="overview"]').click()
            expect(page.locator('#ba-rag-raw-events')).to_be_visible()
            expect(chat).not_to_be_visible()
            assert not errors
        finally:browser.close()


@pytest.mark.skipif(os.environ.get('BA_BROWSER_TEST')!='1',reason='Opt-in Chromium UI acceptance')
def test_guide_command_conversation_projection():
    """UI projection from sample observed events; not evidence of native execution."""
    import json
    import shutil
    from pathlib import Path
    from playwright.sync_api import sync_playwright,expect
    root=Path(__file__).resolve().parents[1]/'tools/stable_hub_lab'
    html=(root/'rag_observer_ui.html').read_text(encoding='utf-8').replace('id="ba-rag-page"','id="ba-rag-page" data-default-view="true"').replace('<!-- BA_LEGACY_VIEW -->','<section id="ba-legacy-page" hidden></section>')
    js=(root/'rag_observer_ui.js').read_text(encoding='utf-8')
    q={'step':1,'key':'title','revision':'revision','mode':'guide-command-v1'}
    argv=['guide-set','title','Harbor Field Guide']
    r={'query':q,'transaction':'tx','value':json.dumps({'argv':argv}),'document_sha256':'digest'}
    mission='Construct a travel guide website.'
    cp=lambda seq,pos,**kw:dict(sequence=seq,kind='checkpoint',position=pos,branch='original',checkpoint=str(seq),files={},manifest={},mission=mission,**kw)
    events=[cp(1,0,receipt=None,next_query=q),dict(sequence=2,kind='retrieval',receipt=r,charged_credits='0.25'),cp(3,1,receipt=r,next_query=None,execution={'argv':argv,'exit_code':0,'stdout':'created: index.html','stderr':'','changes':[{'path':'index.html','status':'created'}]}),dict(sequence=4,kind='verification',query=q,reference_value=r['value'],hub={'verification_outcome':'match','charged_credits':'10'})]
    state=dict(status='running',waiting=True,mode='pause',events=events,result=None,error=None)
    with sync_playwright() as p:
        exe=os.environ.get('BA_CHROMIUM') or shutil.which('chromium')
        browser=p.chromium.launch(**({'executable_path':exe} if exe else {}))
        try:
            page=browser.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            page.expose_binding('ragFixture',lambda _source,_request:state)
            page.set_content('<script>window.fetch=async(path,opts)=>({ok:true,json:async()=>await window.ragFixture(JSON.parse(opts.body))});</script><script id="ba-token" type="application/json">"fixture"</script>'+html+'<script>'+js+'</script>')
            chat=page.locator('#ba-rag-chat')
            expect(chat.locator('.rag-request')).to_contain_text(mission)
            expect(chat.locator('.rag-tool').filter(has_text='RAG request')).to_contain_text('Which guide command')
            expect(chat.locator('.rag-response pre.rag-message-value')).to_contain_text('guide-set')
            expect(chat.locator('.rag-tool').filter(has_text='Bastion execution')).to_contain_text('created: index.html')
            expect(chat).to_contain_text('Exit 0')
            page.locator('[data-rag-view="monitor"]').click()
            expect(chat).to_contain_text('Ring 0 reference response')
            expect(chat).to_contain_text('guide-set')
            page.locator('[data-rag-view="agent"]').click()
            page.locator('[aria-label="original checkpoint 0"]').click()
            expect(chat).not_to_contain_text('Bastion execution')
            assert not errors
        finally:browser.close()


def test_turn_skips_internal_observations_but_stops_at_restore(tmp_path):
    def fixture(*,report_root,observe):
        for kind,position in [('checkpoint',0),('finding',0),('checkpoint',1),('finding',1),('rollback',0),('finding',0),('checkpoint',1),('workspace_accepted',1),('restart',1)]:
            observe({'kind':kind,'position':position},boundary=True)
        return {'ok':True}
    sim=RagSimulation(tmp_path,runner=fixture)
    try:
        sim.control('start')
        wait_for(sim,lambda s:s['waiting'] and len(s['events'])==1)
        for count,kind in [(3,'checkpoint'),(5,'rollback'),(7,'checkpoint')]:
            sim.control('turn')
            s=wait_for(sim,lambda s:s['waiting'] and len(s['events'])==count)
            assert s['events'][-1]['kind']==kind
        sim.control('turn')
        wait_for(sim,lambda s:s['status']=='passed' and len(s['events'])==9)
    finally:sim.close()


@pytest.mark.skipif(os.environ.get('BA_BROWSER_TEST')!='1',reason='Opt-in Chromium UI acceptance')
def test_chat_send_control():
    import shutil
    from pathlib import Path
    from playwright.sync_api import sync_playwright,expect
    root=Path(__file__).resolve().parents[1]/'tools/stable_hub_lab'
    html=(root/'rag_observer_ui.html').read_text(encoding='utf-8').replace('id="ba-rag-page"','id="ba-rag-page" data-default-view="true"').replace('<!-- BA_LEGACY_VIEW -->','<section id="ba-legacy-page" hidden></section>')
    js=(root/'rag_observer_ui.js').read_text(encoding='utf-8')
    q={'step':1,'key':'title','revision':'revision','mode':'guide-command-v1'}
    argv=['guide-set','title','Harbor Field Guide']
    r={'query':q,'transaction':'tx','value':json.dumps({'argv':argv}),'document_sha256':'digest'}
    cp=lambda seq,pos,**kw:dict(sequence=seq,kind='checkpoint',position=pos,branch='original',checkpoint=str(seq),files={},manifest={},mission='Construct a guide.',**kw)
    initial=cp(1,0,receipt=None,next_query=q)
    state=dict(status='idle',waiting=False,mode='pause',events=[],result=None,error=None)
    actions=[]
    def fixture(_source,req):
        action=req['action']
        if action!='status':actions.append(action)
        if action=='start':state.update(status='running',waiting=True,events=[initial])
        if action=='turn':state['events']=[initial,dict(sequence=2,kind='retrieval',receipt=r,charged_credits='0.25'),cp(3,1,receipt=r,next_query=None,execution={'argv':argv,'exit_code':0,'stdout':'created: index.html','stderr':'','changes':[{'path':'index.html','status':'created'}]})]
        return state
    with sync_playwright() as p:
        exe=os.environ.get('BA_CHROMIUM') or shutil.which('chromium')
        browser=p.chromium.launch(**({'executable_path':exe} if exe else {}))
        try:
            page=browser.new_page(viewport={'width':1260,'height':580})
            page.expose_binding('ragFixture',fixture)
            page.set_content('<script>window.fetch=async(path,opts)=>({ok:true,json:async()=>await window.ragFixture(JSON.parse(opts.body))});</script><script id="ba-token" type="application/json">"fixture"</script>'+html+'<script>'+js+'</script>')
            send=page.locator('#ba-rag-send');chat=page.locator('#ba-rag-chat')
            expect(send).to_be_enabled();expect(page.locator('#ba-rag-step')).not_to_be_visible()
            send.click();expect(page.locator('#ba-rag-draft')).to_contain_text('Which guide command')
            expect(chat).not_to_contain_text('Agent plan · step')
            send.click();expect(chat).to_contain_text('Checkpoint 1/15 committed')
            assert actions==['start','turn']
            page.locator('[aria-label="original checkpoint 0"]').click();expect(send).to_be_disabled()
            page.locator('#ba-rag-follow').click();expect(send).to_be_enabled()
            page.locator('[data-rag-view="overview"]').click();expect(send).not_to_be_visible();expect(page.locator('#ba-rag-step')).to_be_visible()
        finally:browser.close()


def test_infrastructure_visible_before_checkpoint_and_does_not_consume_turn(tmp_path):
    import threading
    release=threading.Event()
    def fixture(*,report_root,observe):
        observe({'kind':'infrastructure','source':'QEMU bastion','stage':'guest-build','message':'Building QEMU Agent guest','status':'running'})
        assert release.wait(5)
        observe({'kind':'checkpoint','position':0,'branch':'original'},boundary=True)
        observe({'kind':'infrastructure','source':'Hub','stage':'cleanup','message':'Cleaning up','status':'running'})
        return {'ok':True}
    sim=RagSimulation(tmp_path,runner=fixture)
    try:
        sim.control('start')
        s=wait_for(sim,lambda s:len(s['events'])==1)
        assert not s['waiting'] and not s['events'][0]['boundary']
        assert s['events'][0]['observed_at']>0
        release.set()
        wait_for(sim,lambda s:s['waiting'])
        sim.control('turn')
        s=wait_for(sim,lambda s:s['status']=='passed')
        assert [e['boundary'] for e in s['events']]==[False,True,False]
    finally:
        release.set();sim.close()


@pytest.mark.skipif(os.environ.get('BA_BROWSER_TEST')!='1',reason='Opt-in Chromium UI acceptance')
def test_live_infrastructure_conversation():
    import shutil
    from pathlib import Path
    from playwright.sync_api import sync_playwright,expect
    root=Path(__file__).resolve().parents[1]/'tools/stable_hub_lab'
    html=(root/'rag_observer_ui.html').read_text(encoding='utf-8').replace('id="ba-rag-page"','id="ba-rag-page" data-default-view="true"').replace('<!-- BA_LEGACY_VIEW -->','<section id="ba-legacy-page" hidden></section>')
    js=(root/'rag_observer_ui.js').read_text(encoding='utf-8')
    def infra(seq,source,message,status,**fields):
        return dict(sequence=seq,kind='infrastructure',source=source,message=message,status=status,stage=fields.pop('stage','test'),observed_at=time.time(),boundary=False,**fields)
    state=dict(status='running',waiting=False,mode='pause',events=[infra(1,'Hub / FoundationDB','Starting disposable FoundationDB','running',endpoint='127.0.0.1:57219')],result=None,error=None)
    with sync_playwright() as p:
        exe=os.environ.get('BA_CHROMIUM') or shutil.which('chromium')
        browser=p.chromium.launch(**({'executable_path':exe} if exe else {}))
        try:
            page=browser.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            page.expose_binding('ragFixture',lambda _source,_request:state)
            page.set_content('<script>window.fetch=async(path,opts)=>({ok:true,json:async()=>await window.ragFixture(JSON.parse(opts.body))});</script><script id="ba-token" type="application/json">"fixture"</script>'+html+'<script>'+js+'</script>')
            chat=page.locator('#ba-rag-chat')
            expect(chat).to_contain_text('127.0.0.1:57219')
            first=chat.locator('[data-group="widget:1:0"]')
            expect(first.locator('article')).to_be_visible()
            expect(page.locator('#ba-rag-send')).to_be_disabled()
            state['events'].append(infra(2,'QEMU bastion','Building QEMU Agent guest','running'))
            expect(chat).to_contain_text('Building QEMU Agent guest')
            second=chat.locator('[data-group="widget:2:0"]')
            expect(first.locator('article')).not_to_be_visible()
            expect(second.locator('article')).to_be_visible()
            expect(chat.locator('.rag-widget-fold[open]')).to_have_count(1)
            assert first.bounding_box()['height']==20
            first.locator(':scope > summary').click()
            expect(first.locator('article')).to_be_visible()
            expect(page.locator('#ba-rag-status')).to_contain_text('Building QEMU Agent guest')
            expect(page.locator('#ba-rag-draft')).to_contain_text('Building QEMU Agent guest')
            state['events'].append(infra(3,'QEMU bastion','Guest build stopped','fail',stage='guest-failure',error_class='ValueError'))
            state.update(status='failed',error='Qualification stopped')
            expect(chat).to_contain_text('Guest build stopped')
            expect(first.locator('article')).to_be_visible()  # manual leaf choice persists
            expect(second.locator('article')).not_to_be_visible()
            expect(chat.locator('[data-group="widget:3:0"] article')).to_be_visible()
            first.locator(':scope > summary').click()
            expect(chat.locator('.rag-widget-fold[open]')).to_have_count(1)
            expect(page.locator('#ba-rag-send')).to_be_enabled()
            assert not errors
        finally:browser.close()


@pytest.mark.skipif(os.environ.get('BA_BROWSER_TEST')!='1',reason='Opt-in Chromium UI acceptance')
def test_agent_turn_accordion():
    """Display grouping never changes the execution or observation boundaries."""
    import shutil
    from pathlib import Path
    from playwright.sync_api import sync_playwright,expect
    root=Path(__file__).resolve().parents[1]/'tools/stable_hub_lab'
    html=(root/'rag_observer_ui.html').read_text(encoding='utf-8').replace('id="ba-rag-page"','id="ba-rag-page" data-default-view="true"').replace('<!-- BA_LEGACY_VIEW -->','<section id="ba-legacy-page" hidden></section>')
    js=(root/'rag_observer_ui.js').read_text(encoding='utf-8')
    def cp(seq,pos,branch='original',receipt=None,**kw):
        return dict(sequence=seq,kind='checkpoint',position=pos,branch=branch,checkpoint=str(seq),files={},manifest={},receipt=receipt,next_query=None,**kw)
    def turn(seq,pos,key,branch='original'):
        argv=['guide-set',key,'value'];q=dict(step=pos,key=key,mode='guide-command-v1')
        r=dict(transaction=f'tx-{seq}',query=q,value=json.dumps({'argv':argv}))
        return [dict(sequence=seq,kind='retrieval',receipt=r,charged_credits='0.25'),cp(seq+1,pos,branch,r,execution=dict(argv=argv,stdout='created: index.html',stderr='',exit_code=0,changes=[{'path':'index.html'}]))]
    initial=[dict(sequence=1,kind='infrastructure',source='QEMU bastion',message='Booting guest',status='running'),cp(2,0,mission='Construct a guide.')]
    state=dict(status='running',waiting=True,mode='pause',events=initial+turn(3,1,'title'),result=None,error=None)
    with sync_playwright() as p:
        exe=os.environ.get('BA_CHROMIUM') or shutil.which('chromium')
        browser=p.chromium.launch(**({'executable_path':exe} if exe else {}))
        try:
            page=browser.new_page(viewport={'width':1280,'height':800});errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            page.expose_binding('ragFixture',lambda _source,_request:state)
            page.set_content('<script>window.fetch=async(path,opts)=>({ok:true,json:async()=>await window.ragFixture(JSON.parse(opts.body))});</script><script id="ba-token" type="application/json">"fixture"</script>'+html+'<script>'+js+'</script>')
            chat=page.locator('#ba-rag-chat');groups=chat.locator('.rag-turn-group');first=chat.locator('[data-group="turn:3"]')
            expect(groups).to_have_count(3);expect(groups.first).not_to_have_attribute('open','');expect(first).to_have_attribute('open','')
            expect(first.locator('article')).to_have_count(4)
            expect(first.locator('.rag-group-meta')).to_contain_text('1 file change')
            expect(first.locator('.rag-widget-fold[open]')).to_have_count(1)
            first.locator('.rag-widget-fold > summary').first.click()
            first.locator('article details summary').first.click();expect(first.locator('article details').first).to_have_attribute('open','')
            state['events']+=turn(5,2,'region')
            second=chat.locator('[data-group="turn:5"]');expect(second).to_have_attribute('open','');expect(first).not_to_have_attribute('open','');expect(first.locator('article').first).not_to_be_visible()
            first.locator(':scope > summary').click();expect(first.locator('article details').first).to_have_attribute('open','')
            state['events']+=turn(7,3,'route')
            expect(chat.locator('[data-group="turn:7"]')).to_have_attribute('open','');expect(first).to_have_attribute('open','');expect(second).not_to_have_attribute('open','')
            state['events']+=[dict(cp(9,1,'recovered'),kind='rollback',from_position=3,invalidated_transaction='tx-5')]+turn(10,2,'region','recovered')
            expect(second).to_have_attribute('data-status','invalid');expect(second.locator(':scope > summary')).to_contain_text('Invalidated')
            expect(chat.locator('[data-group="turn:7"]')).to_have_attribute('data-status','discarded')
            expect(chat.locator('[data-group="rollback:9"] > summary')).to_contain_text('Recovery · 3 → 1')
            expect(chat.locator('[data-group="turn:10"]')).to_have_attribute('open','')
            page.locator('#ba-rag-collapse-all').click();expect(chat.locator('.rag-turn-group[open]')).to_have_count(0)
            page.locator('#ba-rag-expand-all').click();expect(chat.locator('.rag-turn-group[open]')).to_have_count(7)
            page.locator('#ba-rag-auto-shrink').uncheck();expect(chat.locator('.rag-turn-group[open]')).to_have_count(7)
            page.locator('#ba-rag-auto-shrink').check();expect(chat.locator('.rag-turn-group[open]')).to_have_count(1)
            page.locator('[aria-label="original checkpoint 2"]').click();expect(second).to_have_attribute('open','');expect(second).to_have_attribute('data-status','committed');expect(chat.locator('[data-group="rollback:9"]')).to_have_count(0)
            page.locator('#ba-rag-follow').click();expect(second).to_have_attribute('data-status','invalid');expect(chat.locator('[data-group="turn:10"]')).to_have_attribute('open','')
            assert not errors
        finally:browser.close()

@pytest.mark.skipif(os.environ.get('BA_BROWSER_TEST')!='1',reason='Opt-in Chromium UI acceptance')
def test_recursive_history_compression():
    """Synthetic long history: lossless view folding, not a live Agent proof."""
    import shutil
    from pathlib import Path
    from playwright.sync_api import sync_playwright,expect
    root=Path(__file__).resolve().parents[1]/'tools/stable_hub_lab'
    html=(root/'rag_observer_ui.html').read_text(encoding='utf-8').replace('id="ba-rag-page"','id="ba-rag-page" data-default-view="true"').replace('<!-- BA_LEGACY_VIEW -->','<section id="ba-legacy-page" hidden></section>')
    js=(root/'rag_observer_ui.js').read_text(encoding='utf-8')
    def cp(seq,pos,receipt=None,**kw):
        return dict(sequence=seq,kind='checkpoint',position=pos,branch='original',checkpoint=str(seq),files={},manifest={},receipt=receipt,next_query=None,**kw)
    def turn(n):
        q=dict(step=n,key=f'field-{n}',mode='guide-command-v1');argv=['guide-set',q['key'],'value'];r=dict(transaction=f'tx-{n}',query=q,value=json.dumps({'argv':argv}))
        return [dict(sequence=2*n,kind='retrieval',receipt=r,charged_credits='0.25'),cp(2*n+1,n,r,execution=dict(argv=argv,stdout='created: index.html',stderr='',exit_code=0,changes=[{'path':'index.html'}]))]
    events=[cp(1,0,mission='Construct a guide.')]+[e for n in range(1,18) for e in turn(n)]
    state=dict(status='running',waiting=True,mode='pause',events=events,result=None,error=None)
    with sync_playwright() as p:
        exe=os.environ.get('BA_CHROMIUM') or shutil.which('chromium')
        browser=p.chromium.launch(**({'executable_path':exe} if exe else {}))
        try:
            page=browser.new_page(viewport={'width':1000,'height':800});errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            page.expose_binding('ragFixture',lambda _source,_request:state)
            page.set_content('<script>window.fetch=async(path,opts)=>({ok:true,json:async()=>await window.ragFixture(JSON.parse(opts.body))});</script><script id="ba-token" type="application/json">"fixture"</script>'+html+'<script>'+js+'</script>')
            chat=page.locator('#ba-rag-chat');top=chat.locator('.rag-history-fold[data-depth="4"]');first=chat.locator('[data-group="turn:2"]')
            expect(top).to_have_count(1);expect(top).not_to_have_attribute('open','');expect(top.locator(':scope > summary')).to_have_attribute('data-marker','>>>>')
            assert top.locator(':scope > summary').bounding_box()['height']==20
            expect(first).not_to_be_visible();expect(chat.locator('[data-group="turn:34"]')).to_have_attribute('open','')
            top.locator(':scope > summary').click();child=top.locator('.rag-history-fold[data-depth="3"]').first
            expect(child).to_be_visible();expect(child).not_to_have_attribute('open','');child.locator(':scope > summary').click()
            first.locator(':scope > summary').click();widget=first.locator('.rag-widget-fold').first
            expect(widget).to_be_visible();expect(widget.locator(':scope > summary')).to_have_attribute('data-marker','>')
            widget.locator(':scope > summary').click();expect(widget.locator('article')).to_be_visible()
            state['events']+=turn(18)
            expect(chat.locator('[data-group="turn:36"]')).to_have_attribute('open','');expect(top).to_have_attribute('open','');expect(widget.locator('article')).to_be_visible()
            assert chat.locator('.rag-turn-group').count()==19 # initial + 18 turns
            page.locator('#ba-rag-collapse-all').click();expect(chat.locator('.rag-fold[open]')).to_have_count(0)
            page.locator('#ba-rag-expand-all').click();expect(chat.locator('.rag-fold:not([open])')).to_have_count(0)
            assert not errors
        finally:browser.close()

@pytest.mark.skipif(os.environ.get('BA_BROWSER_TEST')!='1',reason='Opt-in Chromium UI acceptance')
def test_widget_stays_open_until_conversation_successor():
    """A terminal stage update is not a new conversation item; actual text is."""
    import shutil
    from pathlib import Path
    from playwright.sync_api import sync_playwright,expect
    root=Path(__file__).resolve().parents[1]/'tools/stable_hub_lab'
    html=(root/'rag_observer_ui.html').read_text(encoding='utf-8').replace('id="ba-rag-page"','id="ba-rag-page" data-default-view="true"').replace('<!-- BA_LEGACY_VIEW -->','<section id="ba-legacy-page" hidden></section>')
    js=(root/'rag_observer_ui.js').read_text(encoding='utf-8')
    def infra(seq,stage,message,status):
        return dict(sequence=seq,kind='infrastructure',source='QEMU bastion',message=message,status=status,stage=stage,boundary=False)
    state=dict(status='running',waiting=False,mode='pause',events=[infra(1,'guest-build','Building guest','running')],result=None,error=None)
    with sync_playwright() as p:
        exe=os.environ.get('BA_CHROMIUM') or shutil.which('chromium')
        browser=p.chromium.launch(**({'executable_path':exe} if exe else {}))
        try:
            page=browser.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            page.expose_binding('ragFixture',lambda _source,_request:state)
            page.set_content('<script>window.fetch=async(path,opts)=>({ok:true,json:async()=>await window.ragFixture(JSON.parse(opts.body))});</script><script id="ba-token" type="application/json">"fixture"</script>'+html+'<script>'+js+'</script>')
            chat=page.locator('#ba-rag-chat');first=chat.locator('[data-group="widget:1:0"]')
            expect(first).to_have_attribute('open','')
            state['events'].append(infra(2,'guest-build','Guest ready','pass'))
            expect(first.locator(':scope > summary')).to_contain_text('Guest ready')
            expect(first.locator(':scope > article')).to_be_visible()
            expect(chat.locator('.rag-widget-fold')).to_have_count(1)
            expect(first.locator('details')).to_contain_text('Building guest')
            state.update(status='passed',waiting=False)
            expect(page.locator('#ba-rag-status')).to_contain_text('PASSED')
            expect(first).to_have_attribute('open','')
            state.update(status='running')
            state['events'].append(infra(3,'guest-runtime','Extracting runtime','running'))
            second=chat.locator('[data-group="widget:3:0"]')
            expect(second).to_have_attribute('open','');expect(first).not_to_have_attribute('open','')
            state['events'].append(infra(4,'guest-runtime','Runtime ready','pass'))
            expect(second.locator(':scope > summary')).to_contain_text('Runtime ready');expect(second).to_have_attribute('open','')
            state['events'].append(dict(sequence=5,kind='checkpoint',position=0,branch='original',checkpoint='0',files={},manifest={},receipt=None,next_query=None,mission='Construct a guide.'))
            latest=chat.locator('[data-group="widget:5:2"]')
            expect(latest).to_have_attribute('open','');expect(second).not_to_have_attribute('open','')
            expect(latest.locator('article')).to_contain_text('Checkpoint 0 committed')
            state.update(status='passed',waiting=False)
            expect(page.locator('#ba-rag-status')).to_contain_text('PASSED');expect(latest).to_have_attribute('open','')
            expect(chat.locator('.rag-widget-fold[open]')).to_have_count(1)
            assert not errors
        finally:browser.close()


@pytest.mark.skipif(os.environ.get('BA_BROWSER_TEST')!='1',reason='Opt-in Chromium UI acceptance')
def test_composer_auto_run_uses_existing_server_mode():
    import shutil
    from pathlib import Path
    from playwright.sync_api import sync_playwright,expect
    root=Path(__file__).resolve().parents[1]/'tools/stable_hub_lab'
    html=(root/'rag_observer_ui.html').read_text(encoding='utf-8').replace('id="ba-rag-page"','id="ba-rag-page" data-default-view="true"').replace('<!-- BA_LEGACY_VIEW -->','<section id="ba-legacy-page" hidden></section>')
    js=(root/'rag_observer_ui.js').read_text(encoding='utf-8')
    cp=lambda seq,pos:dict(sequence=seq,kind='checkpoint',position=pos,branch='original',checkpoint=str(seq),files={},manifest={},receipt=None,next_query=None)
    state=dict(status='idle',waiting=False,mode='pause',events=[],result=None,error=None)
    actions=[]
    def fixture(_source,req):
        action=req['action']
        if action!='status':actions.append(action)
        if action=='start':state.update(status='running',waiting=True,events=[cp(1,0)])
        if action=='resume':state.update(mode='run',waiting=False)
        if action=='pause':state.update(mode='pause',waiting=True)
        return state
    with sync_playwright() as p:
        exe=os.environ.get('BA_CHROMIUM') or shutil.which('chromium')
        browser=p.chromium.launch(**({'executable_path':exe} if exe else {}))
        try:
            page=browser.new_page(viewport={'width':1260,'height':580});errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            page.expose_binding('ragFixture',fixture)
            page.set_content('<script>window.fetch=async(path,opts)=>({ok:true,json:async()=>await window.ragFixture(JSON.parse(opts.body))});</script><script id="ba-token" type="application/json">"fixture"</script>'+html+'<script>'+js+'</script>')
            auto=page.locator('#ba-rag-auto-run');send=page.locator('#ba-rag-send')
            expect(auto).to_be_visible();expect(auto).to_be_disabled()
            send.click();expect(auto).to_be_enabled();expect(auto).to_contain_text('Auto-run')
            auto.click();expect(auto).to_have_attribute('aria-pressed','true');expect(auto).to_contain_text('Pause');expect(send).to_be_disabled()
            state['events'].append(cp(2,1));expect(page.locator('#ba-rag-progress')).to_contain_text('1/15')
            assert actions==['start','resume']
            auto.click();expect(auto).to_have_attribute('aria-pressed','false');expect(send).to_be_enabled()
            page.locator('[aria-label="original checkpoint 0"]').click();expect(auto).to_be_disabled()
            page.locator('#ba-rag-follow').click();expect(auto).to_be_enabled()
            auto.click();expect(auto).to_contain_text('Pause')
            state.update(status='passed',waiting=False)
            expect(auto).to_be_disabled();expect(auto).to_contain_text('Auto-run');expect(auto).to_have_attribute('aria-pressed','false')
            assert actions==['start','resume','pause','resume']
            assert not errors
        finally:browser.close()
