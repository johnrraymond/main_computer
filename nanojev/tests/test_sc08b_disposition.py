import itertools
import json
from contextlib import contextmanager
from types import SimpleNamespace
import numpy as np
import pytest
from tools import nanojev_sc08b_disposition as M
from tools import nanojev_sc08b_smoke as S


def case():
    keys=['wait:-1:-1::','route:0:1:energy:','route:0:2:energy:','ship:0:1:food:','reform:-1:-1::','grant:0:1::']
    groups=[np.array([0]),np.array([1,2]),np.array([3]),np.array([4]),np.array([5])]
    return dict(keys=keys,families=['wait','route','ship','reform','grant'],groups=groups,wait=0,actor=0,step=1,turn=1,math=np.array([0.,.6,.3,-.5,.1]),mathUtility=np.array([0.,.5,.2,-.2,.1]),mathGeometry=np.array([0.,.3,.2,-.4,.1]),tactical={m:np.array([0.,.2,.9,.6,.5,.3]) for m in M.AXES[5]},prompts=[(i,k,f'{k}-{i}') for i in range(5) for k in ('direct','panel')],truth=np.array([.5,.8,.65,.25,.55]))

def cfg(arb='shared',sel='sample',prior=.5,mem='reset'):
    return (prior,arb,mem,'logodds',1.,'terminal',sel)

@pytest.mark.parametrize('arb', ['shared','normalized','independent'])
def test_neutral_gate(arb):
    c=case();r=M.mass(c,np.zeros(5),cfg(arb))
    assert np.isclose(r[0],1/16 if arb=='independent' else .5)
    assert np.isclose(r.sum(),1) and np.all(r>=0)

@pytest.mark.parametrize('arb', ['shared','normalized','independent'])
def test_all_legal_have_mass(arb):
    c=case();r=M.distribution(c,c['math'],cfg(arb));assert np.isclose(r.sum(),1) and np.all(r>0)

def test_activity_not_candidate_count():
    c=case();p=M.distribution(c,np.zeros(5),cfg());assert np.isclose(p[1:3].sum(),p[3])

def test_gate_mode_differs_from_family_mode():
    c=case();z=np.zeros(5);assert M.distribution(c,z,cfg('shared','mode',.75))[0]==1;assert M.distribution(c,z,cfg('shared','gate-mode',.75))[2]==1

def test_full_design():
    assert len(list(itertools.product(*M.AXES)))==864
    assert len(M.CPU)*864==4320
    assert len(M.CPU+M.GPU)*864==12096
    c=case()
    for x in itertools.product(*M.AXES):
        p=M.distribution(c,c['math'],x);assert np.isclose(p.sum(),1) and np.all(np.isfinite(p)) and np.all(p>=0)

def test_evidence_controls():
    c=case();cache={p:{'Wide':float(i), 'LoRA':float(4-i)} for i,k,p in c['prompts']}
    for m in M.CPU+M.GPU:
        z=M.evidence(c,m,cache);assert z.shape==(5,) and z[0]==0 and np.all(np.abs(z)<=1)
    assert np.allclose(M.evidence(c,'half-math',cache),M.evidence(c,'math',cache)/2)
    assert np.allclose(M.evidence(c,'complementary',cache),c['math']/2) # opposing ranks cancel
    assert sorted(M.evidence(c,'shuffled-direct',cache))==sorted(M.evidence(c,'direct-Wide',cache))
    assert sorted(M.evidence(c,'shuffled-panel',cache))==sorted(M.evidence(c,'panel-LoRA',cache))

def test_memory_past_only():
    c=case();d=dict(c,step=2,turn=2);z=c['math'];q=np.zeros(5)
    ps=M.policies([c,d],[z,q],cfg(mem='ema'));assert np.allclose(ps[0],M.policies([c,d],[z,-z],cfg(mem='ema'))[0]);assert not np.allclose(ps[1],M.distribution(d,q,cfg()))
    assert np.allclose(M.policies([c,d],[z,q],cfg())[1],M.distribution(d,q,cfg()))

def test_direct_tie_and_clipping():
    c=case();cache={p:{'Wide':50.,'LoRA':.5} for _,_,p in c['prompts']};assert np.all(M.evidence(c,'direct-Wide',cache)==0);assert np.all(M.evidence(c,'direct-Wide-absolute',cache)==0)
    cache['direct-2']['Wide']=1000.;assert M.evidence(c,'direct-Wide-absolute',cache)[2]==1

