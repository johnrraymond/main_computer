from types import SimpleNamespace as NS
import csv
import numpy as np
import pytest
import host
import high_fidelity as hf
from test_njad01a import fake_tensor


def test_precision_accounting():
    assert hf.encoded_bytes((2,65),'int6')==2*2*(48+4)
    assert hf.encoded_bytes((2,65),'int4')==2*2*(32+4)
    assert hf.encoded_bytes((2,65),'fp16')==260
    assert hf.encoded_bytes((2,65),'fp32')==520
    x=np.random.default_rng(12).normal(size=(3,65)).astype('f4');x[0]=0
    for p in hf.PRECISIONS:
        y=hf.roundtrip(x,p);assert y.shape==x.shape and np.isfinite(y).all()
        assert not y[0].any()
    np.testing.assert_array_equal(hf.roundtrip(x,'native'),x)
    assert np.max(abs(hf.roundtrip(x,'int8')-x))<.02


def test_factorization():
    x=np.random.default_rng(1).normal(size=(8,8)).astype('f4');l,r=hf.factorize(x)
    np.testing.assert_allclose(l@r,x,atol=2e-6)
    z=np.ones((2,8),dtype='f4');b=np.zeros(8,dtype='f4')
    np.testing.assert_allclose(hf.affine(z,x,b),z+(z@l)@r,atol=2e-6)


@pytest.mark.parametrize('tied',[False,True])
def test_sweep(tmp_path,tied):
    rng=np.random.default_rng(123);h=12;v=90;m=16
    ts=[fake_tensor('token_embd.weight',rng.normal(0,.1,(v,h)).astype('f4'))]
    if not tied: ts.append(fake_tensor('output.weight',rng.normal(0,.1,(v,h)).astype('f4')))
    for i in range(2):
        for name,shape in [('gate',(2,m,h)),('up',(2,m,h)),('down',(2,h,m))]:
            ts.append(fake_tensor(f'blk.{i}.ffn_{name}_exps.weight',rng.normal(0,.1,shape).astype('f4')))
    args=NS(calibration=36,holdout=12,max_matrix_mib=1,layers=None,expert=1,seed=1,chunk=7,target_gb=hf.TARGET_GB,fidelity_threshold=.99,factor_ranks=[3,6,12],residual_ridge=1e-3)
    report={'donor_primary_blob_bytes':40_000_000_000}
    hf.sweep(NS(tensors=ts),NS(dequantize=lambda raw,q:raw),args,tmp_path,report,host)
    assert report['status']=='PASS_RESTRICTED_HIGH_FIDELITY_MEASURED'
    assert report['native_table_bytes']==v*h*4*(1 if tied else 2)
    assert report['selected_expert_bytes']==2*3*h*m*4
    assert report['full_model_quality'] is None and not report['full_model_qualified']
    assert set(report['calibration_token_ids']).isdisjoint(report['heldout_token_ids'])
    rows=report['candidates'];assert len(rows)==19
    exact=rows[0];assert exact['heldout_restricted_top1_agreement']==1 and exact['equivalent_scope_compression']==1
    assert exact['heldout_restricted_logit_relative_rmse']==0
    assert all(r['rank']==h and r['full_model_intelligence_gate'] is None for r in rows)
    assert all(r['full_model_budget_status']=='UNMEASURED_FULL_MODEL' for r in report['target_budgets'])
    assert len(list(csv.DictReader((tmp_path/'target_budgets.csv').open())))==7
    assert 'NOT full-model intelligence' in (tmp_path/'frontier_agreement.svg').read_text()
    assert len(list(csv.DictReader((tmp_path/'frontier.csv').open())))==len(rows)
    assert report['fusion_max_abs_error']<1e-5


def test_budget_excludes_identity_and_failed():
    row=dict(candidate='identity',restricted_payload_bytes=1,restricted_fidelity_gate=True,control_only=True,improves_identity_hidden_rmse=False)
    bad=dict(row,candidate='failed',control_only=False,restricted_fidelity_gate=False,improves_identity_hidden_rmse=True)
    weak=dict(row,candidate='weak',control_only=False)
    good=dict(row,candidate='good',control_only=False,improves_identity_hidden_rmse=True,restricted_payload_bytes=100)
    b=hf.budgets(36_000_000_000,1000,[row,bad,weak,good],[4])[0]
    assert b['best_restricted_candidate']=='good' and b['full_model_quality'] is None
    assert b['remaining_budget_for_untested_components']==3_999_999_900
