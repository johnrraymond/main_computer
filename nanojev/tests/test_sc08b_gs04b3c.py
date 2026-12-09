import copy
import numpy as np
import pytest
from tools import nanojev_sc08b_gs04b3c as C
from test_sc08b_gs04b3a import real_round

@pytest.fixture(scope='module')
def real_case(real_round):
    req,replay=real_round;p=next(v for v in replay['positions'] if v['role']=='commerce');i=next(i for i,d in enumerate(req['actions']) if d['actor']==5);d=req['actions'][i];keys=d['legalKeys'];d={**d,'scores':[1.]+[0.]*(len(keys)-1),'appliedPolicy':'AB'}
    q={'id':'fixture','spec':{'id':'fixture','seed':62027011},'request':req};state=req['actions'][i-1]['after'];trace=C.invoke(state,5,keys,req['capitalIDs']);return q,p,d,trace

def test_real_law_trace_parity_and_complete_set(real_case):
    q,p,d,t=real_case;c=C.build(q,p,d,t);assert c['keys']==d['legalKeys'];assert set(C.BASE+C.TREND+C.DOMAIN)==set(c['forecast']);assert all(len(v)==len(c['keys']) for v in c['forecast'].values());assert all(len(z['truth']['trace'])==5 for z in t['candidates'])
    ids=q['request']['capitalIDs'];n=C.local(t['initial'],ids)[0];assert n['stock']['food']==0 and n['demand']['food']>=3;assert C.cover(n,'food')==0;assert C.shortage(n,'food')>=3

def test_net_stock_and_runway_are_distinct(real_case):
    q,p,d,t=real_case;z=t['candidates'][0]['forecast'][0];f=C.trace_features(z,q['request']['capitalIDs']);a=C.local(z['trace'][0],q['request']['capitalIDs']);b=C.local(z['trace'][-1],q['request']['capitalIDs']);assert f['foodNet']==(C.sums(b,'food','stock')-C.sums(a,'food','stock'))/4;assert 0<=f['foodRunway']<=8;assert f['foodDistribution']<=0

def test_forecast_parity_detects_corruption(real_case):
    q,p,d,t=real_case;z=copy.deepcopy(t);z['candidates'][0]['forecast'][0]['trace'][4]['capitalPopulation']+=1
    with pytest.raises(ValueError,match='AUDIT_TRACE_PARITY_DRIFT'):C.build(q,p,d,z)

def test_no_hidden_foreign_stock_leak(real_case):
    q,p,d,t=real_case;req=q['request'];i=next(i for i,v in enumerate(req['actions']) if v['actor']==5);state=copy.deepcopy(req['actions'][i-1]['after']);foreign=next(n for n in state['systems'] if n['owner']!=0);foreign['stock']['food']+=100;state['ledger']['source']['food']+=100
    z=C.invoke(state,5,d['legalKeys'],req['capitalIDs']);assert [a['forecast'] for a in z['candidates']]==[a['forecast'] for a in t['candidates']]

def test_features_and_nonprivileged_scores_do_not_read_truth(real_case):
    q,p,d,t=real_case;c=C.build(q,p,d,t);z=copy.deepcopy(c);z['exact']={k:[1000]*len(c['keys']) for k in c['exact']}
    for m in C.MODES:
        np.testing.assert_array_equal(C.matrix(c,m),C.matrix(z,m))
    np.testing.assert_array_equal(C.fixed(c),C.fixed(z))
    assert C.matrix(c,'contextual').shape[1]>C.matrix(c,'linear').shape[1]

def test_two_seed_crossfit_and_outcome(real_case):
    q,p,d,t=real_case;c=C.build(q,p,d,t);z=copy.deepcopy(c);z['id']='other';z['seed']=62027012;res=C.assess([c,z],[p,p]);assert res['folds']['62027011']['fitSeeds']==[62027012] and res['folds']['62027012']['fitSeeds']==[62027011];assert res['decisionResults']['AB']['positions']==2;assert not res['liveAdmitted'];assert len(res['decisions'][0]['shuffledInference']['fixed'])==32
    # Exam label changes can change reported outcomes but not the opposing seed fit.
    k='linear-utility';before=C.fit([c],'linear','utility');z['exact']['utility']=[-v for v in z['exact']['utility']];np.testing.assert_array_equal(before,C.fit([c],'linear','utility'))
    assert len(res['gates'])==10

def test_zero_demand_and_stock_floor():
    n={'stock':{'food':0},'demand':{'food':0}};assert C.cover(n,'food')==8 and C.shortage(n,'food')==0

def test_cached_outcomes_preserve_ties_and_exact_metrics(real_case):
    q,p,d,t=real_case;c=C.build(q,p,d,t);f=C.outcome_cache(c,p);n=len(c['keys']);assert len(c['context'])==6
    for s in (np.zeros(n),np.arange(n),np.arange(n)[::-1],np.linspace(0,1e-12,n)):
        assert f(s)==C.outcome(c,p,s)
