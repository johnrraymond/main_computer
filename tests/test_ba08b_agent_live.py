import json
import threading
from pathlib import Path

from tools.stable_hub_lab.agent_live import AgentLive, CORPUS, evidence_ok


def result(path, *, sufficient=True):
    return {'ok':True,'status':'completed','quality':{'sufficient':sufficient},
            'retrieved_context_paths':[path], 'repair_payload':{'action':'answer','answer':'Observed review',
                'citations':[{'path':path}],'files':[],'commands':[]}, 'written_paths':[], 'proposed_paths':[]}


class Manager:
    def __init__(self, results):
        self.results=iter(results); self.calls=[]
    def run(self, **kwargs):
        self.calls.append(kwargs)
        kwargs['activity_bus'].record(title='Retrieval started',status='running')
        kwargs['activity_bus'].record(title='Retrieval completed',status='completed')
        return {'result':next(self.results)}
    def stop(self, **kwargs):
        pass


def prepare(tmp_path, responses):
    repo=tmp_path/'repo'
    for name in CORPUS:
        p=repo/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text('Approved scope')
    manager=Manager(responses)
    return AgentLive(tmp_path/'reports',repo,manager), manager


def test_actual_result_controls_retry_and_handoff(tmp_path):
    agent,manager=prepare(tmp_path,[result(CORPUS[0],sufficient=False),result(CORPUS[0])])
    start=agent.control('start','Compare the documents')
    agent.thread.join(10)
    state=agent.control('status')
    assert state['status']=='review_pending',state
    assert len(manager.calls)==2
    for call in manager.calls:
        cmd=call['command'];assert cmd['mode']=='rag_assisted_thinking_v4'
        assert cmd['lab_local_temperature_zero'] is True
        assert cmd['config']['ollama_base_url']=='http://127.0.0.1:11434'
        assert not cmd['policy']['auto_apply'] and not cmd['policy']['docker_enabled']
        assert set(p.relative_to(cmd['repo_dir']).as_posix() for p in Path(cmd['repo_dir']).rglob('*.md'))==set(CORPUS)
    assert state['events'][-1]['kind']=='assistant'
    assert json.loads((agent.directory/'mission.json').read_text())==state


def test_execution_proposal_blocks_without_retry(tmp_path):
    r=result(CORPUS[0]);r['repair_payload']['commands']=[{'command':'echo example'}]
    agent,manager=prepare(tmp_path,[r]);agent.control('start','Read documents');agent.thread.join(10)
    assert agent.control('status')['status']=='blocked'
    assert len(manager.calls)==1


def test_citation_gate():
    r=result(CORPUS[0]);assert evidence_ok(r,{CORPUS[0]:'hash'})
    r['repair_payload']['citations']=[{'path':'other.md'}];assert not evidence_ok(r,{CORPUS[0]:'hash'})


def test_cancel_active_mission_and_no_duplicate_dispatch(tmp_path):
    import pytest
    agent,manager=prepare(tmp_path,[])
    entered, released=threading.Event(),threading.Event()
    def run(**kwargs):
        entered.set();assert released.wait(5);return {'result':result(CORPUS[0])}
    manager.run=run
    manager.stop=lambda **kwargs: released.set()
    agent.control('start','Review documents')
    assert entered.wait(5)
    with pytest.raises(ValueError,match='already active'):
        agent.control('start','Another review')
    agent.control('cancel');agent.thread.join(10)
    assert agent.control('status')['status']=='cancelled'
    assert agent.control('status')['events'][-1]['kind']=='assistant'
