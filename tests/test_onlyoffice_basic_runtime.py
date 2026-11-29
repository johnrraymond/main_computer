"""Local BASIC runtime transport, lifecycle and optional real-package smoke."""
import base64
import hashlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import tarfile
import pytest
from tools import install_onlyoffice_basic_runtime as install

ROOT = Path(__file__).resolve().parents[1]
WORKER = ROOT/'main_computer/web/applications/scripts/onlyoffice-basic-worker.js'


def test_provision_integrity_and_license(tmp_path, monkeypatch):
    content = b'function Basic() {} function ConsoleBindings() {}'
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode='w:gz') as archive:
        for name, data in [('wwwbasic.js', content), ('LICENSE', b'test license')]:
            entry = tarfile.TarInfo('package/' + name)
            entry.size = len(data)
            archive.addfile(entry, io.BytesIO(data))
    package = stream.getvalue()
    meta = {'name':'wwwbasic', 'version':install.VERSION, 'dist':{
        'tarball':install.TARBALL,
        'integrity':'sha512-'+base64.b64encode(hashlib.sha512(package).digest()).decode()}}
    monkeypatch.setattr(install, 'fetch', lambda url, limit: json.dumps(meta).encode() if url == install.REGISTRY else package)
    path = install.provision(tmp_path)
    assert path.read_bytes() == content
    assert path.with_suffix('.LICENSE').read_bytes() == b'test license'
    meta['dist']['integrity'] = 'sha512-invalid'
    with pytest.raises(ValueError, match='integrity'):
        install.provision(tmp_path)


def run_worker(runtime, program):
    node = shutil.which('node')
    if not node:
        pytest.skip('Node unavailable')
    script = r'''
const fs=require('fs'),vm=require('vm');
const req=JSON.parse(fs.readFileSync(0,'utf8'));
const ctx={console, TextDecoder, Uint8Array, atob, setTimeout, clearTimeout};ctx.self=ctx;
ctx.postMessage=v=>{process.stdout.write(JSON.stringify(v));process.exit(0)};
vm.createContext(ctx);vm.runInContext(fs.readFileSync(process.argv[1],'utf8'),ctx);
ctx.onmessage({data:req});setTimeout(()=>{console.error('worker did not complete');process.exit(2)},3000);
'''
    request = {'id':'test','source':program,'active_sheet':'Sheet1',
        'workbook_snapshot':{'sheets':{'Sheet1':{'cells':{'A4':{'value':4}}}}},
        'basic_runtime_b64':base64.b64encode(runtime).decode()}
    p = subprocess.run([node,'-e',script,str(WORKER)],input=json.dumps(request),text=True,capture_output=True,timeout=10)
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)


def test_commonjs_export_and_async_halt():
    # Contract double: verifies transport and callbacks, not BASIC parsing.
    runtime = b'''exports.Basic=(source,{bindings:b})=>{
    if(!source.includes('FUNCTION GETNUMBER(ref$)')) throw Error('missing prelude');
    setTimeout(()=>{const n=b.statement_mcgetnumber_io('A4')[0];
    b.call_setcell_ii('B4',n+5); b.PutCh('3');b.PutCh('4');b.PutCh();b.Halt();},20);
    };'''
    result = run_worker(runtime, 'PRINT GETNUMBER("A4") + 30')
    assert result['ok'] and result['value']==34 and result['dependencies']==['A4']
    assert result['writes']==[{'kind':'write','target':'B4','value':9}]


def test_compile_failure_discards_proposals():
    result = run_worker(b'''exports.Basic=(s,{bindings:b})=>{
        b.call_setcell_ii('B4',1);console.error('syntax error');};''', 'INVALID')
    assert not result['ok'] and 'BASIC_COMPILER_ERROR' in result['error'] and result['writes']==[]


def test_real_installed_package():
    path = ROOT/install.RELATIVE
    if not path.is_file():
        pytest.skip('Run python -m tools.install_onlyoffice_basic_runtime first')
    result = run_worker(path.read_bytes(), 'PRINT GETNUMBER("A4") + 30')
    assert result['ok'] and result['value']==34 and result['dependencies']==['A4'], result
    result = run_worker(path.read_bytes(), 'CALL SETCELL("B4", GETNUMBER("A4") + 5)\nPRINT 7')
    assert result['ok'] and result['writes']==[{'kind':'write','target':'B4','value':9}], result
