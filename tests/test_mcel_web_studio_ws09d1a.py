"""UTF-8 container ownership evidence, without a running container daemon."""
import json
import subprocess
import sys
from types import SimpleNamespace

import pytest
from main_computer import website_project_manifest as w
from main_computer import web_studio_runtime as runtime

CID = 'a' * 64
OTHER = 'b' * 64
SITE = 'witness-site'
SERVICE = SITE + '-directus'
COMPOSE = w.site_compose_project_name(SITE)


def inspect_bytes():
    # U+2710 encodes with byte 0x90, undefined in Windows CP1252.
    return json.dumps([{'Id':CID,'Name':'/witness', 'Config':{'Labels':{
        'com.docker.compose.project':COMPOSE,'com.docker.compose.service':SERVICE,
        'witness':'✐'},'Image':'directus/directus:11.5.1'},
        'State':{'Status':'running'}}],ensure_ascii=False).encode('utf-8')


def test_container_probe_real_subprocess_utf8():
    raw = inspect_bytes()
    result = w._run_container_probe([sys.executable,'-c',f'import sys;sys.stdout.buffer.write({raw!r})'],timeout=10)
    assert json.loads(result.stdout)[0]['Config']['Labels']['witness']=='✐'
    assert result.returncode==0
    with pytest.raises(OSError,match='invalid UTF-8'):
        w._run_container_probe([sys.executable,'-c',"import sys;sys.stdout.buffer.write(bytes([255]))"],timeout=10)


@pytest.mark.parametrize('bad', [None,b'',b'[]',b'\xff',b'{}',b'[null]'])
@pytest.mark.parametrize('kind',['service','port'])
def test_incomplete_inspection_is_not_empty_ownership(monkeypatch,bad,kind):
    monkeypatch.setattr(w,'_container_args',lambda *args:list(args))
    def run(args,**kw):
        assert not kw.get('text') and not kw.get('encoding')
        return subprocess.CompletedProcess(args,0,(CID+'\n').encode() if args[0]=='ps' else bad,b'')
    monkeypatch.setattr(w.subprocess,'run',run)
    result=w._docker_containers_for_compose_service(SERVICE) if kind=='service' else w._docker_containers_publishing_port(28111)
    assert result['checked'] is False and result['owners']==[]


@pytest.mark.parametrize('attached',[CID,OTHER,None])
def test_utf8_volume_admission_preserves_ownership_boundary(tmp_path,monkeypatch,attached):
    monkeypatch.setattr(w,'_container_args',lambda *args:list(args))
    def run(args,**kw):
        assert not kw.get('text') and not kw.get('encoding')
        if args[0]=='inspect': out=inspect_bytes()
        elif args[0]=='ps' and any(v.startswith('volume=') for v in args):
            out=None if attached is None else (attached+'\n').encode()
        elif args[0]=='ps':out=(CID+'\n').encode()
        else:pytest.fail('unexpected mutation or probe: '+str(args))
        return subprocess.CompletedProcess(args,0,out,b'')
    monkeypatch.setattr(w.subprocess,'run',run)
    connection={'service_name':SERVICE,'public_port':28111,'database_volume':SITE+'_directus_database','uploads_volume':SITE+'_directus_uploads','mode':'create_new'}
    if attached==CID:
        runtime.verify_start_scope(tmp_path,SimpleNamespace(id=SITE),connection)
    else:
        with pytest.raises(w.WebsiteProjectError,match='Foreign volume' if attached else 'inspection unavailable'):
            runtime.verify_start_scope(tmp_path,SimpleNamespace(id=SITE),connection)
