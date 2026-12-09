import json, sys, subprocess
from types import SimpleNamespace
from pathlib import Path
import pytest
from tools import nanojev_sc08b_competitive as B
from tools import nanojev_sc08_set1_honest_smoke as H
from tools import nanojev_sc08_set1_affix_smoke as R


def test_design():
    d,_,_=H.read_fixture();z=B.make_design(d,77,10)
    assert z==B.make_design(d,77,10)
    assert len(z['enemies'])==10 and len(z['gameSeeds'])==2
    assert sum(a!=b for a,b in zip(z['base']['words'],z['mutant']['words']))==1
    for a in [z['base'],z['mutant'],*z['enemies']]:assert R.decode(a['words'],d).hex()==a['seedHex']


def test_real_authority_numeric_control(tmp_path):
    B.source_check();s=B.game({'op':'start','seed':123},tmp_path)['state'];v=B.game({'op':'inspect','state':s,'actor':2},tmp_path)
    keys=[c['key'] for c in v['candidates']];assert len(keys)>1
    a=next(i for i,c in enumerate(v['candidates']) if c['order']['k']=='wait');b=next(i for i,c in enumerate(v['candidates']) if c['order']['k']=='recruit')
    def req(i):return {'op':'apply','state':s,'actor':2,'keys':keys,'scores':[float(j==i) for j in range(len(keys))],'key':keys[i],'stateHash':v['stateHash']}
    x=B.game(req(a),tmp_path);y=B.game(req(b),tmp_path)
    assert x['receipt']['before']==y['receipt']['before'];assert x['receipt']['after']!=y['receipt']['after'];assert y['receipt']['order']['k']=='recruit';assert y['receipt']['invariants']
    with pytest.raises(RuntimeError,match='ORDER_NOT_HEAD_ARGMAX'):B.game(dict(req(a),key=keys[b]),tmp_path)
    with pytest.raises(RuntimeError,match='STALE_DECISION_STATE'):B.game(dict(req(a),stateHash='stale'),tmp_path)
    with pytest.raises(RuntimeError,match='CANDIDATE_SET_MISMATCH'):B.game(dict(req(a),keys=keys[:-1]),tmp_path)


def test_full_authoritative_round_with_injected_numeric_vectors():
    # Test authority plumbing, not trained-head intelligence. Every actor acts.
    js="""const B=require(process.argv[1]),L=require(process.argv[2]);let s=L.start(123);for(let i=0;i<s.actors.length;i++){let v=B.inspect(s,i),keys=v.candidates.map(c=>c.key),scores=keys.map((k,j)=>j);s=B.apply(s,i,keys.at(-1),scores,v.stateHash,keys).state;}if(s.acted.length!==36)throw Error('NOT_ALL_ACTED');L.tick(s);if(s.t!==1||!L.invariants(s))throw Error('TICK');console.log('PASS');"""
    p=subprocess.run(['node','-e',js,str(B.BRIDGE),str(H.LAB/'lab.js')],capture_output=True,text=True,timeout=120)
    assert p.returncode==0,p.stderr;assert p.stdout.strip()=='PASS'


def test_two_conditionings_real_execution_with_mock_head(tmp_path,monkeypatch):
    # Mock only unavailable model dependencies. Use actual JS game transitions.
    N=SimpleNamespace(tok_ids=lambda tok,text:list(text.encode()),native_ids=lambda tok,p,body,side,**kw:body+list(p.encode()))
    monkeypatch.setitem(sys.modules,'tools.nanojev_ai15_native',N)
    import tools
    monkeypatch.setattr(tools,'nanojev_ai15_native',N,raising=False)
    class Head:
        tok=None;max_length=4096
        def predict(self,c,body,side):
            text=bytes(body).decode();self.last_activation=[float(sum(body)),float(len(c['prompt']))]
            target="'k': 'recruit'" if text.startswith('```') else "'k': 'wait'"
            return {'wide':float(target in c['prompt'])}
    s=B.game({'op':'start','seed':123},tmp_path)['state'];v=B.game({'op':'inspect','state':s,'actor':2},tmp_path)
    _,a=B.execute_decision(Head(),s,2,'raw words',tmp_path,'raw',v)
    _,b=B.execute_decision(Head(),s,2,'```json\nnot valid JSON\n```',tmp_path,'completion',v)
    r=B.compare(a,b);assert all(r[k] for k in ['inputChanged','activationChanged','scoresChanged','actionChanged','stateChanged'])
    rows=[json.loads(x) for x in (tmp_path/'head-observations.jsonl').read_text().splitlines()]
    assert bytes(rows[-1]['conditioningTokenIds']).decode()=='```json\nnot valid JSON\n```'


def test_verbatim_generation(tmp_path,monkeypatch):
    torch=pytest.importorskip('torch')
    class Criteria:pass
    monkeypatch.setitem(sys.modules,'transformers',SimpleNamespace(StoppingCriteria=Criteria,StoppingCriteriaList=list))
    text='```json\nnot valid JSON\n```\n '
    class Tok:
        pad_token_id=0;eos_token_id=2
        def apply_chat_template(self,messages,**kw):
            assert messages[0]['content']==B.DESCRIPTION;return 'chat'
        def __call__(self,*a,**kw):return {'input_ids':[10,11]}
        def decode(self,*a,**kw):return text
    model=SimpleNamespace(config=SimpleNamespace(max_position_embeddings=4096),generate=lambda **kw:torch.tensor([[10,11,12,2]]))
    reader=SimpleNamespace(tok=Tok(),torch=torch,model=model,a=SimpleNamespace(device='cpu'),stops=[2]);identity={'name':H.MODEL,'revision':H.REVISION}
    assert H.request_reading(reader,identity,['one','two'],tmp_path,None,42,prompt=B.DESCRIPTION,verbatim=True)==text
    assert json.loads((tmp_path/'response.json').read_text())['text']==text
    model.generate=lambda **kw:torch.tensor([[10,11]+[12]*H.PREDICT])
    assert H.request_reading(reader,identity,['one','two'],tmp_path,None,42,prompt=B.DESCRIPTION,verbatim=True)==text
    assert json.loads((tmp_path/'response.json').read_text())['stopReason']=='TOKEN_BUDGET'
