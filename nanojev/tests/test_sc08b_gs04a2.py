"""GS04A2 orchestration tests; synthetic authority and numeric capture, no GPU."""
import copy
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
import numpy as np
import pytest
from tools import nanojev_sc08b_gs04a2 as X


def digest(x):return hashlib.sha256(json.dumps(x,sort_keys=True,allow_nan=False).encode()).hexdigest()
def read(p):return json.loads(p.read_text())
def write(p,x):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(x,allow_nan=False))
def sealed(p,binding,data=None):
    if p.exists():
        x=read(p);assert x['binding']==binding and x['digest']==digest(x['payload'])
        if data is not None:assert data==x['payload']
        return x['payload']
    assert data is not None;write(p,{'binding':binding,'digest':digest(data),'payload':data});return data

ROLES=('ruler','industry','military','civic','intelligence','commerce')
KEYS=['wait:-1:-1::','expand:0:-1::','reform:0:-1::']

def view(state,actor):return {'candidates':[{'key':k} for k in KEYS],'stateHash':digest(state),'observationHash':digest([state,actor])}
def snap(state,summary):return {'summary':summary,'local':[{'capitalCount':1,'capitalFoodMinimum':5}]}
def summ(state):
    v={k:0 for k in ('territory','fleet','population','capacity','effectiveCapacity','legitimacy','technology','inventory','credits','unrest','damage','pacts','activeRoutes')};v.update(territory=4,capacity=4,population=60,inventory=100+state['benefit']);return {'totals':[v], 'metrics':{'invalid':0},'turn':state['t'],'invariants':True}
def rpc(req,root):
    op=req['op']
    if op=='start':
        s={'t':0,'seed':req['seed'],'acted':[],'events':[],'benefit':0};return {'state':s,'summary':summ(s)}
    s=copy.deepcopy(req['state'])
    if op=='tick':assert len(s['acted'])==18;s['acted']=[];s['t']+=1;return {'state':s,'summary':summ(s)}
    a=req['actor']
    if op=='gs-control':return {**view(s,a),'rootKeys':KEYS,'scores':[1.,0.,0.]}
    assert op=='apply' and req['stateHash']==digest(s) and req['keys']==KEYS and req['key']==KEYS[int(np.argmax(req['scores']))]
    assert a==(len(s['acted'])+s['t'])%18;s['acted'].append(a);s['events'].append([a,req['key']]);s['benefit']+=int(a<6 and req['key']==KEYS[1]);return {'state':s,'receipt':{'key':req['key'],'order':{'k':req['key'].split(':')[0]},'invariants':True}}
def prompt_set(v,pol,tag):
    assert pol=='AB';n=len(v['candidates']);return [(i,m,f'{v["observationHash"]} {i} {m}') for i in range(n) for m in ('matched_scalar','trajectory')],KEYS[1]
def history(actor,frames):
    assert all(f['actor']<6 and f['actor']!=actor and f['before']['t']==f['after']['t'] for f in frames)
    return [{'role':ROLES[f['actor']], 'changes':{'benefit':[f['before']['benefit'],f['after']['benefit']]}} for f in frames]
def history_rows(v,rows,hist,actor,arm):
    assert arm=='AB2';return [(i,m,json.dumps(hist)+p) for i,m,p in rows if m=='matched_scalar']
G=SimpleNamespace(A=SimpleNamespace(digest=digest,read=read,write=write),M=SimpleNamespace(sealed=sealed),G=SimpleNamespace(rpc=rpc,snapshot=snap),D=SimpleNamespace(ROLES=ROLES),rpc=lambda state,actor,root:view(state,actor),prompt_set=prompt_set)
H=SimpleNamespace(observable_history=history,history_rows=history_rows)
class Capture:
    def __init__(self):self.calls=0;self.cache=set()
    def cost(self,rows):return len({p for _,_,p in rows}-self.cache)
    def score(self,v,policy,rows,anchor):
        n=len(v['candidates']);k=self.cost(rows);self.calls+=k;self.cache.update(p for _,_,p in rows);assert n==3
        w=[0.,2.,1.] if policy=='AB' else [0.,1.,2.];b=[0.,1.,2.];s=X.R.blend(w,b) if policy=='AB' else X.R.stable(w)
        return s,{'wide':w,'B':b},k,['fake-'+digest(p) for _,_,p in rows]

def spec(name,pol,seed=7):return {'id':name,'policy':pol,'seed':seed,'universe':'original' if name.startswith('original') else 'fresh','scenario':'heldout','policies':{'0':pol,'1':'institutional','2':'mobilization'}}

def test_no_history_equals_ab_and_whole_decision_budget():
    s=rpc({'op':'start','seed':1},None)['state'];v=view(s,0);c=Capture()
    assert 'pause' in X.score_learned(G,H,v,s,0,[],'AB4',c,5,{},{});assert c.calls==0
    r=X.score_learned(G,H,v,s,0,[],'AB4',c,6,{},{});assert r['modelCalls']==6 and r['history']==[] and r['scores']==r['components']['AB'];assert c.calls==6
    assert r['scores']==X.score_learned(G,H,v,s,0,[],'AB',c,6,{}, {})['scores']

