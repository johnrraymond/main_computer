import numpy as np
import pytest
from tools import nanojev_sc08b_gs03p5 as J
from test_sc08b_gs03p2 import make_fixture

def test_tie_policy_and_rerank_drift():
    x=np.array([.5,.5+1e-16,.1]);assert np.argmax(x)==1 and J.stable_top(x)==0
    assert np.argmax(J.stable_scores(x))==0
    assert J.stable_top([.5,.500000001,.1])==1
    assert J.stable_top(J.V.ranks(x))==0

def test_supervised_risk_and_utility_distinct():
    v=np.array([[.8,.2,.2,.2],[.2,.8,.8,.8],[.5,.5,.5,.5]])
    data=[(v,np.array([3,2,1]),np.array([1.,0.,0.])),(v,np.array([3,2,1]),np.array([1.,0.,0.]))]
    u,r,rate=J.fit_supervised(data);a,l,b=J.predict(v,u,r)
    assert 0<rate<1 and np.all((l>0)&(l<1))
    assert l[0]>l[1] and np.allclose(a-l,b)
    assert np.allclose(J.predict(v[::-1],u,r)[2],b[::-1])
    with pytest.raises(ValueError,match='NO_INFORMATIVE_SURVIVAL'):J.fit_supervised([(v,np.arange(3),np.zeros(3))]*2)

def test_survival_opportunity_label():
    assert J.risk_label([{'minCapitals':0},{'minCapitals':1},{'minCapitals':1}]).tolist()==[1,0,0]
    assert J.risk_label([{'minCapitals':0}]*3).tolist()==[0,0,0]

def test_full_evaluation_no_heldout_label_leak(tmp_path):
    cases,old,views=make_fixture(tmp_path);deck,sc=J.Q.make_deck(cases,old,views)
    # Independent synthetic state modifications for each added context (real RPC format).
    import copy
    for z,split in enumerate(('prior_fresh_ordinary','prior_fresh_crisis','retrospective_fresh_crisis','fresh_crisis','fresh_ordinary')):
        c=dict(cases[-1],id=split,split=split);v=copy.deepcopy(views[cases[-1]['id']]);
        for a in v['candidates']:
            for k in ('one','responsive'):
                for f in a['forecasts'][k]:f['vector']=[n+10+z for n in f['vector']]
        rr,s=J.T.fresh_rows(c,v);deck.extend(rr);sc['strategic:'+split]=s
    deck=[r for r in deck if r['mode'] in J.V.KEEP]
    # Controlled fixture labels for risk learning; not a claim about actual game outcomes.
    for i,row in enumerate(deck):
        if row['split'] in ('regression','prior_fresh_crisis','fresh_crisis','retrospective_fresh_crisis'):
            row['minCapitals']=int(row['key'].startswith('wait:'))
    n=len(deck);rng=np.random.default_rng(17);features={m:rng.normal(size=(n,4,6)).astype(np.float32) for m in ('base','lora')};native=rng.normal(size=n);sr={'representations':{m:{'selectedByDev':'layer9_final'} for m in features}};plan={'schedules':sc}
    r=J.evaluate(plan,deck,features,native,sr)
    assert len(r['arms'])==9 and r['coordinator']['fitCapitalLossOpportunities']>=1
    assert all('fresh_crisis' not in g or 'prior_fresh_crisis' in g for g in r['coordinator']['fitGroups'])
    assert r['arms']['J/survival-utility']['fresh_crisis']['capitalLossOpportunities']==1
    changed=[dict(d,target=d['target']+900,truth=-d['truth']+40,minCapitals=99) if d['split'] not in J.FIT_SPLITS|{'train'} else d for d in deck]
    r2=J.evaluate(plan,changed,features,native,sr)
    assert r2['coordinator']==r['coordinator']
    for a,b in zip(r['decisions'],r2['decisions']):
        assert a['predictedLossRisk']==b['predictedLossRisk']
        assert {k:v for k,v in a['selected'].items() if not k.startswith('control/')}=={k:v for k,v in b['selected'].items() if not k.startswith('control/')}
