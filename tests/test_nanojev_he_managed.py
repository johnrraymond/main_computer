from __future__ import annotations
import importlib.util
from pathlib import Path
from types import SimpleNamespace
import json
import numpy as np
import pytest
from tools import nanojev_image_bootstrap as B
from tools import nanojev_lifecycle_service as L
from main_computer.providers import nanojev as P

ROOT=Path(__file__).resolve().parents[1]


def test_mode_fingerprints_and_encoder_source(tmp_path,monkeypatch):
    for name in B.IMAGE_INPUTS:
        f=tmp_path/name;f.parent.mkdir(parents=True,exist_ok=True);f.write_text(name)
    compose=tmp_path/'docker-compose.nanojev.yml';monkeypatch.setenv('MAIN_COMPUTER_NANOJEV_HE_AFFINE','0');clef=B.source_fingerprint(tmp_path,compose)
    monkeypatch.setenv('MAIN_COMPUTER_NANOJEV_HE_AFFINE','1')
    with pytest.raises(RuntimeError,match='rewrite.py'):B.source_fingerprint(tmp_path,compose)
    f=tmp_path/'docker/nanojev/affine_rewrite.py';f.parent.mkdir(parents=True,exist_ok=True);f.write_text('a');he=B.source_fingerprint(tmp_path,compose);assert he!=clef
    f.write_text('b');assert B.source_fingerprint(tmp_path,compose)!=he
    monkeypatch.setenv('MAIN_COMPUTER_NANOJEV_HE_AFFINE','0');assert B.source_fingerprint(tmp_path,compose)==clef


def test_optional_health_does_not_disable_clef(monkeypatch,tmp_path):
    monkeypatch.setenv('MAIN_COMPUTER_NANOJEV_HE_AFFINE','1')
    c=L.ComposeNanoJevController(root=tmp_path,compose_file=tmp_path/'compose.yml',project_name='test',backend_port=9766,start_timeout_seconds=2)
    assert c._env()['MAIN_COMPUTER_NANOJEV_HE_AFFINE']=='1'
    payload=dict(ready=True,model_loaded_once=True,model_family='nanojev-clef',checkpoint_selector='champion',checkpoint_repo='johnrraymond/NanoJev-CLEF',he_affine=dict(ready=False,status='load_failed'))
    monkeypatch.setattr(L,'_http_json',lambda *a,**k:payload)
    assert c.health() and c.he_affine_status['status']=='load_failed'
    payload['he_affine']=dict(ready=True,status='ready');assert c.health() and c.he_affine_status['ready']
    payload['checkpoint_selector']='wrong';assert not c.health()


def fixture_client(monkeypatch):
    c=P.NanoJevModelClient(model=P.HE_AFFINE_MODEL);cp=dict(family=P.HE_AFFINE_MODEL,repo_id=P.HE_AFFINE_REPO,release_name=P.HE_AFFINE_RELEASE,model_sha256=P.HE_AFFINE_SHA,release_manifest_sha256='a'*64,production_admitted=False)
    model=dict(id=P.HE_AFFINE_MODEL,ready=True,operations=[P.HE_AFFINE_ENCRYPTED],research_only=True,checkpoint=cp)
    catalog=dict(schema=P.MODEL_CATALOG_SCHEMA,ready=True,models=[model]);rows=[dict(id=str(i),prompt='question',arm=a) for i,a in enumerate(('neutral','plus','minus'))]
    result=dict(execution='ckks',clear_fallbacks=0,physical_backbone_forwards=0,readouts=[dict(id=x['id'],arm=x['arm'],raw_margin=float(i)) for i,x in enumerate(rows)])
    reply=dict(schema=P.INFERENCE_RESULT_SCHEMA,model=P.HE_AFFINE_MODEL,operation=P.HE_AFFINE_ENCRYPTED,checkpoint=cp,result=result);calls=[]
    def call(path,payload=None):calls.append((path,payload));return catalog if path=='/api/models' else reply
    monkeypatch.setattr(c,'_json',call);return c,rows,model,reply,calls


def test_typed_client_actual_affine_envelope(monkeypatch):
    c,rows,model,reply,calls=fixture_client(monkeypatch);out=c.score_encrypted(rows,checkpoint_sha256='a'*64)
    assert out['result']==reply['result'] and calls[-1][1]['checkpoint_sha256']=='a'*64
    assert c.solve(capability=P.HE_AFFINE_ENCRYPTED,payload={'readouts':rows})['model']==model['checkpoint']
    with pytest.raises(P.NanoJevProviderError):c.advertised_market()
    with pytest.raises(P.NanoJevProviderError):c.solve(capability='nanojev.he-affine.clear.v1',payload={'readouts':rows})


@pytest.mark.parametrize('change',['fallback','execution','wrong_order','wrong_checkpoint','nan','production','wrong_pin'])
def test_reject_bad_encrypted_receipts(monkeypatch,change):
    c,rows,m,reply,_=fixture_client(monkeypatch);pin='a'*64
    if change=='fallback':reply['result']['clear_fallbacks']=1
    if change=='execution':reply['result']['execution']='clear'
    if change=='wrong_order':reply['result']['readouts'].reverse()
    if change=='wrong_checkpoint':reply['checkpoint']=dict(reply['checkpoint'],model_sha256='b'*64)
    if change=='nan':reply['result']['readouts'][0]['raw_margin']=float('nan')
    if change=='production':m['checkpoint']['production_admitted']=True
    if change=='wrong_pin':pin='b'*64
    with pytest.raises(P.NanoJevProviderError):c.score_encrypted(rows,checkpoint_sha256=pin)