def test_forced_wait_no_prompts():
    c=dict(case(),families=['wait'],groups=[np.array([0])],keys=[M.D.WAIT],math=np.zeros(1),mathUtility=np.zeros(1),mathGeometry=np.zeros(1),tactical={m:np.zeros(1) for m in M.AXES[5]},prompts=[])
    for m in M.CPU+M.GPU:assert M.distribution(c,M.evidence(c,m,{}),cfg()).tolist()==[1.]

def test_compact_projection_boundary():
    a={'p':0,'role':'commerce','credits':10,'loyalty':70,'objective':'commerce'};v={'actor':a,'polity':{'technology':0,'legitimacy':60,'unrest':5},'t':2,'systems':[{'id':3,'owner':1,'kind':'reactor','capacity':1,'population':None,'fleet':None,'stock':None,'damage':None,'blockaded':False,'observedAt':None,'hiddenSecret':'NOT_OBSERVED'}],'routes':[],'links':[],'pacts':[],'offers':[],'hiddenSecret':'NOT_OBSERVED'}
    p=M.compact(v);assert 'NOT_OBSERVED' not in p and 'null' in p and 'commerce' in p

def test_capture_checkpoint_resume_and_dedup(tmp_path):
    base=tmp_path/'parents';base.mkdir();parent={}
    for i,n in enumerate(S.SOURCE_NAMES):
        d=base/n;d.mkdir();p=d/('full-report.json' if i==0 else 'plan.json');p.write_text('{}');parent[n]=S.sha(p)
    manifest={'parent':parent};c=case();d=dict(c,step=2);deck=[p for _,_,p in c['prompts']];counts=[]
    class Capture:
        def __init__(self):
            self.calls=0;self.cache={};self.feature='feature';self.fits={'component_probability':None};self.h=SimpleNamespace(tok=None);self.context=4096;self.N=SimpleNamespace(native_ids=lambda tok,p,*a,**k:[ord(x) for x in p])
        def score(self,v,pol,rows,anchor):
            for _,_,p in rows:
                self.calls+=1;self.cache[p]=(np.ones((4,2)),M.D.digest([ord(x) for x in p]),.5)
    @contextmanager
    def fake(base):
        cap=Capture();yield SimpleNamespace(predict=lambda x,f:np.array([.25]),A=SimpleNamespace(feature=lambda x,f:x[:,0])),None,None,cap;counts.append(cap.calls)
    root=tmp_path/'result';root.mkdir();one,n=M.capture(root,manifest,[c,d],deck,base,fake);two,m=M.capture(root,manifest,[c,d],deck,base,fake)
    assert one==two and n==m==len(deck) and counts==[len(deck),0]
    f=root/'capture/0001.json';obj=json.loads(f.read_text());obj['payload']['values'][0]['Wide']=42;f.write_text(json.dumps(obj))
    with pytest.raises(ValueError,match='Seal mismatch'):M.capture(root,manifest,[c,d],deck,base,fake)

def test_joint_screen_selection_and_matched_controls(monkeypatch):
    monkeypatch.setattr(M,'AXES',((.5,),('shared',),('reset',),('logodds',),(1.,),('terminal',),('gate-mode','sample')))
    c=case();c['selected']=0;c['role']='commerce'
    outcomes=[]
    for i,k in enumerate(c['keys']):
        delta=dict.fromkeys(M.D.METRICS,0.);delta['utility']=float(i>0)
        outcomes.append({'key':k,'round':delta,'final':delta})
    c['outcomes']=outcomes;M.D.prepare(c);d=dict(c,turn=2,step=2)
    cache={p:{'Wide':float(i),'LoRA':float(i)} for i,_,p in c['prompts']}
    r=M.evaluate([c,d],cache,M.CPU+M.GPU)
    assert r['configurations']==2*len(M.CPU+M.GPU) and not r['liveAdmitted']
    assert r['byEvidence']['math']['bestEarlyResults']['early']['positions']==1
    assert all(set(x)==set(M.CPU+M.GPU) for x in r['matchedControls'].values())
