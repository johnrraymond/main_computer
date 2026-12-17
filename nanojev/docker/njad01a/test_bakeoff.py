from types import SimpleNamespace as NS
import numpy as np
import pytest
import host
import bakeoff as b
from test_njad01a import fake_tensor


def test_factor_math():
    rng=np.random.default_rng(4);h=12;m=8
    w=[rng.normal(0,.2,s).astype('f4') for s in [(m,h),(m,h),(h,m)]]
    x=rng.normal(size=(11,h)).astype('f4');bases=[b.basis(b.gram_of(b.oriented(a,i))) for i,a in enumerate(w)]
    f=[(b.oriented(a,i)@u,u.T) for i,(a,u) in enumerate(zip(w,bases))]
    np.testing.assert_allclose(b.factor_expert(x,f),b.expert_output(x,w),atol=2e-6)
    l,r,c=b.tangent_factors(w,x[0]);a,z=b.compact_svd(l,r)
    np.testing.assert_allclose(a@z,l@r,atol=1e-6)
    np.testing.assert_allclose(b.affine_eval(x[:1],l,r,c),b.expert_output(x[:1],w),atol=1e-6)
    step=1e-3;np.testing.assert_allclose((b.expert_output(x[:1]+step*x[1:2],w)-b.expert_output(x[:1],w))/step,x[1:2]@l@r,atol=2e-3)
    assert b.relerr(b.expert_output(x,w),np.zeros((len(x),h)))==1.


def test_storage():
    shapes=[(8,12),(8,12),(12,8)];n=256
    assert b.expert_cost(shapes,n,'native',None,None,123)==123
    assert b.expert_cost(shapes,n,'shared_spectral',4,'int4',123)<b.expert_cost(shapes,n,'independent_spectral',4,'int4',123)
    assert b.compact_bytes(10,17,'int4')==240
    assert b.compact_bytes(10,17,'fp16')==340


def test_full_bakeoff_fixture(tmp_path):
    rng=np.random.default_rng(123);h=12;v=80;m=8;n=64;d=8
    ts=[fake_tensor('token_embd.weight',rng.normal(0,.1,(v,h)).astype('f4')),fake_tensor('per_layer_token_embd.weight',rng.normal(0,.1,(n,d)).astype('f4'))]
    for i in range(3):
        for name,shape in [('gate',(4,m,h)),('up',(4,m,h)),('down',(4,h,m))]:
            ts.append(fake_tensor(f'blk.{i}.ffn_{name}_exps.weight',rng.normal(0,.1,shape).astype('f4')))
    primary=sum(t.n_bytes for t in ts)+100;report={'donor_primary_blob_bytes':primary,'donor_total_blob_bytes':primary+20}
    args=NS(calibration=24,holdout=12,ple_samples=16,seed=3,layers=None,basis_experts=2,test_experts=1,max_matrix_mib=1,bake_ranks=[2,4,8],activation_dir=None,fidelity_threshold=.99,residual_ridge=.001,target_gb=[7,6,5,4])
    b.sweep(NS(tensors=ts),NS(dequantize=lambda raw,q:raw),args,tmp_path,report,host)
    assert report['status']=='PASS_SAMPLED_COMPONENT_BAKEOFF_MEASURED'
    assert report['full_model_intelligence'] is None and report['full_model_intelligence_curve'] is None
    assert report['untouched_primary_bytes']+report['expert_total_bytes']+report['ple_total_bytes']==primary
    assert report['retained_auxiliary_blob_bytes']==20
    assert len(report['expert_records'])==3*len(list(b.precision_candidates(h,m,args.bake_ranks)))
    assert all(set(v['basis']).isdisjoint(v['evaluation']) for v in report['sampled_expert_ids'].values())
    assert set(report['calibration_token_ids']).isdisjoint(report['heldout_token_ids'])
    assert set(report['ple_calibration_rows']).isdisjoint(report['ple_holdout_rows'])
    ctrl={r['family']:r for r in report['expert_candidates'] if r['control_only']}
    assert ctrl['identity']['relative_rmse']==1 and ctrl['native']['relative_rmse']==0
    assert len(report['progressive_fusion_diagnostic'])==8
    assert all(p['full_model_status']=='UNMEASURED' for p in report['target_budgets'])
    for name in ['expert_samples.csv','expert_frontier.csv','ple_frontier.csv','budget_combinations.csv','target_budgets.csv','experts_frontier.svg','ple_frontier.svg','fusion_diagnostic.csv','budget_pareto.csv','budget_frontier.svg']:
        assert (tmp_path/name).stat().st_size>0


def test_external_capture(tmp_path):
    rng=np.random.default_rng(2);a=rng.normal(size=(3,4)).astype('f4');x=rng.normal(size=(2,4)).astype('f4')
    f=tmp_path/'layer_0_expert_1.npz';np.savez(f,calibration=a,holdout=x)
    r={};cal,test=b.contextual_inputs(NS(activation_dir=tmp_path),r,4,0,1,None,None,host)
    np.testing.assert_array_equal(a,cal);np.testing.assert_array_equal(x,test);assert r['activation_inputs'][0]['sha256']==host.file_sha256(f)
    np.savez(f,calibration=a,holdout=a[:2])
    with pytest.raises(ValueError,match='OVERLAP'):b.contextual_inputs(NS(activation_dir=tmp_path),{},4,0,1,None,None,host)
