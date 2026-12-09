"""Small world, existing game authority, sealed replay, substitute inference only."""
import json, os, shutil, subprocess, threading, time
from contextlib import contextmanager
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.request import Request, urlopen
import numpy as np
import pytest
from tools import nanojev_sc08b_smoke as S


def world(root, mode='player', turns=2):
    p=S.plan_for(62027015,turns,'player',root)
    if mode=='sim':
        p['spec']['mode']='sim';p['spec']['policies']={str(i):S.POLICY for i in range(2)}
    return S.World(root,p)


def test_small_world_laws():
    script=r'''const M=require('./sc08b_smoke_game.js');let orders=0;
    for(let seed=62027015;seed<62027025;seed++){let s=M.start(seed);
    if(new Set(s.systems.map(n=>n.kind)).size!==6)throw Error('kind coverage');
    for(let t=0;t<15;t++){for(const a of M.schedule(s)){let v=M.dispatch({op:'control',state:s,actor:a});s=M.dispatch({op:'apply',state:s,actor:a,key:v.selected,keys:v.keys,scores:v.keys.map(k=>+(k===v.selected)),stateHash:v.stateHash}).state;orders++;}
    s=M.dispatch({op:'tick',state:s}).state;if(s.metrics.invalid)throw Error('invalid');}}
    console.log(orders);'''
    assert subprocess.check_output(['node','-e',script],cwd=S.BRIDGE.parent,text=True).strip()=='1800'


def test_manual_replay_resume_corruption(tmp_path):
    w=world(tmp_path);w.manual('wait:-1:-1::');assert w.step==1
    before=w.state;w=S.World(tmp_path,w.plan);assert w.state==before and w.step==1
    with pytest.raises(ValueError,match='not in current legal'):w.manual('unknown')
    w.advance();assert w.step==13 and w.state['t']==1
    r=S.SmokeStore(tmp_path).load(S.RUN);assert r['stepsPerTurn']==13 and len(r['frames'])==14 and not r['complete']
    assert r['frames'][1]['decision']['source']=='player' and r['frames'][2]['decision']['source']=='delegated'
    w.advance();assert w.complete and w.step==26
    assert S.SmokeStore(tmp_path).load(S.RUN)['frames'][-1]['state']==w.state
    f=w.folder/'step-00000002.json';v=S.RP.read(f);v['payload']['state']['t']=999;S.write(f,v)
    with pytest.raises(ValueError,match='Payload hash mismatch'):S.SmokeStore(tmp_path).load(S.RUN)


def test_hidden_state_and_complete_legal_sets():
    script=r'''const M=require('./sc08b_smoke_game.js'),L=require('../../game_projects/webgl-demo/tools/gameplay-prototype/campaign/galaxy/laboratory/lab.js'),assert=require('node:assert/strict');let s=M.start(62027016);
    for(let a=0;a<5;a++){let v=M.dispatch({op:'legal',state:s,actor:a});s=M.dispatch({op:'apply',state:s,actor:a,key:v.keys[0],scores:v.keys.map((_,i)=>+(i===0)),keys:v.keys,stateHash:v.stateHash}).state;}
    let x=M.inspect(s,5,[3],true);assert.deepEqual(x.candidates.map(c=>c.key),L.actions(s,5).map(L.key));assert(x.candidates.every(c=>c.forecasts.responsive.every(Boolean)));assert.equal(x.composition.length,x.candidates.length);
    let z=L.copy(s);z.systems[4].stock.food+=100;z.systems[4].stock.energy+=100;z.systems[4].fleet+=20;L.seal(z);
    let y=M.inspect(z,5,[3],true);assert.deepEqual(y.observation,x.observation);assert.deepEqual(y.candidates,x.candidates);assert.deepEqual(y.composition,x.composition);'''
    subprocess.run(['node','-e',script],cwd=S.BRIDGE.parent,check=True)


class Capture:
    def __init__(self):
        self.calls=0;self.cache=set();self.context=4096;self.h=SimpleNamespace(tok=None);self.N=SimpleNamespace(native_ids=lambda *a,**k:None)
    def cost(self,rows):return len({p for _,_,p in rows}-self.cache)
    def score(self,view,policy,rows,anchor):
        from tools import nanojev_sc08b_gs04a1 as R
        n=len(view['candidates']);cost=self.cost(rows);self.calls+=cost;self.cache.update(p for _,_,p in rows)
        w=np.arange(n,dtype=float);b=w[::-1].copy();scores=R.blend(w,b) if policy=='AB' else R.stable(w)
        return scores,{'wide':w.tolist(),'B':b.tolist()},cost,['injected']*len(rows)


