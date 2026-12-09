import copy
import numpy as np
import pytest
from tools import nanojev_sc08b_gs04 as G
from test_sc08b_gs03p2 import make_fixture

@pytest.fixture(scope='module')
def start(tmp_path_factory):
    root=tmp_path_factory.mktemp('gs04start')
    return G.G.rpc({'op':'start','seed':G.SEED,'scenario':'heldout','fixture':{}},root)['state']

def test_projection_identical_to_gs03_without_truth(start,tmp_path):
    state=copy.deepcopy(start);live=G.rpc(state,0,tmp_path);offline=G.D.rpc(state,0,4,tmp_path)
    assert live['initial']=={k:offline['initial'][k] for k in ('capitals','territory')}
    assert live['weights']==offline['weights']
    assert [c['key'] for c in live['candidates']]==[c['key'] for c in offline['candidates']]
    for a,b in zip(live['candidates'],offline['candidates']):
        assert 'truth' not in a
        assert a['forecasts']=={k:b['forecasts'][k] for k in ('one','responsive')}
    assert start==state
    rows,anchor=G.prompt_set(live,'AB','x');assert len(rows)==4*len(live['candidates'])-1
    assert anchor in [c['key'] for c in live['candidates']]
    for i,m,p in rows:
        assert 'Return only the number' in p

def test_frozen_ridge_parity():
    rng=np.random.default_rng(123);x=rng.normal(size=(20,12)).astype(np.float32);y=rng.normal(size=20);groups=[[0,1,2],[3,4],[5,6,7,8]]
    f=G.fit_one(x,y,groups);assert np.allclose(G.predict(x,f),G.P.fit_scalar(x,y,groups),atol=1e-10)
    z=y.copy();z[9:]=1e8
    assert np.array_equal(G.predict(x,f),G.predict(x,G.fit_one(x,z,groups)))

def test_blend_parity_with_prior_code(tmp_path):
    cases,old,views=make_fixture(tmp_path);deck,sc=G.Q.make_deck(cases,old,views);deck=[r for r in deck if r['mode'] in G.V.KEEP]
    rng=np.random.default_rng(44);n=len(deck);raw=rng.normal(size=(n,4,6)).astype(np.float32);native=rng.normal(size=n);features={'lora':raw,'base':rng.normal(size=(n,4,6)).astype(np.float32)};sr={'representations':{m:{'selectedByDev':'layer9_final'} for m in features}}
    plan={'schedules':sc};matrix,_,_=G.J.component_scores(plan,deck,features,sr);wide=G.V.align(deck,plan,'matched_scalar',native);ab=G.V.rank_matrix(deck,wide,matrix[:,0]).mean(1)
    x=G.A.feature(raw,'layer9_final');y=np.array([r['target'] for r in deck]);fits={}
    for m in G.V.MODES:
        fit,_=G.Q.fit_groups(deck,m)
        if m=='pairwise':
            rv,_=G.Q.fit_groups(deck,'reverse');by={deck[j[0]]['group']:j for j in rv};fit=[j+by.get(deck[j[0]]['group'],[]) for j in fit]
        fits[m]=G.fit_one(x,y,fit)
    for (s,g),j in G.V.groups(deck,'original').items():
        keys=[deck[i]['key'] for i in j];idx={k:i for i,k in enumerate(keys)};rows=[];ii=[]
        for i,r in enumerate(deck):
            if r['group']==g and r['mode'] in (*G.V.MODES,'matched_scalar'):
                rows.append((idx[r['key']],r['mode'],r['prompt']));ii.append(i)
        v={'candidates':[{'key':k} for k in keys]};pred,_=G.blend_scores(v,'AB',rows,sc[g]['anchor'],raw[ii],native[ii],'layer9_final',fits)
        assert np.allclose(pred,G.J.stable_scores(ab[j]),atol=1e-10)

def test_missing_projection_blocks(start,tmp_path):
    v=G.rpc(start,0,tmp_path);v['candidates'][1]['forecasts']['responsive'][0]=None
    with pytest.raises(ValueError,match='INCOMPLETE_OBSERVATION'):G.prompt_set(v,'AB','x')

class FakeCapture:
    def __init__(self):self.calls=0
    def cost(self,rows):return len(set(p for _,_,p in rows))
    def score(self,view,policy,rows,anchor):
        n=len(view['candidates']);cost=self.cost(rows);self.calls+=cost
        return np.arange(n,dtype=float),{},cost,['stub']*len(rows)

@pytest.mark.parametrize('policy',G.POLICIES[:3])
def test_cpu_controls_two_turns(tmp_path,policy):
    plan={'seed':G.SEED,'randomSeed':G.SEED+1};r=G.campaign(tmp_path,plan,policy,2,None,0)
    assert r['status']=='COMPLETE' and r['actionsComplete']==36 and r['modelCalls']==0
    assert all(t['summary']['metrics']['invalid']==0 for t in r['trajectory'])
    assert G.campaign(tmp_path,plan,policy,2,None,0)==r

def test_budget_resume_and_extend(tmp_path):
    plan={'seed':G.SEED,'randomSeed':G.SEED+1};cap=FakeCapture();r=G.campaign(tmp_path,plan,'AB',1,cap,0)
    assert r['status']=='BUDGET_PAUSE' and r['actionsComplete']==0 and cap.calls==0
    cap=FakeCapture();r=G.campaign(tmp_path,plan,'AB',1,cap,1000)
    assert r['status']=='COMPLETE' and r['actionsComplete']==18 and r['modelCalls']==cap.calls>0
    old=r['actions'];cap=FakeCapture();r=G.campaign(tmp_path,plan,'AB',2,cap,1000)
    assert r['status']=='COMPLETE' and r['actions'][:18]==old and r['actionsComplete']==36
    assert r['modelCalls']>cap.calls
    assert all(a['receipt']['key']==a['legalKeys'][np.argmax(a['scores'])] for a in r['actions'])
    G.summarize(tmp_path,plan,[r],2,cap.calls)
    assert G.A.read(tmp_path/'summary-report.json')['status']=='PARTIAL'
