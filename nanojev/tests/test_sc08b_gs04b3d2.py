import copy
import numpy as np
import pytest
from tools import strategic_composition as S
from tools import strategic_composition_transfer as T
from tools import nanojev_sc08b_gs04b3d2 as D2

@pytest.mark.parametrize('n,h,t',[(1,1,1),(3,2,3),(7,2,4),(9,3,5),(17,4,6)])
def test_variable_dimensions_and_invariance(n,h,t):
    x=np.random.default_rng(22).uniform(0,1,(12,h,t,n));x[0]=0;x[1]=1;u=np.random.default_rng(1).normal(size=(12,h))
    z=S.panels(x)
    assert z['geometric'].shape==(12,h,t)
    assert np.all(z['geometric'][0]==0) and np.all(z['geometric'][1]==1000)
    assert np.all(z['bottleneck'][0]==0) and np.all(z['bottleneck'][1]==1000)
    assert all(S.invariance(x,u).values())


def test_coverage_units_and_invalid():
    np.testing.assert_allclose(S.coverage([0,4,4,8],[0,8,4,4]),[1,.5,1,1])
    with pytest.raises(ValueError,match='INVALID_REQUIREMENTS'):S.coverage([-1],[1])
    with pytest.raises(ValueError,match='INVALID_FACULTY_TENSOR'):S.panels(np.ones((1,2,3,4))*1.01)
    with pytest.raises(ValueError,match='INVALID_UTILITY_SHAPE'):S.features(np.ones((1,2,3,4)),[1])


def test_zero_collapse_and_monotonicity():
    x=np.zeros((4,2,4,7));x[1,...,2]=.5;x[2,...,2]=.8;x[3,...,1:]=1
    v=S.panels(x)
    for k in ('geometric','bottleneck'):assert np.all(np.diff(v[k][:,0,0])>0)


def mock(seed,tag,neural=True):
    c=T.fixture('inventory',seed,5);c['id']=f'{seed}-{tag}';c['world']=tag;c['keys']=list(map(str,range(12)));rng=np.random.default_rng(seed+len(tag));c['scores']['AB']=rng.normal(size=12)
    if neural:c['scores'].update(Wide=rng.normal(size=12),LoRA=rng.normal(size=12))
    c['invariance']=S.invariance(c['faculties'],c['utility']);return c


def test_heldout_label_isolation_and_dimension_independent_fit():
    cs=[mock(s,k) for s in (1,2) for k in ('a','b')];a,f=D2.crossfit(cs,D2.MATCHED_MODES);z=copy.deepcopy(cs)
    for c in z:
        if c['seed']==1:c['labels']['utility']*=-1;c['labels']['sustainability']*=-1
    b,g=D2.crossfit(z,D2.MATCHED_MODES)
    assert f['1']==g['1'] and f['1']['fitSeeds']==[2]
    for c in cs[:2]:
        for k in a[c['id']]:np.testing.assert_array_equal(a[c['id']][k],b[c['id']][k])
    assert D2.composition_checks(cs[0],S.train(cs[2:],D2.MATCHED_MODES))
    assert S.matrix(T.fixture('inventory',1,3)['scores'],'math').shape[1]==S.matrix(T.fixture('service',2,9)['scores'],'math').shape[1]==5


def test_neural_shuffle_preserves_math_and_joint_alignment(monkeypatch):
    c=mock(4,'c');coef=S.train([c],D2.MATCHED_MODES);original=D2.score_case(c,coef);rows=D2.shuffled_scores(c,coef)
    assert len(rows)==32 and all(set(r)==set(rows[0]) for r in rows)
    assert all('learned-math-utility' not in r and 'AB' not in r for r in rows)
    assert any(not np.allclose(r['math+Wide-geometric'],original['math+Wide-geometric']) for r in rows)
    calls=[];old=D2.score_case
    def observed(case,weights):
        for k in (*S.MATH,'AB'):np.testing.assert_array_equal(case['scores'][k],c['scores'][k])
        assert sorted(zip(case['scores']['Wide'],case['scores']['LoRA']))==sorted(zip(c['scores']['Wide'],c['scores']['LoRA']))
        calls.append(1);return old(case,weights)
    monkeypatch.setattr(D2,'score_case',observed);D2.shuffled_scores(c,coef);assert len(calls)==32


def test_transfer_frozen_coefficients_and_different_dynamics():
    cs=[mock(s,'c',False) for s in (1,2)];coefs=S.train(cs,D2.MATH_MODES);before={k:v.copy() for k,v in coefs.items()};r=T.run(coefs)
    assert r['positions']==36 and r['legalCandidates']==432 and r['allInvariancePass'] and not r['neuralTransferTested'] and not r['fitOnTransfer']
    assert set(r['domains'])=={'inventory','service'} and set(r['byDimension'])=={'3','5','9'}
    for k in before:np.testing.assert_array_equal(before[k],coefs[k])
    assert not np.allclose(T.fixture('inventory',1,3)['labels']['utility'],T.fixture('service',1,3)['labels']['utility'])
    for row in r['decisions']:assert all(v['utilityRegret']>=-1e-10 and v['coverageRegret']>=-1e-10 for v in row['arms'].values())


