"""Canonical paired-source native Document Editor host."""
from pathlib import Path
import json
from main_computer.mcel_dsl_compiler import compile_dsl_application
from main_computer.mcel_applications_registry import attach_inert_presentation

ROOT = Path(__file__).resolve().parents[1]
WEB = Path('main_computer/web/applications')
SCRIPTS = ('mcel-resource-navigation.js','mcel-document-engine.js','mcel-element-registry.js','mcel-elements-core.js',
           'mcel-document-surface-element.js','mcel-semantic-layout-inference.js','mcel-semantic-operational-runtime.js','mcel-document-epub.js','mcel-editor-revision-port.js','mcel-document-candidate-port.js','mcel-document-workspace.js')
STYLES = ('document.css','mcel-semantic-workbench.css','mcel-document-surface-element.css','mcel-document-workspace.css')


def compile_document_candidate(repo=ROOT):
    report = compile_dsl_application(repo/'mcel_apps/document/application.js')
    if not report.valid:
        raise ValueError(f'Document candidate compilation failed: {report.diagnostics}')
    ir = report.normalized_ir
    surfaces = ir['surfaces']
    nodes = [n for s in surfaces for n in s['nodes'] if n['nodeKind']=='document-surface']
    if ir['application']['appId']!='document' or len(nodes)!=1 or nodes[0]['id']!='surface-node:document.draft' or nodes[0]['elementId']!='element.authoring.document-surface':
        raise ValueError('Unexpected document candidate contract')
    return ir


def render_document_candidate(repo=ROOT):
    ir = compile_document_candidate(repo)
    payload = json.dumps(ir,ensure_ascii=True).replace('<','\\u003c')
    def asset(kind,name):
        tag = 'script' if kind=='scripts' else 'style'
        content = (repo/WEB/kind/name).read_text(encoding='utf-8')
        if f'</{tag}' in content.lower(): raise ValueError('Unsafe inline asset '+name)
        return f'<{tag}>\n{content}\n</{tag}>'
    page = '''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="color-scheme" content="dark"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Document Editor</title>''' + '\n'.join(asset('styles',f) for f in STYLES) + '''</head><body class="mcel-workbench-page mcel-rich-document-workspace">
<div id="mcel-workbench" aria-label="Native MCEL Document Editor"></div><div id="mcel-workbench-status" role="status"></div>
<script type="application/json" id="mcel-workbench-ir">''' + payload + '</script>\n' + '\n'.join(asset('scripts',f) for f in SCRIPTS) + '''
<script>(function(){"use strict";
const root=document.getElementById('mcel-workbench'),status=document.getElementById('mcel-workbench-status');
let app;try{const ir=JSON.parse(document.getElementById('mcel-workbench-ir').textContent);
const port=McelDocumentCandidatePort.create(()=>app);
app=McelSemanticOperationalRuntime.mount(root,ir,{capabilities:port,presentation:'expert'});
window.__mcelWorkbench=Object.freeze({app,appId:'document',getDocumentMetadata:port.getMetadata});
const guardUnload=event=>{if(port.isBusy()||port.isDirty()){event.preventDefault();event.returnValue='';}};window.addEventListener('beforeunload',guardUnload);
McelDocumentWorkspace.mount(root,app,port);
const nav=window.McelResourceNavigation, base='/applications/document';
const address=nav.bindWorkspaceAddress('document');
let owner=null,departed=false,restoring=false;
try{const shell=window.parent!==window?window.parent.__mcelApplicationsShell:null;
if(shell){owner=shell.registerResourceNavigation(window,{bindingId:'document-workspace',isCurrent:()=>!departed&&root.isConnected,isDirty:()=>port.isBusy()||port.isDirty(),authorize:()=>false,deliver:()=>({status:'refused',effect:'none'}),dispose:()=>{}});if(!owner)throw Error('Document navigation enrollment refused');}}catch(e){address.release();app.unmount();throw e;}
const commit=mode=>{const path=port.getActivePath();if(path===null)return;try{if(!address.commit(nav.buildWorkspaceAddress('document',base,{document:path}),mode))throw Error('Address commitment refused');}catch(e){status.textContent=String(e.message||e);status.dataset.error='true';}};
const onSettled=e=>{const d=e.detail;if(!restoring&&d.phase==='settled'&&d.disposition==='completed'&&['intent:open-document','intent:open-scratchpad','intent:new-document'].includes(d.intentId))commit('push');};
root.addEventListener('mcel:parity-operation',onSettled);
app.onDispose(()=>{departed=true;window.removeEventListener('beforeunload',guardUnload);root.removeEventListener('mcel:parity-operation',onSettled);address.release();owner?.release();port.closeDocument();});
(async()=>{const u=new URL(location.href);if(u.pathname!==base)return;u.searchParams.delete('mcel-shell-child');u.searchParams.delete('mcel-task');
if(!u.search)return;restoring=true;root.inert=true;
try{const href=nav.workspaceAddress('document',u.pathname+u.search),path=u.searchParams.get('document');
if(path===null)throw Error('Document address missing');
if(path){const inventory=await app.execute('intent:list-documents');if(inventory.disposition!=='completed')throw Error('Document inventory unavailable');const choice=await app.execute('intent:select-document',{key:path});if(choice.disposition!=='selected')throw Error('Addressed document unavailable: '+path);}
const opened=await app.execute(path?'intent:open-document':'intent:open-scratchpad');if(opened.disposition!=='completed'||port.getActivePath()!==path)throw Error('Addressed document unavailable: '+path);
if(!departed)commit('replace');
}catch(e){if(!departed){status.dataset.error='true';status.textContent=String(e.message||e);}}finally{restoring=false;if(!departed)root.inert=false;}})();
// Composition adds native controls after the operational runtime's first Theme binding.
// Notify the shared controller once, before declaring the composed workspace ready.
window.McelUnifiedPresentationController?.refreshOperationalColor(root,{structureChanged:true});
if(!status.dataset.error)status.textContent='Document Editor ready';
}catch(e){status.dataset.error='true';status.textContent='Document Editor unavailable: '+String(e.message||e);throw e;}
})();</script></body></html>'''
    return attach_inert_presentation(page,repo,'document','mcel-workbench',promoted=True)
