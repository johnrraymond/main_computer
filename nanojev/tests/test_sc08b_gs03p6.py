import copy
import numpy as np
import pytest
from tools import nanojev_sc08b_gs03p6 as X
from test_sc08b_gs03p2 import make_fixture

@pytest.fixture(scope='module')
def prepared(tmp_path_factory):
    root=tmp_path_factory.mktemp('p6')
    plan={'cases':[],'schedules':{},'sources':{}}
    full,deck,ready=X.make_full(plan,[],root,set())
    return root,plan,full,deck,ready

def test_actual_game_fixtures_qualified(prepared):
    root,plan,full,deck,ready=prepared
    assert ready and len(full['freshCases'])==4
    assert len({c['seed'] for c in full['freshCases']})==4
    assert len({c['stateHash'] for c in full['freshCases']})==4
    assert {c['role'] for c in full['freshCases']}=={'industry','civic','military','ruler'}
    for c in full['freshCases']:
        assert c['initialCapitals']==1 and c['preservingActions']>0
        assert bool(c['lossActions'])==(c['split']=='fresh_crisis')
        assert c['preservingActions']+c['lossActions']==len(c['keys'])
        rows=[r for r in deck if r['group']=='strategic:'+c['id'] and r['mode']=='original']
        assert [r['key'] for r in rows]==c['keys']
        assert sum(r['minCapitals']<1 for r in rows)==c['lossActions']
    assert full['newCallsUpperBound']==2*len({r['prompt'] for r in deck})<=400

def test_resume_is_exact(prepared):
    root,plan,full,deck,ready=prepared
    f,d,r=X.make_full(plan,[],root,set())
    assert (f,d,r)==(full,deck,ready)

def test_no_gpu_qualification_for_uninformative_crisis(tmp_path):
    x=X.generate(62026001,'crisis',0,tmp_path)
    assert not X.qualify(x)[0]
    y=X.generate(62026003,'crisis',2,tmp_path)
    assert X.qualify(y)[0]
    for c in y['view']['candidates']:c['truth']['responsive']['metrics']['minCapitals']=0
    assert not X.qualify(y)[0]

def test_no_action_pruning_when_budget_too_small(monkeypatch,tmp_path):
    monkeypatch.setattr(X,'CAP',2)
    f,d,r=X.make_full({'cases':[],'schedules':{},'sources':{}},[],tmp_path,set())
    assert not r and not d and not f['freshCases']
    assert f['newCallsUpperBound']==0
    assert any(c.get('rejected')=='complete case exceeds budget' for c in f['cpuAttempts'])

def test_sealed_prior_prompts_not_reused_as_fresh(prepared,tmp_path):
    _,_,full,deck,_=prepared
    plan={'cases':[],'schedules':{},'sources':{}}
    f,d,r=X.make_full(plan,deck,tmp_path,{row['prompt'] for row in deck})
    assert any(c.get('rejected')=='previous prompt overlap' for c in f['cpuAttempts'])
    assert not {row['prompt'] for row in d[len(deck):]}&{row['prompt'] for row in deck}

def test_frozen_coordinator_verification():
    c={'fitGroups':['a'],'excludedDuplicateDecisionInputGroups':[],'fitCapitalLossOpportunities':1,'riskPenalty':1.,'regularization':.1,'trainingOnly':True,'utilityCoefficients':[.1,.2],'riskCoefficients':[.3,.4],'fitRiskRate':.5}
    X.verify_coordinator(copy.deepcopy(c),c)
    with pytest.raises(ValueError,match='FROZEN_COORDINATOR_DRIFT'):X.verify_coordinator(dict(c,riskCoefficients=[.1,.4]),c)

def test_fresh_labels_do_not_enter_fits(tmp_path,prepared):
    cases,old,views=make_fixture(tmp_path);deck,sc=X.Q.make_deck(cases,old,views)
    deck=[r for r in deck if r['mode'] in X.V.KEEP]
    for row in deck:
        if row['split']=='regression':row['minCapitals']=int(row['key'].startswith('wait:'))
    n=len(deck);rng=np.random.default_rng(21);features={m:rng.normal(size=(n,4,6)).astype(np.float32) for m in ('base','lora')};native=rng.normal(size=n);sr={'representations':{m:{'selectedByDev':'layer9_final'} for m in features}};plan={'schedules':sc};prior=X.J.evaluate(plan,deck,features,native,sr)
    _,_,fresh,rows,_=prepared
    plan2={'schedules':{**sc,**fresh['schedules']}};both=deck+rows
    f={m:np.concatenate((z,rng.normal(size=(len(rows),4,6)).astype(np.float32))) for m,z in features.items()};p=np.concatenate((native,rng.normal(size=len(rows))))
    r=X.evaluate(plan2,both,f,p,sr,prior)
    assert r['coordinatorReproduced'] and len(r['arms'])==7
    assert all(a['fresh_crisis']['capitalLossOpportunities']==2 for a in r['arms'].values())
    mutated=deck+[dict(row,truth=-row['truth'],target=row['target']+100,minCapitals=99) for row in rows]
    s=X.evaluate(plan2,mutated,f,p,sr,prior)
    assert r['coordinator']==s['coordinator']
    for a,b in zip(r['decisions'],s['decisions']):
        assert a['predictedLossRisk']==b['predictedLossRisk']
        assert {k:v for k,v in a['selected'].items() if not k.startswith('control/')}=={k:v for k,v in b['selected'].items() if not k.startswith('control/')}
