import io
import json
import os
from pathlib import Path
import subprocess
import shutil
from types import SimpleNamespace
import zipfile
from xml.etree import ElementTree as ET
import pytest
from tools.onlyoffice_interop_fixtures import two_sheet_xls, inspect_source_xls
from main_computer.onlyoffice_interop import literal_xlsx,delimited_xlsx,native_import,conversion_source,read_conversion_source,convert_xls

ROOT=Path(__file__).resolve().parents[1]
NS={'x':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}


def cells(data):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        root=ET.fromstring(z.read('xl/worksheets/sheet1.xml'))
    return {c.attrib['r']:(c.attrib['t'],c.findtext('x:v',namespaces=NS) if c.attrib['t']=='n' else c.findtext('x:is/x:t',namespaces=NS)) for c in root.findall('.//x:c',NS)}


def test_blank_and_csv_tsv():
    assert cells(literal_xlsx([]))=={}
    expected={'A1':('n','42'),'B1':('inlineStr','0012'),'C1':('inlineStr','=1+2'),'D1':('inlineStr','one,two'),'E1':('inlineStr','a\nb')}
    assert cells(delimited_xlsx(b'42,0012,=1+2,"one,two","a\nb"\r\n','.csv'))==expected
    assert cells(delimited_xlsx('42\t0012\t=1+2\t"one,two"\t"a\nb"'.encode('utf-16'),'.tsv'))==expected
    with pytest.raises(UnicodeDecodeError):delimited_xlsx(b'\xff','.csv')
    with pytest.raises(ValueError,match='INVALID_IMPORT_CELL_TEXT'):literal_xlsx([['\x00']])
    with pytest.raises(ValueError,match='IMPORT_CELL_LIMIT'):literal_xlsx([['x']*16385])


def test_ephemeral_conversion_capability(monkeypatch):
    a=SimpleNamespace(server=object());b=SimpleNamespace(server=object());data=b'source'
    with conversion_source(a,data) as token:
        assert read_conversion_source(a,token)==data
        assert read_conversion_source(b,token) is None
        assert read_conversion_source(a,'0'*64) is None
        with pytest.raises(ValueError,match='CONVERSION_BUSY'):
            with conversion_source(a,b'other'):pass
    assert read_conversion_source(a,token) is None
    with pytest.raises(ValueError,match='INVALID_XLS_CONTAINER'):convert_xls(a,b'not XLS')


def test_converter_signed_and_pinned(monkeypatch):
    from main_computer import onlyoffice_interop as i
    pytest.importorskip('xlwt')
    result=literal_xlsx([['42']]);raw=two_sheet_xls()
    h=SimpleNamespace(server=SimpleNamespace(config=SimpleNamespace(onlyoffice_jwt_enabled=True,onlyoffice_jwt_secret='x'*32)),_onlyoffice_internal_url=lambda:'http://127.0.0.1:18085',_onlyoffice_callback_base_url=lambda:'http://host.docker.internal:8765',_onlyoffice_attach_token=lambda p:p.update(token='signed'))
    state={}
    class FakeConnection:
        def __init__(self,host,port,timeout):assert (host,port)==('127.0.0.1',18085)
        def request(self,method,path,body,headers):
            assert (method,path)==('POST','/converter');p=json.loads(body);assert p['filetype']=='xls' and p['outputtype']=='xlsx' and p['token']=='signed';token=p['url'].split('conversion=')[1];assert read_conversion_source(h,token)==raw;state['token']=token
        def getresponse(self):return SimpleNamespace(status=200,read=lambda n:b'{"endConvert":true,"fileUrl":"http://127.0.0.1:18085/cache/files/result.xlsx"}')
        def close(self):pass
    monkeypatch.setattr(i.http.client,'HTTPConnection',FakeConnection)
    def fetch(handler,url):assert handler is h and url.endswith('/cache/files/result.xlsx');return result
    monkeypatch.setattr(i,'fetch_edited_document',fetch)
    assert convert_xls(h,raw)==result
    assert read_conversion_source(h,state['token']) is None
    h._onlyoffice_internal_url=lambda:'http://192.168.1.1:80'
    with pytest.raises(ValueError,match='INVALID_PINNED_DOCUMENT_SERVER'):convert_xls(h,raw)


