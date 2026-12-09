import copy
import numpy as np
import pytest
from tools import nanojev_sc08b_gs03p3 as T
from tools import nanojev_sc08b_gs03p2 as Q
from tools import nanojev_sc08b_gs03p as P
from tools import nanojev_sc08b_gs03a as A
from test_sc08b_gs03p2 import make_fixture
from test_sc08b_gs03p import fixture


def test_worst_case_exact_and_no_truth():
    v,c,w=fixture();x=Q.vectors(c,'responsive');weights=Q.weights(v)
    p,t=T.worst_prompt(v,c,w)
    assert t==pytest.approx(min(x@weights))
    c['truth']={'hidden':999999};w['truth']={'hidden':-999999}
    assert T.worst_prompt(v,c,w)==(p,t)


def test_whole_fresh_position_and_budget(tmp_path):
    cases,old,views=make_fixture(tmp_path);case=dict(cases[-1],id='fresh',split='fresh_crisis');v=views[cases[-1]['id']]
    rr,sc=T.fresh_rows(case,v);n=len(case['keys'])
    assert len(rr)==7*n
    for m in (*Q.CACHED,'trajectory','worst_case'):
        assert [r['key'] for r in rr if r['mode']==m]==case['keys']
    assert len([r for r in rr if r['mode']=='pairwise'])==n-1
    assert len([r for r in rr if r['mode']=='reverse'])==1
    assert T.pairs(rr,{'schedules':{'strategic:fresh':sc}},np.array([r['target'] for r in rr])).shape==(len(rr),)


def test_cache_and_new_blends_no_label_leak(tmp_path,monkeypatch):
    cases,old,views=make_fixture(tmp_path);deck,sc=Q.make_deck(cases,old,views)
    for c in cases:
        v=views[c['id']];wait=next(x for x in v['candidates'] if x['key'].startswith('wait:'))
        for x in v['candidates']:
            p,t=T.worst_prompt(v,x,wait);deck.append(T.row(x,v,c,'worst_case',p,t))
    c=dict(cases[-1],id='new',split='fresh_crisis');rr,s=T.fresh_rows(c,views[cases[-1]['id']]);deck.extend(rr);sc['strategic:new']=s
    n=len(deck);x=np.random.default_rng(4).normal(size=(n,4,6)).astype(np.float32);y=np.array([r['target'] for r in deck]);plan={'schedules':sc};sr={'representations':{m:{'selectedByDev':'layer9_final'} for m in ('base','lora')}}
    monkeypatch.setattr(Q,'frozen_heads',lambda *args:{'lora-native-wide':y,'lora-joint':y})
    r=T.evaluate(plan,deck,{'base':x,'lora':x},y,tmp_path,sr,None)
    assert len(r['arms'])==19
    assert r['arms']['B/lora-combined']['fresh_crisis']['positions']==1
    assert r['arms']['control/exact-worst-case']['exam']['positions']==4
    assert 'fresh_crisis' in r['worstCaseMAE']
    altered=[dict(d,target=d['target']+999) if d['split']!='train' else d for d in deck]
    r2=T.evaluate(plan,altered,{'base':x,'lora':x},y,tmp_path,sr,None)
    for arm in r['arms']:
        if not arm.startswith('control/'):
            assert r['arms'][arm]['exam']['meanRegret']==r2['arms'][arm]['exam']['meanRegret']
    cached=[i for i,d in enumerate(deck) if d['mode']!='worst_case' and d['split']!='fresh_crisis'];yy=y[cached];monkeypatch.setattr(Q,'frozen_heads',lambda *args:{'lora-native-wide':yy,'lora-joint':yy})
    r3=T.evaluate(plan,[deck[i] for i in cached],{'base':x[cached],'lora':x[cached]},yy,tmp_path,sr,None)
    assert len(r3['arms'])==11 and not r3['worstCaseMAE']


def test_archive_choice_excludes_known_states_and_overbudget():
    def st(t,owner=0):return {'t':t,'systems':[{'owner':owner}]}
    w={'spec':{'policies':{'0':'F','1':'A','2':'mobilization'}},'frames':[{'state':st(0)},{'state':st(1),'decision':{'actor':2,'legalCount':4}},{'state':st(2),'decision':{'actor':0,'legalCount':9}},{'state':st(3,1),'decision':{'actor':6,'legalCount':2}}]}
    out=T.available_frames(w,'fresh_crisis',set(),5)
    assert len(out)==1 and out[0][2]==2 and out[0][-1]==3
    assert T.available_frames(w,'fresh_crisis',{out[0][4]},5)==[]


def test_cache_only_verified_reader(tmp_path):
    old=[{'prompt':'a'},{'prompt':'b'},{'prompt':'a'}];plan={'headIdentity':{'x':1},'sources':{'p':'q'}};ident={'head':plan['headIdentity'],'source':plan['sources'],'deck':A.digest(old)};A.write(tmp_path/'capture-identity.json',ident);A.write(tmp_path/'capture-report.json',{'status':'COMPLETE','identity':ident})
    for m in ('base','lora'):
        p=tmp_path/'features'/m/'000000.npz';A.atomic_npz(p,x=np.arange(24).reshape(2,4,3),scores=np.array([2.,3.]));A.write(p.with_suffix('.json'),{'key':A.digest([ident,m,0,['a','b']]),'sha256':A.sha(p),'conditioningTokens':0,'inputHashes':['a','b']})
    f,n=T.read_cache(tmp_path,plan,old);assert n.tolist()==[2.,3.,2.] and f['base'].shape==(3,4,3)
    (tmp_path/'features/base/000000.npz').write_bytes(b'bad')
    with pytest.raises(ValueError,match='PARENT_CHUNK_DRIFT'):T.read_cache(tmp_path,plan,old)
