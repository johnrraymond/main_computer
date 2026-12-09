import copy,json,subprocess
from types import SimpleNamespace
import numpy as np
import pytest
from tools import nanojev_sc08b_gs04b4 as X
from test_sc08b_gs04a2 import G,H,Capture


def tensor(n):
    x=np.broadcast_to(np.linspace(.1,.9,n)[:,None,None,None],(n,2,4,7)).copy();u=np.broadcast_to(np.linspace(2,-2,n)[:,None],(n,2)).copy();return x,u

def test_exact_d2_fixed_composition_and_d1_prompt():
    x,u=tensor(9);ab=np.arange(9)[::-1];wide=np.sin(ab);s=X.S.features(x,u);s.update(AB=ab,Wide=wide,LoRA=np.zeros(9));f=X.S.fixed(s)
    for p in X.POLICIES:
        np.testing.assert_allclose(X.compose(p,x,u,ab,wide),f[p],atol=1e-12)
    keys=list(map(str,range(9)));pan=X.E.repaired_panels(x);j={'keys':keys,'reference':0,'repairPanels':pan,'panels':{'geometric':pan['geometric'],'bottleneck':pan['bottleneck'],'additive':pan['geometric']}}
    assert X.wide_rows(keys,x)==X.E.prompt_rows(j)['geometric-scalar']

@pytest.mark.parametrize('p',X.POLICIES)
def test_scope_and_resume(tmp_path,p):
    # Use the existing fake state authority only for orchestration. No fake game result is qualification.
    g=copy.copy(G);old=g.G.rpc
    def rpc(req,root):
        r=old(req,root)
        if req['op']=='start':r['state']['systems']=[{'id':0,'kind':'capital','owner':0}]
        return r
    g.G=SimpleNamespace(rpc=rpc,snapshot=G.G.snapshot)
    spec=next(s for s in X.specs() if s['policy']==p);w=X.W.World(g,tmp_path/'w',{},spec,2);cap=Capture();f=lambda state,actor,keys,ids:tensor(len(keys))
    X.advance_turn(g,H,w,cap,10000,{},f);assert w.step==19
    assert all(d['appliedPolicy']=='AB' for d in w.actions if d['actor']<5)
    commerce=next(d for d in w.actions if d['actor']==5)
    assert commerce['appliedPolicy']==p and len(commerce['legalKeys'])==3
    if p in ('math-utility','math-geometry','utility+bottleneck-50'):assert commerce['modelCalls']==0
    if p=='AB+math+Wide-geometric':assert commerce['composition']['gate']['pass'] and commerce['composition']['wideScores'] is not None
    saved=copy.deepcopy(w.actions);w=X.W.World(g,tmp_path/'w',{},spec,2);X.advance_turn(g,H,w,Capture(),10000,{},f);assert w.complete and w.actions[:18]==saved


def test_gate_and_ceiling(tmp_path):
    state={'systems':[{'id':0,'owner':0,'kind':'capital'}],'t':0};w=SimpleNamespace(state=state,frames=[],policy='AB+math+Wide-geometric',init={'state':state});v=G.rpc(state,5,tmp_path);cap=Capture();f=lambda *a:(np.zeros((3,2,4,7)),np.zeros((3,2)))
    d=X.decision(G,H,w,v,5,cap,0,{},f);assert 'pause' in d and cap.calls==0
    d=X.decision(G,H,w,v,5,cap,1000,{},f);assert d['appliedPolicy']=='AB+geometry' and not d['composition']['gate']['pass'] and d['composition']['wideScores'] is None and d['modelCalls']==6


def test_real_observation_only_bridge():
    js=r'''const L=require('../../game_projects/webgl-demo/tools/gameplay-prototype/campaign/galaxy/laboratory/lab.js');let s=L.start(62027013);s.systems.length=18;s.actors.length=18;s.polities.length=3;s.links=s.links.filter(l=>l.a<18&&l.b<18);L.seal(s);L.invariants(s);for(let a=0;a<5;a++){L.execute(s,a,L.actions(s,a)[0]);L.invariants(s);}const ids=L.own(s,0).filter(n=>n.kind==='capital').map(n=>n.id);console.log(JSON.stringify({state:s,keys:L.actions(s,5).map(L.key),ids}));'''
    q=json.loads(subprocess.check_output(['node','-e',js],cwd=X.JS.parent,text=True));x,u=X.project(q['state'],5,q['keys'],q['ids']);assert x.shape==(len(q['keys']),2,4,7)
    z=copy.deepcopy(q['state']);foreign=next(n for n in z['systems'] if n['owner']==1);foreign['stock']['food']+=100;foreign['stock']['energy']+=100;foreign['fleet']+=5
    xx,uu=X.project(z,5,q['keys'],q['ids']);np.testing.assert_array_equal(x,xx);np.testing.assert_array_equal(u,uu)
    for p in ('math-utility','math-geometry','utility+bottleneck-50'):assert len(X.compose(p,x,u))==len(q['keys'])
    with pytest.raises(ValueError,match='LIVE_PROJECTION_FAILED'):X.project(q['state'],5,q['keys'][:-1],q['ids'])


def test_matched_completed_turn_only(tmp_path):
    g=copy.copy(G);g.G=SimpleNamespace(rpc=G.G.rpc,snapshot=lambda state,summary: {'summary':summary,'local':[{'capitalCount':1,'capitalFood':5 if state['t']==0 else 0,'capitalEnergy':3,'capitalPopulation':30-state['t']}]});ws=[X.W.World(g,tmp_path/s['id'],{},s,1) for s in X.specs()];X.advance_turn(g,H,ws[0],Capture(),1000,{})
    r=X.summary(g,tmp_path,{},ws,1,0);assert r['worlds'][0]['sustainability']['capitalFoodZeroTurns']==1 and r['worlds'][0]['sustainability']['capitalPopulationDeclineTurns']==1;assert r['status']=='PARTIAL' and all(v['matchedCompletedTurns']==0 for v in r['matchedComparisons']) and len(r['worlds'])==12