def test_actual_file_import_route(tmp_path,monkeypatch):
    # Actual handler methods, no external network or active user files.
    # The export excludes the unrelated game bundle required by viewport_state.
    # Compile exact handler method bodies, as the existing hardened handler tests do.
    import ast,hashlib,posixpath,re,tempfile
    from http import HTTPStatus
    from typing import Any
    from main_computer.mcel_navigation_contract import file_resource_handler
    names={'_handle_onlyoffice_import_file','_onlyoffice_safe_path','_onlyoffice_relative_path','_onlyoffice_atomic_write','_onlyoffice_content_hash','_onlyoffice_file_payload','_onlyoffice_looks_like_xlsx','_onlyoffice_blank_xlsx','_file_explorer_root_path','_file_explorer_resolve','_file_explorer_category'}
    methods=[]
    for source in ('viewport_routes_onlyoffice.py','viewport_routes_file_explorer.py'):
        tree=ast.parse((ROOT/'main_computer'/source).read_text())
        methods.extend(m for c in tree.body if isinstance(c,ast.ClassDef) for m in c.body if isinstance(m,ast.FunctionDef) and m.name in names)
    assert {m.name for m in methods}==names
    scope=dict(globals(),hashlib=hashlib,posixpath=posixpath,re=re,tempfile=tempfile,HTTPStatus=HTTPStatus,Any=Any,file_resource_handler=file_resource_handler)
    exec(compile(ast.fix_missing_locations(ast.Module(body=[ast.ClassDef(name='H',bases=[],keywords=[],body=methods,decorator_list=[])],type_ignores=[])),'route-source','exec'),scope)
    H=scope['H']
    h=H();managed=tmp_path/'managed';managed.mkdir();source=tmp_path/'source';source.mkdir()
    h._onlyoffice_root=lambda:managed;h.server=SimpleNamespace(mounted_windows_path_resolver=SimpleNamespace(enabled=False),signal=lambda *a,**k:None)
    h._file_explorer_root_candidates=lambda:{'source':source,'managed':managed}
    h._send_json=lambda data,status=200:setattr(h,'receipt',(int(status),data))
    fixture=source/'a.csv';fixture.write_bytes(b'42,0012,=1+2')
    def call(root,rel):
        h._read_json=lambda:{'root_id':root,'relative_path':rel};h._handle_onlyoffice_import_file();return h.receipt
    status,data=call('source','a.csv');assert status==200 and data['disposition']=='copy'
    native=managed/data['path'];assert cells(native.read_bytes())['C1']==('inlineStr','=1+2');assert fixture.read_bytes()==b'42,0012,=1+2'
    status,again=call('managed',native.name);assert status==200 and again['path']==native.name and again['disposition']=='managed'
    assert call('source','../managed/'+native.name)[0]==400
    assert call('unobserved','a.csv')[0]==400
    (source/'legacy.json').write_text('{}');assert call('source','legacy.json')[0]==400
    assert h._file_explorer_category(fixture,'assets/a.csv','file')==('spreadsheet','onlyoffice')
    assert len(list(managed.glob('*.xlsx')))==1
    assert cells(h._onlyoffice_blank_xlsx())=={}


def test_compiled_contract_and_csv_encoding():
    from main_computer.mcel_onlyoffice_application import compile_onlyoffice,render_onlyoffice_page
    ir=compile_onlyoffice(ROOT);assert 'intent:import-file' in {x['id'] for x in ir['intents']}
    page=render_onlyoffice_page(ROOT);assert 'Open / import file' in page and 'Export selected range (CSV)' in page
    node=shutil.which('node')
    if not node:pytest.skip('node unavailable')
    code='''const vm=require('vm'),fs=require('fs'),assert=require('assert/strict');const c={};c.window=c;vm.createContext(c);vm.runInContext(fs.readFileSync(process.argv[1],'utf8'),c);assert.equal(c.McelOnlyOfficeWorkspace.selectionCSV({range:'A1:B2',cells:[{value:42},{value:'=1+2'},{value:'one,two'},{value:'a"b'}]}),`"42","'=1+2"\\r\\n"one,two","a""b"\\r\\n`);assert.throws(()=>c.McelOnlyOfficeWorkspace.selectionCSV({range:'A1:B2',cells:[]}),/EXPORT_RANGE_LIMIT/);'''
    run=subprocess.run([node,'-e',code,str(ROOT/'main_computer/web/applications/scripts/mcel-onlyoffice-workspace.js')],capture_output=True,text=True,timeout=20);assert run.returncode==0,run.stderr


def test_generated_xls_fixture():
    pytest.importorskip('xlwt')
    pytest.importorskip('xlrd')
    data=two_sheet_xls()
    assert data[:8]==bytes.fromhex('d0cf11e0a1b11ae1')
    evidence=inspect_source_xls(data)
    assert evidence['matches'] is True
    assert evidence['cells']['Sheet1!A1']['value']==42
    assert evidence['cells']['Other!A1']['value']==17
