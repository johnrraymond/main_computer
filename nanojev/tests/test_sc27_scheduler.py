import json
from types import SimpleNamespace
import pytest
from tools import sc27_scheduler as M
from tools import nanojev_sc27_schedule_bakeoff as B
from tools import nanojev_sc26a_play as P
from test_sc25a_single_round import MockReader
from test_sc25_game_smoke import native_fixture


def test_tensor_batch_actual_cpu(monkeypatch):
    torch=pytest.importorskip('torch')
    class Model(torch.nn.Module):
        def __init__(self):
            super().__init__();self.layer=torch.nn.Identity()
        def forward(self,input_ids,attention_mask,use_cache,return_dict,logits_to_keep=None):
            x=torch.nn.functional.one_hot(input_ids,num_classes=8).float()
            x=self.layer(x.cumsum(1));return SimpleNamespace(logits=x if logits_to_keep is None else x[:,logits_to_keep])
    monkeypatch.setattr(M.H,'encode_choice',lambda tok,q:([int(c) for c in q],[1,2]))
    model=Model();reader=SimpleNamespace(torch=torch,model=model,layer=model.layer,tok=SimpleNamespace(pad_token_id=0),device='cpu',delta=torch.arange(8).float()/10,calls=0)
    def forward(q,level):return M.H.Native.forward(reader,q,level)
    reader.forward=forward
    requests=[('123',0),('21',1),('123412',-1),('2',.5)]
    expected=[forward(*r) for r in requests];actual=M.batch_forward(reader,requests)
    assert actual==expected and reader.calls==8
    assert not model.layer._forward_hooks


def test_policy_scopes_and_switches():
    from itertools import permutations
    items=[dict(index=i,round=1,actor=a,stage=s,request=('x'*(i+1),0)) for i,(a,s) in enumerate([(0,'s'),(0,'e'),(1,'s'),(6,'s'),(12,'s')])]
    assert [len(x) for x in M.groups(items,'institutional',8)]==[1]*5
    assert [len(x) for x in M.groups(items,'civilization',8)]==[3,1,1]
    assert [i['actor'] for g in M.groups(items,'rival',8) for i in g]==[6,12]
    assert len(M.groups(items,'global',8)[0])==5
    r=M.Runtime(admitted={'institutional':4,'greedy':8})
    for a,b in permutations(M.LIVE,2):
        r.request(a);r.begin(0,0);r.request(b,50);assert r.active==a;r.begin(1,0);assert r.active==b and r.speed==50
    for p in M.BLOCKED:
        with pytest.raises(ValueError):r.request(p)
    with pytest.raises(ValueError):M.Runtime(admitted={'institutional':1})


def test_stage_campaign_and_frozen_parity(tmp_path,monkeypatch):
    T=B.T; initial=native_fixture(monkeypatch);reader=MockReader()
    monkeypatch.setattr(M,'batch_forward',lambda r,req:[r.forward(*x) for x in req])
    row=B.S.configured_row(36,20,B.S.DEFAULT_DIALS,'configured');row['phaseGains']={'beginning':85.,'middle':11.,'endgame':35.}
    settings={r:('plus','plus') for r in B.E.ROLES};targets=dict(beginning=33.,middle=33.,endgame=51.)
    def select(d,inc,phase,turn,sampler,row,limit):return B.E.select(d,inc,phase,turn,sampler,row,limit,mode='combined',settings=settings,targets=targets)
    def run(policy):
        runtime=M.Runtime(policy,admitted={'institutional':4,'greedy':8});folder=tmp_path/policy
        result=T.run_arm(reader,folder,initial,B.A.SEED,'directed',3,row,policy,1,decision_policy=select,before_action=runtime.begin,sampler_factory=lambda r,p:M.Sampler(r,p,runtime))
        return result,runtime
    ref,_=run('sequential');items,contexts=B.workload(tmp_path/'sequential',ref)
    records=B.B.rows_at(tmp_path/'sequential/game/records.jsonl')
    # Native fixture does not contain the real receipt's original scores.
    from test_sc25a_single_round import first_round
    for rec in records:
        if rec['kind']=='action' and rec['actor']<6:rec['detail']['mathScores']=first_round()[rec['actor']][1]['scores']
    for p in ('institutional','greedy'):
        result,runtime=run(p);assert result['decisions']==[dict(d,arm=p,winners={p:d['appliedWinner']}) for d in ref['decisions']]
        assert any(b['size']>1 for b in runtime.batches)
        assert B.live_parity(tmp_path/p,items,contexts,ref,records)
    values,_=M.dispatch(reader,items,'global',8);assert B.parity(items,values,contexts,ref,records)['passed']


def test_runtime_control_preserves_pending(tmp_path):
    s=P.Session(tmp_path);s.config=P.defaults();s.status='AWAITING_ORDER';s.pending={'id':9};s.deadline=123.;s.schedule=M.Runtime(admitted={'institutional':4})
    s.set_schedule('institutional',50);assert s.pending=={'id':9} and s.deadline==123. and s.schedule.active=='sequential'
    s.before_action(1,0);assert s.schedule.active=='institutional'


def test_profile_evidence_binding(tmp_path):
    import hashlib
    path=tmp_path/'profile.json';report=tmp_path/'report.json'
    admitted={'sequential':1,'institutional':4};identity={'fixture':'binding-only'}
    data=dict(status='PARTIAL_SCOPE_QUALIFIED',admitted=admitted,sources=M.sources(),runtimeIdentity=identity,campaigns={'switching':{'liveNumericalParity':True},'institutional':{'decisionAndTickParity':True,'liveNumericalParity':True,'batchedForwards':1,'batchSize':4}})
    report.write_text(json.dumps(data));p=dict(schema='nanojev.sc27.admission.v1',sources=M.sources(),runtimeIdentity=identity,nativeLaw={},mathematicalSources={},admitted=admitted,report=str(report),reportSHA256=hashlib.sha256(report.read_bytes()).hexdigest())
    path.write_text(json.dumps(p));assert M.read_profile(path)==p
    report.write_text('{}');assert M.read_profile(path) is None
