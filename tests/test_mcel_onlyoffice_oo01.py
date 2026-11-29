"""OO01 isolated host and parent contract tests; NOT real editor evidence."""
from pathlib import Path
import shutil
import subprocess
import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_workbook_command_and_host_admission():
    node = shutil.which('node')
    if not node:
        pytest.skip('Node.js required')
    script = r'''
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const cells={A1:{value:3,formula:''},A2:{value:5,formula:''},B1:{value:'',formula:''},E1:{value:'=1+2',formula:''},E2:{value:'=1+2',formula:'="=1+2"'},E3:{value:'=A1',formula:'=A1'}};
const range=ref=>({GetAddress:()=>ref,GetValue:()=>cells[ref]?.value??'',GetFormula:()=>cells[ref]?.formula||String(cells[ref]?.value??''),isFormula:()=>Boolean(cells[ref]?.formula),SetValue:ref==='C1'?undefined:v=>{if(ref==='D1')return false;cells[ref]=typeof v==='string'&&v.startsWith('=')?{value:8,formula:v}:{value:v,formula:''};return true}});
const sheet={GetName:()=> 'Sheet1',GetRange:range,GetUsedRange:()=>range('A1:B2')};
const ctx={Asc:{scope:{}},Api:{GetWorksheetFunction:()=>({ISFORMULA:r=>r.isFormula()}),GetSheet:n=>n==='Sheet1'?sheet:null,GetSheets:()=>[sheet],GetActiveSheet:()=>sheet,GetSelection:()=>range('A1:A2')}};ctx.window=ctx;vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[1],'utf8'),ctx);
const c=ctx.McelOnlyOfficeWorkbookHost;
const send=(op,args={})=>{try{ctx.Asc.scope.mcOoWorkbookRequest={op,args:c.validate(op,args)};return c.parseResult(c.workbookCommand());}catch(e){return {ok:false,error:e.message};}};
const read=(op,args)=>{const r=send(op,args);assert.equal(r.ok,true,JSON.stringify(r));return r.result};
assert.equal(read('getSelection').range,'A1:A2');assert.equal(read('getWorksheets').sheets[0].name,'Sheet1');assert.equal(read('getCell',{sheet:'Sheet1',range:'A1'}).cells[0].value,3);
assert.equal(read('getRange',{sheet:'Sheet1',range:'A1:A2'}).cells.length,2);assert.equal(read('getWorkbookSnapshot').sheets[0].cells.length,4);
assert.equal(send('getRange',{sheet:'Sheet1',range:'A1:XFD1048576'}).error,'RANGE_LIMIT');assert.equal(send('eval').error,'INVALID_REQUEST');
const write={sheet:'Sheet1',cell:'B1',kind:'formula',value:'=SUM(A1:A2)',expected:{value:'',formula:''}};
assert.equal(send('applyWrites',{writes:[{...write,expected:{value:7,formula:''}}]}).error,'STALE_CELL');assert.equal(cells.B1.value,'');
assert.equal(send('applyWrites',{writes:[write,write]}).error,'DUPLICATE_WRITE');assert.equal(cells.B1.value,'');
assert.equal(send('applyWrites',{writes:[{...write,kind:'value'}]}).error,'INVALID_VALUE');
assert.equal(send('applyWrites',{writes:[write,{...write,cell:'C1'}]}).error,'CELL_WRITE_API_UNAVAILABLE');assert.equal(cells.B1.value,'');
assert.equal(read('applyWrites',{writes:[write]}).applied,1);assert.equal(read('getCell',{sheet:'Sheet1',range:'B1'}).cells[0].formula,write.value);
assert.equal(send('applyWrites',{writes:[write]}).error,'STALE_CELL');
assert.deepEqual(JSON.parse(JSON.stringify(read('getCell',{sheet:'Sheet1',range:'E1'}).cells[0])),{cell:'E1',value:'=1+2',formula:''});
assert.equal(read('getCell',{sheet:'Sheet1',range:'E2'}).cells[0].formula,'="=1+2"');
assert.equal(read('getCell',{sheet:'Sheet1',range:'E3'}).cells[0].formula,'=A1');
assert.equal(send('applyWrites',{guards:[{sheet:'Sheet1',cell:'E1',expected:{value:'=1+2',formula:'=1+2'}}],writes:[{...write,cell:'F1'}]}).error,'STALE_DEPENDENCY');
assert.equal(cells.F1,undefined);
const functions=ctx.Api.GetWorksheetFunction;delete ctx.Api.GetWorksheetFunction;
assert.equal(send('getCell',{sheet:'Sheet1',range:'E1'}).error,'FORMULA_STATUS_UNAVAILABLE');
assert.equal(send('applyWrites',{guards:[{sheet:'Sheet1',cell:'E1',expected:{value:'=1+2',formula:''}}],writes:[{...write,cell:'F1'}]}).error,'FORMULA_STATUS_UNAVAILABLE');
assert.equal(cells.F1,undefined);ctx.Api.GetWorksheetFunction=functions;

const refused=send('applyWrites',{writes:[{...write,cell:'D1'}]});assert.equal(refused.error,'PARTIAL_WRITE_POSSIBLE');assert.equal(refused.applied,0);
'''
    proc = subprocess.run([node, '-e', script, str(ROOT/'deploy/onlyoffice-workbook-capabilities.js')], capture_output=True, text=True, timeout=30)
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_parent_admitted_editor_and_stale_write():
    node = shutil.which('node')
    if not node:
        pytest.skip('Node.js required')
    script = r'''
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),crypto=require('node:crypto').webcrypto;
const ctx={URL,crypto,location:{origin:'https://dev.main-computer.localhost:8875'},fetch:()=>{},setTimeout,clearTimeout};ctx.window=ctx;vm.createContext(ctx);vm.runInContext(fs.readFileSync(process.argv[1],'utf8'),ctx);
let writes=0;const host={replaceChildren(){}};
const port=ctx.McelOnlyOfficePort.create(()=>host,()=>null,{fetcher:async(url)=>({ok:true,json:async()=>url.endsWith('/files')?{ok:true,files:[{path:'One.xlsx'},{path:'Two.xlsx'}]}:{ok:true,hardened_editor_origin:true,public_url:'https://onlyoffice.main-computer.localhost:18086'}}),mount:()=>({ready:Promise.resolve(),destroy(){},workbook:async(op)=>{if(op==='applyWrites')writes++;return op==='applyWrites'?{applied:1}:{sheet:'Sheet1',range:'A1'}}})});
const req=(name,cap,op,method,risk,args)=>({appId:'onlyoffice',intentId:'intent:'+name,effectId:'effect:'+name+'.request',capabilityId:'capability:'+cap,operation:op,runtimeMethod:method,risk,arguments:args});
const list=req('refresh-workbooks','workbook-reader','list','listWorkbooks','external-read',{}),open=path=>req('open-workbook','workbook-reader','open','openWorkbook','external-read',{path}),read=req('read-workbook','workbook-live-reader','read','readWorkbook','external-read',{operation:'getSelection',query:'{}'}),write=r=>req('apply-workbook-writes','workbook-live-writer','apply','applyWorkbookWrites','consequential',{request:JSON.stringify(r)});
let commits=[];const settlement={isCurrent:()=>true,stageCommit:f=>commits.push(f),stageDiscard:()=>{}};
async function invoke(r){const value=await port.invoke(r,settlement);for(const f of commits.splice(0))f();return value;}
(async()=>{await invoke(list);await assert.rejects(()=>invoke(read),/Open a workbook/);await invoke(open('One.xlsx'));const a=JSON.parse(await invoke(read));const approval={workbook:a.workbook,editorToken:a.editorToken,approved:true,writes:[]};await assert.rejects(()=>invoke(write({...approval,approved:false})),/NOT_APPROVED/);await invoke(write(approval));assert.equal(writes,1);port.invalidateOpen();await assert.rejects(()=>invoke(write(approval)),/NOT_ADMITTED/);await invoke(open('Two.xlsx'));await assert.rejects(()=>invoke(write(approval)),/NOT_APPROVED_OR_STALE/);assert.equal(writes,1);port.closeDocument();await assert.rejects(()=>invoke(read),/REFUSED/);})().catch(e=>{console.error(e);process.exitCode=1});
'''
    proc = subprocess.run([node, '-e', script, str(ROOT/'main_computer/web/applications/scripts/mcel-onlyoffice-port.js')], capture_output=True, text=True, timeout=30)
    assert proc.returncode == 0, proc.stdout + proc.stderr
