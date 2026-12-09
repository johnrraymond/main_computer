"""Run 1 CPU acceptance: actual PyTorch head training, real game projections, injected activations."""
import copy
from fractions import Fraction
from types import SimpleNamespace
import numpy as np
import pytest
from tools import nanojev_sc08b_gs03a as A
from tools import nanojev_sc08b_gs03 as D
from tools import nanojev_ai15 as AI
from tools import nanojev_qwen_c0_compressive_train as C


def test_new_deck_and_reversals():
    rows=A.synthetic(11,(3,2,2));audit=A.deck_audit(rows)
    assert rows==A.synthetic(11,(3,2,2)) and set(audit['counts'])==set(A.SPLITS)
    assert audit['trainPromptOverlap']['exam']==0
    for sp in A.SPLITS:
        for j in A.groups(rows,sp).values():
            for i in j:
                r=rows[i];assert float(Fraction(r['exact']))==r['target']
                if 'reverseOf' in r:
                    v=next(rows[k] for k in j if rows[k]['case']==r['reverseOf']);assert Fraction(v['exact'])==-Fraction(r['exact'])
    ii=A.indices(rows,'exam');m=A.metrics(rows,ii,np.array([rows[i]['target'] for i in ii]));assert m['balancedSign']==1 and m['pairAccuracy']==1 and m['normalizedMAE']==0
    assert all(v['bothSigns']==1 and v['meanAntisymmetryError']==0 for v in m['reversal'].values())


def test_leakage_rejected():
    rows=A.synthetic(12,(2,1,1));dup=copy.deepcopy(rows[0]);dup['split']='exam'
    with pytest.raises(ValueError,match='GROUP_LEAKAGE'):A.deck_audit(rows+[dup])
    dup['group']='different'
    with pytest.raises(ValueError,match='MATH_EXAM_PROMPT_LEAKAGE'):A.deck_audit(rows+[dup])


def test_fresh_games_and_ai15_scalar():
    rows=A.synthetic(4,(1,1,1));ai,ex=A.fresh_ai15(rows,4);assert ai and ex['symbolic_scale']>0
    games=A.fresh_games(rows+ai,4);assert len(games)==876 and len({r['family'] for r in games})==146
    assert all(len(A.groups(games,s))==146 for s in A.SPLITS);assert A.deck_audit(rows+ai+games)['trainPromptOverlap']['exam']==0


def test_strategy_real_game(tmp_path):
    fix=D.B.read(D.H.FIX/'grand_strategy_fixture.json');s=D.G.rpc({'op':'start','seed':20261207,'fixture':fix,'scenario':'threat'},tmp_path)['state'];v=D.rpc(s,0,4,tmp_path)
    item={'position':{'id':'probe','role':'ruler','run':'probe-world'},'view':v};rows=A.strategy_rows(item,'exam');assert len(rows)==len(v['candidates']);assert [r['case'] for r in rows]==[c['key'] for c in v['candidates']]
    item2=copy.deepcopy(item);item2['view']['candidates'][0]['truth']['responsive']['metrics']['minCapitals']=99
    other=A.strategy_rows(item2,'exam');assert rows[0]['prompt']==other[0]['prompt'] and rows[0]['metrics']!=other[0]['metrics']
    scores=np.array([r['target'] for r in rows]);m=A.metrics(rows,np.arange(len(rows)),scores);assert m['strategicSummary']['positions']==1
    item2['view']['candidates'][0]['forecasts']['responsive'][0]=None
    with pytest.raises(ValueError,match='UNAVAILABLE_PROJECTION'):A.strategy_rows(item2,'exam')


def training_rows():
    rows=A.synthetic(2,(3,2,2));rows += [dict(r,split='regression',group='r:'+r['group']) for r in rows if r['split']=='exam']
    for split in ('train','dev','exam','regression'):
        for j in range(3):rows.append(A.row(split,'strategic:ruler','world:'+split,f'strategic {split} {j}',j,source='authoritative_counterfactual',case=str(j),truth=float(j),metrics={m:j for m in A.METRICS},world='world:'+split))
    rng=np.random.default_rng(1);x=rng.normal(size=(len(rows),8)).astype(np.float32);return rows,x

@pytest.mark.parametrize('kind',['wide','continued','revised','separate','pairwise','joint','outcome','consequences'])
def test_gradient_training_resume(tmp_path,kind):
    import torch
    torch.set_num_threads(1);rows,x=training_rows();initial=C.make_network(torch,x.shape[1],C.VARIANTS['wide']).state_dict() if kind=='continued' else None
    before={k:v.clone() for k,v in initial.items()} if initial is not None else None
    plan={'seed':4,'steps':3,'batch_groups':4};report=A.train_arm(torch,C,x,rows,kind,initial,tmp_path,plan,'cpu');assert len(report['history'])==2 and report['history'][-1]['step']==3
    st=torch.load(tmp_path/'latest.pt',weights_only=True);assert st['step']==3 and len(st['opt']['state'])>0
    assert set(report['splits'])=={'exam','regression'} and A.sha(tmp_path/'best.pt')==report['sha256']
    old=copy.deepcopy(st['history']);again=A.train_arm(torch,C,x,rows,kind,initial,tmp_path,plan,'cpu');assert again['history']==old and again['splits']==report['splits']
    if before is not None:assert all(torch.equal(initial[k],v) for k,v in before.items())
    with pytest.raises(ValueError,match='TRAIN_RESUME_DRIFT'):A.train_arm(torch,C,x,rows,kind,initial,tmp_path,{**plan,'seed':5},'cpu')


def test_ridge_and_geometric():
    import torch
    torch.set_num_threads(1);rows,x=training_rows();tr=A.indices(rows,'train');y=np.array([r['target'] for r in rows]);p,c=A.ridge(torch,x,y,tr,'cpu');assert p.shape==y.shape and np.isfinite(p).all();p,c=A.geometric(x,y,tr);assert p.shape==y.shape and np.isfinite(p).all()


def test_activation_extraction_empty_conditioning():
    import torch
    class Model:
        def __call__(self,**kw):
            assert kw['input_ids'].tolist()==[[1,2,3]] and kw['use_cache'] is False
            return SimpleNamespace(hidden_states=tuple(torch.arange(12,dtype=torch.float32).reshape(1,3,4)+i for i in range(29)))
    def ids(tok,prompt,body,side,**kw):assert body==[] and side==0 and kw['special'];return [1,2,3]
    x,h=A.capture_features(torch,Model(),None,'question','cpu',1024,ids);assert x.shape==(4,4) and h==A.digest([1,2,3]);assert np.array_equal(x[0],[36,37,38,39]) and np.array_equal(x[3],[13,14,15,16])
