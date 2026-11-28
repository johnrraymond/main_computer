"""Canonical native MCEL Email. Gofer access is limited to the secured mail API."""
from __future__ import annotations
import json
from pathlib import Path
from main_computer.mcel_dsl_compiler import compile_dsl_application
from main_computer.mcel_applications_registry import attach_inert_presentation
from main_computer.mcel_knowledge.semantic_composition import P3_POLICY, synthesize_composition, verify_composition

ROOT = Path(__file__).resolve().parents[1]
SOURCE = Path('mcel_apps/email/application.js')
WEB = Path('main_computer/web/applications')
SCRIPTS = ('mcel-diagnostic-early-bootstrap.js', 'mcel-semantic-layout-inference.js',
           'mcel-semantic-value-updaters.js', 'mcel-semantic-operational-runtime.js',
           'mcel-semantic-email-ports.js')


def compile_email_application(repo=ROOT):
    report = compile_dsl_application(repo / SOURCE)
    if not report.valid or not report.normalized_ir or report.app_id != 'email':
        raise ValueError('Invalid Email semantics: ' + str(report.diagnostics))
    ir = report.normalized_ir
    if ir.get('layouts'):
        raise ValueError('Email must use native MCEL composition')
    composition = synthesize_composition(ir, policy=P3_POLICY)
    verify_composition(ir, composition)
    return ir, composition


