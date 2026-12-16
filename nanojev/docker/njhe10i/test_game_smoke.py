import hashlib,json
from pathlib import Path
from types import SimpleNamespace
import numpy as np
import pytest
import game_smoke as G
from rewrite import artifact


def test_artifact_selection_and_hash(tmp_path):
    rows=[];conf={}
    for ident,score,ct,qual in [('affine',.82,0,False),('quad',.80,2,True),('other',.77,0,False)]:
        file=tmp_path/(ident+'.npz');np.savez(file,**artifact(np.ones((8,2)),0),basis=np.zeros((1024,2)),bins=np.array(8));rows.append(dict(id=ident,file=file.name,sha256=G.sha(file),status='SCREENED',bins=8,rank=2,schedule={'ct_ct':ct}));conf[ident]=dict(swap_corrected={'accuracy':score},qualified=qual)
    r=dict(schema='nanojev.he10i.weight-rewrite.v1',fixture=False,status='RESEARCH_COMPLETE_GAME_UNQUALIFIED',candidates=rows,confirmation=conf)
    assert [x['id'] for x in G.select_artifacts(r)]==['affine','quad'];assert G.load_artifact(tmp_path,rows[0])['w'].shape==(16,)
    (tmp_path/'affine.npz').write_bytes(b'drift')
    with pytest.raises(ValueError,match='ARTIFACT_HASH'):G.load_artifact(tmp_path,rows[0])
    with pytest.raises(ValueError,match='UNSAVED_CANDIDATE'):G.select_artifacts(r,['absent'])


def test_paired_sampler_real_count_and_replay(tmp_path):
    def requests(c,ctx,phase,profile):
        for rev,q in [(False,'A'),(True,'B')]:yield q,dict(reverse=rev,arm='neutral')
    N=SimpleNamespace(Profile=lambda *a,**k:k,requests=requests)
    enc=SimpleNamespace(encode=lambda q,p:np.array([1.,2.]) if q=='A' else np.array([-1.,2.]))
    s=G.Sampler(tmp_path,artifact(np.array([1.,0.]),0),enc,N,1)
    assert s.sample(dict(id='test',mathProbabilityX=.5),{},'beginning')==1
    assert s.calls==2 and s.pairs==1
    assert s.diagnostics()['physicalBackboneForwards']==0
    with np.load(tmp_path/'he-sample.npz') as z:assert z['x'].shape==(2,2)
    assert len(json.loads((tmp_path/'he-pairs.json').read_text()))==1


def test_selector_preserves_two_stages_and_anchor(tmp_path):
    def case(view,detail,obs,limit):
        return ([dict(id='test',yIndex=detail['indices'][-1],mathProbabilityX=.5)] if len(detail['indices'])>1 else [],0,0)
    E=SimpleNamespace(family_representatives=lambda v,d:{'a':0,'b':1},activity=lambda v,i:'a' if i==0 else 'b',conditional_detail=lambda d,a,i:dict(indices=i))
    A=SimpleNamespace(cases_for=lambda *a:None,project=lambda *a:{},forecasts=lambda *a:[],choose=lambda scores,anchor,rows,arm:rows[0]['yIndex'] if rows else anchor)
    M=SimpleNamespace(A=A,E=E,T=SimpleNamespace(supported_cases=case),S=SimpleNamespace(D=SimpleNamespace(C=SimpleNamespace(bounded=lambda p,m:dict(probabilityY=.6)))))
    sampler=SimpleNamespace(root=tmp_path,sample=lambda *a:-1.)
    d=dict(sc25View={},sc25Observation={'actor':{'id':0}},scores=[2,1,0],eligibleFinalists=[0,1,2]);assert G.choose_game(M,d,0,'beginning',0,sampler,None,2,'combined',None)==2
    rows=[json.loads(s) for s in (tmp_path/'research-decisions.jsonl').read_text().splitlines()];assert [r['stage'] for r in rows]==['strategic','execution']
