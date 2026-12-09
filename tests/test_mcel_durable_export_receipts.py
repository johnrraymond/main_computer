"""Source-linked production receipt handlers; disposable gateway/library only.
The game manifest is not present in some exports, so compile exact handler
methods without importing unrelated Viewport/game initialization.
"""
from __future__ import annotations
import ast
import io
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import uuid
from http import HTTPStatus
from types import SimpleNamespace
import zipfile
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from main_computer.hardened_ingress import AssertionVerifier, issue_assertion, admit, HEADER
from main_computer.mcel_navigation_receipts import EXPORT_ROUTE, LOOKUP_ROUTE, ExportLedger, for_handler, ReceiptError
from main_computer.onlyoffice_programs import program_path, variables_xlsx
KEY=b'e'*32
TOKEN='disposable-session-'+('a'*32)
REQUEST={'variables':{'total':42,'literal':'=1+2'},'source':{'thread_id':'thread-one'}}


def source_mixin(filename,name,methods):
    p=ROOT/'main_computer'/filename
    cls=next(n for n in ast.parse(p.read_text(encoding='utf-8')).body if isinstance(n,ast.ClassDef) and n.name==name)
    cls.body=[n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name in methods]
    assert {n.name for n in cls.body}==methods
    scope=globals().copy();exec(compile(ast.Module(body=[cls],type_ignores=[]),str(p),'exec'),scope)
    return scope[name]


Chat=source_mixin('viewport_routes_chat_console.py','ViewportChatConsoleRoutesMixin',{'_chat_console_clean_shared_variables','_handle_chat_console_shared_variables_export'})
Office=source_mixin('viewport_routes_onlyoffice.py','ViewportOnlyOfficeRoutesMixin',{'_handle_onlyoffice_import_chat_variables','_onlyoffice_root'})


class Headers(dict):
    def get_all(self,k,default=None):return [self[k]] if k in self else default or []


class Sessions:
    def __init__(self):self.tokens={TOKEN}
    def valid(self,token):return token in self.tokens


class Handler(Chat,Office):
    def __init__(self,root,key=KEY):
        self.sessions=Sessions()
        self.server=SimpleNamespace(debug_root=Path(root),config=SimpleNamespace(onlyoffice_storage_root=Path('workbooks')),signal=lambda *a,**k:None,mc_gateway_verifier=AssertionVerifier(SimpleNamespace(key=key,sessions=self.sessions)))
    def _read_json(self):return json.loads(self.rfile.read())
    def _send_json(self,data,status=HTTPStatus.OK):self.result=int(status),data
    def call(self,route,body,*,token=TOKEN,signed=True,alter=False):
        raw=json.dumps(body).encode();self.path=route;self.rfile=io.BytesIO(raw);self.headers=Headers({'Host':'127.0.0.1:8765','Content-Length':str(len(raw))})
        if signed:self.headers[HEADER]=issue_assertion(self.server.mc_gateway_verifier.authority.key,session=token,method='POST',path=route,body=raw+b' ' if alter else raw,host=self.headers['Host'])
        if admit(self,'POST'):
            (self._handle_chat_console_shared_variables_export if route==EXPORT_ROUTE else self._handle_onlyoffice_import_chat_variables)()
        return self.result


def op():return uuid.uuid4().hex

def submit(h,id,**kw):return h.call(EXPORT_ROUTE,{'operation_id':id,**REQUEST},**kw)

def lookup(h,id,**kw):return h.call(LOOKUP_ROUTE,{'blob_id':id},**kw)

def books(h):return list(h._onlyoffice_root().glob('*.xlsx'))


@pytest.fixture(autouse=True)
def hardened(monkeypatch):monkeypatch.setenv('MAIN_COMPUTER_HARDENED_CANDIDATE','1')


def test_real_handlers_retry_literal_thread_and_fresh_process(tmp_path):
    h=Handler(tmp_path);id=op();code,r=submit(h,id);assert code==200,r
    assert submit(Handler(tmp_path),id)==(200,r)
    assert lookup(Handler(tmp_path),id)==(200,r)
    assert len(books(h))==1 and books(h)[0].name==r['path']
    with zipfile.ZipFile(books(h)[0]) as z:
        xml=z.read('xl/worksheets/sheet1.xml');assert b'=1+2' in xml and b'<f>' not in xml
    assert json.loads(program_path(h._onlyoffice_root(),books(h)[0]).read_text())['thread']=='thread-one'
    assert h.call(EXPORT_ROUTE,{'operation_id':id,'resume':True})==(200,r)
    assert submit(h,op())[0]==200 and len(books(h))==2