def render_email_page(repo=ROOT):
    ir, composition = compile_email_application(repo)
    payload = json.dumps({'ir': ir, 'composition': composition}, separators=(',', ':')).replace('<', '\\u003c')
    def asset(kind, name):
        tag = 'script' if kind == 'scripts' else 'style'
        code = (repo / WEB / kind / name).read_text(encoding='utf-8')
        if f'</{tag}' in code.lower():
            raise ValueError('Unsafe inline asset')
        return f'<{tag}>\n{code}\n</{tag}>'
    page = '''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Email · MCEL</title>''' + asset('styles', 'mcel-semantic-workbench.css') + '''</head><body class="mcel-workbench-page"><main id="mcel-workbench" aria-label="MCEL Email workspace"></main><p id="mcel-workbench-status" role="status">Connecting to email service</p><script type="application/json" id="mcel-generated-data">''' + payload + '</script>' + ''.join(asset('scripts', f) for f in SCRIPTS) + '''<script>(function(){"use strict";
 const root=document.getElementById('mcel-workbench'), notice=document.getElementById('mcel-workbench-status');
 try{
  const data=JSON.parse(document.getElementById('mcel-generated-data').textContent);
  const port=McelSemanticEmailPorts.create();
  const app=McelSemanticOperationalRuntime.mount(root,data.ir,{capabilities:port,composition:data.composition,presentation:'expert',regionTitles:{navigation:'',controls:'',queries:'',collection:'',operations:'',results:''},collectionMessages:{'surface-node:email.mailboxes':{pending:'',empty:''},'surface-node:email.message-list':{pending:'Loading messages',empty:'No messages'},'surface-node:email.attachment-list':{pending:'Loading attachments',empty:'No attachments'}}});
  window.__mcelEmail=Object.freeze({app,appId:'email',composition:data.composition});
  let disposed=false,queue=Promise.resolve(),handling=false,connected=false,hostSelection=false,nextPoll=0,failures=0,selectionVersion=0;
  class SupersededRead extends Error{}
  const say=value=>{notice.textContent=value;};
  const ready=()=>say([port.mailNotice(),port.inventoryNotice()].filter(Boolean).join(' · ')||'Connected to email service');
  const execute=async(name,args)=>{const receipt=await app.execute('intent:'+name,args);if(receipt.disposition==='superseded'||receipt.reason==='Mail read superseded')throw new SupersededRead();if(!['completed','selected'].includes(receipt.disposition))throw Error(receipt.reason||receipt.disposition);return receipt;};
  function enqueue(task,version=null){queue=queue.then(async()=>{if(disposed||version!==null&&version!==selectionVersion)return;handling=true;try{await task();}catch(error){if((version===null||version===selectionVersion)&&!(error instanceof SupersededRead))say('Email: '+String(error.message||error));}finally{handling=false;}});return queue;}
  async function switchMailbox(key,version=selectionVersion){
   const current=()=>!disposed&&version===selectionVersion&&app.readState('state:mail-location')===key;
   if(!key||!current())return;
   const destination=port.setLocation(key);
   await execute('view',{mode:'connecting'});if(!current())return;
   // Navigation is a projection of the last verified inventory, not network IO.
   await execute('navigation');if(!current())return;
   if(destination.account===null){port.markAdd();await execute('view',{mode:'add'});ready();return;}
   say('Loading selected mailbox…');
   try{await execute('load-mailbox',{query:''});if(!current())return;await execute('page');if(!current())return;await execute('view',{mode:'mail'});if(current())ready();}
   catch(error){if(current()&&!(error instanceof SupersededRead))say('Mailbox unavailable: '+String(error.message||error)+'. Select a mailbox to retry.');}
  }
  async function reconcile(version=selectionVersion){
   if(version!==selectionVersion)return;
   const prior=app.readState('state:mail-location'),key=port.preferred(prior);
   if(!key)return;
   if(key!==prior){hostSelection=true;try{await execute('choose-mailbox',{key});}finally{hostSelection=false;}}
   if(version===selectionVersion)await switchMailbox(key,version);
  }
  async function connect(version=selectionVersion){
   try{await execute('inventory');if(version!==selectionVersion)return;connected=true;failures=0;nextPoll=0;await reconcile(version);if(version===selectionVersion&&app.readState('state:mail-view')!=='connecting')ready();}
   catch(error){if(version!==selectionVersion||error instanceof SupersededRead)return;connected=false;nextPoll=Date.now()+Math.min(300000,60000*2**Math.min(failures++,3));throw error;}
  }
  root.addEventListener('mcel:parity-operation',event=>{
   const d=event.detail;if(d.appId!=='email'||disposed)return;
   if(d.phase==='dispatch'&&d.intentId==='intent:create-atomic'){say('Creating your email address. This may take a few minutes.');return;}
   if(d.phase==='dispatch'&&['intent:list','intent:next','intent:previous','intent:refresh'].includes(d.intentId)&&!handling){say('Loading selected mailbox…');return;}
   if(d.phase!=='settled')return;
   const name=d.intentId.slice(7);
   if(d.disposition==='selected'&&name==='choose-mailbox'&&!hostSelection){
    const key=app.readState('state:mail-location'),version=++selectionVersion;
    port.cancelRead();say(key==='add'?'Opening account setup…':'Loading selected mailbox…');
    void enqueue(async()=>{while(port.isBusy()&&!disposed&&version===selectionVersion)await new Promise(r=>setTimeout(r,25));if(version===selectionVersion)await switchMailbox(key,version);},version);return;
   }
   const version=selectionVersion;
   if(d.disposition==='selected'&&name==='choose-message'){
    void enqueue(async()=>{say('Loading selected message…');await execute('read');if(version!==selectionVersion)return;await execute('attachments');if(version!==selectionVersion)return;await execute('choose-attachment',{key:''});if(version===selectionVersion){await execute('view',{mode:'reader'});ready();}},version);return;
   }
   if(d.disposition!=='completed'){if(['failed','refused-before-attempt','refused'].includes(d.disposition))say('Email operation unavailable; see operation result');return;}
   if(['reconnect','enroll','enroll-other','create-atomic'].includes(name))void enqueue(()=>connect(version),version);
   if(!handling&&['list','next','previous','refresh'].includes(name))void enqueue(async()=>{await execute('page');ready();},version);
   if(['compose','reply'].includes(name))void enqueue(()=>execute('prepare-draft'),version);
   if(name==='send'){
    const draft=port.takeSubmittedDraft(),form=root.querySelector('form[data-intent="intent:send"]');
    if(draft&&form&&Object.entries(draft).every(([key,value])=>form.elements[key]?.value===value))form.reset();
    void enqueue(async()=>{await execute('view',{mode:'mail'});await execute('refresh');if(version===selectionVersion){await execute('page');ready();}},version);
   }
  });
  void enqueue(connect);
  const poll=()=>{
   if(disposed||document.hidden||handling||port.isBusy())return;
   const version=selectionVersion,current=app.readState('state:mail-view');
   if(['add','compose','reader'].includes(current))return;
   if(!connected){if(Date.now()>=nextPoll)void enqueue(()=>connect(version),version);return;}
   if(current==='connecting')return;
   void enqueue(async()=>{
    try{await execute('inventory');if(version!==selectionVersion)return;const prior=app.readState('state:mail-location');if(port.preferred(prior)!==prior)await reconcile(version);ready();}
    catch(error){if(version!==selectionVersion||error instanceof SupersededRead)return;nextPoll=Date.now()+60000;say('Account inventory unavailable; retained last observed accounts');}
   },version);
  };
  const timer=setInterval(()=>{if(Date.now()>=nextPoll)poll();},10000);
  const progressTimer=setInterval(()=>{
   if(disposed||document.hidden||handling||port.isBusy()||app.readState('state:mail-view')!=='mail')return;
   const version=selectionVersion;
   if(port.hasPending())void enqueue(async()=>{await execute('refresh');if(version===selectionVersion){await execute('page');ready();}},version);
   else if(port.hasInventoryPending())poll();
  },1000);
  window.addEventListener('pagehide',()=>{disposed=true;port.cancelRead();clearInterval(timer);clearInterval(progressTimer);app.unmount();},{once:true});
 }catch(error){notice.textContent='MCEL Email unavailable: '+String(error.message||error);}
})();</script></body></html>'''
    return attach_inert_presentation(page, repo, 'email', 'mcel-workbench', promoted=True)
