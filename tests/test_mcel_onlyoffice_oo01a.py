"""Offline native plugin contract; not a substitute for real-editor acceptance."""
from pathlib import Path
import json
import shutil
import subprocess
import pytest

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT/'deploy/onlyoffice-workbook-plugin'


def test_registration_and_deployment():
    config = json.loads((PLUGIN/'config.json').read_text())
    assert config['variations'][0]['EditorsSupport'] == ['cell']
    assert config['variations'][0]['isVisual'] is False
    html = (PLUGIN/'index.html').read_text()
    assert html.index('src="/sdkjs-plugins/v1/plugins.js"') < html.index('src="probe.js"')
    assert html.count('plugins.js') == 1
    route = (ROOT/'main_computer/viewport_routes_onlyoffice.py').read_text()
    assert config['guid'] in route
    assert route.index('"pluginsData": [f"{public_url}/sdkjs-plugins/mc-workbook-probe/config.json"]') < route.index('self._onlyoffice_attach_token(config)')
    proxy = (ROOT/'deploy/onlyoffice-hardened-nginx.conf').read_text()
    for name in ('config.json','index.html','probe.js'):
        assert f'location = /sdkjs-plugins/mc-workbook-probe/{name} {{' in proxy
        assert f'alias /etc/nginx/mc-editor/workbook-plugin/{name};' in proxy
    assert 'proxy_set_header Cookie "";' in proxy
    assert './deploy/onlyoffice-workbook-plugin:/etc/nginx/mc-editor/workbook-plugin:ro' in (ROOT/'docker-compose.onlyoffice.hardened.yml').read_text()
    lab = (ROOT/'tools/mcel_onlyoffice_cutover.py').read_text()
    assert "(ROOT/'deploy/onlyoffice-workbook-plugin','/etc/nginx/mc-editor/workbook-plugin')" in lab
    assert all(f"'deploy/onlyoffice-workbook-plugin/{f}'" in lab for f in ('config.json','index.html','probe.js'))


def test_probe_delayed_sdk_handshake_and_read_only_command():
    node = shutil.which('node')
    if not node: pytest.skip('Node.js required')
    script = r'''
const assert=require('node:assert/strict'), fs=require('node:fs'),vm=require('node:vm');
const src=fs.readFileSync(process.argv[1],'utf8'), pending=[];
let b1='', selection='A1:A2';
const sheet={GetName:()=> 'Sheet1',GetRange:r=>({GetValue:()=>r==='A1'?1:b1})};
const ctx={setTimeout,clearTimeout,Api:{GetActiveSheet:()=>sheet,GetSelection:()=>({GetAddress:()=>selection})},Asc:{plugin:{}}};
ctx.window=ctx;vm.createContext(ctx);vm.runInContext(src,ctx);
(async()=>{
  assert.equal(ctx.MCWorkbookPluginProbe.status().state,'awaiting-init');
  assert.equal(ctx.MCWorkbookPluginProbe.status().commandAvailable,false);
  assert.equal(ctx.MCWorkbookPluginProbe.status().initSeen,false);
  assert.equal((await ctx.MCWorkbookPluginProbe.read()).ok,false);
  ctx.Asc.plugin.init();
  assert.equal(ctx.MCWorkbookPluginProbe.status().state,'command-api-unavailable');
  ctx.Asc.plugin.callCommand=(fn,close,calc,cb)=>{assert.equal(close,false);assert.equal(calc,false);pending.push(()=>cb(fn()));};
  ctx.Asc.plugin.init();assert.equal(ctx.MCWorkbookPluginProbe.status().state,'ready');
  assert.equal(ctx.MCWorkbookPluginProbe.status().initSeen,true);
  let p=ctx.MCWorkbookPluginProbe.read();assert.equal((await ctx.MCWorkbookPluginProbe.read()).ok,false);pending.shift()();let v=await p;assert.equal(v.range,'A1:A2');assert.equal(v.a1,1);
  b1=12345; selection='B2';p=ctx.MCWorkbookPluginProbe.read();pending.shift()();v=await p;assert.equal(v.b1,12345);assert.equal(v.range,'B2');
})().catch(e=>{console.error(e);process.exitCode=1});
'''
    proc = subprocess.run([node,'-e',script,str(PLUGIN/'probe.js')],capture_output=True,text=True,timeout=20)
    assert proc.returncode == 0, proc.stdout+proc.stderr


def test_probe_missing_bootstrap_is_explicit():
    node = shutil.which('node')
    if not node: pytest.skip('Node.js required')
    script = r"""
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const ctx={};ctx.window=ctx;vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[1],'utf8'),ctx);
assert.equal(ctx.MCWorkbookPluginProbe.status().state,'sdk-unavailable');
assert.equal(ctx.MCWorkbookPluginProbe.status().initSeen,false);
assert.equal(ctx.MCWorkbookPluginProbe.status().pluginObject,false);
"""
    proc = subprocess.run([node,'-e',script,str(PLUGIN/'probe.js')],capture_output=True,text=True,timeout=20)
    assert proc.returncode == 0, proc.stdout+proc.stderr
