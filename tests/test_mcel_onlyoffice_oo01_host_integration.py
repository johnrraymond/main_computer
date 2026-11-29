"""OO01 deployed host wiring (mock DocsAPI; not live editor evidence)."""
from pathlib import Path
import shutil
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_capability_asset_wiring():
    host = (ROOT / 'deploy/onlyoffice-editor-host.html').read_text()
    proxy = (ROOT / 'deploy/onlyoffice-hardened-nginx.conf').read_text()
    compose = (ROOT / 'docker-compose.onlyoffice.hardened.yml').read_text()
    lab = (ROOT / 'tools/mcel_onlyoffice_cutover.py').read_text()
    assert host.index('/mc-editor-workbook-capabilities.js') < host.index('/mc-editor-host.js')
    assert 'location = /mc-editor-workbook-capabilities.js {' in proxy
    assert 'alias /etc/nginx/mc-editor/workbook-capabilities.js;' in proxy
    assert './deploy/onlyoffice-workbook-capabilities.js:/etc/nginx/mc-editor/workbook-capabilities.js:ro' in compose
    assert "(ROOT/'deploy/onlyoffice-workbook-capabilities.js','/etc/nginx/mc-editor/workbook-capabilities.js')" in lab
    assert "'deploy/onlyoffice-workbook-capabilities.js'," in lab
    assert 'proxy_set_header Cookie "";' in proxy
    assert "frame-ancestors https://dev.main-computer.localhost:*" in proxy


