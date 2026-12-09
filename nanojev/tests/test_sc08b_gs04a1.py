import copy
import numpy as np
import pytest
from tools import nanojev_sc08b_gs04a1 as X


def ranking(scores,truth):
    i=int(np.argmax(scores));y=np.asarray(truth,float);r=float(y.max()-y[i])
    return {'best':i,'regret':r,'randomRegret':float(y.max()-y.mean()),'optimal':r<=1e-10}


def fixture(cid='AB-t1-a2',n=3):
    keys=[f'a{i}' for i in range(n)];w=np.arange(n,dtype=float);b=np.arange(n,0,-1,dtype=float);ctx=np.roll(w,1);truth=w.tolist();caps=[1]*n;territory=[4]*n
    h=[{'role':'ruler','changes':{'systems':[{'id':2,'changes':{'stock':[{'food':4,'energy':8},{'food':7,'energy':8}],'owner':[None,0]}}],'polity':{},'self':{},'relations':{}}},{'role':'industry','changes':{'systems':[],'polity':{'legitimacy':[60,65]},'self':{},'relations':{}}}]
    c={'id':cid,'actor':2,'history':h,'view':{'candidates':[{'key':k} for k in keys]},'rows':[[i,'matched_scalar',f'question {i}'] for i in range(n)]}
    base={'wide':w.tolist(),'B':b.tolist(),'scores':X.blend(w,b).tolist()};c['baseline']=base
    r={'baseline':base,'variantDetails':{a:{'wide':ctx.tolist()} for a in ('AB0','AB1','AB2')},'truth':truth,'minCapitals':caps,'minTerritory':territory,'arms':{a:X.score_one(s,truth,caps,territory,keys,ranking) for a,s in {'A':w,'AB':X.blend(w,b),'AB0':X.blend(ctx,b),'AB1':X.blend(ctx,b),'AB2':X.blend(ctx,b),'exact':w}.items()}}
    return c,r


def test_history_only_removes_candidate_prefix():
    c,r=fixture();q=X.prompts(c,'AB3')
    assert len(q)==3 and all('Candidate legal action:' not in p and 'Focal institution:' not in p for _,_,p in q)
    assert all(p.endswith(f'question {i}') for i,_,p in q)
    assert all('Earlier own institutional actions' in p for _,_,p in q)


def test_compact_preserves_changed_observed_leaves():
    c,_=fixture();h=copy.deepcopy(c['history']);v=X.compact_history(h)
    assert [e['role'] for e in v]==['ruler','industry']
    assert [['systems',2,'stock','food'],4,7] in v[0]['changes']
    assert [['systems',2,'owner'],None,0] in v[0]['changes']
    assert not any('energy' in p for p,_,_ in v[0]['changes'])
    assert h==c['history']
    assert X.leaves(['x'],{'a':1},{'b':1})==[[['x'],{'a':1},{'b':1}]]
    assert X.leaves(['x'],[1,2],[2,1])==[[['x'],[1,2],[2,1]]]


def test_retained_rank_weights_and_ties():
    w=[1.,2.,3.];c=[3.,2.,1.];b=[3.,1.,2.]
    np.testing.assert_allclose(X.retained(w,w,b),X.blend(w,b))
    np.testing.assert_allclose(X.retained(w,c,b),X.stable(.25*X.ranks(w)+.25*X.ranks(c)+.5*X.ranks(b)))
    assert np.argmax(X.stable([1,1+1e-16]))==0


def test_budget_whole_sets():
    cases=[fixture(cid,n)[0] for cid,n in zip(X.TARGETS,[8,14,81])]
    # Distinguish otherwise synthetic identical prompt strings across cases.
    for c in cases:
        for row in c['rows']:row[2]+=' '+c['id']
    assert len(X.new_prompts(cases))==192<=X.CAP
    assert set(X.case_variants(cases[1]))=={'AB3'}
    assert len(X.case_variants(cases[2])['AB5'])==81


class Capture:
    def __init__(self):self.calls=0;self.cache=set()
    def cost(self,rows):return len({p for _,_,p in rows}-self.cache)
    def score(self,view,policy,rows,anchor):
        assert policy=='A' and anchor is None
        n=len(view['candidates']);assert len(rows)==n
        k=self.cost(rows);self.calls+=k;self.cache.update(p for _,_,p in rows)
        return None,{'wide':np.arange(n).tolist()},k,['stub']*n


def test_cached_and_live_evaluation_and_matched_coverage():
    cap=Capture();cases=[fixture(cid) for cid in X.TARGETS]
    cached=[X.evaluate(c,r,None,ranking,True) for c,r in cases]
    assert all('AB4' in r['arms'] and 'AB3' not in r['arms'] for r in cached)
    result=[X.evaluate(c,r,cap,ranking) for c,r in cases]
    plan={'cases':list(X.TARGETS),'parentPlanHash':'x','newCallsUpperBound':15}
    report=X.summary(plan,result,cap.calls,'run')
    assert report['status']=='COMPLETE'
    assert report['results']['AB3']['positions']==3 and 'AB5' not in report['results']
    assert report['compactMatchedResults']['AB5']['positions']==2
    assert report['compactMatchedResults']['AB']['positions']==2
    assert cap.calls<=15


def test_reject_corrupt_baseline():
    c,r=fixture();r['arms']['AB']['scores'][0]+=1
    with pytest.raises(ValueError,match='PARENT_SCORE_DRIFT'):X.cached_scores(c,r)


def test_labels_do_not_change_inference_or_selection():
    c,r=fixture();a=X.evaluate(c,r,Capture(),ranking)
    r2=copy.deepcopy(r);r2['truth']=[100,0,200];r2['minCapitals']=[0,1,1]
    b=X.evaluate(c,r2,Capture(),ranking)
    for arm in ('AB3','AB4','AB5'):assert a['arms'][arm]['selected']==b['arms'][arm]['selected']
    assert a['newDetails']==b['newDetails']