def test_history_retained_weights_and_cache_parity():
    s=rpc({'op':'start','seed':1},None)['state'];v=view(s,1);f={'actor':0,'before':s,'after':s};c=Capture();a=X.score_learned(G,H,v,s,1,[f],'AB4',c,9,{},{});assert a['modelCalls']==9 and len(a['historyPrompts'])==3
    np.testing.assert_allclose(a['scores'],X.R.retained(a['components']['wide'],a['components']['historyWide'],a['components']['B']))
    # Both baseline and history from exact matching inputs cost no new calls.
    rec={**a,'policy':'AB','legalKeys':KEYS,'observationHash':v['observationHash'],'scores':a['components']['AB'],'selected':KEYS[int(np.argmax(a['components']['AB']))]}
    entry={'observationHash':v['observationHash'],'stateHash':v['stateHash'],'rows':a['prompts'],'anchor':a['anchor'],'history':a['history'],'historyRows':a['historyPrompts'],'keys':KEYS,'baseline':{'wide':a['components']['wide'],'B':a['components']['B'],'scores':a['components']['AB']},'context':{'wide':a['components']['historyWide'],'tokenHashes':a['historyTokenHashes']}}
    key=(digest(s),1);c=Capture();b=X.score_learned(G,H,v,s,1,[f],'AB4',c,0,{key:rec},{key:entry});assert b['scores']==a['scores'] and b['archivedBaselineReuse'] and b['archivedHistoryReuse'] and c.calls==0
    rec['prompts']=[]
    with pytest.raises(ValueError,match='ARCHIVE_PROMPT'):X.score_learned(G,H,v,s,1,[f],'AB4',c,0,{key:rec},{key:entry})

def test_pause_resume_history_and_extend(tmp_path):
    plan={'a':1};s=spec('fresh-AB4','AB4');w=X.World(G,tmp_path,plan,s,2);c=Capture()
    r=X.advance(G,H,w,c,6,{},{});assert r['status']=='BUDGET_PAUSE' and w.step==1 and c.calls==6
    old=copy.deepcopy(w.actions);w=X.World(G,tmp_path,plan,s,2);assert len(w.frames)==1 and w.actions==old
    c=Capture();r=X.advance(G,H,w,c,500,{},{});assert r['status']=='COMPLETE' and w.step==38 and w.actions[:1]==old
    for t in (1,2):
        acts=[d for d in w.actions if d['actor']<6 and d['turn']==t]
        assert [len(d['history']) for d in acts]==list(range(6))
        assert all(len(d['legalKeys'])==3 for d in acts)
    before=copy.deepcopy(w.actions);w=X.World(G,tmp_path,plan,s,3);X.advance(G,H,w,Capture(),500,{},{});assert w.step==57 and w.actions[:36]==before

def test_original_import_and_matched_comparison(tmp_path):
    p={'a':1};specs=[spec('original-AB','AB'),spec('original-AB4','AB4'),spec('fresh-AB','AB',8),spec('fresh-AB4','AB4',8)]
    src=X.World(G,tmp_path/'source',{'original':True},specs[0],2);X.advance(G,H,src,Capture(),500,{},{});items=[sealed(src.folder/f'step-{i:08d}.json',src.binding) for i in range(1,39)];before={f:hashlib.sha256(f.read_bytes()).hexdigest() for f in src.root.rglob('*.json')}
    worlds=[X.World(G,tmp_path/s['id'],p,s,2,(src.init,items) if s['id']=='original-AB' else None) for s in specs]
    assert worlds[0].complete and worlds[0].actions==src.actions
    archive=dict(worlds[0].baseline_records);reports={};cap=Capture()
    for w in worlds:
        if not w.complete:reports[w.spec['id']]=X.advance(G,H,w,cap,1000,archive,{});archive.update(w.baseline_records)
    rep=X.summary(G,tmp_path,p,worlds,reports,2,cap.calls);assert rep['status']=='COMPLETE' and [x['matchedCompletedTurns'] for x in rep['matchedComparisons']]==[2,2]
    assert worlds[0].report()['importedModelCalls']==src.report()['modelCalls']
    assert worlds[1].report()['archivedBaselineReuses']>0 and worlds[3].report()['archivedBaselineReuses']>0
    assert before=={f:hashlib.sha256(f.read_bytes()).hexdigest() for f in src.root.rglob('*.json')}
    assert worlds[0].init!=worlds[2].init

def test_partial_reports_use_common_completed_turn(tmp_path):
    plan={'a':1};specs=[spec('original-AB','AB'),spec('original-AB4','AB4'),spec('fresh-AB','AB',8),spec('fresh-AB4','AB4',8)];ws=[X.World(G,tmp_path/s['id'],plan,s,2) for s in specs];X.advance(G,H,ws[0],Capture(),500,{},{});r=X.advance(G,H,ws[1],Capture(),6,{},{});rep=X.summary(G,tmp_path,plan,ws,{'original-AB4':r},2,6);assert rep['status']=='PARTIAL' and rep['matchedComparisons'][0]['matchedCompletedTurns']==0
    assert rep['matchedComparisons'][0]['deltaAB4MinusAB']['inventory']==0

def test_corrupt_checkpoint_rejected(tmp_path):
    w=X.World(G,tmp_path,{},spec('fresh-AB','AB'),2);X.advance(G,H,w,Capture(),6,{},{});f=w.folder/'step-00000001.json';x=read(f);x['payload']['decision']['selected']=KEYS[2];x['digest']=digest(x['payload']);write(f,x)
    with pytest.raises(ValueError,match='ACTION_DRIFT|DECISION_SCORE_DRIFT'):X.World(G,tmp_path,{},spec('fresh-AB','AB'),2)