def test_real_simulation_all_roles(tmp_path):
    from tools import nanojev_sc08b_gs04a as H
    from tools import nanojev_sc08b_gs04b4 as B4
    w=world(tmp_path,'sim',1);cap=Capture();model=(H.G,H,B4,cap)
    for _ in range(12):
        v,d=S.infer(w,model);w.action(v,d,'forced' if len(v['keys'])==1 else 'inferred',time.monotonic())
    w.tick();r=S.SmokeStore(tmp_path).load(S.RUN);assert r['complete'] and w.calls>0
    ds=[f['decision'] for f in r['frames'] if 'decision' in f];assert [d['actor'] for d in ds]==list(range(12))
    assert all(d['appliedPolicy']=='AB' for d in ds if d['actor']%6!=5)
    assert all(d['appliedPolicy'] in (S.POLICY,'AB+geometry') for d in ds if d['actor']%6==5)


def test_pause_step_and_failure(tmp_path):
    w=world(tmp_path,'sim',1)
    @contextmanager
    def model(_):yield object()
    def scorer(w,_):
        v=S.game('legal',state=w.state,actor=w.actor)
        return v,{'scores':[1]+[0]*(len(v['keys'])-1),'modelCalls':1 if len(v['keys'])>1 else 0,'appliedPolicy':'AB'}
    s=S.Session(w,'sim',tmp_path,model,scorer);s.command({'command':'pause'})
    th=threading.Thread(target=s.worker);th.start()
    try:
        s.command({'command':'step'});limit=time.monotonic()+10
        while (w.step!=1 or s.busy) and time.monotonic()<limit:time.sleep(.02)
        assert w.step==1 and s.paused and not s.busy
        time.sleep(.15);assert w.step==1
        s.command({'command':'resume'});th.join(15);assert not th.is_alive() and w.complete
    finally:s.shutdown();th.join(10)
    w=world(tmp_path/'bad','sim',1)
    def bad(*args):raise ValueError('blocked projection')
    s=S.Session(w,'sim',tmp_path,model,bad);s.worker();assert s.error=='blocked projection' and w.step==0 and (w.root/'failure.json').exists()


def test_http_authority_and_browser(tmp_path):
    w=world(tmp_path);session=S.Session(w,'player',tmp_path);store=S.SmokeStore(tmp_path,mode='player')
    with S.RP.ThreadingHTTPServer(('127.0.0.1',0),S.handler(store,session)) as server:
        th=threading.Thread(target=server.serve_forever,daemon=True);th.start();url=f'http://127.0.0.1:{server.server_port}'
        def get(p):return urlopen(url+p).read().decode()
        def post(payload,origin=url):return urlopen(Request(url+'/api/command',data=json.dumps(payload).encode(),headers={'Content-Type':'application/json','Origin':origin})).read()
        try:
            with pytest.raises(HTTPError) as e:post({'command':'advance','step':0},'http://evil.invalid')
            assert e.value.code==403 and w.step==0
            with pytest.raises(HTTPError) as e:post({'command':'issue','step':0,'actor':1,'key':'wait:-1:-1::'})
            assert e.value.code==409 and w.step==0
            post({'command':'issue','step':0,'actor':0,'key':'wait:-1:-1::'});assert w.step==1
            with pytest.raises(HTTPError) as e:post({'command':'advance','step':0})
            assert e.value.code==409 and w.step==1
            post({'command':'advance','step':1});assert w.step==13
            pytest.importorskip('playwright.sync_api')
            from playwright.sync_api import sync_playwright
            html=get('/')
            for name in ('lab.js','exams.js','policy.js','replay.js'):
                html=html.replace(f'<script src="{name}"></script>','<script>'+get('/'+name)+'</script>').replace(f'<script src="/{name}"></script>','<script>'+get('/'+name)+'</script>')
            data={p:json.loads(get(p)) for p in ('/api/campaigns','/api/replay?run=small-world','/api/session')}
            with sync_playwright() as pw:
                exe=os.environ.get('SC07_CHROMIUM') or shutil.which('chromium') or shutil.which('chrome');b=pw.chromium.launch(executable_path=exe,headless=True,args=['--no-sandbox'] if exe else [])
                page=b.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
                page.set_content('<script>const replies='+json.dumps(data).replace('</','<\\/')+';window.fetch=async p=>({ok:true,json:async()=>replies[p]});</script>'+html)
                page.wait_for_function("document.querySelector('#rp-position')?.textContent.includes('state 13/13')",timeout=10000)
                assert page.locator('#map [data-node]').count()==8 and page.locator('#polity option').count()==2
                assert not page.locator('#execute').is_disabled()
                page.click('#rp-prevturn');assert 'state 0/13' in page.locator('#rp-position').inner_text();assert page.locator('#execute').is_disabled()
                page.click('#rp-nextturn');assert 'state 13/13' in page.locator('#rp-position').inner_text()
                page.click('#rp-follow');assert not page.locator('#execute').is_disabled()
                assert not errors,errors;b.close()
        finally:server.shutdown();th.join(10)


