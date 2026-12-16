"""Offline regression tests for the managed NJHE12A release boundary."""
import importlib.util
import json
from pathlib import Path
import sys
import threading
from types import SimpleNamespace

import numpy as np
import pytest
from main_computer.providers import nanojev as provider

ROOT = Path(__file__).resolve().parents[1]


def load(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def release(tmp_path, monkeypatch):
    a = load('njhe12a_test_affine', 'docker/nanojev/affine_service.py')
    # Synthetic fixture only. Production constants are never changed on disk.
    base = dict(weights=np.arange(3*a.BLOCK).reshape(3, a.BLOCK)/8192,
                bias=np.zeros(3), u=np.empty((0,a.BLOCK)), q=np.empty(0), powers=np.empty(0))
    delta = np.full(a.BLOCK, .125)
    np.savez(tmp_path/'base-model.npz', **base)
    np.savez(tmp_path/'model.npz', **dict(base, weights=base['weights']+delta))
    np.savez(tmp_path/'residual.npz', delta=delta)
    np.savez(tmp_path/'source-candidate.npz', basis=np.zeros((1024,128)), bins=16)
    for name in ('residual-manifest.json', 'README.md', 'LICENSE', 'inference.py', *a.CODE_HASHES):
        (tmp_path/name).write_text(name)
    for const, file in {'MODEL_SHA':'base-model.npz','RESIDUAL_MODEL_SHA':'model.npz',
                        'RESIDUAL_SHA':'residual.npz','SOURCE_SHA':'source-candidate.npz',
                        'RESIDUAL_PACK_SHA':'residual-manifest.json'}.items():
        monkeypatch.setattr(a,const,a.sha(tmp_path/file))
    monkeypatch.setattr(a,'CODE_HASHES',{k:a.sha(tmp_path/k) for k in a.CODE_HASHES})
    meta = dict(schema='nanojev.he-affine-residual.release.v1', repo_id=a.RESIDUAL_REPO,
                tag=a.RESIDUAL_TAG,research_only=True,production_admitted=False,
                model_sha256=a.RESIDUAL_MODEL_SHA,residual_sha256=a.RESIDUAL_SHA,
                residual_manifest_sha256=a.RESIDUAL_PACK_SHA,source_candidate=a.SOURCE_ID,
                source_candidate_sha256=a.SOURCE_SHA,base_model=a.BASE,feature_contract=a.FEATURE_CONTRACT,
                donor_sha256='70a4fdbab35bffa36d3cac60c09e56023921511544120f42ce2b9fe2feaec6df',
                parent=dict(repo_id=a.REPO,tag=a.TAG,model_sha256=a.MODEL_SHA,manifest_sha256=a.PARENT_MANIFEST_SHA))
    (tmp_path/'release.json').write_text(json.dumps(meta))
    def manifest():
        (tmp_path/'SHA256_MANIFEST.json').write_text(json.dumps(dict(schema='nanojev.he-affine-residual.sha256.v1',files={n:a.sha(tmp_path/n) for n in a.RESIDUAL_FILES})))
    manifest()
    return a,tmp_path,meta,manifest


def test_release_pins_and_fusion(release):
    a,p,meta,_=release
    assert a.verify_residual_release(p)[0]==meta
    w,b,basis=a.load_arrays(p)
    assert w.shape==(3,2048) and basis.shape==(1024,128) and not w.flags.writeable
    with (p/'residual.npz').open('ab') as f:f.write(b'tampered')
    with pytest.raises(RuntimeError,match='RESIDUAL_RELEASE_HASH'):a.verify_residual_release(p)


def test_rehashed_wrong_weights_fail_pin(release):
    a,p,_,manifest=release
    np.savez(p/'model.npz',weights=np.zeros((3,2048)))
    manifest()
    with pytest.raises(RuntimeError,match='RESIDUAL_PINNED_ARTIFACT_IDENTITY'):a.verify_residual_release(p)


def test_reject_wrong_parent(release):
    a,p,meta,manifest=release
    meta['parent']['manifest_sha256']='0'*64
    (p/'release.json').write_text(json.dumps(meta));manifest()
    with pytest.raises(RuntimeError,match='RESIDUAL_RELEASE_IDENTITY'):a.verify_residual_release(p)


def test_reject_bad_fusion_even_with_fixture_pins(release,monkeypatch):
    a,p,meta,manifest=release
    np.savez(p/'residual.npz',delta=np.ones(a.BLOCK))
    monkeypatch.setattr(a,'RESIDUAL_SHA',a.sha(p/'residual.npz'))
    meta['residual_sha256']=a.RESIDUAL_SHA
    (p/'release.json').write_text(json.dumps(meta));manifest()
    with pytest.raises(RuntimeError,match='RESIDUAL_FUSION'):a.verify_residual_release(p)


def test_residual_runtime_shared_encoder_and_separate_identity(release,monkeypatch):
    a,p,meta,_=release
    monkeypatch.setattr(a,'resolve_release',lambda offline,**kw:(p,'a'*40,meta,'b'*64))
    # Mock encryption solely for offline routing/startup checks.
    class Engine:
        def __init__(self,w,b):self.w,self.b=w,b
        def score(self,x,arms):return np.sum(x*self.w[arms],axis=1)+self.b[arms],{}
    monkeypatch.setattr(a,'CKKS',Engine)
    encoder=SimpleNamespace(basis=np.zeros((1024,128)),features=lambda p:np.ones(2048))
    parent=SimpleNamespace(encoder=encoder,lock=threading.Lock())
    rt=a.AffineRuntime(residual=True,shared=parent)
    assert rt.encoder is parent.encoder and rt.lock is parent.lock
    assert rt.checkpoint()['model_sha256']==a.RESIDUAL_MODEL_SHA
    assert rt.checkpoint()['family']==a.RESIDUAL_MODEL_ID
    request=dict(schema='nanojev.inference-request.v1',model=a.RESIDUAL_MODEL_ID,operation=a.OPERATION,
                 checkpoint_sha256='b'*64,input={'readouts':[dict(id='a',prompt='test',arm='neutral')]})
    assert rt.infer(request)['model']==a.RESIDUAL_MODEL_ID
    with pytest.raises(ValueError):rt.infer(dict(request,model=a.MODEL_ID))
    with pytest.raises(ValueError):rt.infer(dict(request,checkpoint_sha256='c'*64))


def test_loaded_catalog_residual_failure_isolated():
    s=load('njhe12a_test_service','docker/nanojev/clef_service.py')
    def runtime(name):
        return SimpleNamespace(ready=True, model_catalog=lambda:dict(ready=True,models=[{'id':name}]))
    clef,base,res=[runtime(n) for n in ('nanojev-clef','nanojev-he-affine','nanojev-he-affine-residual')]
    loaded=s.LoadedNanoJevModels({'nanojev-clef':clef,'nanojev-he-affine':base,'nanojev-he-affine-residual':res})
    assert len(loaded.catalog()['models'])==3
    res.ready=False
    assert [v['id'] for v in loaded.catalog()['models']]==['nanojev-clef','nanojev-he-affine']


def test_client_pins_residual_and_rejects_market(monkeypatch):
    c=provider.NanoJevModelClient(model=provider.HE_AFFINE_RESIDUAL_MODEL)
    cp=dict(family=c.model,repo_id=provider.HE_AFFINE_RESIDUAL_REPO,model_sha256=provider.HE_AFFINE_RESIDUAL_SHA,
            release_name=provider.HE_AFFINE_RESIDUAL_RELEASE,release_manifest_sha256='d'*64,production_admitted=False)
    row=dict(id=c.model,ready=True,operations=[provider.HE_AFFINE_ENCRYPTED],research_only=True,checkpoint=cp)
    monkeypatch.setattr(c,'discover_models',lambda:dict(models=[row]))
    def api(path,payload):
        assert path=='/api/infer' and payload['model']==c.model and payload['checkpoint_sha256']=='d'*64
        return dict(schema=provider.INFERENCE_RESULT_SCHEMA,model=c.model,operation=provider.HE_AFFINE_ENCRYPTED,
                    checkpoint=cp,result=dict(execution='ckks',clear_fallbacks=0,physical_backbone_forwards=0,
                    readouts=[dict(id='a',arm='neutral',raw_margin=.1)]))
    monkeypatch.setattr(c,'_json',api)
    data=[dict(id='a',arm='neutral',prompt='Choose A or B.')]
    assert c.score_encrypted(data)['model']==cp
    assert c.solve(capability=provider.HE_AFFINE_ENCRYPTED,payload={'readouts':data})['model']==cp
    with pytest.raises(provider.NanoJevProviderError):c.advertised_market()
    cp['model_sha256']=provider.HE_AFFINE_SHA
    with pytest.raises(provider.NanoJevProviderError,match='identity mismatch'):c.score_encrypted(data)
