from fractions import Fraction as Q
from types import SimpleNamespace
import pytest
from tools import nanojev_sc21_campaign as C
from tools import nanojev_sc19e_bias_math as M


def test_reference_selection_and_individual_exchange():
    a=M.constant([100,800,100,100,100,100,200]);b=M.constant([100,200,100,100,100,100,800])
    p={'words':[]};v={0:a,1:b};s=[1.,0.]
    for w,expected in [([1,5,1,1,1,1,1],0),([1,1,1,1,1,1,5],1),([1]*7,0)]:
        win,_=C.choose([0,1],0,v,M.shard(w),p,'preference',s)
        assert win==expected
    assert C.selected_scores(s,[0,1],1)==[1.,2.]


def test_reversal_and_abstention():
    x=M.constant([100]*7);y=M.constant([200]*7);b=M.shard([1]*7)
    for vals,expected in [([1,-1],1),([-1,1],-1),([1,1],0),([0,1],0)]:
        z=iter(vals);r=C.pair(0,1,x,y,b,{},'preference',lambda p,q:{'raw':next(z)})
        assert r['vote']==expected and r['expected']==-1


def test_tournament_cycles_and_pair_coverage():
    rows=[dict(a=0,b=1,vote=1),dict(a=0,b=2,vote=-1),dict(a=1,b=2,vote=1)]
    win,r=C.tournament([0,1,2],1,rows,[.5,.7,.1]);assert win==1 and r['cycles']==1
    with pytest.raises(ValueError):C.tournament([0,1,2],1,rows[:-1],[.5,.7,.1])


def test_replacement_and_swapped_identity():
    p,r=C.profile_set(43)
    assert all(a['affixId']!=b['affixId'] and a['biasShard']==b['biasShard'] for a,b in zip(p,r))
    assert C.condition('wide-swapped',p,r,0)==(p[0],p[1]['biasShard'],1)
    assert C.condition('wide-replaced',p,r,0)==(r[0],p[0]['biasShard'],0)


def test_trajectory_reference():
    x=[[0,1,2,3],[4,5,6,7]];y=[[0,0,0,0],[9,9,9,9]]
    assert C.trajectory_fraction(x,y)==Q(7,16)
    assert C.trajectory_fraction(y,x)==1-Q(7,16)
    assert C.trajectory_fraction(x,x)==Q(1,2)


def test_security_and_forced():
    with pytest.raises(ValueError):C.frontier(dict(scores=[1,0],eligibleFinalists=[0],securityEligible=[1]),[])
    assert C.frontier(dict(scores=[0]),[])==([0],0,{})
    with pytest.raises(ValueError):C.selected_scores([0.,-1.],[0],1)


def test_missing_head_no_fallback(tmp_path):
    with pytest.raises(SystemExit):C.main(['--root',str(tmp_path/'a'),'--arms','math','reference','wide'])
    assert not (tmp_path/'a').exists()


def test_historical_ridge_factoring_parity():
    import numpy as np
    from tools import sc21_lora_trajectory as L
    from tools.nanojev_sc08b_gs03p import fit_scalar
    rng=np.random.default_rng(321);x=rng.normal(size=(18,12));y=rng.normal(size=18);groups=[[0,2,4],[1,5,8],[3,9,11]]
    assert np.allclose(L.predict(x,L.fit_parameters(x,y,groups)),fit_scalar(x,y,groups),rtol=1e-10,atol=1e-10)


def test_historical_specialist_reference_selection():
    d={'view':{'weights':[1,1,1,1,1],'horizon':4},'candidates':{}}
    for i,v in enumerate([50,75,25]):d['candidates'][str(i)]={'forecasts':{k:[{'vector':[v]*5} for _ in range(2)] for k in ('one','responsive')}}
    winner,rec=C.specialist_choose([1,2],2,[0.,0.,1.],d)
    assert winner==1 and rec['exactWinner']==1 and [x['reference'] for x in rec['rows']]==[1.,0.]
    class Fixture:
        def historical(self,prompt):return {'raw':0. if '75' in prompt else 1.}
    winner,rec=C.specialist_choose([1,2],2,[0.,0.,1.],d,Fixture())
    assert winner==2 and rec['exactWinner']==1


def test_neural_score_is_ordinal_not_additive_and_no_truth_leak():
    x=M.constant([0]*7);y=M.constant([1000]*7);b=M.shard([1]*7);vals=iter([.001,-.001]);prompts=[]
    def fixture(person,prompt):
        prompts.append(prompt);return {'raw':next(vals)}
    w,detail=C.choose([0,1],1,{0:x,1:y},b,{},'preference',[-100.,100.],fixture)
    assert w==0 and detail['referenceCorrect']==0 and C.selected_scores([-100.,100.],[0,1],w)==[101.,100.]
    assert all('expected' not in p for p in prompts)


def test_matched_reference_reports():
    fields=('population','territory','fleet','effectiveCapacity','credits','inventory','legitimacy','unrest')
    def r(policy,k):return dict(scenario='directed',seed=1,policy=policy,final={f:k for f in fields},capitalLossCheckpoints=0,continuousCapital=True)
    assert C.matched_comparisons([r('math',1),r('reference',2),r('wide',3)])[0]['delta']['fleet']==1
