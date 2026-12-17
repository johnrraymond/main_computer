import csv
from types import SimpleNamespace as NS
import numpy as np
import pytest
import host
import frontier
from test_njad01a import fake_tensor


def test_qwen_budget_plan():
    rows=frontier.plan(248320,2048,[512,512],36078191648,frontier.TARGETS)
    assert len(rows)==24
    for family in frontier.FAMILIES:
        subset=[r for r in rows if r['family']==family]
        assert [r['target_ratio'] for r in subset]==list(frontier.TARGETS)
        assert subset[0]['rank']==subset[1]['rank']==2048
        assert subset[-1]['rank']<300
        for r in subset:
            assert r['restricted_payload_bytes']<=r['target_bytes']
            if r['rank']<2048: assert frontier.payload_bytes(248320,r['rank']+1,[512,512],family)>r['target_bytes']
            assert r['full_model_quality'] is None


def test_frontier(tmp_path):
    rng=np.random.default_rng(123);h=12;v=90;m=16
    ts=[fake_tensor('token_embd.weight',rng.normal(0,.1,(v,h)).astype('f4')),fake_tensor('output.weight',rng.normal(0,.1,(v,h)).astype('f4'))]
    for i in range(2):
        for name,shape in [('gate',(2,m,h)),('up',(2,m,h)),('down',(2,h,m))]:
            ts.append(fake_tensor(f'blk.{i}.ffn_{name}_exps.weight',rng.normal(0,.1,shape).astype('f4')))
    args=NS(calibration=36,holdout=12,max_matrix_mib=1,layers=None,expert=1,seed=1,chunk=7,target_ratios=[6,8,12,16,24,32,48,64],residual_ridge=1e-3)
    report={'donor_primary_blob_bytes':40000}
    frontier.sweep(NS(tensors=ts),NS(dequantize=lambda raw,q:raw),args,tmp_path,report,host)
    assert report['status']=='PASS_RESTRICTED_FRONTIER_MEASURED'
    assert len(report['candidate_budgets'])==27
    assert report['full_model_intelligence_curve'] is None
    assert set(report['calibration_token_ids']).isdisjoint(report['heldout_token_ids'])
    controls=[r for r in report['candidate_budgets'] if r['budget_status']=='FULL_WIDTH_CONTROL']
    hybrid=next(r for r in controls if r['family']=='projected_nonlinear')
    assert hybrid['heldout_hidden_rmse']<1e-6
    assert hybrid['heldout_restricted_top1_agreement']==1
    assert report['unique_evaluations']<27
    assert len(list(csv.DictReader((tmp_path/'frontier.csv').open())))==27
    assert 'NOT full-model intelligence' in (tmp_path/'frontier_agreement.svg').read_text()
    assert (tmp_path/'frontier_error.svg').exists()
    args.calibration=12
    with pytest.raises(ValueError,match='CALIBRATION_GT_HIDDEN'): frontier.sweep(NS(tensors=ts),NS(dequantize=lambda raw,q:raw),args,tmp_path,report,host)


def test_residual_fit():
    rng=np.random.default_rng(9);z=rng.normal(size=(100,6)).astype('f4');A=rng.normal(size=(6,6)).astype('f4');b=rng.normal(size=6).astype('f4')
    f,c=frontier._fit_residual(z,z@A+b,np.eye(6,dtype='f4'),1e-6)
    np.testing.assert_allclose(z@f+c,z@A+b,atol=2e-5)