def test_bakeoff_full_directional_service_only_no_fallback(tmp_path):
    spec=importlib.util.spec_from_file_location('published_bakeoff',ROOT/'nanojev/docker/njhe10i/published_bakeoff.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
    profile=SimpleNamespace(scales=(120,100,80),channels=('phase','short','long'),requests=54)
    def requests(c,ctx,phase,p):
        for ch in p.channels:
            for w in p.scales:
                for rev in (False,True):
                    for arm in m.ARMS:yield f'{ch}-{w}-{rev}',dict(id=c['id'],channel=ch,W=w,reverse=rev,arm=arm)
    n=SimpleNamespace(requests=requests,J=SimpleNamespace(jsonline=lambda f,x:f.write(json.dumps(x)+'\n')),H=SimpleNamespace(digest=lambda s:s))
    class Client:
        def score_encrypted(self,rows,*,checkpoint_sha256):
            assert checkpoint_sha256=='a'*64
            return dict(model={'manifest':checkpoint_sha256},result=dict(readouts=[dict(raw_margin=(1+m.ARMS.index(r['arm']))*(-1 if r['prompt'].endswith('True') else 1)) for r in rows],metrics={'ciphertexts':1}))
    class NoClear:
        def features(self,p):raise AssertionError('clear fallback')
    s=m.Sampler(tmp_path,n,profile,NoClear(),'service',client=Client(),manifest='a'*64);result=s.sample_many([({'id':str(i)}, {}) for i in range(3)],'beginning')
    assert s.calls==162 and s.pairs==3 and s.service_metrics['http_batches']==2
    assert result[0]['phase'][100]==dict(neutral=1.,plus=2.,minus=3.)
    assert s.diagnostics()['encryptedDuringGame'] and s.diagnostics()['clearFallbacks']==0


def test_fresh_install_defaults_to_both_without_research_tree(tmp_path, monkeypatch):
    import hashlib
    import shutil
    import yaml
    monkeypatch.delenv('MAIN_COMPUTER_NANOJEV_HE_AFFINE', raising=False)
    monkeypatch.delenv('MAIN_COMPUTER_NANOJEV_CHECKPOINT', raising=False)
    for name in (*B.IMAGE_INPUTS, 'docker/nanojev/affine_rewrite.py', 'docker/nanojev/.gitattributes'):
        dest=tmp_path/name; dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT/name, dest)
    assert not (tmp_path/'nanojev').exists()
    compose=tmp_path/'docker-compose.nanojev.yml'
    config=yaml.safe_load(compose.read_text())['services']['nanojev']
    assert config['build']['args']['NANOJEV_BASE']=='managed-${MAIN_COMPUTER_NANOJEV_HE_AFFINE:-1}'
    assert config['environment']['MAIN_COMPUTER_NANOJEV_HE_AFFINE']=='${MAIN_COMPUTER_NANOJEV_HE_AFFINE:-1}'
    assert config['environment']['MAIN_COMPUTER_NANOJEV_CHECKPOINT']=='${MAIN_COMPUTER_NANOJEV_CHECKPOINT:-champion}'
    dockerfile=(tmp_path/'docker/nanojev/Dockerfile').read_text()
    assert 'ARG NANOJEV_BASE=managed-1' in dockerfile
    assert 'COPY docker/nanojev/affine_rewrite.py /opt/nanojev-clef-service/affine_rewrite.py' in dockerfile
    assert 'nanojev/docker/njhe10i/' not in dockerfile
    assert 'affine_rewrite.py text eol=lf' in (tmp_path/'docker/nanojev/.gitattributes').read_text()
    encoder=tmp_path/'docker/nanojev/affine_rewrite.py'
    assert hashlib.sha256(encoder.read_bytes()).hexdigest()=='1d5588cfaea9b89b9813b679d0488686213bccc3535e9ec7563b3fd925429da9'
    assert B.he_affine_mode()=='1'
    fingerprint=B.source_fingerprint(tmp_path,compose)
    controller=L.ComposeNanoJevController(root=tmp_path,compose_file=compose,project_name='test',backend_port=9766,start_timeout_seconds=2)
    assert controller.checkpoint_selector=='champion' and controller._env()['MAIN_COMPUTER_NANOJEV_HE_AFFINE']=='1'
    assert controller.start_timeout_seconds>=900
    assert P.NanoJevClefProvider().model==P.CLEF_MODEL
    monkeypatch.setenv('MAIN_COMPUTER_NANOJEV_HE_AFFINE','0')
    encoder.unlink()
    assert B.source_fingerprint(tmp_path,compose)!=fingerprint
    assert L.ComposeNanoJevController(root=tmp_path,compose_file=compose,project_name='test',backend_port=9766,start_timeout_seconds=2)._env()['MAIN_COMPUTER_NANOJEV_HE_AFFINE']=='0'


def test_explicit_legacy_selector_keeps_previous_default(monkeypatch,tmp_path):
    monkeypatch.delenv('MAIN_COMPUTER_NANOJEV_HE_AFFINE',raising=False)
    monkeypatch.setenv('MAIN_COMPUTER_NANOJEV_CHECKPOINT','unified-games-v1')
    assert B.he_affine_mode()=='0'
    c=L.ComposeNanoJevController(root=tmp_path,compose_file=tmp_path/'compose.yml',project_name='test',backend_port=9766,start_timeout_seconds=2,checkpoint_selector='unified-games-v1')
    assert c.he_affine_enabled=='0'
