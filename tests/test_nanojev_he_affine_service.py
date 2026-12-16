from __future__ import annotations
import importlib.util, json, sys, threading
from pathlib import Path
from types import SimpleNamespace
import numpy as np
import pytest

ROOT=Path(__file__).resolve().parents[1]

def module(name,path):
    spec=importlib.util.spec_from_file_location(name,ROOT/path);m=importlib.util.module_from_spec(spec);sys.modules[name]=m;spec.loader.exec_module(m);return m

A=module('nanojev_affine_test','docker/nanojev/affine_service.py')
C=module('nanojev_clef_affine_test','docker/nanojev/clef_service.py')

def write(path,obj):path.write_text(json.dumps(obj),encoding='utf-8')

def fixture(root,mp):
    for name in A.FILES:(root/name).write_text(name,encoding='utf-8')
    mp.setattr(A,'MODEL_SHA',A.sha(root/'model.npz'));mp.setattr(A,'SOURCE_SHA',A.sha(root/'source-candidate.npz'));mp.setattr(A,'CODE_HASHES',{n:A.sha(root/n) for n in A.CODE_HASHES})
    meta=dict(schema='nanojev.he-affine.release.v1',repo_id=A.REPO,tag=A.TAG,research_only=True,production_admitted=False,source_candidate=A.SOURCE_ID,model_sha256=A.MODEL_SHA,source_candidate_sha256=A.SOURCE_SHA,base_model=A.BASE,feature_contract=A.FEATURE_CONTRACT,code_sha256=A.CODE_HASHES,donor_sha256='70a4fdbab35bffa36d3cac60c09e56023921511544120f42ce2b9fe2feaec6df')
    def manifest():write(root/'SHA256_MANIFEST.json',dict(schema='nanojev.he-affine.sha256.v1',files={n:A.sha(root/n) for n in A.FILES}))
    write(root/'release.json',meta);manifest();return meta,manifest

def test_release_pin_not_just_self_consistent_manifest(tmp_path,monkeypatch):
    meta,manifest=fixture(tmp_path,monkeypatch);assert A.verify_release(tmp_path)[0]==meta
    (tmp_path/'model.npz').write_text('altered');manifest()
    with pytest.raises(RuntimeError,match='PINNED_ARTIFACT'):A.verify_release(tmp_path)

def test_release_rejects_base_and_direction_contract_drift(tmp_path,monkeypatch):
    meta,manifest=fixture(tmp_path,monkeypatch);meta['base_model']=dict(A.BASE,revision='other');write(tmp_path/'release.json',meta);manifest()
    with pytest.raises(RuntimeError,match='RELEASE_IDENTITY'):A.verify_release(tmp_path)

def test_array_shapes_and_readonly(tmp_path):
    np.savez(tmp_path/'model.npz',weights=np.zeros((3,2048)),bias=np.zeros(3),u=np.zeros((0,2048)),q=np.zeros(0),powers=np.zeros(0))
    np.savez(tmp_path/'source-candidate.npz',basis=np.zeros((1024,128)),bins=16)
    assert all(not a.flags.writeable for a in A.load_arrays(tmp_path))
    np.savez(tmp_path/'model.npz',weights=np.zeros((3,2048)),bias=np.zeros(3),u=np.zeros((1,2048)),q=np.ones(1),powers=np.ones(1))
    with pytest.raises(RuntimeError,match='MODEL_SHAPE'):A.load_arrays(tmp_path)

def test_packed_four_independent_directional_scores():
    rng=np.random.default_rng(15);w=rng.normal(size=(3,A.BLOCK));b=rng.normal(size=3)
    for n in (1,3,4):
        x=rng.normal(size=(n,A.BLOCK));arms=np.arange(n)%3;v,weights,bias=A.pack(x,arms,w,b);z=v*weights
        for k in range(11):z+=np.roll(z,-(1<<k))
        assert np.allclose((z+bias)[::A.BLOCK][:n],np.sum(x*w[arms],axis=1)+b[arms],atol=1e-10)

def runtime():
    r=A.AffineRuntime.__new__(A.AffineRuntime);r.ready=True;r.manifest='a'*64;r.revision='b'*40;r.lock=threading.Lock();calls=[]
    def features(q):calls.append(q);return np.zeros(2048)
    r.encoder=SimpleNamespace(features=features);r.engine=SimpleNamespace(score=lambda x,a:(a+1.,{'ciphertexts':1}));return r,calls

def request(r):return dict(schema='nanojev.inference-request.v1',model=A.MODEL_ID,operation=A.OPERATION,checkpoint_sha256=r.manifest,input={'readouts':[dict(id=str(i),prompt='same',arm=arm) for i,arm in enumerate(A.ARMS)]})

def test_encrypted_only_service_contract_and_reuse():
    r,calls=runtime();q=request(r);out=r.infer(q);assert calls==['same'];assert [v['raw_margin'] for v in out['result']['readouts']]==[1.,2.,3.];assert out['result']['execution']=='ckks';assert out['result']['clear_fallbacks']==0
    assert r.model_catalog()['models'][0]['operations']==[A.OPERATION]
    for bad in (dict(q,operation='nanojev.he-affine.clear.v1'),dict(q,checkpoint_sha256='0'*64),dict(q,input={'readouts':[dict(id='a',prompt='a',arm='wrong')]})):
        with pytest.raises(ValueError):r.infer(bad)
    assert r.ready

def test_he_failure_is_explicit_and_clef_remains_discoverable():
    r,_=runtime();clef=SimpleNamespace(model_catalog=lambda:{'ready':True,'models':[{'id':C.MODEL_ID}]},health=lambda:{'ready':True})
    models=C.LoadedNanoJevModels({C.MODEL_ID:clef,A.MODEL_ID:r});assert len(models.catalog()['models'])==2
    def fail(*_):raise RuntimeError('HE_FAILURE')
    r.engine.score=fail
    with pytest.raises(RuntimeError,match='HE_FAILURE'):models.infer(request(r))
    assert [m['id'] for m in models.catalog()['models']]==[C.MODEL_ID]
    with pytest.raises(RuntimeError,match='NOT_READY'):models.infer(request(r))

def test_real_ckks_when_dependency_available():
    pytest.importorskip('openfhe');rng=np.random.default_rng(42);w=rng.normal(0,.01,(3,2048));b=np.array([.1,.2,.3]);x=rng.normal(0,.1,(5,2048));arms=np.arange(5)%3
    y,t=A.CKKS(w,b).score(x,arms);assert t['ciphertexts']==2;assert np.allclose(y,np.sum(x*w[arms],axis=1)+b[arms],atol=1e-4,rtol=1e-5)