def test_replay_read_only(tmp_path):
    w=world(tmp_path);w.manual();store=S.SmokeStore(tmp_path)
    before={p:p.read_bytes() for p in tmp_path.rglob('*.json')};assert store.load(S.RUN)['verifiedSteps']==1
    with S.RP.ThreadingHTTPServer(('127.0.0.1',0),S.handler(store)) as server:
        th=threading.Thread(target=server.serve_forever,daemon=True);th.start();url=f'http://127.0.0.1:{server.server_port}'
        try:
            with pytest.raises(HTTPError) as e:urlopen(Request(url+'/api/command',data=b'{}',headers={'Origin':url,'Content-Type':'application/json'}))
            assert e.value.code==405
        finally:server.shutdown();th.join(10)
    assert before=={p:p.read_bytes() for p in tmp_path.rglob('*.json')}


def browser_fixture(page, html, replies):
    for name in ('lab.js','exams.js','policy.js','replay.js'):
        text=(S.RP.UI if name=='replay.js' else S.RP.LAB/name).read_text(encoding='utf-8')
        html=html.replace(f'<script src="{name}"></script>','<script>'+text+'</script>').replace(f'<script src="/{name}"></script>','<script>'+text+'</script>')
    page.set_content('<script>window.replies='+json.dumps(replies).replace('</','<\\/')+';window.requests=[];window.fetch=async(p,o)=>{if(o?.method==="POST"){requests.push(JSON.parse(o.body));return {ok:true,json:async()=>({...replies["/api/session"],paused:true,busy:false,status:"PAUSED"})};}return {ok:true,json:async()=>replies[p]};};</script>'+html)


def test_sim_live_follow_and_rewind(tmp_path):
    pytest.importorskip('playwright.sync_api')
    from playwright.sync_api import sync_playwright
    w=world(tmp_path,'sim',1);store=S.SmokeStore(tmp_path,mode='sim')
    initial=store.load(S.RUN);rows=store.list()
    v=S.game('legal',state=w.state,actor=w.actor);w.action(v,{'scores':[1]+[0]*(len(v['keys'])-1),'modelCalls':1,'appliedPolicy':'AB'},'inferred',time.monotonic())
    later=store.load(S.RUN);later_rows=store.list()
    with sync_playwright() as pw:
        exe=os.environ.get('SC07_CHROMIUM') or shutil.which('chromium') or shutil.which('chrome');b=pw.chromium.launch(executable_path=exe,headless=True,args=['--no-sandbox'] if exe else [])
        p=b.new_page();errs=[];p.on('pageerror',lambda e:errs.append(str(e)))
        browser_fixture(p,store.html(),{'/api/campaigns':rows,'/api/replay?run=small-world':initial,'/api/session':{'mode':'sim','status':'RUNNING','paused':False,'busy':True}})
        p.wait_for_function("document.querySelector('#rp-position')?.textContent.includes('state 0/0')")
        p.evaluate('(v)=>{replies["/api/campaigns"]=v.rows;replies["/api/replay?run=small-world"]=v.data;}',{'rows':later_rows,'data':later})
        p.wait_for_function("document.querySelector('#rp-position')?.textContent.includes('state 1/1')",timeout=10000)
        assert p.locator('#map [data-node]').count()==8 and p.locator('#execute').is_disabled()
        p.click('#rp-sim-pause');assert p.evaluate('requests.at(-1).command')=='pause'
        p.click('#rp-prev');assert 'state 0/1' in p.locator('#rp-position').inner_text()
        p.click('#rp-follow');p.wait_for_function("document.querySelector('#rp-position')?.textContent.includes('state 1/1')")
        assert p.locator('#execute').is_disabled() and not errs,errs;b.close()


