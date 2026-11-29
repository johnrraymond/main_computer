"""Migration failures distinguish engine, image and container without secret logging."""
import json
import subprocess
from types import SimpleNamespace

import pytest

from main_computer import gofer_service as g
from tools import mcel_email_gofer_migrate as tool


def failed(monkeypatch, stderr):
    monkeypatch.setattr(g.subprocess, 'run', lambda *a, **k:
                        SimpleNamespace(returncode=1, stdout='secret output', stderr=stderr))


def test_windows_engine_failure_is_not_missing_image(monkeypatch):
    failed(monkeypatch, 'error during connect: open //./pipe/dockerDesktopLinuxEngine: The system cannot find the file specified')
    with pytest.raises(g.GoferDockerError) as info:
        g.docker('image', 'inspect', 'private-value', allow_missing=True)
    assert str(info.value) == 'GOFER_DOCKER_COMMAND_FAILED'
    assert info.value.diagnostic() == {'operation':'image inspect', 'reason':'ENGINE_CONNECTION_FAILED', 'returncode':1}


@pytest.mark.parametrize('role,code', [('candidate','BUILT'), ('configured','CONFIGURED'), ('previous','PREVIOUS')])
def test_missing_image_is_role_specific(monkeypatch, role, code):
    failed(monkeypatch, 'Error response from daemon: No such image: private-value')
    with pytest.raises(g.GoferError, match=f'GOFER_ATOMIC_{code}_IMAGE_MISSING'):
        tool.inspect_image('private-value', role=role)


def test_install_diagnostics_do_not_leak_arguments_or_stderr(monkeypatch, tmp_path, capsys):
    failed(monkeypatch, 'permission denied password=do-not-log@example.test')
    monkeypatch.setattr(tool, 'activate', lambda *a: pytest.fail('activation attempted'))
    assert tool.main(['install','--root',str(tmp_path),'--authorize-gofer-replacement']) == 2
    output = capsys.readouterr().out
    assert '"operation": "image inspect"' in output
    assert '"reason": "ACCESS_DENIED"' in output
    assert 'GOFER_DOCKER_COMMAND_FAILED' in output
    assert 'do-not-log' not in output and 'secret output' not in output


def test_timeout_does_not_retain_subprocess_args(monkeypatch):
    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired(['docker','exec','secret'], 30, stderr='secret')
    monkeypatch.setattr(g.subprocess,'run',timeout)
    with pytest.raises(g.GoferDockerError) as info:
        g.docker('exec','private','secret')
    assert info.value.diagnostic()['reason'] == 'COMMAND_TIMEOUT'
    assert 'secret' not in str(info.value)


def test_diagnose_is_read_only_when_candidate_missing(monkeypatch, tmp_path, capsys):
    calls=[]
    image='sha256:'+'a'*64
    record={'installation':'x','image':image}
    monkeypatch.setattr(g,'state',lambda root: (tmp_path/'service.json',record))
    monkeypatch.setattr(g,'inspect',lambda rec: {'State':{'Running':True}})
    def docker(*args, **kwargs):
        calls.append(args)
        if args[0]=='version': return '29.0'
        assert args[:2]==('image','inspect')
        if args[2]==image:
            return json.dumps([{'Config':{'Labels':{'com.main-computer.gofer.base':g.IMAGE,tool.LOCAL_SOURCE_LABEL:tool.LOCAL_SOURCE_VERSION}}}])
        return None
    monkeypatch.setattr(g,'docker',docker)
    assert tool.main(['diagnose','--root',str(tmp_path)])==2
    out=capsys.readouterr().out
    assert 'configured READY' in out and 'candidate MISSING' in out and 'container RUNNING' in out
    assert len(calls)==3


def test_migrate_checks_image_before_provider_inventory(monkeypatch,tmp_path):
    monkeypatch.setattr(g,'state',lambda root: (tmp_path/'service.json',{'image':'sha256:'+'a'*64}))
    monkeypatch.setattr(g,'docker',lambda *a,**k:None)
    monkeypatch.setattr(tool.public,'atomic_inventory',lambda root:pytest.fail('provider inventory attempted'))
    assert tool.main(['migrate','--root',str(tmp_path),'--authorize-enrollment'])==2