def test_archive_adapter_shape_and_truth_separation():
    from tools import nanojev_sc08b_gs04b3d1 as E
    x=np.random.default_rng(10).uniform(0,1,(8,2,4,7));e=x[:,:1].copy();u=np.linspace(-3,3,8);p=E.repaired_panels(x);j=dict(id='test',seed=1,world='w',keys=list(map(str,range(8))),AB=u[::-1],forecastFaculties=x,exactFaculties=e,forecast={'utility':u,**{k:v.mean((1,2))*.1 for k,v in p.items()}},exact={'utility':u})
    capture={'id':'test','keys':j['keys'],'scores':{'geometric-scalar':u,'LoRA-combined':u[::-1]}}
    a=D2.make_generic(j,capture);z=copy.deepcopy(j);z['exactFaculties'][:]=0;z['exact']['utility']=-u;b=D2.make_generic(z,capture)
    for k,v in a['scores'].items():np.testing.assert_array_equal(v,b['scores'][k])
    assert not np.array_equal(a['labels']['sustainability'],b['labels']['sustainability'])
    z=copy.deepcopy(j);z['forecast']['geometric']+=1
    with pytest.raises(ValueError,match='GENERIC_REFERENCE_DRIFT'):D2.make_generic(z,capture)


def test_real_exported_law_adapter():
    # Use the actual exported game's read-only trace bridge, not mock game dynamics.
    import subprocess,json
    from tools import nanojev_sc08b_gs04b3d1 as E
    script=r'''const L=require('../../game_projects/webgl-demo/tools/gameplay-prototype/campaign/galaxy/laboratory/lab.js');let s=L.start(62027011);s.systems.length=18;s.actors.length=18;s.polities.length=3;s.links=s.links.filter(l=>l.a<18&&l.b<18);s.systems[5].stock.food=0;L.seal(s);L.invariants(s);for(let a=0;a<5;a++){L.execute(s,a,L.actions(s,a)[0]);L.invariants(s);}let keys=L.actions(s,5).map(L.key);console.log(JSON.stringify({state:s,keys,capitalIDs:[5]}));'''
    q=json.loads(subprocess.check_output(['node','-e',script],cwd=E.C.JS.parent,text=True));trace=E.C.invoke(q['state'],5,q['keys'],q['capitalIDs']);n=len(q['keys']);x=np.asarray([[E.D.faculties(h,q['capitalIDs']) for h in z['forecast']] for z in trace['candidates']]);e=np.asarray([[E.D.faculties(z['truth'],q['capitalIDs'])] for z in trace['candidates']]);p=E.repaired_panels(x);u=np.array([[h['trace'][-1]['utility'] for h in z['forecast']] for z in trace['candidates']]).mean(1);eu=np.array([z['truth']['trace'][-1]['utility'] for z in trace['candidates']]);j=dict(id='law',seed=1,world='law',keys=q['keys'],AB=np.arange(n),forecastFaculties=x,exactFaculties=e,forecast={'utility':u,**{k:v.mean((1,2))*.1 for k,v in p.items()}},exact={'utility':eu})
    c=D2.make_generic(j);assert len(c['keys'])==n and all(c['invariance'].values());assert all(len(v)==n for v in S.fixed(c['scores']).values())


def test_complete_assessment_and_historical_controls():
    from tools import nanojev_sc08b_gs04b3c as C
    cases=[mock(s,k) for s in (1,2) for k in ('a','b')];evals={};old={}
    def evaluator(c):
        def evaluate(v,retain=True):
            i=int(np.argmax(v));u=c['labels']['utility'];p=c['labels']['sustainability'];delta={'capitalPopulation':float(p[i]-p[0]),'capitalFood':0.,'capitalEnergy':0.,'capitalFleet':0.,'fleet':0.,'territory':0.,'utility':float(u[i]-u[0])};suffix={k:v for k,v in delta.items() if k not in ('capitalFleet','utility')};suffix['capitalHeld']=0.
            r={'selected':c['keys'][i],'utilityRegret':float(u.max()-u[i]),'populationRegret':float(p.max()-p[i]),'deltaFromAB':delta,'avoidableCapitalLoss':False,'avoidableTerritoryLoss':False,'suffixDeltaFromAB':suffix}
            return r|{'scores':np.asarray(v).tolist()} if retain else r
        return evaluate
    for c in cases:
        k=c['id'];evals[k]=evaluator(c);old[k]={'AB':evals[k](c['scores']['AB'])}
    r=D2.assess(cases,evals,old,C.summarize,D2.MATCHED_MODES)
    assert r['allInvariancePass'] and r['decisionResults']['AB']==r['decisionResults']['archived-D1-AB']
    assert r['decisionResults']['learned-full-joint']['positions']==4
    assert r['shuffledNeuralResults']['learned-full-joint']['positions']==128
    assert len(r['shuffledNeuralDecisions'])==128
    assert all(v['fitPositions']==2 for v in r['folds'].values())
