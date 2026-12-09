"""BC01I: regression coverage for concrete fixture defects and safe diagnostics."""
import ast
import io
import json
import math
import re
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace

import pytest

from tools import backend_completeness as bc
from tools import backend_completeness_bc01d as d
from tools import backend_completeness_bc01h as h


def load_function(filename, name, namespace):
    tree = ast.parse(h.fixture(filename))
    node = next(x for x in tree.body if isinstance(x, ast.FunctionDef) and x.name == name)
    exec(compile(ast.Module(body=[node], type_ignores=[]), filename, 'exec'), namespace)
    return namespace[name]


@pytest.mark.parametrize('received,expected', [(400,(200,)), (401,(200,201,204)), (200,(401,403))])
def test_http_assertion_status_numbers_only(received, expected):
    result = bc.probe_failure_details('private-token', f'AssertionError: {(received,expected)!r}',1)
    assert result['http_status']==received and result['expected_http_statuses']==list(expected)
    assert 'private-token' not in json.dumps(result)


def test_http_assertion_rejects_unstructured_content():
    result = bc.probe_failure_details('', 'AssertionError: (401, (200, private-token))',1)
    assert 'http_status' not in result and 'private-token' not in json.dumps(result)


@pytest.mark.parametrize('error,signal', [
    ('libXfixes.so.3: cannot open shared object file: No such file or directory','SHARED_LIBRARY_MISSING'),
    ('ERROR: No matching distribution found for package','DEPENDENCY_RESOLUTION'),
    ('exec: "/private": executable file not found in $PATH','EXECUTABLE_NOT_FOUND'),
])
def test_new_diagnostics(error,signal):
    result=bc.probe_failure_details('',error,1)
    assert signal in result['signals'] and error not in json.dumps(result)


def test_sdk_build_failure_keeps_structured_evidence(monkeypatch):
    lab=d.Lab({'images':{}},True,20,4)
    monkeypatch.setattr(lab,'image',lambda key:'sha256:fixture')
    monkeypatch.setattr(lab,'disk',lambda:None)
    monkeypatch.setattr(lab,'docker_disk',lambda:None)
    def resolve(*_): raise bc.Blocked('IMAGE_NOT_LOCAL')
    def docker(args,**kw):
        assert args[0]=='build' and 'failure_details' in kw
        kw['failure_details'].update({'exit_code':1,'signals':['DEPENDENCY_RESOLUTION']})
        raise bc.Failed('docker build exit 1')
    monkeypatch.setattr(bc,'image_id',resolve)
    monkeypatch.setattr(bc,'docker',docker)
    with pytest.raises(bc.Blocked,match='SDK_FIXTURE_BUILD_FAILED'): lab.sdk('gateway')
    assert lab.probe_failure=={'operation':'sdk_build','sdk':'gateway','exit_code':1,'signals':['DEPENDENCY_RESOLUTION']}


def test_service_start_failure_keeps_structured_evidence(monkeypatch):
    lab=d.Lab({'images':{}},False,20,4)
    def docker(args,**kw):
        kw['failure_details'].update({'exit_code':127,'signals':['EXECUTABLE_NOT_FOUND']})
        raise bc.Failed('docker run exit 127')
    monkeypatch.setattr(bc,'docker',docker)
    with pytest.raises(bc.Failed): lab.service('garage','sha256:fixture',entry='/garage')
    assert lab.probe_failure['service']=='garage' and lab.probe_failure['exit_code']==127
    assert lab.started==[lab.prefix+'-garage']


def test_gazebo_parser_uses_actual_xyz_row():
    parse=load_function('gazebo.py','parse_z',{'re':re,'math':math})
    pose='Requesting state for world [fixture]...\nModel: [8]\n- Name: ball\n- Pose [ XYZ (m) ] [ RPY (rad) ]:\n [0.000000 | 2.000000 | 10.000000]\n [0.0 | 0.0 | 0.0]\n'
    assert parse(pose)==10.
    assert parse(pose.replace('10.000000','-1.25e-1'))==-.125
    with pytest.raises(AssertionError,match='GZ_POSE_INVALID'): parse(pose.replace('10.000000','nan'))
    with pytest.raises(AssertionError,match='GZ_POSE_MISSING'): parse('Model: [8]')


def test_home_assistant_denial_accepts_plain_text_not_success(monkeypatch):
    def denied(req,**kwargs):
        raise urllib.error.HTTPError(req.full_url,401,'Unauthorized',{},io.BytesIO(b'401: Unauthorized'))
    monkeypatch.setattr(urllib.request,'urlopen',denied)
    req=load_function('home_assistant.py','req',{'u':urllib.request,'urllib':__import__('urllib'),'json':json,'base':'http://ha:8123'})
    assert req('/api/services/input_boolean/turn_off','POST',{'entity_id':'input_boolean.fixture'},'wrong',expected=(401,403)) is None
    with pytest.raises(AssertionError): req('/api/states/input_boolean.fixture',token='wrong')
    class Response:
        status=200
        def __enter__(self): return self
        def __exit__(self,*_): pass
        def read(self): return b'[]'
    monkeypatch.setattr(urllib.request,'urlopen',lambda *a,**k:Response())
    with pytest.raises(AssertionError): req('/api/services/input_boolean/turn_off','POST',{},'wrong',expected=(401,403))


