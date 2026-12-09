"""GS04B3 orchestration tests; fake neural capture, real forecast bridge."""
import json, subprocess
from types import SimpleNamespace
import numpy as np
import pytest
from tools import nanojev_sc08b_gs04b3 as X
from test_sc08b_gs04a2 import G,H,Capture

def test_forecast_reproduces_b2b_input_transform():
    x=np.array([[[[10,20],[20,30]],[[20,40],[30,50]]],[[[5,10],[30,10]],[[10,20],[40,20]]],[[[10,10],[20,20]],[[10,20],[10,20]]]])
    keys=['a','b','c'];ab=[.3,.8,.5];s,e=X.forecast_scores({},1,keys,ab,'industry',X.EXPECTED,lambda c:x)
    r={'AB':ab,'role':'industry','evidence':{'forecast':e['terminalDomainScores']}};assert np.allclose(s,X.R.stable(X.B.features(r,X.Q.inputs(r,'forecast'),X.B.DOMAINS,list(X.ROLES))@X.EXPECTED));assert e['terminalDomainScores']=={'military':[25.,35.,15.],'economic':[40.,15.,20.]}
    with pytest.raises(ValueError,match='UNQUALIFIED'):X.forecast_scores({},0,keys,ab,'ruler',X.EXPECTED,lambda c:x)

def test_real_forecast_fresh_seeds():
    js="""const L=require('../../game_projects/webgl-demo/tools/gameplay-prototype/campaign/galaxy/laboratory/lab.js');const B=require('./sc08b_gs04b.js');let out=[];for(const seed of [62027011,62027012])for(const actor of [1,2]){const s=B.dispatch({op:'prefix',state:L.start(seed),actor});out.push({state:s,actor,keys:L.actions(s,actor).map(L.key)});}console.log(JSON.stringify(out));"""
    cases=json.loads(subprocess.check_output(['node','-e',js],cwd=X.B.JS.parent,text=True))
    for c in cases:
        n=len(c['keys']);s,e=X.forecast_scores(c['state'],c['actor'],c['keys'],list(range(n)),X.ROLES[c['actor']-1],X.EXPECTED);assert len(s)==n and np.isfinite(s).all();assert np.asarray(e['hypotheses']).shape==(n,2,2,2)

def test_policy_scope_and_budget(tmp_path,monkeypatch):
    calls=[]
    def forecast(state,actor,keys,ab,role,coef):
        calls.append(actor);return [0.,1.,0.],{'synthetic':True}
    monkeypatch.setattr(X,'forecast_scores',forecast)
    spec={'id':'test','seed':7,'policy':'learned-forecast','universe':'7','scenario':'heldout','policies':{'0':'learned-forecast','1':'institutional','2':'mobilization'}};w=X.W.World(G,tmp_path/'w',{},spec,2);cap=Capture()
    r=X.advance_turn(G,H,w,cap,5,X.EXPECTED,{});assert r['status']=='BUDGET_PAUSE' and w.step==0 and not calls
    r=X.advance_turn(G,H,w,cap,1000,X.EXPECTED,{});assert w.step==19 and calls==[1,2] and r['turnsComplete']==1
    assert [d['actor'] for d in w.actions if d['appliedPolicy']=='learned-forecast']==[1,2]
    assert all(d['policy']=='learned-forecast' for d in w.actions if d['actor']<6)
    restored=X.W.World(G,tmp_path/'w',{},spec,2);assert restored.state==w.state and restored.actions==w.actions
    X.advance_turn(G,H,restored,cap,1000,X.EXPECTED,{});assert restored.complete and calls==[1,2,1,2]

def test_summary_matched_turn_only(tmp_path,monkeypatch):
    monkeypatch.setattr(X,'forecast_scores',lambda *args:([0.,1.,0.],{'synthetic':True}));worlds=[];plan={'coordinator':{'coefficients':X.EXPECTED.tolist()}}
    for seed in X.SEEDS:
        for pol in X.POLICIES:
            spec={'id':f'{seed}-{pol}','seed':seed,'policy':pol,'universe':str(seed)};worlds.append(X.W.World(G,tmp_path/spec['id'],plan,spec,2))
    cap=Capture();X.advance_turn(G,H,worlds[0],cap,1000,X.EXPECTED,{})
    r=X.summary(G,tmp_path,plan,worlds,{},2,cap.calls);assert r['matchedComparisons'][0]['matchedCompletedTurns']==0 and r['status']=='PARTIAL'
    X.advance_turn(G,H,worlds[1],cap,1000,X.EXPECTED,{})
    r=X.summary(G,tmp_path,plan,worlds,{},2,cap.calls);assert r['matchedComparisons'][0]['matchedCompletedTurns']==1 and r['worlds'][1]['advisorDecisions']==2 and not r['liveAdmitted']
