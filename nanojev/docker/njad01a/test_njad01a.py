from pathlib import Path
from types import SimpleNamespace as NS
import json
import numpy as np
import pytest
import host
from inference import Affine


def fake_tensor(name, data):
    return NS(name=name, data=data, shape=np.array(data.shape[::-1]), tensor_type=NS(name='F32'), n_elements=data.size,n_bytes=data.nbytes)


def test_tangent():
    rng=np.random.default_rng(42); h=8; m=12
    g,u,d=[rng.normal(0,.2,s) for s in [(m,h),(m,h),(h,m)]]
    ref=rng.normal(size=h); U=np.linalg.qr(rng.normal(size=(h,3)))[0]
    value,A=host.tangent(g,u,d,ref,U)
    np.testing.assert_allclose(value,host.nonlinear(ref,g,u,d))
    delta=1e-5
    fd=(host.nonlinear(ref+delta*U.T,g,u,d)-host.nonlinear(ref-delta*U.T,g,u,d))/(2*delta)
    np.testing.assert_allclose(A,fd@U,atol=1e-8)


def test_discover(monkeypatch,tmp_path):
    p=tmp_path/'first';q=tmp_path/'second'
    monkeypatch.setattr(host.subprocess,'check_output',lambda *a,**kw:f'FROM {p}\nFROM {q}\nTEMPLATE x\n')
    assert host.discover('test',None)==[p,q]
    assert host.discover('test',[str(q)])==[q]


def test_pilot(tmp_path):
    rng=np.random.default_rng(123);h=12;v=50;m=16
    ts=[fake_tensor('token_embd.weight',rng.normal(0,.1,(v,h)).astype('f4')),fake_tensor('output.weight',rng.normal(0,.1,(v,h)).astype('f4'))]
    for i in range(2):
        for name,shape in [('gate',(2,m,h)),('up',(2,m,h)),('down',(2,h,m))]:
            ts.append(fake_tensor(f'blk.{i}.ffn_{name}_exps.weight',rng.normal(0,.1,shape).astype('f4')))
    args=NS(rank=4,calibration=24,holdout=8,max_artifact_mib=1,max_matrix_mib=1,layers=None,expert=1,seed=1,chunk=7)
    gguf=NS(dequantize=lambda raw,q:raw)
    report={};host.pilot(NS(tensors=ts),gguf,args,tmp_path,report)
    assert report['status']=='PASS_RESTRICTED_AFFINE_PILOT' and not report['full_model_qualified']
    assert report['fusion_max_abs_error']<1e-5
    assert report['heldout_restricted_logit_rmse']>0
    assert 0<=report['heldout_restricted_top1_agreement']<=1
    assert set(report['calibration_token_ids']).isdisjoint(report['heldout_token_ids'])
    assert len(report['layers'])==2 and report['layers'][0]['expert']==1
    a=Affine(tmp_path/'affine.npz');assert a.logits(0).shape==(v,)
    with pytest.raises(ValueError): a.logits(-1)
    args.layers=[999]
    with pytest.raises(ValueError,match='REQUESTED_LAYERS'):host.pilot(NS(tensors=ts),gguf,args,tmp_path,{})


def test_real_gguf_fixture(tmp_path):
    gguf=pytest.importorskip('gguf')
    p=tmp_path/'tiny.gguf';w=gguf.GGUFWriter(str(p),'llama');w.add_name('NJAD fixture')
    rng=np.random.default_rng(9);h=8;v=24;m=12
    for name,shape in [('token_embd.weight',(v,h)),('blk.0.ffn_gate.weight',(m,h)),('blk.0.ffn_up.weight',(m,h)),('blk.0.ffn_down.weight',(h,m))]:
        w.add_tensor(name,rng.normal(0,.1,shape).astype('f4'))
    w.write_header_to_file();w.write_kv_data_to_file();w.write_tensors_to_file();w.close()
    info,reader=host.inspect_blob(p,gguf,True)
    assert len(info['tensors'])==4
    args=NS(rank=3,calibration=12,holdout=4,max_artifact_mib=1,max_matrix_mib=1,layers=None,expert=0,seed=1,chunk=5)
    report={};host.pilot(reader,gguf,args,tmp_path,report)
    assert report['status']=='PASS_RESTRICTED_AFFINE_PILOT'
