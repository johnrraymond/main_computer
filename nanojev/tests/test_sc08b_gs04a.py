import copy
import numpy as np
import pytest
from tools import nanojev_sc08b_gs04a as X
G=X.G

class FakeCapture:
    def __init__(self):self.calls=0;self.cache=set()
    def cost(self,rows):return len({p for _,_,p in rows}-self.cache)
    def score(self,view,policy,rows,anchor):
        n=len(view['candidates']);cost=self.cost(rows);self.calls+=cost;self.cache.update(p for _,_,p in rows)
        w=np.arange(n,dtype=float);b=np.arange(n,dtype=float)/max(1,n-1)
        return (X.blend(w,b) if policy=='AB' else G.J.stable_scores(w)),{'wide':w.tolist(),'B':b.tolist()},cost,['stub']*len(rows)

@pytest.fixture(scope='module')
def archives(tmp_path_factory):
    root=tmp_path_factory.mktemp('gs04a');plan={'seed':G.SEED,'randomSeed':G.SEED+1}
    for pol in ('AB','A','exact'):
        r=G.campaign(root/'worlds'/pol,plan,pol,2,FakeCapture() if pol!='exact' else None,10000)
        assert r['status']=='COMPLETE'
    return root,plan

def test_observable_history_no_foreign_stock_leak(archives):
    root,plan=archives;pos=X.archive(root,plan,'AB')[0];frames=pos['prior'];assert frames
    old=X.observable_history(pos['actor'],frames);changed=copy.deepcopy(frames)
    for f in changed:
        for s in (f['before'],f['after']):
            for n in s['systems']:
                if n['owner']!=0:n['stock']['ore']+=991; n['fleet']+=99
    assert X.observable_history(pos['actor'],changed)==old
    assert all('changes' in h and 'role' in h for h in old)

def test_history_variants_are_matched(archives,tmp_path):
    root,plan=archives;pos=next(x for x in X.archive(root,plan,'AB') if len(x['prior'])>=2);v=G.rpc(pos['state'],pos['actor'],tmp_path);hist=X.observable_history(pos['actor'],pos['prior']);rows,anchor,variants=X.rows_for(v,pos,hist)
    assert all(len(r)==len(v['candidates']) for r in variants.values())
    assert all('Earlier own institutional actions' not in p for _,_,p in variants['AB0'])
    assert all('Earlier own institutional actions' in p for _,_,p in variants['AB1'])
    assert all('Candidate legal action:' in p for rr in variants.values() for _,_,p in rr)
    assert all(p.endswith('Return only the number.') for rr in variants.values() for _,_,p in rr)
    assert X.reuse_baseline(v,pos,rows,anchor) is not None
    assert all('truth' not in c for c in v['candidates'])

def test_prepare_evaluate_resume(archives,tmp_path):
    root,source=archives;plan,cases,ready=X.prepare(root,tmp_path,source)
    assert ready and len(cases)==6 and plan['newCallsUpperBound']<=400
    assert sum(c['baseline'] is not None for c in cases)>0
    assert sum(len(c['history'])>1 for c in cases)>=2
    before={p:G.A.sha(p) for p in root.rglob('*.json')}
    cap=FakeCapture();r=[X.evaluate_case(c,tmp_path,cap) for c in cases]
    s=X.summary(plan,r,cap.calls);assert s['status']=='COMPLETE' and cap.calls<=plan['newCallsUpperBound']
    assert set(s['results'])==set(X.ARMS)
    assert all(set(x['arms'])==set(X.ARMS) for x in r)
    assert before=={p:G.A.sha(p) for p in root.rglob('*.json')}
    assert X.prepare(root,tmp_path,source)==(plan,cases,ready)

def test_pairwise_blend_fixed():
    a=np.array([.1,.3,.2]);b=np.array([1.,0.,.5]);assert np.allclose(X.blend(a,b),G.J.stable_scores((G.V.ranks(a)+G.V.ranks(b))/2))