def test_legacy_sealed_viewer(tmp_path):
    # Exercise the unchanged GS01 reader and shared JS using an actual engine
    # state and legal receipt. The older exported B.fixture is unavailable.
    pytest.importorskip('playwright.sync_api')
    from playwright.sync_api import sync_playwright
    script=r'''const L=require('../../game_projects/webgl-demo/tools/gameplay-prototype/campaign/galaxy/laboratory/lab.js'),B=require('../../game_projects/webgl-demo/tools/gameplay-prototype/campaign/galaxy/laboratory/foundry/competitive_authority.js'),crypto=require('crypto');let s=L.start(7),ns=s.systems;s.polities.length=3;s.actors.length=18;s.systems=[];s.links=[];for(let p=0;p<3;p++)for(let k of [0,1,2,5]){let n=L.copy(ns[p*6+k]);n.id=s.systems.length;s.systems.push(n);}for(let p=0;p<3;p++){let b=4*p;for(let j=0;j<3;j++)s.links.push({a:b+j,b:b+3,capacity:8});}s.links.push({a:3,b:7,capacity:8},{a:7,b:11,capacity:8});L.seal(s);L.invariants(s);let init={state:L.copy(s),summary:B.summary(s)},keys=L.actions(s,0).map(L.key),scores=keys.map((_,i)=>+(i===0)),hash=crypto.createHash('sha256').update(JSON.stringify(s)).digest('hex');let r=B.apply(s,0,keys[0],scores,hash,keys);console.log(JSON.stringify({init,r,keys,scores}));'''
    data=json.loads(subprocess.check_output(['node','-e',script],cwd=S.BRIDGE.parent,text=True));p={'schema':S.RP.SCHEMA,'sources':{'lab.js':S.sha(S.RP.LAB/'lab.js')},'screenScenarios':['supply'],'arithmeticAblations':[],'methods':[],'randomSeeds':[],'mapSeed':7,'screenTurns':1,'affixes':{}}
    run='supply-institutional';spec={'id':run,'scenario':'supply','seed':7,'turns':1,'policies':{'0':'institutional','1':'institutional','2':'mobilization'},'randomSeed':None};binding=S.digest({'plan':S.digest(p),'spec':spec,'initial':S.digest(data['init'])});folder=tmp_path/'worlds'/run
    S.sealed(tmp_path/'plan.json',S.digest(p),p);S.sealed(folder/'initial.json',binding,data['init']);state=data['r']['state'];d={'actor':0,'turn':1,'policy':'institutional','source':'control','modelCalls':0,'selected':data['keys'][0],'legalKeys':data['keys'],'receipt':data['r']['receipt'],'conditioningHash':None}
    S.sealed(folder/'checkpoints'/'step-00000001.json',binding,{'step':1,'kind':'action','previous':S.digest(data['init']['state']),'stateDigest':S.digest(state),'previousMemory':S.digest({}),'memory':{},'memoryDigest':S.digest({}),'state':state,'decision':d})
    store=S.RP.ReplayStore(tmp_path);r=store.load(run);assert r['verifiedSteps']==1
    with sync_playwright() as pw:
        exe=os.environ.get('SC07_CHROMIUM') or shutil.which('chromium') or shutil.which('chrome');b=pw.chromium.launch(executable_path=exe,headless=True,args=['--no-sandbox'] if exe else [])
        page=b.new_page();errs=[];page.on('pageerror',lambda e:errs.append(str(e)));browser_fixture(page,store.html(),{'/api/campaigns':store.list(),'/api/replay?run='+run:r})
        page.wait_for_function("document.querySelector('#rp-position')?.textContent.includes('state 0/1')")
        assert page.locator('#map [data-node]').count()==12 and page.locator('#polity option').count()==3 and page.locator('#execute').is_disabled()
        page.click('#rp-next');assert 'state 1/1' in page.locator('#rp-position').inner_text();assert not errs,errs;b.close()
