import copy
import numpy as np
import pytest
from tools import nanojev_sc08b_gs04b3d as D
from test_sc08b_gs04b3c import real_case
from test_sc08b_gs04b3a import real_round

@pytest.fixture(scope='module')
def case(real_case):
    q,p,d,t=real_case;c=D.C.build(q,p,d,t);return D.make_case(c,t,q['request']['capitalIDs'],0),p

def test_matched_arithmetic():
    x=np.ones((2,2,4,7));x[1,:,:,2]=0
    p,s=D.arithmetic(x,[[10,20],[30,40]])
    assert s['utility'].tolist()==[15,35];assert s['geometric'].tolist()==[100,0];assert s['bottleneck'].tolist()==[100,0];assert s['additive'].tolist()==[100,86]
    r=D.comparisons(p,0);assert r['geometric-pairwise'].tolist()==[.5,0];assert r['bottleneck-probability'].tolist()==[.5,0];assert r['additive-trajectory'].tolist()==[.5,0]

def test_minimax_uses_all_hypotheses_and_ticks():
    x=np.ones((2,2,4,7));x[1,1,1]=0
    _,s=D.arithmetic(x,[[0,0],[0,0]]);assert s['additive'][0]==s['additive'][1]==100;assert s['minimax'].tolist()==[100,50];assert s['trajectory'].tolist()==[100,87.5]

def test_real_law_full_deck(case):
    c,p=case;n=len(c['keys']);assert c['forecastFaculties'].shape==(n,2,4,7);assert np.min(c['forecastFaculties'])>=0 and np.max(c['forecastFaculties'])<=1;rows=D.prompt_rows(c);assert all([r[0] for r in v]==list(range(n)) for v in rows.values());assert all(len(v)==n for v in D.cpu_scores(c).values())
    assert len({r[2] for v in rows.values() for r in v})<=4*n

def test_truth_never_enters_prompts_or_nonprivileged_scores(case):
    c,_=case;z=copy.deepcopy(c);z['exactFaculties'][:]=0;z['exactPanels']={};z['exact']={k:np.arange(len(c['keys'])) for k in D.OBJECTIVES};z['probeTruth']={}
    assert D.prompt_rows(c)==D.prompt_rows(z)
    for k,v in D.cpu_scores(c).items():
        if not k.startswith('privileged-'):np.testing.assert_array_equal(v,D.cpu_scores(z)[k])
    for mode in ('AB','math','math+utility','AB+math','AB+math+utility'):np.testing.assert_array_equal(D.inputs(c,None,mode),D.inputs(z,None,mode))

def test_adapter_and_capture(case):
    c,_=case;n=len(c['keys']);old=[[i,m,'old'] for m in D.MODES for i in range(n) if m!='pairwise' or i!=c['reference']];d={'prompts':old,'anchor':c['reference']};rows=D.prompt_rows(c);a=D.adapter(c,d,rows);assert [(i,m) for i,m,_ in a]==[(i,m) for i,m,_ in old]
    class Fake:
        def __init__(self):self.calls=0;self.seen=set()
        def cost(self,rows):return len({r[2] for r in rows}-self.seen)
        def score(self,view,policy,rows,anchor):
            self.calls+=self.cost(rows);self.seen.update(r[2] for r in rows);w=np.arange(n,dtype=float);b=w[::-1];return D.R.blend(w,b),{'wide':w,'B':b},None,[]
    cap=Fake();g=D.capture(c,{},d,cap);assert set(g['scores'])==set((*D.PROBES,'LoRA-combined'));assert 0<g['modelCalls']<=4*n;assert len(D.gpu_scores(c,g['scores']))==26
    with pytest.raises(ValueError,match='AB_MODE_COVERAGE_DRIFT'):D.adapter(c,{'prompts':old[1:]},rows)

def test_crossfit_and_ablation(case):
    c,p=case;z=copy.deepcopy(c);z['id']='other';z['seed']=c['seed']+1;g={k:c['probeReference'][k].tolist() for k in D.PROBES};g['LoRA-combined']=g[D.PROBES[0]];gpu={c['id']:g,z['id']:g};r=D.assess([c,z],[p,p],gpu);assert r['folds'][str(c['seed'])]['fitSeeds']==[z['seed']];assert r['decisionResults']['AB']['positions']==2;assert 'learned-full-joint' in r['decisionResults'];assert 'learned-AB+math-joint' in r['decisionResults'];assert r['decisionResults']['AB']['meanSuffixDeltaFromAB']['capitalPopulation']==0
    assert all(r['representationDiagnostics'][c['id']][k]['WideVsIdenticalForecast']['pairAccuracy'] in (1.,None) for k in D.PROBES)
    for k in D.OBJECTIVES:assert 'AB+math+neural-'+k in r['decisionResults']
    z['exact']['utility']=-z['exact']['utility'];_,f=D.crossfit([c,z],gpu);assert f[str(z['seed'])]==r['folds'][str(z['seed'])]
