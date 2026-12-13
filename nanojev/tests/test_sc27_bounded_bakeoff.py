import json
from types import SimpleNamespace
import pytest
from tools import nanojev_sc27_schedule_bakeoff as B
from test_sc25a_single_round import MockReader, first_round
from test_sc25_game_smoke import native_fixture


class Reader(MockReader):
    device='cpu'
    torch=SimpleNamespace(OutOfMemoryError=MemoryError)
    def prepare(self):
        self.calls+=2
        return {'deltaSHA256':'fixture-donor'}


def fixture_precheck(tmp_path,monkeypatch):
    initial=native_fixture(monkeypatch);r=Reader();S=B.S
    extras=S.extra_rows(S.DEFAULT_DIALS,20.);matrix=S.validate_design(S.design())
    folder=tmp_path/'precheck-20x'
    S.native_run(r,folder,B.A.SEED,'directed',extras[2],matrix,initial,supplemental=extras)
    row=S.configured_row(36,20.,S.DEFAULT_DIALS,'Calibrated game');row['phaseGains']={'beginning':85.,'middle':11.,'endgame':35.}
    return initial,r,folder,row


def test_precheck_sample_and_aliases(tmp_path,monkeypatch):
    _,r,folder,row=fixture_precheck(tmp_path,monkeypatch)
    items,contexts=B.precheck_workload(folder,row)
    assert len(items)==270 and len(contexts)==3
    assert B.frozen_parity(items,{i['index']:i['expected'] for i in items},contexts,row)['passed']
    for n in (1,2,8,128):
        sig=lambda p:B.batch_signature(B.group_plan(items,p,n))
        assert sig('institutional')==sig('civilization')==sig('global')
        if n==1:assert sig('institutional')==sig('greedy')
    assert all(len({(i['round'],i['actor']) for i in g})==1 for g in B.group_plan(items,'greedy',128))


def test_checkpoint_resume_exact_batch(tmp_path,monkeypatch):
    _,r,folder,row=fixture_precheck(tmp_path,monkeypatch);items,ctx=B.precheck_workload(folder,row)
    groups=B.group_plan(items,'institutional',8);checkpoint=tmp_path/'sweep';calls=[]
    def forward(reader,req):
        calls.append(len(req))
        if len(calls)==3:raise KeyboardInterrupt
        return [reader.forward(*x) for x in req]
    monkeypatch.setattr(B.M,'batch_forward',forward)
    with pytest.raises(KeyboardInterrupt):B.sweep(r,items,ctx,row,groups,checkpoint)
    assert len(B.read_json(checkpoint/'checkpoint.json')['batches'])==2
    before=r.calls;res=B.sweep(r,items,ctx,row,groups,checkpoint)
    assert res['status']=='PASS' and r.calls-before==270-16
    before=r.calls;assert B.sweep(r,items,ctx,row,groups,checkpoint)==res and r.calls==before
    with pytest.raises(ValueError,match='CHECKPOINT_PLAN_DRIFT'):B.sweep(r,items,ctx,row,B.group_plan(items,'institutional',4),checkpoint)


def test_one_round_keeps_full_sampling(tmp_path,monkeypatch):
    initial,r,folder,row=fixture_precheck(tmp_path,monkeypatch);S=B.S
    settings={role:('plus','plus') for role in B.E.ROLES};targets=dict(beginning=33.,middle=33.,endgame=51.)
    def select(d,inc,phase,turn,sampler,row,limit):return B.E.select(d,inc,phase,turn,sampler,row,limit,mode='combined',settings=settings,targets=targets)
    arm=B.T.run_arm(r,tmp_path/'single',initial,B.A.SEED,'directed',1,row,'sequential',1,decision_policy=select,phase_route=['beginning'])
    assert len(arm['decisions'])==6 and arm['game']['replayTransitions']==19
    assert arm['modelCalls']==90*sum(len(d['pairs']) for d in arm['decisions'])+4
    assert all(d['phase']=='beginning' for d in arm['decisions'])


def test_bounded_run_reuses_completed_campaigns(tmp_path,monkeypatch):
    initial,reader,folder,row=fixture_precheck(tmp_path,monkeypatch);T=B.T;S=B.S
    import shutil
    def prepare(args,root,plan,**kw):
        shutil.copytree(folder,root/'precheck-20x')
        kw['prepared_callback'](reader,initial,row,dict(nativeLaw={},mathematicalSources={},precheck={'status':'PASS'},calibration={'status':'PASS'}));return 0
    monkeypatch.setattr(T,'execute',prepare);monkeypatch.setattr(T.PC,'runtime_identity',lambda r,a:{'fixture':True})
    monkeypatch.setattr(B.M,'batch_forward',lambda r,req:[r.forward(*x) for x in req]);monkeypatch.setattr(B.M,'PROFILE',tmp_path/'admission.json')
    # The pre-existing native fixture lacks timing and math-score details;
    # supplement these test-only receipts. Real timing has its own tests.
    original=T.G.campaign
    def campaign(out,*a,**kw):
        result=original(out,*a,**kw);path=out/'records.jsonl';rs=B.B.rows_at(path)
        for rec in rs:
            if rec['kind']=='action' and rec['actor']<6:rec['detail']['mathScores']=first_round()[rec['actor']][1]['scores']
        path.write_text('\n'.join(json.dumps(r) for r in rs),encoding='utf-8');return result
    monkeypatch.setattr(T.G,'campaign',campaign);monkeypatch.setattr(B.B,'summarize',lambda *a:{'status':'FIXTURE'})
    args=SimpleNamespace(seed=B.A.SEED,scenario='directed',turns=1,pairs=1,batch_sizes=[1,2],device='cpu',threads=1)
    root=tmp_path/'run';assert B.run(args,root)==0
    result=B.read_json(root/'schedule-report.json');assert result['admitted']=={'sequential':1,'institutional':2,'greedy':2}
    assert result['campaigns']['switching']['allDirectedTransitions'] and B.M.read_profile() is not None
    assert result['uniqueFrozenMeasurements']==3
    before=reader.calls;assert B.run(args,root)==0
    # Only donor preparation and the small directed handoff checks repeat.
    assert reader.calls-before==14
    assert len(list((root/'live'/'sequential').glob('attempt-*')))==1
