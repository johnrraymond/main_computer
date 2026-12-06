import importlib.util
from pathlib import Path
import numpy as np
import pytest
# Avoid the main_computer/tools vs nanojev/tools pytest namespace collision.
FILE=Path(__file__).resolve().parents[1]/'tools'/'nanojev_gamer_v1_geometric_prediction_0144.py'
spec=importlib.util.spec_from_file_location('nanojev_0144_test_target',FILE)
G=importlib.util.module_from_spec(spec);spec.loader.exec_module(G)

def row(alpha,gain,qualified=True):
    keys=set(k for fs in G.FEATURES.values() for k in fs)
    return {'features':{k:float(alpha) for k in keys},'gain':gain,'qualified':qualified}

def windows():
    return [{'parent':n,'natural':'1.0','candidates':{'1.0':row(1,.001),'0.5':row(.5,.005 if n==290 else .0005),'1.5':row(1.5,0,False)}} for n in (100,110,290)]

def test_kernel_probe_diagonal():
    K=np.diag([1.,4.]);r=np.array([1.,1.]);q=r/np.linalg.norm(r);k=K@q;w=k-q*(q@k);v=w/np.linalg.norm(w);f=G.spectrum_features(r,k,K@v,q,v)
    assert np.exp(f['log_eigen_max'])==pytest.approx(4)
    assert np.exp(f['log_eigen_min'])==pytest.approx(1)
    assert np.exp(f['log_condition'])==pytest.approx(4)
    assert f['projection_gain']==pytest.approx(1)
    assert 0<f['alignment']<1

def test_rank_one_probe():
    r=np.array([1.,0.]);f=G.spectrum_features(r,2*r,None,r,None)
    assert f['log_condition']==0
    assert f['projection_gain']==pytest.approx(1)
    assert all(np.isfinite(v) for v in f.values())

def test_calibration_includes_failed_candidates_and_group_holdout():
    m=G.train(windows());assert m['rows']==9
    assert m['calibration_parents']==[100,110,290]
    assert m['known_positive_290_not_blind']
    assert all(len(v)==3 for v in m['retrospective_grouped_cv'].values())

def test_decisions_do_not_read_oracle_labels():
    w=windows()[0];m=G.train(windows())['models'];a=G.choose(m,w['candidates'],w['natural']);flipped={k:{**v,'gain':100-v['gain'],'qualified':not v['qualified']} for k,v in w['candidates'].items()};assert G.choose(m,flipped,w['natural'])==a

def test_tie_prefers_natural():
    w=windows()[0];models={m:{'keys':list(keys),'mean':[0]*len(keys),'scale':[1]*len(keys),'intercept':0.,'weights':[0]*len(keys)} for m,keys in G.FEATURES.items()};assert all(v['selected']=='1.0' for v in G.choose(models,w['candidates'],'1.0').values())

def test_lock_detects_mutation(tmp_path):
    p=tmp_path/'lock.json';G.lock(p,{'value':1});G.lock(p,{'value':1})
    with pytest.raises(RuntimeError,match='LOCK_DRIFT'):G.lock(p,{'value':2})

def fake_comparison(fail=False):
    counts={'choice':{'retained':6}};guard={'guard':{'kl':.01}}
    independent={k:{'choice_ids':['a'],'free_ids':[]} for k in ('math','preserve')}
    candidates={'1.0':{'gain':.002,'qualified':True,'second':{'end':.998,'counts':counts,'guard':guard},'probe_pairs':2,'forward_seconds':1,'probe_seconds':1,'second_pairs':5,'second_seconds':2,'independent':independent},'0.5':{'gain':0 if fail else .02,'qualified':not fail,'second':None if fail else {'end':.98},'probe_pairs':2,'forward_seconds':1,'probe_seconds':1,'second_pairs':5,'second_seconds':2,'independent':None if fail else independent}}
    w={'parent':300,'natural':'1.0','oracle':'1.0' if fail else '0.5','parent_residual':1.,'first_pairs':5,'first_seconds':2.,'candidates':candidates,'rejected':{'2.0':{'forward_seconds':3}},'predictions':{m:{'selected':'0.5','predicted_gain':.02,'predicted_uplift':.018} for m in G.METHODS}}
    q={'trajectory':[{'common_residual':1-i*.001,'counts':counts,'kl':.01} for i in range(11)],'history':[{'step':300+i,'spent_pairs':5*i,'seconds':4*i} for i in range(1,11)],'derivative_pairs':50,'optimizer_seconds':40}
    return w,q

def test_actual_cost_including_rejected_candidate_and_probe():
    w,q=fake_comparison();r=G.comparison(w,q);s=r['methods']['spectrum'];c=r['methods']['curvature'];assert s['pairs_including_prediction']==14 and c['pairs_including_prediction']==10
    assert s['seconds_including_prediction']==11 and c['seconds_including_prediction']==9
    assert s['matched_pair_control']['step']==303 and c['matched_pair_control']['step']==302
    assert s['matched_time_control']['step']==303 and c['matched_time_control']['step']==303
    assert s['beats_pair_cost_control'] and s['beats_time_cost_control']
    assert r['oracle_all_pairs']==19
    assert G.summarize([r])['winner'] is not None

def test_failed_policy_is_not_qualified():
    w,q=fake_comparison(True);r=G.comparison(w,q);assert r['methods']['spectrum']['false_positive'];assert not r['methods']['spectrum']['beats_pair_cost_control'];assert G.summarize([r])['winner'] is None

def test_unmatched_cost_not_promoted():
    w,q=fake_comparison();w['first_seconds']=100;r=G.comparison(w,q);assert r['methods']['spectrum']['matched_time_control'] is None;assert G.summarize([r])['winner'] is None

def test_natural_replay_drift_blocks():
    w,q=fake_comparison();q['trajectory'][2]['common_residual']=.8
    with pytest.raises(RuntimeError,match='NATURAL_REPLAY_DRIFT'):G.comparison(w,q)

def test_deck_and_window_identity():
    d=G.deck();assert len(d)==24==len({x['id'] for x in d});assert len(G.HISTORY)==20 and G.HISTORY[-1]==290;assert len(G.PROSPECTIVE)==10 and G.PROSPECTIVE[0]==300

def test_real_matrix_free_inherited_probe():
    import torch
    _,H,_=G.inherited()
    model=torch.nn.Linear(2,2,bias=False,dtype=torch.float32)
    with torch.no_grad():model.weight.copy_(torch.tensor([[2.,.1],[.2,1.]]))
    x=torch.tensor([[1.,2.],[2.,-1.]])
    op=H.L.Operator(model,[lambda call:call(x).flatten()]);live=G.Live.__new__(G.Live);live.op=op;live.O=H.O;live.H=H
    r=torch.tensor([1.,2.,3.,4.],dtype=torch.float64);f,cost=live.probe(r)
    assert 1<=cost['jvp']==cost['vjp']<=2
    assert f['alignment']>0 and all(np.isfinite(v) for v in f.values())
