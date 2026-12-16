import json
import math
from pathlib import Path
import pytest
from docker.njhe08a import host as B,wire as W
from test_sc25a_single_round import first_round,MockReader
S,E,H=B.S,B.E,B.H

@pytest.mark.parametrize('n',[1,2,3,4,399,862])
def test_exact_token_packing(n):
    ids=[(i*91823+151935)%W.VOCAB for i in range(n)];b=W.pack_ids(ids)
    assert len(b)==math.ceil(18*n/8) and W.unpack_ids(b,n)==ids
    with pytest.raises(ValueError):W.unpack_ids(b+b'\0',n)

def test_wire_budget_and_seeded_estimate():
    q='x'*8000;ids=list(range(862));r=W.measure(W.Control(),q,ids,[11,12],[0,1],[[1.,2.],[3.,4.]])
    assert r['budget_bytes']==80000
    assert r['direct']['33']['dense_embedding_ciphertexts']==27
    assert r['direct']['33']['raw_uint32_bytes']==27*33*524288
    assert not r['direct']['1']['seeded_token_ingress_within_budget']
    assert all(v['within_budget'] and v['status']=='AEAD_CONTROL_ONLY_NOT_PRIVATE_INFERENCE' for v in r['control'].values())
    assert r['control']['token18']['request_bytes']==math.ceil(862*18/8)+W.META.size+W.HEADER.size+28
    assert r['control']['utf8']['total_bytes']==8000+W.META.size+2*(W.HEADER.size+28)+33

def test_aead_tamper_and_unique_envelopes():
    from cryptography.exceptions import InvalidTag
    c=W.Control();nonce=b'\0'*12;msg=b'actual request';hdr=b'header';enc=c.aead.encrypt(nonce,msg,hdr)
    with pytest.raises(InvalidTag):c.aead.decrypt(nonce,enc[:-1]+bytes([enc[-1]^1]),hdr)
    c.roundtrip(msg,1);c.roundtrip(msg,1);assert c.seq==2

@pytest.fixture
def receipts(tmp_path,monkeypatch):
    # Real selector and prompt generator with the existing archived game-law
    # fixture and mocked model. Never represented as live model evidence.
    class Reader(MockReader):
        def forward(self,q,level=0):
            z=super().forward(q,level);ids=list(q.encode('utf-8'));z['inputSHA256']=H.digest(ids);return z
    reader=Reader();folder=tmp_path/'combined';folder.mkdir();sampler=S.Sampler(reader,folder);ds=[]
    targets={'beginning':33.,'middle':0.,'endgame':0.};settings={r:('off','off') for r in E.ROLES};settings['ruler']=('plus','neutral')
    row=S.configured_row(36,20,S.DEFAULT_DIALS,'test');row['phaseGains']=dict.fromkeys(S.PHASES,33.)
    for turn in range(3):
        phase=E.T.phase_at(turn,3)
        for actor,(v,d,o) in first_round().items():
            inc=max(range(len(d['scores'])),key=d['scores'].__getitem__)
            win,pairs,_,_,extra=E.select(dict(d,sc25View=v,sc25Observation=o),inc,phase,turn,sampler,row,1,mode='combined',settings=settings,targets=targets)
            ds.append(dict(round=turn+1,phase=phase,actor=actor,role=o['actor']['role'],incumbent=inc,eligible=d['eligibleFinalists'],securityEligible=d['securityEligible'],appliedWinner=win,pairs=pairs,**extra))
    assert sampler.pairs>0
    H.save(folder/'decisions.json',ds)
    p=dict(schema=B.SCHEMA,turns=3,targetsPP=targets,institutionArms=settings)
    r=dict(status='SIMULATION_COMPLETE',plan=p,configuredRow=row,runnerSources={},identity=dict(model='Qwen/Qwen3-0.6B',revision=B.PIN,tokenizer=B.TOK),precheck=dict(status='PASS'),calibration=dict(status='PASS',phaseGains=row['phaseGains']),runs=[dict(name='combined',row=row,decisions=ds,game=dict(replayTransitions=57,modelCalls=reader.calls))])
    path=tmp_path/'report.json';H.save(path,r)
    monkeypatch.setattr(B.H,'encode_choice',lambda tok,q:(list(q.encode('utf-8')),[1,2]))
    return path,r

def test_smoke_replay_exact_scope(receipts):
    path,r=receipts;data=B.replay(path);result=B.evaluate(data,object())
    assert len(result['decisions'])==18
    assert all(d['role']=='ruler' and d['phase']=='beginning' for d in result['decisions'] if d['pairs'])
    assert result['required_readouts']==sum(c['pair']['required_readouts'] for c in data['contexts'])
    assert result['unique_input_groups']<result['required_readouts']
    assert all(result['control_summary'][k]['requests_over_budget']==0 for k in result['control_summary'])
    assert result['direct_summary']['1']['requests_over_budget']==result['unique_input_groups']

def test_no_head_fallback(receipts):
    path,r=receipts;r['plan']['schema']='nanojev.sc26a.play.v1';H.save(path,r)
    with pytest.raises(ValueError,match='NOT_SC26A_EXECUTION_SMOKE'):B.replay(path)

def test_reject_changed_prompt(receipts):
    path,r=receipts;ctx=next((path.parent/'combined/contexts').glob('*.json'));d=B.load(ctx);d['prompts']['phase'][0]['forward']+='changed';H.save(ctx,d)
    with pytest.raises(ValueError,match='PROMPT_RECEIPT_DRIFT'):B.replay(path)
