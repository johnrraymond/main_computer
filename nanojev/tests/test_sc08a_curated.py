import json
from pathlib import Path
import pytest
from tools.sc08.curated import CHALLENGES
from tools.sc08.authored_solvers import SOLVERS
from tools.sc08.experiment import Component,trial
from tools import nanojev_sc08a_curated_smoke as smoke

@pytest.mark.parametrize('item',CHALLENGES,ids=lambda c:c.id)
def test_public_laws_and_constructive_witness(item):
    c=Component(item.source,item.verifier)
    sample,held=smoke.instances(8082026,CHALLENGES.index(item))
    p=smoke.prompt(item,c.initial(*sample))
    assert p['user']['publicComponentSource']==item.source
    assert 'verifier' not in p['user'] and 'witness' not in p['user']
    assert 'holdoutSeeds' not in p['user']
    for seed,n in held:
        r=smoke.run_trial(c,'reference',seed,n,item.witness)
        assert r['success'],r
        assert r['oracleCalls']==0
        assert not c.won(c.initial(seed,n))
        assert SOLVERS[item.id][1]!=item.witness
        candidate=smoke.run_trial(c,'authored',seed,n,SOLVERS[item.id][1])
        assert candidate['success'],candidate

def test_unattended_default_runs_all_and_resumes(tmp_path,monkeypatch):
    def fail(*args,**kw):pytest.fail('unattended smoke attempted input or network')
    monkeypatch.setattr(smoke,'urlopen',fail)
    monkeypatch.setattr('builtins.input',fail)
    assert smoke.main(['--run-dir',str(tmp_path)])==0
    report=json.loads((tmp_path/'report.json').read_text())
    assert report['status']=='COMPLETE' and report['completed']==10
    assert report['solverProvenance']=='OFFLINE_AUTHORED_ALGORITHMS_NOT_LIVE_AI'
    assert report['summary']['authored']['trials']==20
    assert report['summary']['authored']['successes']==20
    assert sum(len(r['controls']) for r in report['results'])==100
    assert [r['releaseTurn'] for r in report['results']]==list(range(4,41,4))
    assert report['gameTimeline']['qualified']['turn']==44
    assert report['gameTimeline']['qualified']['metrics']['invalid']==0
    for c in CHALLENGES:
        assert (tmp_path/c.id/'prompt.txt').is_file()
        assert (tmp_path/c.id/'completed.json').is_file()
        assert not (tmp_path/c.id/'model-request.json').exists()
    monkeypatch.setattr(smoke,'run_trial',fail)
    assert smoke.main(['--run-dir',str(tmp_path),'--paste'])==0
    assert json.loads((tmp_path/'report.json').read_text())['completed']==10


def test_one_request_and_no_retry(tmp_path,monkeypatch):
    store=smoke.Store(tmp_path);calls=[]
    def fail(req,**kw):
        calls.append(json.loads(req.data));raise TimeoutError('mock timeout')
    monkeypatch.setattr(smoke,'urlopen',fail)
    p={'system':'test','user':{'test':1}}
    for _ in range(2):
        r=smoke.request_model(store,'test',p,'mock','http://localhost:11434',10)
        assert r['status']=='ERROR'
    assert len(calls)==1
    assert calls[0]['options']['num_ctx']==4096 and calls[0]['options']['num_predict']==1024
    assert calls[0]['keep_alive']==0

def test_interrupted_request_not_relaunched(tmp_path,monkeypatch):
    store=smoke.Store(tmp_path);store.write('test/model-request.json',{})
    monkeypatch.setattr(smoke,'urlopen',lambda *args,**kw:pytest.fail('unexpected retry'))
    r=smoke.request_model(store,'test',{'system':'test','user':{}},'mock','http://localhost:11434',10)
    assert r['error']=='INTERRUPTED_MODEL_REQUEST_NOT_RETRIED'

def test_timeline_authority_and_staggered_turns():
    r=smoke.timeline(8082026,[{'id':c.id,'qualified':True} for c in CHALLENGES])
    assert [e['turn'] for e in r['qualified']['events']]==list(range(4,41,4))
    assert r['control']['turn']==r['qualified']['turn']==44
    assert all(e['status']=='NOT_AUTHORIZED' for e in r['control']['events'])
    assert any(e['status']=='ORDER_EXECUTED' for e in r['qualified']['events'])
    assert r['qualified']['metrics']['invalid']==r['control']['metrics']['invalid']==0

def test_local_mock_freezes_one_solver_and_advances(tmp_path,monkeypatch):
    import io
    calls=[]
    def response(req,**kw):
        calls.append(req)
        return io.BytesIO(json.dumps({'model':'mock','message':{'content':json.dumps({'source':CHALLENGES[0].witness,'abstraction':'mock reference only'})},'eval_count':100}).encode())
    monkeypatch.setattr(smoke,'urlopen',response)
    assert smoke.main(['--run-dir',str(tmp_path),'--local','--model','mock'])==0
    r=json.loads((tmp_path/'report.json').read_text())
    assert len(calls)==1 and r['completed']==1 and r['results'][0]['qualified']
    assert (tmp_path/CHALLENGES[0].id/'frozen.json').is_file()
    assert not (tmp_path/CHALLENGES[1].id).exists()
    assert smoke.main(['--run-dir',str(tmp_path),'--show-prompt'])==0
    assert len(calls)==1 and (tmp_path/CHALLENGES[1].id/'prompt.txt').is_file()