def test_verified_owner_revocation_and_immutable_payload(tmp_path,monkeypatch):
    h=Handler(tmp_path);id=op();assert submit(h,id,signed=False)[0]==401
    assert submit(h,id,alter=True)[0]==401
    assert not books(h)
    assert submit(h,id)[0]==200
    assert h.call(EXPORT_ROUTE,{'operation_id':id,**{**REQUEST,'variables':{'total':43}}})[1]['error']=='PAYLOAD_CONFLICT'
    other=Handler(tmp_path,b'o'*32);assert lookup(other,id)[0]==404 and submit(other,id)[0]==404
    h.sessions.tokens.clear();assert lookup(h,id)[0]==401
    new='replacement-session-'+('b'*32);h.sessions.tokens.add(new);assert lookup(h,id,token=new)[0]==200
    monkeypatch.setenv('MAIN_COMPUTER_HARDENED_CANDIDATE','0');assert lookup(h,id)[0]==401
    assert len(books(h))==1


def test_destination_never_executes_reserved_unknown_or_legacy(tmp_path):
    h=Handler(tmp_path);id=op();assert lookup(h,id)[0]==404
    # Obtain authority via the real signed ingress, then create only a reservation.
    assert submit(h,op(),signed=False)[0]==401
    owner=hmac.new(KEY,b'MC-NAVIGATION-OWNER-V1',hashlib.sha256).hexdigest();h.mc_navigation_owner=owner
    ledger,_=for_handler(h);ledger.reserve(owner,id,REQUEST['variables'],REQUEST['source'])
    assert lookup(h,id)[1]['error']=='HANDOFF_RESERVED' and not books(h)
    legacy=op();p=tmp_path/'chat_console_shared_variables';p.mkdir();(p/(legacy+'.json')).write_text(json.dumps({'kind':'chat-console-shared-variables',**REQUEST}))
    assert lookup(h,legacy)[0]==404 and not books(h)
    assert h.call(EXPORT_ROUTE,{'operation_id':id,'resume':True})[0]==200 and len(books(h))==1


def test_completed_receipt_never_overwrites_or_recreates(tmp_path):
    h=Handler(tmp_path);id=op();_,r=submit(h,id);p=books(h)[0];edited=variables_xlsx({'edited':999});p.write_bytes(edited)
    assert lookup(h,id)==(200,r) and submit(h,id)==(200,r) and p.read_bytes()==edited
    p.unlink();assert lookup(h,id)[0]==410 and submit(h,id)[0]==410 and not p.exists()


def test_collision_and_invalid_request_fail_closed(tmp_path):
    h=Handler(tmp_path);id=op();owner=hmac.new(KEY,b'MC-NAVIGATION-OWNER-V1',hashlib.sha256).hexdigest();h.mc_navigation_owner=owner;ledger,_=for_handler(h)
    r=ledger.reserve(owner,id,REQUEST['variables'],REQUEST['source']);path=h._onlyoffice_root()/r['path'];path.write_bytes(b'unrelated')
    assert submit(h,id)[1]['error']=='TARGET_CONFLICT';assert path.read_bytes()==b'unrelated'
    assert h.call(EXPORT_ROUTE,{'operation_id':op(),'variables':{'bad':float('nan')},'source':{}})[0]==400
    assert h.call(EXPORT_ROUTE,REQUEST)[0]==400
    assert len(books(h))==1


def worker(root,id,phase):
    # Fault injection is test-only, not exposed by any production request.
    import main_computer.mcel_navigation_receipts as module
    original=module.publish_once
    def publish(path,data):
        original(path,data)
        if phase=='after-metadata' and path.suffix=='.json' or phase=='after-workbook' and path.suffix=='.xlsx':os._exit(73)
    module.publish_once=publish
    if phase=='after-reservation':module.ExportLedger.complete=lambda *a:os._exit(73)
    h=Handler(root)
    if phase=='after-completion':h._send_json=lambda *a,**kw:os._exit(73)
    code,result=submit(h,id);assert code==200,result


def spawn(root,id,phase):
    return subprocess.Popen([sys.executable,str(Path(__file__).resolve()),'--worker',str(root),id,phase],env={**os.environ,'MAIN_COMPUTER_HARDENED_CANDIDATE':'1'})


@pytest.mark.parametrize('phase',['after-reservation','after-metadata','after-workbook','after-completion'])
def test_process_crash_recovery(tmp_path,phase):
    id=op();p=spawn(tmp_path,id,phase);assert p.wait(timeout=60)==73
    h=Handler(tmp_path);before=books(h)
    if phase!='after-completion':assert lookup(h,id)[0]==409 and books(h)==before
    code,r=submit(h,id);assert code==200,r
    assert len(books(h))==1 and lookup(h,id)==(200,r)


def test_concurrent_independent_processes(tmp_path):
    id=op();workers=[spawn(tmp_path,id,'none') for _ in range(4)]
    try:assert all(p.wait(timeout=60)==0 for p in workers)
    finally:
        for p in workers:
            if p.poll() is None:p.kill();p.wait()
    h=Handler(tmp_path);assert len(books(h))==1 and lookup(h,id)[0]==200


if __name__=='__main__':
    assert sys.argv[1]=='--worker';worker(Path(sys.argv[2]),sys.argv[3],sys.argv[4])
