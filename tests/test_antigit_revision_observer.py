from __future__ import annotations
import json
from pathlib import Path
import subprocess
import sys

import pytest
from main_computer.mcel_revision_ai_tool import execute_revision_ai_tool, observe_checkout, observe_registered, summarize
from main_computer.revision_service import RevisionService, RevisionError
from main_computer.executor_tool_loop import run_executor_tool_loop, ExecutorToolLoopConfig
from main_computer.models import ChatResponse

ROOT = Path(__file__).resolve().parents[1]


def git(repo, *args):
    return subprocess.check_output(['git', '-C', str(repo), *args], stderr=subprocess.PIPE)


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / 'project'; root.mkdir()
    git(root, 'init', '--initial-branch=main', '--template=')
    git(root, 'config', 'user.name', 'Fixture')
    git(root, 'config', 'user.email', 'fixture@example.invalid')
    (root / 'tracked.txt').write_text('first\n')
    (root / '.gitignore').write_text('private.bin\n')
    git(root, 'add', '.'); git(root, 'commit', '-m', 'initial')
    return root


def test_automatic_checkpoint_state_machine(repo):
    def run():
        out = subprocess.run([sys.executable, str(ROOT/'antigit.py'), 'auto', '--json'], cwd=repo,
                             capture_output=True, text=True, check=True)
        return [json.loads(line) for line in out.stdout.splitlines()]
    first = run()
    assert first[0]['event'] == 'antigit.revision.observed'
    assert first[-1]['event'] == 'antigit.snapshot.created'
    assert run()[-1]['event'] == 'antigit.snapshot.unchanged'
    (repo/'private.bin').write_bytes(b'raw ignored bytes')
    events = run()
    assert events[0]['changed_files'] == 0  # Git and raw checkpoint are independent.
    assert any(x.get('path') == 'private.bin' for x in events)
    assert events[-1]['event'] == 'antigit.snapshot.created'
    assert (repo.parent/'checkpoint/antigit_project_checkpoint/private.bin').read_bytes() == b'raw ignored bytes'
    assert run()[-1]['event'] == 'antigit.snapshot.unchanged'


def test_registered_observation_reuses_app_authority(repo, tmp_path):
    svc = RevisionService(tmp_path/'registry', [repo])
    project, _ = svc.register(str(repo), 'Fixture')
    svc.transition(project['id'], 'lock', project['version'])
    (repo/'tracked.txt').write_text('changed\n')
    (repo/'secret-name.txt').write_text('secret-content')
    index = (repo/'.git/index').read_bytes()
    receipt = execute_revision_ai_tool({'action':'revision.observe'}, service=svc,
                                       project_id=project['id'], repo_root=ROOT)
    assert receipt['project']['locked']
    assert receipt['changed_files'] == 2 and receipt['untracked_files'] == 1
    assert receipt['recommendation'] == 'review_preserve_changes'
    assert receipt['execution_authorized'] is False and not receipt['remote_observed']
    assert 'secret' not in json.dumps(receipt) and str(repo) not in json.dumps(receipt)
    assert (repo/'.git/index').read_bytes() == index
    assert observe_checkout(repo)['changed_files'] == receipt['changed_files']
    with pytest.raises(ValueError):
        execute_revision_ai_tool({'action':'revision.observe','project_id':'0'*32},service=svc,project_id=project['id'])
    with pytest.raises(RevisionError):
        observe_registered(svc, '0'*32)


@pytest.mark.parametrize('ab,expected', [('+0 -0','no_local_action'),('+1 -0','review_publication'),('+0 -1','review_integration'),('+1 -1','review_divergence'),(None,'review_tracking_configuration')])
def test_tracking_state_does_not_claim_remote_observation(ab,expected):
    receipt = summarize({'head_state':'attached'}, {'changes':[], 'headers':{'branch.ab':ab} if ab else {}})
    assert receipt['recommendation'] == expected and not receipt['remote_observed']


class Provider:
    name = model = 'fake'
    def __init__(self): self.messages = []
    def chat(self, messages):
        self.messages.append(list(messages))
        return ChatResponse(content='{"action":"revision.observe"}' if len(self.messages)==1 else '{"action":"final","content":"Observed"}', provider=self.name, model=self.model)


class NoShell:
    def run(self, *a, **k): raise AssertionError('Observation must not execute shell')


def test_ai_dispatch_requires_operator_bound_project(repo,tmp_path):
    svc = RevisionService(tmp_path/'registry', [repo]); project,_ = svc.register(str(repo),'Fixture')
    provider = Provider()
    kwargs = dict(prompt='Observe repo',context_text='',executor_backend=NoShell(),config=ExecutorToolLoopConfig(max_steps=2))
    refused = run_executor_tool_loop(provider=provider,**kwargs)
    assert not refused.ok and refused.status == 'invalid_tool_request'
    provider = Provider()
    accepted = run_executor_tool_loop(provider=provider,**kwargs,revision_observer=lambda request:execute_revision_ai_tool(request,service=svc,project_id=project['id'],repo_root=ROOT))
    assert accepted.ok and accepted.status == 'complete'
    assert any(step.kind=='revision_result' for step in accepted.steps)
    assert 'revision_result:' in provider.messages[-1][-1].content
