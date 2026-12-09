import copy
import numpy as np
import pytest
from tools import nanojev_sc08b_gs04b3d1 as E
from test_sc08b_gs04b3c import real_case
from test_sc08b_gs04b3a import real_round


def synthetic(seed=1,tag='a',constant=False):
    n=8;x=np.ones((n,2,4,7))*.6;x[...,2]=0
    for i in range(n):x[i,:,:,3]=.1 if constant else i/10
    p,_=E.D.arithmetic(x,np.zeros((n,2)));r=E.repaired_panels(x);a=3
    refs=E.D.comparisons(p,a);new={**refs,**E.repaired_reference(r,a)}
    return dict(id=f'{seed}-{tag}',seed=seed,world=tag,keys=[f'order-{i}' for i in range(n)],reference=a,panels=p,repairPanels=r,forecastFaculties=x,originalReference=refs,probeReference=new)


def test_zero_collapse_repaired_monotone():
    x=np.zeros((3,2,4,7));x[1,...,1]=.5;x[2]=1
    old,_=E.D.arithmetic(x,np.zeros((3,2)));new=E.repaired_panels(x)
    for k in ('geometric','bottleneck'):
        assert np.all(old[k][:2]==0);assert new[k][0,0,0]==0<new[k][1,0,0]<new[k][2,0,0]==1000
    x[0,...,0]=.2;v=E.repaired_panels(x);assert all(v[k][0,0,0]>0 for k in v)


def test_noninformative_and_reference_only_rejected():
    assert not E.discrimination(np.zeros(10),0)['pass']
    assert not E.discrimination([1]+[0]*9,0)['pass']
    assert E.discrimination(np.arange(10),0)['pass']
    assert not E.preflight(synthetic(constant=True))['allPass']


def test_reference_exact_and_prompt_equivalence():
    c=synthetic();p=c['repairPanels'];a=c['reference'];refs=c['probeReference'];rows=E.prompt_rows(c)
    assert all([r[0] for r in v]==list(range(8)) for v in rows.values())
    for i in range(8):
        g=p['geometric'][i];b=p['bottleneck'][i]
        assert refs['geometric-scalar'][i]==sum(g.flatten())/8
        for name,v in [('geometric-pairwise',g),('bottleneck-probability',b)]:
            ref=p['geometric' if name=='geometric-pairwise' else 'bottleneck'][a]
            assert refs[name][i]==sum(1 if x>y else .5 if x==y else 0 for x,y in zip(v.flatten(),ref.flatten()))/8
    assert rows[E.TRAJECTORY]==E.D.prompt_rows(c)[E.TRAJECTORY]
    assert E.preflight(c)['terminalAnyZeroFraction']==1
    assert E.preflight(c)['oldTerminalGeometricZeroFraction']==1


def test_deterministic_balanced_selection_and_ceiling(monkeypatch):
    cs=[synthetic(seed,k) for seed in (1,2) for k in ('a','b','c')]+[synthetic(1,'bad',True)];ds=[E.preflight(c) for c in cs];old={'1-a','1-b','2-a','2-b'}
    assert all(d['allPass'] for d in ds[:-1]);ids,cost=E.select_jobs(cs,ds,old);assert set(ids)==old and cost<=E.MAX_CALLS
    assert E.select_jobs(cs,ds,old)==E.select_jobs(cs,ds,old)
    monkeypatch.setattr(E,'MAX_CALLS',1);assert E.select_jobs(cs,ds,old)==([],0)
    monkeypatch.setattr(E,'MAX_CALLS',884);ds=[d for d in ds if d['seed']==1];cs=[c for c in cs if c['seed']==1]
    with pytest.raises(ValueError,match='TWO_SEED_REQUIRED'):E.select_jobs(cs,ds,old)


def test_capture_gated_and_deduplicated():
    c=synthetic();n=len(c['keys']);d={'prompts':[[i,m,'old'] for m in E.D.MODES for i in range(n) if m!='pairwise' or i!=c['reference']],'anchor':c['reference']}
    class Fake:
        def __init__(self):self.calls=0;self.seen=set()
        def cost(self,rows):return len({r[2] for r in rows}-self.seen)
        def score(self,view,policy,rows,anchor):
            self.calls+=self.cost(rows);self.seen.update(r[2] for r in rows);w=np.arange(n,dtype=float);b=w[::-1];return E.R.blend(w,b),{'wide':w,'B':b},None,[]
    cap=Fake();z=E.capture(c,{},d,cap);assert z['modelCalls']==len(E.strings(c)) and set(z['scores'])==set((*E.PROBES,'LoRA-combined'))
    with pytest.raises(ValueError,match='NONINFORMATIVE_GPU_POSITION'):E.capture(synthetic(constant=True),{},d,cap)


def test_real_law_full_deck_and_unchanged_trajectory(real_case):
    q,p,d,t=real_case;c=E.C.build(q,p,d,t);j=E.make_case(c,t,q['request']['capitalIDs'],0);old=E.D.make_case(c,t,q['request']['capitalIDs'],0)
    assert j['keys']==old['keys'];assert E.prompt_rows(j)[E.TRAJECTORY]==E.D.prompt_rows(old)[E.TRAJECTORY]
    for k in ('utility','additive','trajectory','minimax'):np.testing.assert_array_equal(j['forecast'][k],old['forecast'][k])
    for k in ('geometric','bottleneck'):assert np.all((j['forecast'][k]>=0)&(j['forecast'][k]<=100))
    z=copy.deepcopy(j);z['exactFaculties'][:]=0;z['repairExactPanels']={};z['probeTruth']={};z['exact']={k:np.zeros(len(j['keys'])) for k in E.OBJECTIVES}
    assert E.prompt_rows(z)==E.prompt_rows(j) and E.preflight(z)==E.preflight(j)
    for k,v in E.D.cpu_scores(j).items():
        if not k.startswith('privileged-'):np.testing.assert_array_equal(v,E.D.cpu_scores(z)[k])
    assert len(E.preflight(j)['repaired'])==4


def test_crossfit_uses_only_other_seed(real_case):
    q,p,d,t=real_case;c=E.C.build(q,p,d,t);a=E.make_case(c,t,q['request']['capitalIDs'],0);b=copy.deepcopy(a);b['seed']+=1;b['id']='other'
    g={k:np.asarray(a['probeReference'][k]).tolist() for k in E.PROBES};g['LoRA-combined']=g['geometric-scalar'];gpu={a['id']:g,b['id']:g}
    r=E.D.assess([a,b],[p,p],gpu);assert r['folds'][str(a['seed'])]['fitSeeds']==[b['seed']];assert 'learned-full-joint' in r['decisionResults'];assert r['decisionResults']['AB']['positions']==2
    b['exact']['utility']*=-1;_,f=E.D.crossfit([a,b],gpu);assert f[str(b['seed'])]==r['folds'][str(b['seed'])]