def test_actual_host_script_admission_and_serialization():
    node = shutil.which('node')
    if not node:
        pytest.skip('Node.js required')
    script = r'''
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const moduleSource=fs.readFileSync(process.argv[1],'utf8'),hostSource=fs.readFileSync(process.argv[2],'utf8'),pluginSource=fs.readFileSync(process.argv[3],'utf8');
const channel='12345678-1234-1234-1234-123456789012',requestId='87654321-4321-4321-4321-210987654321';
const docsOrigin='https://onlyoffice.main-computer.localhost:18086';
function fixture({origin='https://dev.main-computer.localhost:8875',edit=true,loadModule=true,syncReady=false}={}) {
  const replies=[],commands=[],cells={A1:3,B1:''},comments=[],timers=new Map();let clock=0;
  function events(ctx){const listeners=new Map();ctx.addEventListener=(n,f)=>{if(!listeners.has(n))listeners.set(n,new Set());listeners.get(n).add(f)};ctx.removeEventListener=(n,f)=>listeners.get(n)?.delete(f);ctx.emit=(n,e)=>{for(const f of [...(listeners.get(n)||[])])f(e)};return ctx;}
  const parent={postMessage:(msg,target)=>{assert.equal(target,origin);assert.equal(msg.channel,channel);replies.push(msg)}};
  function Link(){function endpoint(){return {start(){},close(){this.closed=true;},postMessage(m){if(!this.closed&&!this.other.closed)this.other.onmessage?.({data:m});}};}this.port1=endpoint();this.port2=endpoint();this.port1.other=this.port2;this.port2.other=this.port1;}
  const range=ref=>({GetAddress:()=>ref,GetValue:()=>cells[ref]??'',GetFormula:()=>'',SetValue:v=>{cells[ref]=v;return true},AddComment:t=>comments.push(t)});
  const sheet={GetName:()=> 'Sheet1',GetRange:range,GetUsedRange:()=>range('A1:B1')};
  let config,created=0;
  const timing={setTimeout:(f,ms)=>{timers.set(++clock,{f,ms});return clock;},clearTimeout:id=>timers.delete(id)};
  const host=events({parent,URL,URLSearchParams,JSON,...timing,MessageChannel:Link,frames:[],
    location:{protocol:'https:',hostname:'onlyoffice.main-computer.localhost',origin:docsOrigin,pathname:'/mc-editor-host.html',hash:'#'+new URLSearchParams({parent:origin,channel})},
    DocsAPI:{DocEditor:function(_,c){config=c;created++;if(syncReady)c.events.onDocumentReady();}}
  });host.window=host;vm.createContext(host);
  const editor={parent:host,location:{origin:docsOrigin,pathname:'/web-apps/apps/spreadsheeteditor/main/index.html'},frames:[]};host.frames.push(editor);
  const plugin=events({parent:editor,frames:[],document:{},location:{origin:docsOrigin,pathname:'/sdkjs-plugins/mc-workbook-probe/index.html'},URLSearchParams,JSON,...timing,Asc:{plugin:{callCommand:(fn,close,calc,cb)=>{assert.equal(close,false);commands.push({fn,cb,calc});}}},Api:{GetSheet:n=>n==='Sheet1'?sheet:null,GetSheets:()=>[sheet],GetActiveSheet:()=>sheet,GetSelection:()=>range('A1:A2')}});
  plugin.window=plugin;plugin.postMessage=(data,target,ports)=>{assert.equal(target,docsOrigin);plugin.emit('message',{data,origin:docsOrigin,source:host,ports});};editor.frames.push(plugin);vm.createContext(plugin);
  vm.runInContext(moduleSource,plugin);vm.runInContext(pluginSource,plugin);plugin.Asc.plugin.init();
  if(loadModule)vm.runInContext(moduleSource,host);vm.runInContext(hostSource,host);
  const send=(data,over={})=>host.emit('message',{source:parent,origin,data:{channel,...data},...over});
  const configure=over=>send({type:'mc-oo-config',config:{token:'test-signed-config',document:{permissions:{edit}},editorConfig:{mode:edit?'edit':'view'}}},over);
  const workbook=(operation,args={},over={})=>send({type:'mc-oo-workbook',requestId,operation,arguments:args},over);
  const comment=()=>send({type:'mc-oo-comment',requestId,text:'example'});
  const finish=()=>{const c=commands.shift();c.cb(c.fn());return replies.at(-1)};
  const hide=()=>host.emit('pagehide',{});
  const fire=ms=>{for(const [id,t] of [...timers])if(t.ms===ms){timers.delete(id);t.f();}};
  return {host,plugin,editor,replies,commands,cells,comments,configure,workbook,comment,finish,hide,fire,ready:()=>config.events.onDocumentReady(),created:()=>created,Link};
}
const f=fixture();assert.equal(f.replies.at(-1).type,'mc-oo-host-ready');
f.workbook('getSelection');assert.equal(f.commands.length,0);
f.configure({origin:'https://evil.test'});assert.equal(f.created(),0);f.configure({source:{}});assert.equal(f.created(),0);
f.configure();assert.equal(f.created(),1);f.configure();assert.equal(f.created(),1);
f.workbook('getSelection');assert.equal(f.replies.at(-1).error,'EDITOR_NOT_READY_OR_BUSY');f.ready();assert.equal(f.replies.at(-1).type,'mc-oo-document-ready');
// Same-origin editor frame and MC parent may not bind the plugin.
for(const source of [f.editor,{},f.host.parent]){const link=new f.Link();let ack=false;link.port1.onmessage=()=>ack=true;f.plugin.emit('message',{source,origin:docsOrigin,data:{type:'mc-oo-plugin-bind',channel,writable:true},ports:[link.port2]});assert.equal(ack,false);}
f.workbook('getSelection',{}, {origin:'https://evil.test'});assert.equal(f.commands.length,0);f.workbook('getSelection',{}, {source:{}});assert.equal(f.commands.length,0);
f.workbook('getSelection');assert.equal(f.commands.length,1);assert.equal(f.commands[0].calc,false);f.comment();assert.equal(f.replies.at(-1).message,'EDITOR_NOT_READY_OR_BUSY');
let r=f.finish();assert.equal(r.type,'mc-oo-workbook-result');assert.equal(r.operation,'getSelection');assert.equal(r.result.range,'A1:A2');
f.comment();assert.equal(f.commands.length,1);f.workbook('getSelection');assert.equal(f.replies.at(-1).error,'EDITOR_NOT_READY_OR_BUSY');r=f.finish();assert.equal(r.message,'Code add-on attached');assert.equal(r.ok,true);assert.equal(f.comments.length,1);
const w={sheet:'Sheet1',cell:'B1',kind:'value',value:42,expected:{value:'',formula:''}};
f.workbook('applyWrites',{writes:[w]});assert.equal(f.commands[0].calc,true);r=f.finish();assert.equal(r.result.applied,1);assert.equal(f.cells.B1,42);
f.workbook('applyWrites',{writes:[w]});assert.equal(f.finish().error,'STALE_CELL');
f.workbook('getRange',{sheet:'Sheet1',range:'A1:XFD1048576'});assert.equal(f.replies.at(-1).error,'RANGE_LIMIT');
f.workbook('getSelection');const pending=f.commands.shift();const count=f.replies.length;f.hide();pending.cb(pending.fn());assert.equal(f.replies.length,count);f.workbook('getSelection');assert.equal(f.commands.length,0);
const ro=fixture({edit:false});ro.configure();ro.ready();ro.workbook('applyWrites',{writes:[w]});assert.equal(ro.replies.at(-1).error,'WRITE_NOT_PERMITTED');ro.comment();assert.equal(ro.replies.at(-1).message,'WRITE_NOT_PERMITTED');assert.equal(ro.commands.length,0);ro.workbook('getSelection');assert.equal(ro.finish().ok,true);ro.hide();
const lab=fixture({origin:'https://dev.main-computer.localhost:49152',syncReady:true});lab.configure();assert.equal(lab.replies.at(-1).type,'mc-oo-document-ready');lab.workbook('getSelection');assert.equal(lab.finish().ok,true);lab.plugin.document={};lab.workbook('getSelection');assert.equal(lab.replies.at(-1).error,'EDITOR_RELOAD_REQUIRED');lab.hide();
const t=fixture();t.configure();t.ready();t.workbook('applyWrites',{writes:[w]});t.fire(15000);assert.equal(t.replies.at(-1).error,'WRITE_OUTCOME_UNKNOWN');t.workbook('getSelection');assert.equal(t.replies.at(-1).error,'EDITOR_RELOAD_REQUIRED');t.hide();
const missing=fixture({loadModule:false});missing.configure();assert.equal(missing.replies.at(-1).message,'WORKBOOK_CAPABILITY_MODULE_UNAVAILABLE');assert.equal(missing.created(),0);missing.hide();
const hostile=fixture({origin:'https://evil.test:8875'});assert.equal(hostile.replies.length,0);hostile.configure();assert.equal(hostile.created(),0);
'''
    proc = subprocess.run([node, '-e', script, str(ROOT / 'deploy/onlyoffice-workbook-capabilities.js'),
                           str(ROOT / 'deploy/onlyoffice-editor-host.js'), str(ROOT/'deploy/onlyoffice-workbook-plugin/probe.js')], capture_output=True, text=True, timeout=30)
    assert proc.returncode == 0, proc.stdout + proc.stderr
