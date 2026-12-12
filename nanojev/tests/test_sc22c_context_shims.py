import ast
import re
import numpy as np
import pytest
from tools import nanojev_sc22c_context_shims as C
from tools import nanojev_sc22b_shim_bakeoff as B
from tools import nanojev_sc22a_shim_smoke as Q


def records(x, truth=999):
    x=np.asarray(x,float);return [dict(r,activation=(x*(1+np.asarray(r['levels'])@np.eye(5)*.1)).tolist(),exact=truth) for r in Q.design(True)]

@pytest.mark.parametrize('method',B.METHODS)
def test_contextual_estimators_are_label_free_and_neutral(method):
    xs=[[1,2,3,4,5],[-1,2,3,4,5],[2,3,4,5,6],[-2,3,4,5,6]]
    p=C.fit([records(x) for x in xs],method);other=C.fit([records(x,-999) for x in xs],method)
    for k in p:assert np.array_equal(p[k],other[k])
    s=[1,0,0,0,0];a,b=np.array(xs[0]),np.array(xs[1])
    for kind in ('multiplicative','context-rbf'):
        assert np.array_equal(C.apply(a,[0]*5,p,kind),a)
        assert (C.apply(a,s,p,kind)-a)[0]>0
        assert (C.apply(b,s,p,kind)-b)[0]<0
        assert np.allclose(C.apply(a,s,p,kind)-a,-(C.apply(a,[-1,0,0,0,0],p,kind)-a))
        assert np.allclose(C.apply(a,np.array(s)*.5,p,kind)-a,.5*(C.apply(a,s,p,kind)-a))
        assert np.allclose((C.apply(a,[1,1,0,0,0],p,kind)-a),(C.apply(a,s,p,kind)-a)+(C.apply(a,[0,1,0,0,0],p,kind)-a))
    rr=records(xs[0]);rr[0]['trainingPromptOverlap']=True
    with pytest.raises(ValueError,match='OVERLAP'):C.fit([rr,records(xs[1]),records(xs[2])],method)


def test_context_contrast_discriminates_fixed_bias():
    rr=[]
    for sign in (-1,1):
        a=[dict(r,exact=.5+sign*.03*r['levels'][0],fixed=.5+.03*r['levels'][0]) for r in Q.design(True)];rr.append(a)
    good=C.context_contrast(rr,'exact',.002);bad=C.context_contrast(rr,'fixed',.002)
    assert good['correct']==good['informative']>0
    assert bad['correct']==0 and bad['abstain']==bad['informative']==good['informative']
    assert C.context_contrast(rr,'exact',.002,opposite=True)['directionAccuracy']==1
    assert C.context_contrast(rr,'fixed',.002,opposite=True)['directionAccuracy']==0

@pytest.mark.parametrize('mode',B.MODES)
def test_fresh_deck_disjoint(mode):
    rows=Q.design(True);a=B.build_blocks(mode,rows,6,None,0);b=B.build_blocks(mode,rows,6,None,0,seed_offset=C.SEED_OFFSET)
    assert {r['id'] for r in a}.isdisjoint({r['id'] for r in b})
    assert {r['seed'] for r in a}.isdisjoint({r['seed'] for r in b})

class Reader:
    calls=0;identity={'testDouble':True}
    def capture(self,model,mode,prompt):
        w=np.array(ast.literal_eval(re.search(r': (\[[^\]]+\])',prompt)[1]),float);a=np.log2(w);self.calls+=1
        return dict(raw=self.predict('',a),activation=a.tolist(),activationHash=Q.digest(a.tolist()),trainingPromptOverlap=False,inputHash=Q.digest(prompt),layerActivation=a.tolist(),layerActivationHash=Q.digest(a.tolist()))
    def predict(self,key,x):return float(.5+.01*np.sum(x))
    def intervene(self,model,mode,prompt,delta):
        r=self.capture(model,mode,prompt);a=np.asarray(r['activation'])+delta;r.update(raw=self.predict('',a),activationHash=Q.digest(a.tolist()),layerActivationHash=Q.digest(a.tolist()));return r
    restore=capture

@pytest.mark.parametrize('layer',[None,4])
def test_full_runner(tmp_path,layer):
    r=C.run(tmp_path/'run',blocks=6,native=0,modes=B.MODES,both=True,half=True,reader=Reader(),layer=layer)
    assert r['captureCalls']==8*6*43
    assert r['layerCalls']==(8*3*44 if layer is not None else 0)
    assert r['modelCalls']==r['captureCalls']+r['layerCalls'] and not r['productionAdmitted']
    for a in r['heldout'].values():
        d=a['controlled'];assert set(d)=={'exact','raw','single','orthogonal',*C.CONTEXT_METHODS,*([C.LAYER_METHOD] if layer is not None else [])}
        assert d['exact']['contextContrast']['correct']==d['exact']['contextContrast']['informative']>0
        for m in C.CONTEXT_METHODS:assert d[m]['null']['neutralCorrect']==3


def test_real_torch_layer_hook_propagates_and_restores(monkeypatch):
    import torch
    from types import SimpleNamespace
    class Base(torch.nn.Module):
        def __init__(self):super().__init__();self.model=SimpleNamespace(layers=[torch.nn.Identity()])
    base=Base();head=SimpleNamespace(model=base,torch=torch)
    def init(self,h,lineage,arms):self.head=h;self.calls=0;self.identity={}
    def capture(self,model,mode,prompt):
        self.calls+=1
        v=torch.tensor([[[1.,2.],[2.,3.]]]);h=base.model.layers[0](v);return {'raw':float((h**2).mean()),'inputHash':prompt,'trainingPromptOverlap':False}
    monkeypatch.setattr(B.Historical,'__init__',init);monkeypatch.setattr(B.Historical,'capture',capture)
    reader=C.LayerHistorical(head,[],[],0);plain=reader.capture('base','trajectory','same');after=reader.intervene('base','trajectory','same',[1.,0.]);restored=reader.restore('base','trajectory','same')
    assert after['raw']>plain['raw']==restored['raw'];assert after['layerActivation']==[2.5,2.5];assert not base.model.layers[0]._forward_hooks
    with pytest.raises(ValueError,match='DELTA'):reader.intervene('base','trajectory','same',[1.])
    assert not base.model.layers[0]._forward_hooks
