from types import SimpleNamespace
import numpy as np
import pytest
from tools import nanojev_sc08b_b06d as D


def test_adaptive_queries_only_budgeted_and_reproducible():
    x=np.linspace(0,1,181).reshape(-1,1);y=np.sin(x[:,0]);calls=[]
    def oracle(i):calls.append(i);return y[i]
    r=D.adaptive(x,oracle,101)
    assert calls==r['order'] and len(set(calls))==len(calls)<=46
    assert r['order']==D.adaptive(x,lambda i:y[i],101)['order']
    checked=D.assess(r,y);assert checked['regret']>=0 and checked['forwardReduction']>=181/46
    # Perturb only unseen labels. Acquisition must remain identical; oracle verdict may change.
    z=y.copy();unseen=list(set(range(len(y)))-set(calls));z[unseen]=100
    s=D.adaptive(x,lambda i:z[i],101)
    assert s['order']==r['order'] and s['choice']==r['choice']
    assert not D.assess(s,z)['sameArgmax']


def test_adaptive_ridge_and_validation():
    x=np.arange(40.).reshape(-1,1);y=np.cos(x[:,0]);r=D.adaptive(x,lambda i:y[i],173,'ridge',.5)
    assert len(r['order'])<=20 and len(r['trace'])>0
    with pytest.raises(D.H.Blocked,match='REFERENCE_DRIFT'):D.assess(r,y+1)
    with pytest.raises(ValueError,match='NONFINITE'):D.adaptive(x,lambda i:float('nan'),1)


def test_local_geometry_and_context_aggregation():
    x=np.array([[0.],[0.],[1.],[2.]]);r=D.local_geometry(x,[0.,1.,2.,3.]);assert r['zeroDistancePairs']==2 and r['maxNearestScoreDifference']>=1
    features={k:np.arange(12.).reshape(-1,1) for k in ('tokens','game','joint')};y=np.arange(12.)
    trials=D.offline_trials(features,y,101,2);assert len(trials)==2*(3*3*2*3+4)
    report=D.summarize([{'id':'one','trials':trials},{'id':'two','trials':trials}]);assert all(r['contexts']==2 and r['trials']==4 for r in report)


def test_live_game_authority_commerce_reference(tmp_path,monkeypatch):
    d,_,_=D.H.read_fixture();design=D.B.make_design(d,101,10,True);fixture=D.B.read('fixtures/sc08_set1/grand_strategy_fixture.json');state=D.B.game({'op':'start','seed':design['gameSeeds'][0],'fixture':fixture},tmp_path)['state'];view=D.B.game({'op':'inspect','state':state,'actor':5},tmp_path)
    assert view['observation']['actor']['role']=='commerce' and len(view['candidates'])>=180
    N=SimpleNamespace(tok_ids=lambda tok,t:list(t.encode()),native_ids=lambda tok,p,b,s,**kw:b+list(p.encode()))
    class Head:tok=None;max_length=4096
    calls=[]
    def eval_(head,cases,body):
        i=int(cases[0]['id'].split('-')[-1]);calls.append(i);return [(float(i),[float(i)])]
    monkeypatch.setattr(D.P,'evaluate',eval_);monkeypatch.setattr(D.P,'synchronize',lambda head:None)
    # Use actual authority feature set, no actual neural inference in this local test.
    monkeypatch.setattr(D,'offline_trials',lambda *a:[])
    a=D.group_run(Head(),N,view,D.B.raw(design['base']),101,5,'base',1,100)
    n=a['legalCandidates'];assert len(calls)==n+2 and len(set(calls[:n]))==n and calls[:a['online']['exactCalls']]==a['online']['order'];assert a['referenceScores']==list(map(float,range(n))) and a['repeatExact']
    b=D.group_run(Head(),N,view,D.B.raw(design['mutant']),101,5,'mutant',1,100)
    assert D.paired([a,b])[0]['changeIndicatorPreserved'];assert a['conditioningHash']!=b['conditioningHash']
    b['stateHash']='wrong'
    with pytest.raises(D.H.Blocked,match='UNMATCHED'):D.paired([a,b])


def test_sealed_group_resume(tmp_path,monkeypatch):
    import sys, tools, contextlib
    N=SimpleNamespace();monkeypatch.setitem(sys.modules,'tools.nanojev_ai15_native',N);monkeypatch.setattr(tools,'nanojev_ai15_native',N,raising=False)
    head=SimpleNamespace(identity={'model':'injected'});monkeypatch.setattr(D.B,'native_head',lambda a:(contextlib.nullcontext(head),head.identity));monkeypatch.setattr(D.U,'configure',lambda *a:{'batchSize':1});monkeypatch.setattr(D.E,'namespace',lambda h:{'test':'injected'})
    calls=[]
    def group(head,N,view,conditioning,seed,actor,variant,repeats,minimum):
        calls.append(variant)
        return {'id':f'{seed}-{actor}-{variant}','seed':seed,'actor':actor,'variant':variant,'stateHash':view['stateHash'],'candidateKeys':['a','b'],'referenceScores':[0.,1.],'trials':[],'online':{'choice':1,'referenceChoice':1,'sameArgmax':True,'forwardReduction':1.,'observedCostRatio':1.}}
    monkeypatch.setattr(D,'group_run',group)
    a=SimpleNamespace(root=tmp_path,fixture=D.Path('fixtures/sc08_set1/grand_strategy_fixture.json'),seeds=[101],actors=[5],repeats=1,min_candidates=100,context=2048)
    assert D.run(a)==0 and calls==['base','mutant']
    assert D.run(a)==0 and calls==['base','mutant']
    assert D.B.read(tmp_path/'report.json')['completedContexts']==2
    a.repeats=2
    with pytest.raises(D.H.Blocked,match='MANIFEST_DRIFT'):D.run(a)
    a.repeats=1
    p=tmp_path/'groups/101-5-base.json';bad=D.B.read(p);bad['group']['referenceScores']=[0.,9.];D.H.write(p,bad)
    with pytest.raises(D.H.Blocked,match='CHECKPOINT_DRIFT'):D.run(a)
