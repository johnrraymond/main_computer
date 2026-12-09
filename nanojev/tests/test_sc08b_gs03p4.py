import numpy as np
import pytest
from tools import nanojev_sc08b_gs03p4 as T
from test_sc08b_gs03p2 import make_fixture


def test_rank_features_and_permutation():
    v=np.array([[.1,.9,.2],[.4,.3,.9],[.9,.3,.4]])
    data=[(v,np.array([0,1,3]))]
    for ad in (False,True):
        c=T.fit_coordinator(data,ad);p=T.coordinate(v,c,ad)
        assert np.isfinite(p).all()
        np.testing.assert_allclose(T.coordinate(v[[2,0,1]],c,ad),p[[2,0,1]])
        assert len(c)==(7 if ad else 3)
    assert T.ranks([0,0,0]).tolist()==[.5]*3


def test_crossfit_and_no_heldout_label_leak(tmp_path):
    cases,old,views=make_fixture(tmp_path);deck,sc=T.Q.make_deck(cases,old,views)
    # Prior and fresh archived position groups have separate report splits.
    for kind in ('prior_fresh_crisis','fresh_crisis','fresh_ordinary'):
        c=dict(cases[-1],id=kind,split=kind);rr,s=T.T.fresh_rows(c,views[cases[-1]['id']]);deck.extend(rr);sc['strategic:'+kind]=s
    deck=[r for r in deck if r['mode'] in T.KEEP]
    n=len(deck);rng=np.random.default_rng(5);features={m:rng.normal(size=(n,4,6)).astype(np.float32) for m in ('base','lora')};native=rng.normal(size=n);sr={'representations':{m:{'selectedByDev':'layer9_final'} for m in features}};plan={'schedules':sc}
    r=T.evaluate(plan,deck,features,native,sr)
    assert len(r['arms'])==11
    assert r['arms']['H/adaptive-disagreement']['fresh_crisis']['positions']==1
    assert r['arms']['B/lora-combined']['prior_fresh_crisis']['positions']==1
    for f in r['crossfit']:
        assert all(f['heldOutGroup'] not in a['groups'] and len(a['groups'])==2 for a in f['componentFit'].values())
    # Change both truth and mathematical labels outside the fit set: predictions unchanged.
    changed=[dict(d,target=d['target']+900,truth=-d['truth']+40,minCapitals=99) if d['split']!='train' else d for d in deck]
    r2=T.evaluate(plan,changed,features,native,sr)
    assert r2['coordinator']==r['coordinator']
    for a,b in zip(r['disagreement'],r2['disagreement']):
        assert a['headSelections']==b['headSelections']
        assert {k:v for k,v in a['selected'].items() if not k.startswith('control/')}=={k:v for k,v in b['selected'].items() if not k.startswith('control/')}
    # Reproduce P3 constituent decisions on historical positions.
    for ad in (False,True):assert np.isfinite(r['coordinator']['adaptiveCoefficients' if ad else 'fixedCoefficients']).all()


def test_budget_counts_unique_prompts_both_models():
    assert T.budget([{'prompt':'a'},{'prompt':'a'},{'prompt':'b'}],{'a'})==2
    assert T.budget([{'prompt':str(i)} for i in range(201)],set())>T.CAP


def test_ordinary_prefers_role_without_looking_at_truth():
    def st(t):return {'t':t,'systems':[{'owner':0}]}
    w={'frames':[{'state':st(1)},{'state':st(2),'decision':{'actor':1,'legalCount':4}},{'state':st(3),'decision':{'actor':5,'legalCount':3}},{'state':st(4),'decision':{'actor':5,'legalCount':9}}]}
    c=T.ordinary_frames(w,set(),6,5);assert c[0][2]==5 and len(c)==2
    assert T.ordinary_frames(w,{c[0][4]},6,5)[0][2]==1
