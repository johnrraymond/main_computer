import copy
import json
from types import SimpleNamespace
import pytest
from tools import nanojev_sc27a_schedule_bakeoff as B
from test_sc25_game_smoke import native_fixture
from test_sc25a_single_round import MockReader


def events_for(records):
    """Deterministic timing fixture, never reported as live throughput."""
    ns=1000;events=[dict(kind='initial',elapsedNs=ns,sinceStartNs=ns)]
    for step,r in enumerate(records,1):
        t=(step-1)//19+1;ns+=1000
        if r['kind']=='action':
            actor=r['actor'];detail=(r.get('detail') or {}).get('experimental') or {}
            events.append(dict(kind='action',step=step,round=t,actor=actor,polity=actor//6,key=r['key'],
                policyPath='subject-planner' if actor<6 else 'native-opponent',elapsedNs=1000,decisionNs=800,planningNs=700,scoringNs=100,
                commitNs=150,recordNs=50,modelCalls=detail.get('modelCalls',0),sinceStartNs=ns))
        else:
            events.append(dict(kind='tick',step=step,round=t,elapsedNs=1000,sinceStartNs=ns))
            events.append(dict(kind='round',round=t,elapsedNs=19000,sinceStartNs=ns))
    events.append(dict(kind='replay',elapsedNs=500,sinceStartNs=ns+500,transitions=len(records)))
    return events


def test_preview_is_headless_and_no_winner(capsys):
    assert B.main([])==0
    plan=json.loads(capsys.readouterr().out)
    assert plan['inventory']['noSchedulerWinner'] and plan['inventory']['runtimeSwitchingRequired']
    assert plan['inventory']['policies']['sequential']=='REFERENCE'
    assert set(plan['inventory']['policies'].values())=={'REFERENCE','PLANNED'}
    with pytest.raises(SystemExit):B.main(['--run','--mode','neural'])
    with pytest.raises(SystemExit):B.main(['--mode','neural','--turns','1'])


def test_report_receipt_bijection_and_speed_accounting(tmp_path,monkeypatch):
    native_fixture(monkeypatch)
    g=B.G.campaign(tmp_path/'math','directed',B.A.SEED,3,4,'math',planner=B.X.planner_for('relative'))
    records=B.rows_at(tmp_path/'math/records.jsonl');events=events_for(records)
    r=B.summarize(events,records,g)
    assert r['actions']==54 and r['ticks']==3 and r['nativeReplay']=='PASS'
    assert r['committedActionsPerSecond']==pytest.approx(54/(57000/1e9))
    assert all(p['activeTurn']['medianSeconds']==pytest.approx(6000/1e9) for p in r['polity'].values())
    assert r['polity']['1']['modelCalls']==0 and not r['speedAdmission']
    invalid=copy.deepcopy(events);invalid[1]['key']='bad'
    with pytest.raises(ValueError,match='SC27_ACTION_IDENTITY'):B.summarize(invalid,records,g)
    invalid=copy.deepcopy(events);invalid[7]['modelCalls']=1
    with pytest.raises(ValueError,match='SC27_RIVAL_INFERENCE_DRIFT'):B.summarize(invalid,records,g)
    with pytest.raises(ValueError,match='SC27_TIMING_COVERAGE'):B.summarize(events[:-1],records,g)


class Reader(MockReader):
    device='cpu';identity={'fixture':True}
    def forward(self,q,level=0,capture=False):
        assert not capture
        return super().forward(q,level)


def test_reader_preserves_native_calls_and_outputs(tmp_path):
    reader=Reader();path=tmp_path/'calls.jsonl';timed=B.TimedReader(reader,path)
    assert timed.prepare()=={'mock':True}
    question='Option A: foo. Option B: bar. Which option'
    a=timed.forward(question,1);b=timed.forward(question,0)
    assert a['inputSHA256']==b['inputSHA256'] and timed.calls==4
    timed.assert_frozen();r=timed.summary(3,4)
    assert r['gameplayCalls']==3 and r['restorationCalls']==1 and r['initialMemory'] is None
    assert r['forward']['count']==r['restoration']['count']==1
    assert sum(e['modelCalls'] for e in B.rows_at(path))==4


