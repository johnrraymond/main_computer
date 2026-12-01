"""Native MCEL workbook application; privileged host never loads DocsAPI."""
from pathlib import Path
import json
import base64
from main_computer.mcel_dsl_compiler import compile_dsl_application
from main_computer.mcel_applications_registry import attach_inert_presentation
from main_computer.mcel_chat_console_host import SCRIPTS as CHAT_SCRIPTS, WORKERS as CHAT_WORKERS

ROOT = Path(__file__).resolve().parents[1]
WEB = Path('main_computer/web/applications')
SCRIPTS = ('mcel-semantic-operational-runtime.js','mcel-onlyoffice-port.js','mcel-onlyoffice-programs.js','mcel-onlyoffice-workspace.js')
STYLES = ('mcel-semantic-workbench.css','chat-console.css','mcel-semantic-chat-console.css','mcel-onlyoffice-workspace.css')


def compile_onlyoffice(repo=ROOT):
    report = compile_dsl_application(repo/'mcel_apps/onlyoffice/application.js')
    if not report.valid or report.normalized_ir is None or report.app_id != 'onlyoffice':
        raise ValueError(f'ONLYOFFICE compilation failed: {report.diagnostics}')
    return report.normalized_ir


def render_onlyoffice_page(repo=ROOT):
    ir = compile_onlyoffice(repo)
    payload = json.dumps(ir,ensure_ascii=True).replace('<','\\u003c')
    def asset(kind,name):
        tag = 'script' if kind=='scripts' else 'style'
        source = (repo/WEB/kind/name).read_text(encoding='utf-8')
        if f'</{tag}' in source.lower(): raise ValueError('Unsafe inline asset '+name)
        return f'<{tag}>\n{source}\n</{tag}>'
    # Reuse the exact shared Chat Console controller and worker sources.
    chat = '<script>function evaluateCalculatorArithmeticExpression(expression){return window.MainComputerCalculatorCore.evaluateCalculatorExpression(expression);}</script>'
    for name in (*CHAT_WORKERS, 'onlyoffice-js-worker.js','onlyoffice-python-worker.js','onlyoffice-basic-worker.js'):
        source = (repo/WEB/'scripts'/name).read_text(encoding='utf-8')
        if '</script' in source.lower(): raise ValueError('Unsafe Chat Console worker '+name)
        chat += f'<script type="text/plain" id="{name.removesuffix(".js")}-source">{source}</script>'
    # Inert base64, never evaluated on the authenticated origin. The worker
    # decodes the locally provisioned pinned runtime in its opaque sandbox.
    basic_runtime = repo/'runtime/onlyoffice/language-runtimes/wwwbasic-1.0.2.js'
    if basic_runtime.is_file() and basic_runtime.stat().st_size <= 2 * 1024 * 1024:
        encoded = base64.b64encode(basic_runtime.read_bytes()).decode('ascii')
        chat += f'<script type="text/plain" id="onlyoffice-basic-runtime-source">{encoded}</script>'
    for path in CHAT_SCRIPTS:
        name = str(Path(path).relative_to(WEB/'scripts')).replace('\\','/')
        chat += asset('scripts',name)
    page = '''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="color-scheme" content="dark"><meta name="viewport" content="width=device-width,initial-scale=1"><title>ONLYOFFICE</title>''' + '\n'.join(asset('styles',f) for f in STYLES) + '''</head><body class="mcel-workbench-page mcel-onlyoffice-page" data-active-app="onlyoffice"><main id="mcel-onlyoffice-root" aria-label="Native MCEL ONLYOFFICE"></main><script type="application/json" id="mcel-onlyoffice-ir">''' + payload + '</script>\n' + chat + '\n'.join(asset('scripts',f) for f in SCRIPTS) + '''
<script>(function(){"use strict";
const root=document.getElementById('mcel-onlyoffice-root');let workspace,app;
try{const ir=JSON.parse(document.getElementById('mcel-onlyoffice-ir').textContent);
const port=McelOnlyOfficePort.create(()=>workspace?.host,()=>workspace?.picker.files[0],{onStatus:message=>{if(workspace)workspace.notice.textContent=message;},onIdle:()=>queueMicrotask(()=>{void drain();})});
app=McelSemanticOperationalRuntime.mount(root,ir,{capabilities:port,presentation:'expert'});
workspace=McelOnlyOfficeWorkspace.mount(root,()=>app.execute('intent:upload-workbook'),app);
// Follow the MCEL selection receipt, not a DOM click or a private state write.
// A selection made while a capability is pending is opened when it settles.
let pendingOpen=false,draining=false,pendingWritten='';
async function drain(){
  if(draining||port.isBusy()||port.isClosed())return;
  draining=true;
  try{
    while(!port.isBusy()&&!port.isClosed()&&(pendingOpen||pendingWritten)){
      if(pendingWritten){const path=pendingWritten;pendingWritten='';
        const selected=await app.execute('intent:select-workbook',{key:path});
        if(selected.disposition!=='selected')workspace.notice.textContent='Workbook saved; select '+path+' to open. '+String(selected.reason||'');
      }
      if(pendingOpen&&!port.isBusy()&&!port.isClosed()){pendingOpen=false;
        const opened=await app.execute('intent:open-workbook');
        if(!port.isClosed()&&!['completed','superseded'].includes(opened.disposition))workspace.notice.textContent='Open failed: '+String(opened.reason||opened.disposition);
      }
    }
  }finally{draining=false;}
}
root.addEventListener('mcel:collection-selection',event=>{
  if(event.detail.intentId==='intent:select-workbook'){port.invalidateOpen();workspace.programs.invalidate();}
});
root.addEventListener('mcel:parity-operation',event=>{
  const d=event.detail;if(d.appId!=='onlyoffice'||d.phase!=='settled')return;
  if(d.intentId==='intent:select-workbook'&&d.disposition==='selected')pendingOpen=true;
  if(d.disposition==='completed'){
    if(d.intentId==='intent:create-workbook'||d.intentId==='intent:upload-workbook'||d.intentId==='intent:import-chat-variables'||d.intentId==='intent:import-file'){
      pendingWritten=port.takeWrittenPath();
      if(d.intentId==='intent:create-workbook')workspace.name.value='';
    }
  }
  if(d.intentId==='intent:open-workbook'||d.intentId==='intent:reload-editor')if(d.disposition==='completed')queueMicrotask(()=>workspace.programs.opened());
  queueMicrotask(()=>{void drain();});
});
window.__mcelWorkbench=Object.freeze({app,appId:'onlyoffice'});
document.body.dataset.mcelOnlyofficeReady='true';
window.addEventListener('pagehide',()=>{workspace.programs.invalidate();if(!port.isClosed())app.unmount();},{once:true});
(async()=>{await app.execute('intent:refresh-workbooks');await app.execute('intent:refresh-server-status');
const params=new URL(location.href).searchParams, fileRoot=params.get('file_root'),filePath=params.get('file_path');
if(fileRoot&&filePath){
  const prompt=document.createElement('div');prompt.dataset.ooFileHandoff='true';
  const label=document.createElement('p');label.textContent='Open '+filePath+' in ONLYOFFICE. Files outside the workbook library are imported as new copies; the source is unchanged.';
  const accept=document.createElement('button');accept.type='button';accept.textContent='Open / import file';
  const cancel=document.createElement('button');cancel.type='button';cancel.textContent='Cancel';
  function clear(){const u=new URL(location.href);u.searchParams.delete('file_root');u.searchParams.delete('file_path');history.replaceState(history.state,'',u);try{if(window.parent!==window){const outer=new URL(window.parent.location.href);if(outer.pathname==='/applications/onlyoffice'&&outer.searchParams.get('file_root')===fileRoot&&outer.searchParams.get('file_path')===filePath){outer.searchParams.delete('file_root');outer.searchParams.delete('file_path');window.parent.history.replaceState(window.parent.history.state,'',outer);}}}catch(_){}prompt.remove();}
  prompt.append(label,accept,cancel);workspace.notice.before(prompt);
  cancel.onclick=clear;accept.onclick=async()=>{accept.disabled=true;cancel.disabled=true;try{const r=await app.execute('intent:import-file',{root:fileRoot,path:filePath});if(r.disposition==='completed')clear();else workspace.notice.textContent='File import failed: '+String(r.reason||r.disposition);}finally{accept.disabled=false;cancel.disabled=false;}};
}
const blob=params.get('chat_vars');if(blob){const r=await app.execute('intent:import-chat-variables',{blob});if(r.disposition==='completed'){const u=new URL(location.href);u.searchParams.delete('chat_vars');u.searchParams.delete('thread');history.replaceState(history.state,'',u);}else workspace.notice.textContent='Chat variable import failed: '+String(r.reason||r.disposition);}})();
}catch(error){root.textContent='ONLYOFFICE unavailable: '+String(error.message||error);throw error;}
})();</script></body></html>'''
    return attach_inert_presentation(page,repo,'onlyoffice','mcel-onlyoffice-root',promoted=True)
