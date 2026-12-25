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
           'mcel-resource-navigation.js', 'mcel-semantic-email-ports.js', 'mcel-semantic-modal-subprogram.js',
           'mcel-semantic-email-credential-modal.js', 'mcel-email-managed-servers.js')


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
    page = '''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Email · MCEL</title>''' + asset('styles', 'mcel-semantic-workbench.css') + asset('styles', 'email.css') + asset('styles', 'mcel-semantic-modal-subprogram.css') + '''</head><body class="mcel-workbench-page mcel-email-page"><main id="mcel-workbench" aria-label="MCEL Email workspace"></main><p id="mcel-workbench-status" role="status">Connecting to email service</p><script type="application/json" id="mcel-generated-data">''' + payload + '</script>' + ''.join(asset('scripts', f) for f in SCRIPTS) + '''<script>(function(){"use strict";
 const root=document.getElementById('mcel-workbench'), notice=document.getElementById('mcel-workbench-status');
 try{
  const data=JSON.parse(document.getElementById('mcel-generated-data').textContent);
  const port=McelSemanticEmailPorts.create();
  const app=McelSemanticOperationalRuntime.mount(root,data.ir,{capabilities:port,composition:data.composition,presentation:'expert',regionTitles:{navigation:'',controls:'',queries:'',collection:'',operations:'',results:''},collectionMessages:{'surface-node:email.mailboxes':{pending:'',empty:''},'surface-node:email.selected-folders':{pending:'',empty:''},'surface-node:email.message-list':{pending:'Loading messages',get empty(){return port.emptyMessage();}},'surface-node:email.attachment-list':{pending:'Loading attachments',empty:'No attachments'}}});
  const manifest=root.querySelector('form[data-intent="intent:send"] [name="attachment_manifest"]');
  if(!manifest)throw Error('Attachment manifest unavailable');
  manifest.readOnly=true;
  const picker=document.createElement('input');picker.type='file';picker.multiple=true;picker.setAttribute('aria-label','Attach files');
  const remove=document.createElement('button');remove.type='button';remove.textContent='Remove attachments';
  manifest.parentElement.append(picker,remove);
  function selectAttachments(files){manifest.value=port.chooseAttachments(files);manifest.dispatchEvent(new Event('input',{bubbles:true}));}
  function clearAttachments(){picker.value='';selectAttachments([]);}
  picker.addEventListener('change',()=>selectAttachments(picker.files));remove.addEventListener('click',clearAttachments);
  window.__mcelEmail=Object.freeze({app,appId:'email',composition:data.composition});window.__mcelWorkbench=window.__mcelEmail;
  let disposed=false,queue=Promise.resolve(),handling=false,connected=false,hostSelection=false,nextPoll=0,failures=0,selectionVersion=0,inventoryTurn=false,composeQueued=false;
  class SupersededRead extends Error{}
  const say=value=>{notice.textContent=value;};
  const ready=()=>say([port.mailNotice(),port.inventoryNotice()].filter(Boolean).join(' · ')||'Connected to email service');
  const profile=window.__mcEmailProfile;
  const stamp=()=>Number.isInteger(window.__mcEmailProfileCase)?window.__mcEmailProfileCase:0;
  const trace=(stage,fields={},id=stamp())=>profile?.emit(stage,fields,id);
  function projected(id,name){
   if(!profile)return;
   const account=app.readState('state:selected-account'),folder=app.readState('state:selected-folder');
   const target={account:account==='unified'?'unified':account?.startsWith('account:')?profile.slot(account.slice(8)):'none',folder:folder?.startsWith('folder:')?JSON.parse(folder.slice(7))[1]:account==='unified'?'inbox':null};
   const holder=root.querySelector('[data-mcel-node="surface-node:email.message-list"]'),projectionId=port.profileProjection();
   const observe=()=>({projection_id:projectionId,rows:app.readState('state:messages')?.length??null,dom_rows:holder?.querySelectorAll('[data-record-key]').length??null,visible:!!holder?.getClientRects().length&&(holder?.checkVisibility?.()??true),view:app.readState('state:mail-view')});
   trace('ui.projected',{...target,operation:name,...observe()},id);
   requestAnimationFrame(()=>requestAnimationFrame(()=>{if(stamp()===id&&app.readState('state:selected-account')===account&&app.readState('state:selected-folder')===folder&&port.profileProjection()===projectionId)trace('ui.frame',{...target,operation:name,...observe()},id);}));
  }
  const execute=async(name,args)=>{const id=stamp();if(profile)trace('mcel.dispatch',{operation:name},id);const receipt=await app.execute('intent:'+name,name==='view'?{choice:args.mode}:args);if(profile){trace('mcel.settled',{operation:name,disposition:receipt.disposition},id);if(['load-mailbox','refresh','view','page'].includes(name))projected(id,name);}if(receipt.disposition==='superseded'||receipt.reason==='Mail read superseded')throw new SupersededRead();if(!['completed','selected'].includes(receipt.disposition))throw Error(receipt.reason||receipt.disposition);return receipt;};
  function enqueue(task,version=null){const id=stamp();if(profile)trace("queue.enter",{},id);queue=queue.then(async()=>{if(disposed||version!==null&&version!==selectionVersion)return;if(profile)trace("queue.begin",{},id);handling=true;try{await task();}catch(error){if((version===null||version===selectionVersion)&&!(error instanceof SupersededRead))say('Email: '+String(error.message||error));}finally{handling=false;}});return queue;}
  let managedOrigin=null;
  const selectedAccount=()=>app.readState('state:selected-account');
  const selectedFolder=()=>app.readState('state:selected-folder');
  async function selectHost(name,key){hostSelection=true;try{await execute(name,{key});}finally{hostSelection=false;}}
  const base='/applications/email', nav=window.McelResourceNavigation;
  let initialAddress=null, invalidAddress=false, binding=null;
  function decodeAddress(href){
   const u=new URL(nav.workspaceAddress('email',href),'https://mcel.invalid');
   const account=u.searchParams.get('account');
   return account?{account,folder:account==='unified'?'':'folder:'+JSON.stringify([account.slice(8),u.searchParams.get('folder')])}:null;
  }
  try{const u=new URL(location.href);if(u.pathname===base){u.searchParams.delete('mcel-shell-child');u.searchParams.delete('mcel-task');initialAddress=decodeAddress(u.pathname+u.search);}}catch(_){invalidAddress=true;}
  function observed(target){return !!target&&port.navRows().some(row=>row.id===target.account)&&(target.account==='unified'||port.validFolder(target.account,target.folder));}
  function publish(account,destination,mode){
   if(!binding||invalidAddress)return;
   let href=base;
   if(destination.account!==null){try{href=nav.buildWorkspaceAddress('email',base,account==='unified'?{account}:{account,folder:destination.folder});}catch(_){return;}}
   if(binding.getAddress()!==href)binding.commit(href,mode);
  }
  function restoreAddress(href){
   const target=decodeAddress(href);
   if(disposed||port.isWriting()||composeQueued||credentials.isOpen()||credentials.isBusy()||['compose','servers'].includes(app.readState('state:mail-view')))return false;
   if(target&&!observed(target))return false;
   const account=target?.account||port.preferred('');if(!account)return false;
   invalidAddress=false;initialAddress=null;
   const version=++selectionVersion;port.cancelRead();managedOrigin=null;
   void enqueue(async()=>{while(port.isBusy()&&!disposed&&version===selectionVersion)await new Promise(r=>setTimeout(r,25));if(disposed||version!==selectionVersion)return;if(selectedAccount()!==account)await selectHost('choose-account',account);await switchMailbox(account,target?.folder??null,version,null);},version);
   return true;
  }
  binding=nav.bindWorkspaceAddress('email',restoreAddress);
  async function switchMailbox(account,requestedFolder=null,version=selectionVersion,historyMode='push'){
   const current=()=>!disposed&&version===selectionVersion&&selectedAccount()===account;
   if(!account||!current())return;
   await execute('view',{mode:'connecting'});if(!current())return;
   // Project folders only for the current account, then select through MCEL.
   await execute('navigation');if(!current())return;
   const folder=requestedFolder!==null&&port.validFolder(account,requestedFolder)?requestedFolder:port.preferredFolder(account);
   if(selectedFolder()!==folder)await selectHost('choose-folder',folder);
   if(!current())return;
   const destination=port.setLocation(account,folder);
   if(historyMode!==null)publish(account,destination,historyMode);
   if(account==='servers'){await execute('view',{mode:'servers'});if(current())managed.enter(managedOrigin);managedOrigin=null;say('Mail server management');return;}
   managed.leave();
   if(destination.account===null){await execute('view',{mode:'add'});ready();return;}
   say('Loading selected mailbox…');
   try{await execute('load-mailbox',{query:''});if(!current())return;await execute('page');if(!current())return;await execute('credential-availability');if(!current())return;await execute('view',{mode:'mail'});if(current())ready();}
   catch(error){if(current()&&!(error instanceof SupersededRead)){await execute('credential-availability');await execute('view',{mode:'mail'});say('Mailbox unavailable: '+String(error.message||error)+'. Refresh to retry.');}}
  }
  // Serialize the credential intent with already admitted reads; no
  // secrets enter app.execute, observation state, or the parity trace.
  async function credentialIntent(name,args){
   const deadline=Date.now()+15000;
   while((handling||port.isBusy())&&!disposed&&Date.now()<deadline)await new Promise(r=>setTimeout(r,25));
   if(disposed||handling||port.isBusy())throw Error('EMAIL_CREDENTIAL_OPERATION_BUSY');
   return execute(name,args);
  }
  const credentials=McelSemanticEmailCredentialModal.mount(root,{
   account:id=>port.credentialAccount('account:'+id),stage:port.stageCredentials,clear:port.clearCredential,notice:say,
   status:async server=>{await credentialIntent('rfc-cm05-managed-status',{server_id:server});return app.readState('state:credential-pending');},
   mutate:async(name,target,ticket)=>{const args={account:target.account,email:target.email};if(name!=='rfc-cm05-replace')args.server_id=target.server_id;if(ticket)args.ticket=ticket;await credentialIntent(name,args);if(app.readState('state:credential-result')!=='VERIFIED')throw Error('EMAIL_CREDENTIAL_OUTCOME_UNVERIFIED');}
  });
  const managed=McelEmailManagedServers.mount(root,{call:port.managedCall,
   credentialAccounts:port.credentialAccounts,
   openCredential:(server,email,account)=>credentials.openManaged(server,email,account),
   open:origin=>{managedOrigin=origin;const v=++selectionVersion;port.cancelRead();void enqueue(async()=>{while(port.isBusy()&&!disposed&&v===selectionVersion)await new Promise(r=>setTimeout(r,25));if(v!==selectionVersion)return;await selectHost('choose-account','servers');await switchMailbox('servers',null,v);},v);},
   returnToSetup:()=>{const v=++selectionVersion;port.cancelRead();void enqueue(async()=>{await selectHost('choose-account','add');await switchMailbox('add',null,v);if(v===selectionVersion&&selectedAccount()==='add')managed.restore();},v);},
   enrolled:()=>{const v=++selectionVersion;void enqueue(async()=>{await connect(v);},v);}});
  async function reconcile(version=selectionVersion){
   if(version!==selectionVersion)return;
   if(invalidAddress){say('Invalid email workspace address');return;}
   if(initialAddress){
    if(!observed(initialAddress)){say('Requested email workspace unavailable');return;}
    const target=initialAddress;initialAddress=null;
    if(selectedAccount()!==target.account)await selectHost('choose-account',target.account);
    if(version===selectionVersion)await switchMailbox(target.account,target.folder,version,'replace');return;
   }
   const prior=selectedAccount(),key=port.preferred(prior);
   if(!key)return;
   if(key!==prior)await selectHost('choose-account',key);
   if(version===selectionVersion)await switchMailbox(key,null,version,binding.getAddress()===null?'replace':'push');
  }
  async function connect(version=selectionVersion){
   try{await execute('inventory');while(initialAddress&&!observed(initialAddress)&&port.hasInventoryPending()&&!disposed&&version===selectionVersion){await new Promise(r=>setTimeout(r,1000));if(disposed||version!==selectionVersion)return;await execute('inventory');}if(version!==selectionVersion)return;connected=true;failures=0;nextPoll=0;await reconcile(version);if(version===selectionVersion&&!initialAddress&&!invalidAddress&&app.readState('state:mail-view')!=='connecting')ready();}
   catch(error){if(version!==selectionVersion||error instanceof SupersededRead)return;connected=false;nextPoll=Date.now()+Math.min(300000,60000*2**Math.min(failures++,3));throw error;}
  }
  if(profile)root.addEventListener('click',event=>{
   const key=event.target.closest?.('button[data-select-key]')?.getAttribute('data-select-key');
   if(key==='unified')trace('ui.click',{account:'unified',folder:'inbox'});
   else if(key?.startsWith('account:'))trace('ui.click',{account:profile.slot(key.slice(8)),folder:null});
   else if(key?.startsWith('folder:')){const [account,folder]=JSON.parse(key.slice(7));trace('ui.click',{account:profile.slot(account),folder});}
  },true);
  // Compose is a local view transition, not an outgoing mutation. Serialize
  // the user's click with the existing host read queue instead of letting a
  // background snapshot consume it at the port's busy admission gate.
  root.addEventListener('click',event=>{
   const button=event.target.closest?.('button[data-intent="intent:compose"]');
   if(!button||button.disabled||disposed)return;
   event.preventDefault();event.stopImmediatePropagation();
   if(composeQueued||app.readState('state:mail-view')!=='mail')return;
   composeQueued=true;
   const version=selectionVersion,account=selectedAccount(),folder=selectedFolder();
   const current=()=>!disposed&&version===selectionVersion&&selectedAccount()===account&&selectedFolder()===folder&&app.readState('state:mail-view')==='mail';
   void enqueue(async()=>{
    try{
     if(!current())return;
     // A direct user read may also be in flight outside the host queue.
     const deadline=Date.now()+15000;
     while(port.isBusy()&&current()&&Date.now()<deadline)await new Promise(r=>setTimeout(r,25));
     if(!current())return;
     if(port.isBusy())throw Error('Mailbox read still in progress; choose Compose again');
     await execute('compose');
    }finally{composeQueued=false;}
   });
  },true);
  root.addEventListener('click',event=>{
   const button=event.target.closest?.('button[data-intent="intent:change-credentials"],button[data-intent="intent:update-credentials"]');
   if(!button||button.disabled||disposed)return;
   event.preventDefault();event.stopImmediatePropagation();
   if(credentials.isOpen()||credentials.isBusy()||app.readState('state:mail-view')!=='mail')return;
   const key=selectedAccount(),version=selectionVersion,name=button.dataset.intent.slice(7);
   void enqueue(async()=>{
    const deadline=Date.now()+15000;
    while(port.isBusy()&&!disposed&&version===selectionVersion&&Date.now()<deadline)await new Promise(r=>setTimeout(r,25));
    if(disposed||version!==selectionVersion||selectedAccount()!==key)return;
    await execute(name);
    const target=port.credentialAccount(key);
    if(version===selectionVersion&&selectedAccount()===key&&target&&app.readState('state:credential-target')===target.email)credentials.openLocal(target);
   },version);
  },true);
  root.addEventListener('mcel:parity-operation',event=>{
   const d=event.detail;if(d.appId!=='email'||disposed)return;
   if(d.phase==='dispatch'&&d.intentId==='intent:create-atomic'){say('Creating your email address. This may take a few minutes.');return;}
   if(d.phase==='dispatch'&&['intent:list','intent:next','intent:previous','intent:refresh'].includes(d.intentId)&&!handling){say('Loading selected mailbox…');return;}
   if(d.phase!=='settled')return;
   const name=d.intentId.slice(7);
   if(d.disposition==='selected'&&['choose-account','choose-folder'].includes(name)&&!hostSelection){
    const account=selectedAccount(),folder=name==='choose-folder'?selectedFolder():null;
    // A click on a stale folder from a prior account must never route mail there.
    if(folder!==null&&!port.validFolder(account,folder))return;
    const version=++selectionVersion;managedOrigin=null;initialAddress=null;invalidAddress=false;
    if(profile)trace('ui.selection',{operation:name});
    clearAttachments();port.cancelRead();say(account==='add'?'Opening account setup…':'Loading selected mailbox…');
    void enqueue(async()=>{while(port.isBusy()&&!disposed&&version===selectionVersion)await new Promise(r=>setTimeout(r,25));if(version===selectionVersion)await switchMailbox(account,folder,version);},version);return;
   }
   const version=selectionVersion;
   if(d.disposition==='selected'&&name==='choose-message'){
    const messageId=app.readState('state:message');
    const current=()=>!disposed&&version===selectionVersion&&app.readState('state:message')===messageId;
    void enqueue(async()=>{
     if(!current())return;
     say('Loading selected message…');await execute('read');if(!current())return;
     await execute('attachments');if(!current())return;
     await execute('choose-attachment',{key:''});if(!current())return;
     // Only a user-selected, successfully loaded message can trigger a write.
     // The separate writer intent preserves the read-only detail capability.
     let markError=null;
     try{await execute('mark-read');}catch(error){markError=error;}
     if(!current())return;
     await execute('folder-context');if(!current())return;
     await execute('view',{mode:'reader'});
     if(current()){if(markError)say('Message opened; read status not confirmed: '+String(markError.message||markError));else ready();}
    },version);return;
   }
   if(d.disposition!=='completed'){if(['failed','refused-before-attempt','refused'].includes(d.disposition))say('Email operation unavailable; see operation result');return;}
   if(['reconnect','enroll','enroll-other','create-atomic','rfc-managed-enroll-initial','rfc-managed-create','rfc-managed-reset','rfc-managed-enroll-pending'].includes(name))void enqueue(()=>connect(version),version);
   if(!handling&&['list','next','previous','refresh'].includes(name))void enqueue(async()=>{await execute('page');await execute('credential-availability');ready();},version);
   if(['compose','reply','back'].includes(name)){
    // The admitted capability sets draft mode; local selection owns visibility.
    const target=app.readState('state:mail-view-transition');
    if(target!==(name==='back'?'mail':'compose'))return;
    clearAttachments();void enqueue(async()=>{await execute('view',{mode:target});if(name!=='back'&&version===selectionVersion)await execute('prepare-draft');},version);
   }
   if(['move-message','trash-message','restore-message','permanent-delete'].includes(name)){
    void enqueue(async()=>{await execute('view',{mode:'mail'});await execute('refresh');if(version===selectionVersion){await execute('page');await execute('credential-availability');ready();}},version);
   }
   if(name==='send'){
    const draft=port.takeSubmittedDraft(),form=root.querySelector('form[data-intent="intent:send"]');
    if(draft&&form&&Object.entries(draft).every(([key,value])=>form.elements[key]?.value===value))form.reset();
    clearAttachments();void enqueue(async()=>{await execute('view',{mode:'mail'});await execute('refresh');if(version===selectionVersion){await execute('page');await execute('credential-availability');ready();}},version);
   }
  });
  void enqueue(connect);
  const poll=()=>{
   if(disposed||document.hidden||handling||composeQueued||credentials.isOpen()||credentials.isBusy()||port.isBusy()||Date.now()<nextPoll)return;
   const version=selectionVersion,current=app.readState('state:mail-view');
   if(['add','compose','reader','servers'].includes(current))return;
   if(!connected){if(Date.now()>=nextPoll)void enqueue(()=>connect(version),version);return;}
   if(current==='connecting')return;
   void enqueue(async()=>{
    try{await execute('inventory');if(version!==selectionVersion)return;const prior=selectedAccount();if(port.preferred(prior)!==prior)await reconcile(version);ready();}
    catch(error){if(version!==selectionVersion||error instanceof SupersededRead)return;nextPoll=Date.now()+60000;say('Account inventory unavailable; retained last observed accounts');}
   },version);
  };
  const timer=setInterval(()=>{if(!port.hasInventoryPending()&&Date.now()>=nextPoll)poll();},60000);
  const progressTimer=setInterval(()=>{
   if(disposed||document.hidden||handling||composeQueued||credentials.isOpen()||credentials.isBusy()||port.isBusy()||app.readState('state:mail-view')!=='mail')return;
   const version=selectionVersion;
   // Alternate outstanding inventory and message snapshots so neither starves.
   if(port.inventoryPollDue()&&(!port.mailPollDue()||inventoryTurn)){inventoryTurn=false;poll();}
   else if(port.mailPollDue()){if(profile)trace('poll.dispatch');inventoryTurn=true;void enqueue(async()=>{await execute('refresh');if(version===selectionVersion){await execute('page');await execute('credential-availability');ready();}},version);}
  },1000);
  window.addEventListener('pagehide',()=>{disposed=true;binding.release();port.cancelRead();clearInterval(timer);clearInterval(progressTimer);credentials.dispose();managed.dispose();app.unmount();},{once:true});
 }catch(error){notice.textContent='MCEL Email unavailable: '+String(error.message||error);}
})();</script></body></html>'''
    return attach_inert_presentation(page, repo, 'email', 'mcel-workbench', promoted=True)