@pytest.mark.parametrize('mode,target',[('math','0'),('neural','0'),('neural','1')])
def test_headless_runner_uses_existing_campaign_contract(tmp_path,monkeypatch,mode,target):
    native_fixture(monkeypatch);original=B.G.campaign
    def campaign(folder,*a,on_timing=None,**kw):
        game=original(folder,*a,**kw)
        if on_timing:
            for e in events_for(B.rows_at(folder/'records.jsonl')):on_timing(e)
        return game
    monkeypatch.setattr(B.G,'campaign',campaign)
    monkeypatch.setattr(B.S.B.S,'law_hashes',lambda:{})
    monkeypatch.setattr(B.X.P,'source_hashes',lambda:{})
    monkeypatch.setattr(B.X,'source_hashes',lambda:{})
    monkeypatch.setattr(B.A,'load_reader',lambda args:Reader())
    monkeypatch.setattr(B,'ROOT',tmp_path)
    assert B.main(['--run','--smoke-routing','--mode',mode,'--turns','3','--target-pp',target,'--target-composed-endgame',target])==0
    root=next(tmp_path.iterdir());r=json.loads((root/'benchmark-report.json').read_text())
    assert r['status']=='REFERENCE_COMPLETE' and r['campaigns']['math']['actions']==54
    assert not r['runtimeSchedulerSwitchingImplemented'] and not r['qualifiedSchedulers']
    assert not (root/'replay.html').exists()
    if mode=='neural':
        assert r['precheck']['status']=='PASS'
        combined=r['campaigns']['combined'];assert (combined['inference']['gameplayCalls']==0)==(target=='0')
        assert combined['frozenWorkload']['status']==('NO_SAMPLED_PAIRS' if target=='0' else 'FROZEN_WORKLOAD_RECORDED')
        if target!='0':assert combined['frozenWorkload']['requests']==combined['inference']['gameplayCalls']-2


def test_native_control_preserves_commit_observer(tmp_path,monkeypatch):
    # Native campaign orchestration itself: use a tiny deterministic engine to
    # verify timing callbacks coexist with on_commit and never change receipts.
    state={'systems':[{'id':i,'owner':i//6,'kind':'capital' if i%6==0 else 'farm'} for i in range(18)],'n':0}
    class Game:
        def call(self,op,**kw):
            assert op=='start';return copy.deepcopy(state)
        def close(self):pass
    def native(variant,op,**kw):
        s=copy.deepcopy(kw['state'])
        if op=='legal':return dict(keys=['wait'],orders=[{'k':'wait'}],stateHash=str(s['n']))
        s['n']+=1
        if op=='apply':return dict(state=s,receipt={'n':s['n']})
        if op=='tick':return dict(state=s,summary={'totals':[{}, {}, {}],'metrics':{},'invariants':True})
        raise AssertionError(op)
    monkeypatch.setattr(B.G,'Game',Game);monkeypatch.setattr(B.G,'spec_for',lambda *a:{})
    monkeypatch.setattr(B.G.B,'game',native);monkeypatch.setattr(B.G.B,'validate_state',lambda s:None)
    monkeypatch.setattr(B.G,'opponent',lambda *a:'wait')
    def planner(w,_):return native('current','legal',state=w.state,actor=w.actor),dict(scores=[0.])
    events=[];commits=[]
    common=('directed',B.A.SEED,2,4,'math')
    a=B.G.campaign(tmp_path/'a',*common,planner=planner)
    b=B.G.campaign(tmp_path/'b',*common,planner=planner,on_timing=events.append,on_commit=lambda s,r,i,actor:commits.append((i,r)))
    ra=B.rows_at(tmp_path/'a/records.jsonl');rb=B.rows_at(tmp_path/'b/records.jsonl')
    assert a['finalState']==b['finalState'] and ra==rb and [r for i,r in commits]==rb
    assert B.summarize(events,rb,b)['actions']==36
