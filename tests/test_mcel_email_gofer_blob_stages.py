import json
import subprocess
from types import SimpleNamespace
from pathlib import Path
import pytest
from tools import mcel_email_gofer_migrate as m


def test_named_timeout_does_not_leak_command(capsys):
    def timeout(): raise subprocess.TimeoutExpired(['PRIVATE TOKEN'], 12)
    with pytest.raises(m.g.GoferError,match='GOFER_ATOMIC_BLOB_HOST_CAPABILITY_TIMEOUT'):
        m.blob_stage('host-capability',timeout)
    out=capsys.readouterr().out
    assert 'host-capability BEGIN' in out and 'host-capability TIMEOUT' in out
    assert 'PRIVATE TOKEN' not in out


def test_container_results_survive_host_timeout(monkeypatch,capsys):
    root=Path('.')
    monkeypatch.setattr(m.g,'state',lambda _: (root,{}))
    monkeypatch.setattr(m,'require_local_image',lambda _:None)
    monkeypatch.setattr(m.g,'inspect',lambda *a,**k:None)
    monkeypatch.setattr(m.migration,'journal_path',lambda _:root)
    monkeypatch.setattr(m.migration,'load',lambda _:{'accounts':{'private':{'phase':'enrolled','account':'1','slot':'a'*64}}})
    monkeypatch.setattr(m.g,'authenticated',lambda *a:SimpleNamespace(sending_accounts=lambda:{'1':{'email':'private@atomicmail.ai'}}))
    monkeypatch.setattr(m.g,'container_name',lambda _: 'test-container')
    monkeypatch.setattr(m.migration,'report_sync_signals',lambda _:{})
    calls=[]
    def probe(cmd,**kwargs):
        calls.append('container')
        assert json.loads(kwargs['input'])=={'expected':'private@atomicmail.ai','slot':'a'*64}
        assert kwargs['timeout']==90
        return SimpleNamespace(returncode=0,stdout=json.dumps({'samples':[{'download':{'identity_match':True}}]}))
    monkeypatch.setattr(m.subprocess,'run',probe)
    def mint(*a):
        calls.append('host')
        raise subprocess.TimeoutExpired(['secret'],12)
    monkeypatch.setattr(m,'fresh_host_token',mint)
    assert m.diagnose_blob(root)==0
    assert calls==['container','host']
    out=capsys.readouterr().out
    assert 'container-gofer-token {"samples"' in out
    assert 'GOFER_ATOMIC_BLOB_HOST_CAPABILITY_TIMEOUT' in out
    assert 'private@atomicmail.ai' not in out and 'secret' not in out


def test_renewal_report_redacts_unknown_fields(monkeypatch,capsys):
    token='a.b.c'
    raw={'token':token,'session_valid':True,'capability_valid':True,'sdk':{'result':'OK','ms':120,'secret':'private'},'arbitrary':'private'}
    monkeypatch.setattr(m.subprocess,'run',lambda *a,**kw:SimpleNamespace(returncode=0,stdout=json.dumps(raw)))
    assert m.renew_blob_token('container','a'*64,'private@atomicmail.ai')==token
    out=capsys.readouterr().out
    assert '"result": "OK"' in out and 'private' not in out and token not in out


def test_renewal_failure_does_not_return_token(monkeypatch,capsys):
    monkeypatch.setattr(m.subprocess,'run',lambda *a,**kw:SimpleNamespace(returncode=0,stdout=json.dumps({'error':'SESSION_RENEWAL_NOT_VERIFIED','sdk':{'result':'AUTH_REJECTED'},'token':'a.b.c'})))
    assert m.renew_blob_token('container','a'*64,'private@atomicmail.ai') is None
    assert 'AUTH_REJECTED' in capsys.readouterr().out


def test_expired_sessions_trigger_isolated_renewal(monkeypatch,capsys):
    root=Path('.')
    monkeypatch.setattr(m.g,'state',lambda _: (root,{}))
    monkeypatch.setattr(m,'require_local_image',lambda _:None)
    monkeypatch.setattr(m.g,'inspect',lambda *a,**k:None)
    monkeypatch.setattr(m.migration,'journal_path',lambda _:root)
    monkeypatch.setattr(m.migration,'load',lambda _:{'accounts':{'private':{'phase':'enrolled','account':'1','slot':'a'*64}}})
    monkeypatch.setattr(m.g,'authenticated',lambda *a:SimpleNamespace(sending_accounts=lambda:{'1':{'email':'private@atomicmail.ai'}}))
    monkeypatch.setattr(m.g,'container_name',lambda _: 'test-container')
    monkeypatch.setattr(m.migration,'report_sync_signals',lambda _:{})
    monkeypatch.setattr(m.shutil,'which',lambda _:None)
    def mint(*a):raise m.g.GoferError('GOFER_ATOMIC_HOST_MINT_HTTP_401')
    monkeypatch.setattr(m,'fresh_host_token',mint)
    calls=[]
    def probe(cmd,**kw):
        inp=json.loads(kw['input']);calls.append(inp)
        report={'error':'SESSION_EXPIRED_OR_INVALID'} if 'slot' in inp else {'samples':[{'download':{'identity_match':True}}]}
        return SimpleNamespace(returncode=0,stdout=json.dumps(report))
    monkeypatch.setattr(m.subprocess,'run',probe)
    monkeypatch.setattr(m,'renew_blob_token',lambda *a:'a.b.c')
    assert m.diagnose_blob(root)==0
    assert len(calls)==2 and calls[1]['token']=='a.b.c'
    out=capsys.readouterr().out
    assert 'existing-account-renewal OK' in out and 'a.b.c' not in out