def test_home_assistant_denial_still_checks_independent_state():
    tree=ast.parse(h.fixture('home_assistant.py'))
    branch=next(x for x in ast.walk(tree) if isinstance(x,ast.If) and ast.unparse(x.test)=="mode == 'unauthorized_denied'")
    calls=[]
    env={'req':lambda *a,**kw:calls.append(kw['expected']), 'state':lambda token:'off', 'p':SimpleNamespace(read_text=lambda:'valid') , 'entity':'input_boolean.fixture'}
    with pytest.raises(AssertionError): exec(compile(ast.Module(body=branch.body,type_ignores=[]),'ha','exec'),env)
    assert calls==[(401,403)]


def test_keycloak_fixtures_have_complete_profiles():
    tree=ast.parse(h.fixture('keycloak.py'))
    branch=next(x for x in ast.walk(tree) if isinstance(x,ast.If) and ast.unparse(x.test)=="mode == 'issue_oidc'")
    calls=[]
    def req(*args,**kwargs): calls.append(args[2])
    env={'admin':lambda:'admin','req':req,'pw':'fixture','login':lambda:{'access_token':'a','refresh_token':'r'},'json':json,'p':SimpleNamespace(write_text=lambda _:None)}
    exec(compile(ast.Module(body=branch.body,type_ignores=[]),'keycloak','exec'),env)
    users=calls[0]['users']; assert len(users)==2 and users[0]['realmRoles']==['fixture-read'] and 'realmRoles' not in users[1]
    assert all(x['firstName'] and x['lastName'] and x['email'] and x['emailVerified'] for x in users)


class RecordingLab:
    pw='test-fixture'; nonce='nonce'
    def __init__(self): self.calls=[]; self.r={}
    def image(self,key): return key
    def sdk(self,key): return key
    def volume(self,key): return 'fixture-'+key
    def config(self,*a): pass
    def service(self,*a,**kw): self.calls.append(('service',a,kw))
    def run(self,*a,**kw):
        self.calls.append(('run',a,kw))
        args=a[1]
        if 'status' in args and a[0]=='garage': return '0123456789abcdef  fixture'
        if 'key' in args and 'create' in args: return 'GK1234\nSecret key: abcd'
        if 'snapshot' in args: return json.dumps({'rootEntry':{'obj':str(len(self.calls))}})
        if kw.get('env',{}).get('KOPIA_PASSWORD')=='wrong-fixture-password': raise bc.Failed('docker run exit 1')
        return 'BC01D_PASS'
    def wait(self,fn,*a): return fn()
    def check(self,*a,**kw): pass
    def restart(self,*a): pass


def test_garage_scratch_explicit_executable_for_service_and_cli():
    lab=RecordingLab(); h.garage(lab,lambda k,fn:fn())
    calls=[x for x in lab.calls if x[0] in ('run','service')]
    assert calls and all(x[2]['entry']=='/garage' for x in calls)
    assert any('layout' in x[1][1] and 'apply' in x[1][1] for x in calls if x[0]=='run')


def test_kopia_correct_binary_and_password_positive_control():
    lab=RecordingLab(); h.kopia(lab,lambda k,fn:fn())
    calls=[x for x in lab.calls if x[0]=='run']; assert calls and all(x[2]['entry']=='/bin/kopia' for x in calls)
    connections=[x for x in calls if 'connect' in x[1][1]]
    assert len(connections)==2 and connections[0][2]['env']['KOPIA_PASSWORD']==lab.pw and connections[1][2]['env']['KOPIA_PASSWORD']!=lab.pw


def test_nakama_separates_access_and_refresh_keys():
    lab=RecordingLab(); h.nakama(lab,lambda k,fn:fn())
    args=next(x[1][2] for x in lab.calls if x[0]=='service' and x[1][0]=='nakama')
    assert args[args.index('--session.encryption_key')+1]!=args[args.index('--session.refresh_encryption_key')+1]


def test_changed_candidates_never_relabel_existing_passes():
    previous_passes={'kafka','redpanda','dagster','camel','pocketbase','syncthing','langfuse','ollama','opentelemetry','jaeger','schemathesis'}
    assert h.CORRECTIVE_CASES.isdisjoint(previous_passes)
    assert len(h.CASES)==31 and len(h.DEFERRED)==11
    assert len(d.COMPOSITIONS)==7
