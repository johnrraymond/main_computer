"use strict";
(function(global){
 const folders={inbox:'Inbox',starred:'Starred',sent:'Sent',drafts:'Drafts',all:'All mail',spam:'Spam',trash:'Trash'};
 const text=v=>v==null?'':String(v);
 // Enabled only by the authenticated profiling browser before the page loads.
 const profiling=global.__mcEmailProfileEnabled===true;
 const profileEvents=[], profileAccounts=new Map(), profileJobIds=new Map();let profileDropped=0,requestSequence=0;
 const now=()=>global.performance.now();
 const caseId=()=>Number.isInteger(global.__mcEmailProfileCase)?global.__mcEmailProfileCase:0;
 function emit(stage,fields={},id=caseId()){
  if(!profiling)return;
  if(profileEvents.length>=20000){profileDropped++;return;}
  profileEvents.push({stage,case:id,t_ms:now(),...fields});
 }
 function slot(account){if(!account)return 'unified';if(!profileAccounts.has(account))profileAccounts.set(account,(account.startsWith('atomic:')?'atomic':'gofer')+'-'+(profileAccounts.size+1));return profileAccounts.get(account);}
 if(profiling)global.__mcEmailProfile=Object.freeze({emit,slot,drain:()=>({events:profileEvents.splice(0),dropped:profileDropped})});
 const specs={inventory:[],navigation:['account'],reconnect:[],'load-mailbox':['account','folder','query'],view:['mode'],list:['account','query'],next:[],previous:[],refresh:[],page:[],read:['selected'],attachments:['selected'],download:['selected','file'],back:[],compose:[],reply:['selected'],'prepare-draft':[],sync:[],flag:['kind','selected'],'mark-read':['selected'],'folder-context':['selected'],'move-message':['selected','target'],'trash-message':['selected'],'restore-message':['selected'],'permanent-delete':['selected','confirmation'],enroll:['provider','email','password'],'create-atomic':['username'],'enroll-other':['email','password','username','imap_host','imap_port','imap_tls_mode','smtp_host','smtp_port','smtp_tls_mode'],'rfc-coolify-discover':['coolify_url','password','server_uuid'],'rfc-managed-deploy':['coolify_url','password','server_uuid','project_uuid','environment_uuid','domain','mail_host','email'],'rfc-managed-list':[],'rfc-managed-identities':['server_id'],'rfc-managed-enroll-initial':['server_id','email'],'rfc-managed-create':['server_id','email','confirmation'],'rfc-managed-reset':['server_id','email','confirmation'],'rfc-managed-enroll-pending':['server_id','email'],'rfc-managed-forget-authority':['server_id','confirmation'],'rfc-managed-restore-authority':['server_id','password'],send:['from_email','to','subject','body','attachment_manifest']};
 Object.assign(specs,{'credential-availability':['account'],'change-credentials':['account'],'update-credentials':['account'],'rfc-cm05-replace':['account','email','ticket'],'rfc-cm05-managed-change':['server_id','account','email','ticket'],'rfc-cm05-managed-recover':['server_id','account','email'],'rfc-cm05-managed-status':['server_id']});
 const writes=new Set(['rfc-cm05-replace','rfc-cm05-managed-change','rfc-cm05-managed-recover','sync','flag','mark-read','move-message','trash-message','restore-message','permanent-delete','enroll','enroll-other','create-atomic','rfc-coolify-discover','rfc-managed-deploy','rfc-managed-enroll-initial','rfc-managed-create','rfc-managed-reset','rfc-managed-enroll-pending','rfc-managed-forget-authority','rfc-managed-restore-authority','send']);
 function admitted(r){const name=r?.intentId?.slice(7);return !!name&&Object.hasOwn(specs,name)&&r.appId==='email'&&r.intentId==='intent:'+name&&r.effectId==='effect:'+name+'.request'&&r.capabilityId==='capability:mail-'+(writes.has(name)?'writer':'reader')&&r.operation===name&&r.runtimeMethod===name.replace(/-([a-z])/g,(_,c)=>c.toUpperCase())&&r.risk===(writes.has(name)?'consequential':'external-read')&&r.arguments&&Object.keys(r.arguments).sort().join(',')===specs[name].slice().sort().join(',')&&Object.entries(r.arguments).every(([k,v])=>k.endsWith('_port')?Number.isInteger(v):typeof v==='string');}
 async function api(action,args={},signal){
  const tracked=profiling&&['read-start','read-poll'].includes(action), id=tracked?caseId():0, start=tracked?now():0;
  const info=tracked?{action,request_id:++requestSequence,trace_id:profileJobIds.get(args.job)||null,kind:args.request?.action||'poll',...(args.request?.action==='list'?{account:slot(args.request.account),folder:args.request.folder}:{})}:null;
  if(tracked)emit('http.start',info,id);
  const parityId=++global.__mcelEmailParityId||(global.__mcelEmailParityId=1),parityStart=performance.now();
  try{global.document?.dispatchEvent(new global.CustomEvent('mcel:parity-transport',{detail:{phase:'request',requestId:parityId,endpoint:'/api/applications/email',method:'POST'}}));}catch(_){}
  let response;try{response=await global.fetch('/api/applications/email',{method:'POST',signal,credentials:'same-origin',cache:'no-store',headers:{'Content-Type':'application/json'},body:JSON.stringify({action,...args,...(tracked?{profile:true}:{})})});}catch(e){if(tracked)emit('http.error',{...info,duration_ms:now()-start,aborted:!!signal?.aborted},id);if(signal?.aborted)throw Error('Mail read superseded');throw Error('Email service unavailable');}
  const headers=tracked?now():0;
  let data;try{data=await response.json();}catch(_){throw Error('Invalid mail service response');}
  if(tracked&&data?.profile?.trace_id&&data.job){profileJobIds.set(data.job,data.profile.trace_id);if(profileJobIds.size>128)profileJobIds.delete(profileJobIds.keys().next().value);}
  if(tracked)emit('http.end',{...info,duration_ms:now()-start,headers_ms:headers-start,json_ms:now()-headers,status:response.status||0,done:data?.done===true,profile:data?.profile||null},id);
  try{global.document?.dispatchEvent(new global.CustomEvent('mcel:parity-transport',{detail:{phase:'response',requestId:parityId,endpoint:'/api/applications/email',status:response.status,outcome:response.ok&&data?.ok===true?'http-ok':'http-failed',durationMs:Math.round(performance.now()-parityStart)}}));}catch(_){}
  if(!response.ok||data?.ok!==true){const error=text(data?.error);throw Error(/^[A-Z][A-Z_0-9]{1,100}$/.test(error)?error:'Mail operation refused');}return data;
 }
 function create(){
  let senders={}, location='', destination=null, query='',offset=0,available=0,total=0,size=20,truncated=false,rows=[],message=null,reply=false,busy=false,inventoryKnown=false;
  let accountOrder=[], rememberedFolders=new Map(), activeRead=null, mailJob=null, inventoryJob=null, mailNotice='', inventoryNotice='', submittedDraft=null;
  let attachmentFiles=[],attachmentManifest='',attachmentInvalid=false;
  const fileType=f=>f.type||'application/octet-stream';
  function chooseAttachments(files){
   attachmentFiles=Array.from(files);attachmentInvalid=attachmentFiles.length>8||attachmentFiles.reduce((n,f)=>n+f.size,0)>1000000||attachmentFiles.some(f=>!f.size||!f.name||f.name.length>200||/[\x00-\x1f\x7f/\\"]/.test(f.name)||['.','..'].includes(f.name)||!/^[-A-Za-z0-9!#$&^_.+]+\/[-A-Za-z0-9!#$&^_.+]+$/.test(fileType(f))||fileType(f).length>127);
   if(attachmentInvalid){attachmentFiles=[];attachmentManifest='Invalid attachments — remove or replace (8 files, 1 MB total)';}
   else attachmentManifest=attachmentFiles.map(f=>`${f.name} (${f.size} bytes; ${fileType(f)})`).join('; ');
   return attachmentManifest;
  }
  async function encodeAttachment(f){const bytes=new Uint8Array(await f.arrayBuffer());let binary='';for(let i=0;i<bytes.length;i+=32768)binary+=String.fromCharCode(...bytes.subarray(i,i+32768));return {name:f.name,content_type:fileType(f),data:global.btoa(binary)};}
  const MAILBOX_REFRESH_MS=15000;
  const mailboxCache=new Map();let nextMailboxRefresh=0,mailObserved=false,mailCached=false,transportFailures=0,projectionSequence=0,projectionId=null;
  function resetMailbox(){available=0;total=0;size=20;truncated=false;rows=[];message=null;mailObserved=false;mailCached=false;transportFailures=0;projectionId=null;}
  function publicRows(){return rows.map(({accountId,...r})=>r);}
  function cancelRead(){activeRead?.abort();}
  function assertCurrent(signal){if(signal?.aborted)throw Error('Mail read superseded');}
  async function readApi(action,args,signal,timeout=0){
   assertCurrent(signal);
   // Race abort even when a transport does not implement AbortSignal (e.g. tests).
   let abort,timer;const transport=new AbortController();
   const cancelled=new Promise((_,reject)=>{abort=()=>{transport.abort();reject(Error('Mail read superseded'));};signal.addEventListener('abort',abort,{once:true});});
   const limit=timeout?new Promise((_,reject)=>{timer=global.setTimeout(()=>{reject(Error('EMAIL_READ_TRANSPORT_TIMEOUT'));transport.abort();},timeout);}):null;
   try{return await Promise.race([api(action,args,transport.signal),cancelled,...(limit?[limit]:[])]);}
   finally{if(timer)global.clearTimeout(timer);signal.removeEventListener('abort',abort);}
  }
  async function snapshot(request,job,signal,allowPending=false){
   const deadline=Date.now()+450000;
   const timeout=allowPending?2000:0;
   let d=job?.id?await readApi('read-poll',{job:job.id},signal,timeout):await readApi('read-start',{request},signal,timeout);
   while(!allowPending&&!d.done&&!d.result){
    if(Date.now()>deadline)throw Error('EMAIL_READ_TIMEOUT');
    await new Promise(resolve=>global.setTimeout(resolve,400));assertCurrent(signal);
    d=await readApi('read-poll',{job:d.job},signal);
   }
   assertCurrent(signal);
   if(!d.result&&(!allowPending||d.done))throw Error(Object.values(d.errors||{}).join(', ')||'EMAIL_READ_UNAVAILABLE');
   return d;
  }
  function nextJob(d,prior){
   if(d.done)return null;
   const revision=d.revision??JSON.stringify([d.pending,d.errors,!!d.result]);
   const delay=prior?.id===d.job&&prior.revision===revision?Math.min(4000,(prior.delay||1000)*2):1000;
   if(profiling)emit('poll.scheduled',{delay_ms:delay,trace_id:d.profile?.trace_id||null});
   return {id:d.job,revision,delay,due:Date.now()+delay};
  }
  function progress(d){const pending=d.pending||[], errors=Object.entries(d.errors||{});return [pending.length?'Loading remaining sources: '+pending.length:'',errors.length?'Unavailable sources: '+errors.map(([k,v])=>k+' ('+v+')').join(', '):''].filter(Boolean).join(' · ');}
  async function loadInventory(signal){
   let d;try{d=await snapshot({action:'status'},inventoryJob,signal,inventoryKnown&&!!location);}catch(error){if(!signal.aborted){inventoryJob=null;inventoryNotice='Account inventory unavailable';}throw error;}
   inventoryJob=nextJob(d,inventoryJob);inventoryNotice=progress(d);
   if(profiling)emit("inventory.snapshot",{done:!!d.done,errors:Object.keys(d.errors||{}).length,trace_id:d.profile?.trace_id||null});
   if(!d.result)return navRows(); // Background poll never waits on provider IO.
   const observed=d.result.observed_sources||[];
   // Replace only inventories actually observed; an unavailable backend does not remove accounts.
   const retained=Object.fromEntries(Object.entries(senders).filter(([id])=>!observed.includes(id.startsWith('atomic:')?'atomic':'gofer')));
   return acceptInventory({...retained,...d.result.senders});
  }
  // Stable account IDs and first-observed order, independent of snapshot order.
  // Duplicate addresses can represent different transports; never merge them by email.
  const sourceLabel=id=>id.startsWith('atomic:')?'Atomic Mail':'Gofer';
  function accountLabel(id){const sender=senders[id];if(!sender)return text(id);
   const same=accountOrder.filter(key=>senders[key].email.toLowerCase()===sender.email.toLowerCase());
   if(same.length<2)return sender.email;
   const source=sourceLabel(id), peers=same.filter(key=>sourceLabel(key)===source);
   return sender.email+' · '+source+(peers.length>1?' ('+id+')':'');
  }
  function navRows(){const result=[];
   if(accountOrder.length>1)result.push({id:'unified',label:'Unified Inbox'});
   for(const id of accountOrder)result.push({id:'account:'+id,label:accountLabel(id)});
   result.push({id:'add',label:'Add Account'},{id:'servers',label:'My Mail Servers'});return result;
  }
  const accountId=key=>typeof key==='string'&&key.startsWith('account:')&&Object.hasOwn(senders,key.slice(8))?key.slice(8):null;
  // The observed account ID is immutable; no selection by label or first match.
  function passwordAccount(key){const id=accountId(key);return id&&!id.startsWith('atomic:')&&!senders[id].default_identity?{account:id,email:senders[id].email}:null;}
  function credentialAccounts(email){return accountOrder.map(id=>passwordAccount('account:'+id)).filter(a=>a&&a.email.toLowerCase()===email.toLowerCase());}
  function credentialAccount(key){const a=passwordAccount(key);return a&&credentialAccounts(a.email).length===1?a:null;}
  const credentialDrafts=new Map();
  function stageCredentials(action,target,password,smtpPassword){
   if(!['rfc-cm05-replace','rfc-cm05-managed-change'].includes(action)||!password||typeof password!=='string')throw Error('Credential input required');
   const ticket=Array.from(global.crypto.getRandomValues(new Uint8Array(24)),x=>x.toString(16).padStart(2,'0')).join('');
   credentialDrafts.set(ticket,{action,account:target.account,email:target.email,server_id:target.server_id||'',password,smtpPassword});return ticket;
  }
  function clearCredential(ticket){credentialDrafts.delete(ticket);}
  function verifiedAccount(a){const observed=credentialAccount('account:'+a.account);if(!observed||observed.email!==a.email)throw Error('Credential account binding unavailable');return observed;}
  async function credentialMutation(action,a){
   const staged=credentialDrafts.get(a.ticket);clearCredential(a.ticket);
   verifiedAccount(a);
   const {account,email}=a;let payload={account,email};
   if(action!=='rfc-cm05-replace')payload={...payload,server_id:a.server_id,confirmation:email};
   if(action!=='rfc-cm05-managed-recover'){
    if(!staged||staged.action!==action||staged.account!==account||staged.email!==email||staged.server_id!==(a.server_id||''))throw Error('Credential submission expired or target changed');
    payload.password=staged.password;if(action==='rfc-cm05-replace'&&staged.smtpPassword)payload.smtp_password=staged.smtpPassword;
   }
   const result=await api(action,payload);
   if(result.account!==account||result.state!=='VERIFIED')throw Error('Credential outcome unverified');
   mailboxCache.clear();mailJob=null;nextMailboxRefresh=Date.now();return 'VERIFIED';
  }
  const folderKey=(id,folder)=>'folder:'+JSON.stringify([id,folder]);
  function folderRows(key){const id=accountId(key);return id===null?[]:Object.entries(folders).map(([folder,label])=>({id:folderKey(id,folder),label}));}
  function preferredFolder(key){const id=accountId(key);return id===null?'':folderKey(id,rememberedFolders.get(id)||'inbox');}
  function validFolder(key,folder){return folderRows(key).some(row=>row.id===folder);}
  function acceptInventory(data){if(!data||typeof data!=='object'||Array.isArray(data)||Object.entries(data).some(([id,v])=>!id||typeof v?.email!=='string'||!v.email))throw Error('Invalid account inventory');
   const retained=accountOrder.filter(id=>Object.hasOwn(data,id));const known=new Set(retained);
   accountOrder=[...retained,...Object.keys(data).filter(id=>!known.has(id)).sort()];
   if(accountOrder.some(id=>!senders[id]||senders[id].email!==data[id]?.email)||Object.keys(senders).some(id=>!Object.hasOwn(data,id)))mailboxCache.clear();
   senders=Object.fromEntries(Object.entries(data));inventoryKnown=true;for(const id of rememberedFolders.keys())if(!Object.hasOwn(senders,id))rememberedFolders.delete(id);return navRows();}
  function preferred(current){if(current==='servers')return current;if(!inventoryKnown)return '';if(!accountOrder.length)return 'add';if(current&&current!=='add'&&navRows().some(row=>row.id===current))return current;if(current==='add'&&location==='add')return current;return accountOrder.length>1?'unified':'account:'+accountOrder[0];}
  function setLocation(account,folder){let d,key;
   if(['add','servers'].includes(account)&&!folder){d={account:null,folder:null};key=account;}
   else if(account==='unified'&&!folder&&accountOrder.length>1){d={account:'',folder:'inbox'};key='unified';}
   else {const id=accountId(account);if(id===null||!validFolder(account,folder))throw Error('Select an observed account and folder');const name=JSON.parse(folder.slice(7))[1];d={account:id,folder:name};key=folder;rememberedFolders.set(id,name);}
   if(key!==location){location=key;query='';offset=0;resetMailbox();mailJob=null;nextMailboxRefresh=0;mailNotice='';}destination=d;return d;
  }
  function applyMailbox(data){
   if(!Array.isArray(data.messages))throw Error('Invalid message inventory');
   const started=profiling?now():0;
   available=data.available;total=data.total;size=data.page_size;truncated=data.truncated;
   rows=data.messages.map(r=>({id:text(r.id),sender:text(r.sender||'Message unavailable'),subject:text(r.subject||'(No subject)'),preview:text(r.snippet),date:text(r.date),account:accountLabel(r.account),accountId:text(r.account)}));
   mailObserved=true;if(profiling){projectionId=++projectionSequence;emit("mail.transform",{duration_ms:now()-started,rows:rows.length,projection_id:projectionId});}
  }
  async function list(a,name,signal){
   // Only navigation may establish a new mailbox destination. User searches
   // operate on the current observed destination (including Unified Inbox).
   const d=name==='load-mailbox'?setLocation(a.account,a.folder):destination;
   if(name==='list'&&(!d||a.account!==(d.account===''?'unified':'account:'+d.account)))throw Error('Mailbox selection changed');
   if(!d||d.account===null)throw Error('Select a mailbox');
   // Keep completed snapshots live as well as in-flight jobs. Refresh uses
   // the current account, folder, query and page, never a provider sync.
   nextMailboxRefresh=Date.now()+MAILBOX_REFRESH_MS;
   if(name==='list'||name==='load-mailbox'){query=a.query;offset=0;mailJob=null;resetMailbox();}
   let requested=offset;
   if(mailJob&&['next','previous'].includes(name))throw Error('Wait for remaining mailbox sources before paging');
   if(name==='next')requested=offset+size;if(name==='previous')requested=Math.max(0,offset-size);
   if(name==='next'&&requested>=available)return publicRows();
   const request={action:'list',folder:d.folder,query,account:d.account,offset:requested};
   const target=profiling?{account:slot(d.account),folder:d.folder,operation:name}:null;
   if(profiling)emit('mail.begin',target);
   const cacheKey=JSON.stringify(request), priorJob=name==='refresh'?mailJob:null;
   if(name==='refresh'&&!priorJob)transportFailures=0;
   if(requested!==offset){resetMailbox();offset=requested;}
   const cached=mailboxCache.get(cacheKey);
   if(!mailObserved&&cached){applyMailbox(cached);mailCached=true;if(profiling)emit('mail.cache',{...target,rows:rows.length,projection_id:projectionId});
    if(name==='load-mailbox'){mailJob={id:null,due:Date.now(),delay:1000};mailNotice='Refreshing mailbox · Showing last loaded messages';return publicRows();}
   }
   // A single read-start/poll is an admission/snapshot request, not a wait for
   // provider IO. The controller continues polling only in the mailbox view.
   let snap;
   try{snap=await snapshot(request,priorJob,signal,true);}
   catch(error){if(signal.aborted)throw error;const code=String(error.message||error);
    if(['EMAIL_READ_TRANSPORT_TIMEOUT','Email service unavailable','EMAIL_READ_JOB_EXPIRED'].includes(code)&&++transportFailures<=3){
     // A lost admission response is not a failed provider read. Retry start (server
     // coalesces in-flight requests) or poll the existing token after a timeout.
     mailJob={id:code==='EMAIL_READ_JOB_EXPIRED'?null:priorJob?.id||null,due:Date.now()+Math.min(4000,1000*transportFailures)};
     if(profiling)emit('mail.retry',{...target,attempt:transportFailures});
     mailNotice='Mailbox connection interrupted · Retrying ('+transportFailures+'/3)'+(mailObserved?' · Showing last loaded messages':'');return publicRows();
    }
    if(profiling)emit('mail.failed',target);
    mailJob=null;mailNotice='Mailbox unavailable: '+code+(mailObserved?' · Showing last loaded messages':'')+' · Refresh to retry';return publicRows();} 
   assertCurrent(signal);transportFailures=0;mailJob=nextJob(snap,priorJob);mailNotice=progress(snap);
   if(profiling)emit('mail.snapshot',{...target,trace_id:snap.profile?.trace_id||null,done:!!snap.done,has_result:!!snap.result,errors:Object.keys(snap.errors||{}).length,rows:snap.result?.messages?.length??null,projection_id:snap.result?projectionSequence+1:null});
   if(!snap.result){mailNotice=(mailNotice||'Loading mailbox')+(mailObserved?' · Showing last loaded messages':'');return publicRows();}
   applyMailbox(snap.result);mailCached=false;
   // Only complete successful snapshots are reusable. Bound memory and keep
   // cached data in this authenticated page, keyed by exact account/query/page.
   if(snap.done&&!Object.keys(snap.errors||{}).length){mailboxCache.delete(cacheKey);mailboxCache.set(cacheKey,snap.result);if(mailboxCache.size>24)mailboxCache.delete(mailboxCache.keys().next().value);}
   return publicRows();
  }
  function currentMessage(id){if(!message||message.id!==id)throw Error('Open the selected message first');return message;}
  function senderFor(value){const entries=Object.entries(senders).filter(([id,v])=>!v.default_identity&&(v.email.toLowerCase()===value.toLowerCase()||accountLabel(id)===value));if(entries.length!==1)throw Error('Choose an exact connected sending address (use its full navigation label if duplicated)');return entries[0];}
  function senderChoice(id){return senders[id]&&!senders[id].default_identity?accountLabel(id):'';}
  function suggestedSender(){const id=destination?.account;return senderChoice(id)||(accountOrder.length===1?senderChoice(accountOrder[0]):'');}
  async function invoke(r){if(!admitted(r)||busy)throw Error('Mail operation not admitted');busy=true;const a=r.arguments;const controller=writes.has(r.operation)?null:new AbortController();if(controller)activeRead=controller;const signal=controller?.signal;try{switch(r.operation){
   case 'inventory':case 'reconnect':return await loadInventory(signal);
   case 'navigation':return folderRows(a.account);
   case 'credential-availability':return !credentialAccount(a.account)?'unavailable':/^(Mailbox unavailable:|Mailbox connection interrupted|Unavailable sources:)| · Unavailable sources:/.test(mailNotice)?'repair':'available';
   case 'change-credentials':case 'update-credentials':{const target=credentialAccount(a.account);if(!target)throw Error('Choose a supported existing account');return target.email;}
   case 'rfc-cm05-replace':case 'rfc-cm05-managed-change':case 'rfc-cm05-managed-recover':return await credentialMutation(r.operation,a);
   case 'rfc-cm05-managed-status':{const d=await api(r.operation,{server_id:a.server_id});if(d.pending===null)return {state:'NONE',account:'',email:''};const p=d.pending;if(!p||!['REMOTE_RESET_INTENT','REMOTE_VERIFIED'].includes(p.state)||typeof p.account!=='string'||!p.account||typeof p.email!=='string'||!p.email)throw Error('Credential status unverified');return {state:p.state,account:p.account,email:p.email};}
   case 'view':if(!['connecting','add','mail','reader','compose','servers'].includes(a.mode))throw Error('Invalid view');return a.mode;
   case 'load-mailbox':case 'list':case 'next':case 'previous':case 'refresh':return await list(a,r.operation,signal);
   case 'page':if(!mailObserved)return mailJob?'Loading messages…':mailNotice?'Mailbox unavailable · Refresh to retry':'No mailbox loaded';if(mailCached)return mailJob?'Last loaded mailbox · Refreshing':'Last loaded mailbox · Refresh to retry';return available?`${offset+1}–${Math.min(offset+rows.length,available)} of ${truncated?available+'+':total}${mailNotice?' (responding sources)':''}`:mailNotice?'No messages in responding sources':'No messages';
   case 'read':{const row=rows.find(x=>x.id===a.selected);if(!row)throw Error('Select an observed message');const d=(await snapshot({action:'detail',id:a.selected},null,signal)).result;assertCurrent(signal);message={...d,id:a.selected,accountId:row.accountId,sourceFolder:destination?.folder,sourceAccount:destination?.account};return {subject:text(d.subject),from:text(d.sender),to:text(d.to),date:text(d.date),body:text(d.body)};}
   case 'attachments':return (currentMessage(a.selected).files||[]).map(x=>({id:String(x.index),name:text(x.name)}));
   case 'download':{const m=currentMessage(a.selected);const f=(m.files||[]).find(x=>String(x.index)===a.file);if(!f)throw Error('Select an attachment');const d=(await snapshot({action:'attachment',id:m.id,index:f.index},null,signal)).result;const bytes=Uint8Array.from(global.atob(d.data),x=>x.charCodeAt(0));const url=global.URL.createObjectURL(new Blob([bytes],{type:'application/octet-stream'}));const link=global.document.createElement('a');link.href=url;link.download=text(d.name).replace(/[\\/\x00-\x1f]/g,'_');global.document.body.append(link);link.click();link.remove();global.setTimeout(()=>global.URL.revokeObjectURL(url),30000);return 'Attachment downloaded';}
   case 'back':reply=false;return 'mail';
   case 'compose':reply=false;return 'compose';
   case 'reply':currentMessage(a.selected);reply=true;return 'compose';
   case 'prepare-draft':chooseAttachments([]);return reply&&message?{from_email:senderChoice(message.accountId),to:text(message.reply_to),subject:/^re:/i.test(message.subject)?text(message.subject):'Re: '+text(message.subject),body:'',attachment_manifest:''}:{from_email:suggestedSender(),to:'',subject:'',body:'',attachment_manifest:''};
   case 'sync':await api('sync');mailboxCache.clear();return 'Synchronization requested';
   case 'flag':currentMessage(a.selected);await api('flag',{id:a.selected,kind:a.kind});mailboxCache.clear();mailJob=null;nextMailboxRefresh=Date.now();return 'Flag change requested';
   case 'mark-read':{const m=currentMessage(a.selected);const result=await api('flag',{id:m.id,account:m.accountId,kind:'mark-read'});mailboxCache.clear();mailJob=null;nextMailboxRefresh=Date.now();return result.state==='already_read'?'Message already read':'Read flag change requested';}
   case 'folder-context':{const m=currentMessage(a.selected);return m.sourceAccount&&m.sourceAccount===m.accountId&&['inbox','sent','drafts','spam','trash'].includes(m.sourceFolder)?m.sourceFolder==='trash'?'trash':'concrete':'none';}
   case 'move-message':case 'trash-message':case 'restore-message':case 'permanent-delete':{const m=currentMessage(a.selected);if(!m.sourceAccount||m.sourceAccount!==m.accountId||destination?.account!==m.sourceAccount||destination?.folder!==m.sourceFolder||!['inbox','sent','drafts','spam','trash'].includes(m.sourceFolder))throw Error('Open message in its account folder');const kind={'move-message':'move','trash-message':'trash','restore-message':'restore','permanent-delete':'permanent-delete'}[r.operation];await api('folder-mutation',{id:m.id,account:m.accountId,source:m.sourceFolder,kind,target:a.target||'',confirmation:a.confirmation||''});resetMailbox();offset=0;mailboxCache.clear();mailJob=null;nextMailboxRefresh=Date.now();return 'Folder change requested';}
   case 'create-atomic':{const provider='atomicmail';const username=text(a.username).trim().toLowerCase();if(provider==='atomicmail'&&username&&!/^[a-z][a-z0-9]{4,20}$/.test(username))throw Error('Choose 5–21 lowercase letters or digits, starting with a letter');let d=await api('create-account',{provider,username,agent_mailbox_consent:true});const deadline=Date.now()+1200000;while(d.state==='running'&&Date.now()<deadline){await new Promise(resolve=>global.setTimeout(resolve,2500));d=await api('provision-status',{provider,username:d.username});}if(d.state!=='ready')throw Error(d.error||'EMAIL_PROVISION_PENDING_REOPEN_CREATE');inventoryJob=null;location='';destination=null;return 'Address created: '+text(d.email);}
   case 'enroll':case 'enroll-other':{if(r.operation==='enroll'&&!['gmail','yahoo'].includes(a.provider))throw Error('Choose Gmail or Yahoo');const d=await api('enroll',r.operation==='enroll-other'?{...a,provider:'other'}:a);acceptInventory({...senders,...d.senders});inventoryJob=null;location='';destination=null;return 'Account connected';}
   case 'rfc-coolify-discover':{const d=await api(r.operation,a);return 'Coolify authority verified. Projects: '+d.projects.map(x=>text(x.name)+' ('+text(x.uuid)+')').join('; ');}
   case 'rfc-managed-list':{const d=await api(r.operation,a);return d.servers.length?d.servers.map(x=>text(x.domain)+' · '+text(x.id)+' · '+text(x.state)+' · '+text(x.initial_email||x.pending_email)).join('; '):'No managed mail servers';}
   case 'rfc-managed-identities':{const d=await api(r.operation,a);return d.identities.length?d.identities.join('; '):'No hosted mailboxes';}
   case 'rfc-managed-deploy':{const d=await api(r.operation,a);return 'Deployment requested: '+text(d.server_id)+'. Connect initial mailbox after DNS/TLS and server readiness.';}
   case 'rfc-managed-forget-authority':case 'rfc-managed-restore-authority':await api(r.operation,a);return 'Administrative authority updated';
   case 'rfc-managed-enroll-initial':case 'rfc-managed-create':case 'rfc-managed-reset':case 'rfc-managed-enroll-pending':{const d=await api(r.operation,a);acceptInventory({...senders,...d.senders});inventoryJob=null;location='';destination=null;return 'Managed account connected';}
   case 'send':{const [account_id,sender]=senderFor(a.from_email);if(reply&&message&&account_id!==message.accountId)throw Error('Reply must use the original account');if(attachmentInvalid||a.attachment_manifest!==attachmentManifest)throw Error('Attachment selection changed; remove or reselect attachments');const {attachment_manifest,...fields}=a;const files=attachmentFiles.slice();const attachments=await Promise.all(files.map(encodeAttachment));await api('send',{...fields,from_email:sender.email,account_id,in_reply_to:reply?text(message?.message_id):'',references:reply?text(message?.message_id):'',...(attachments.length?{attachments}:{})});mailboxCache.clear();submittedDraft={...a};reply=false;return 'Submitted; delivery not independently verified';}
   default:throw Error('Mail operation not admitted');
  }}finally{if(activeRead===controller)activeRead=null;busy=false;}}
  const managedActions=new Set(['list','controllers','register','discover','prepare','status','identities','deploy','recover','diagnostics','undeploy','withdraw','create-mailbox','reset-mailbox','recover-mailbox','enroll']);
  async function managedCall(action,args={}){if(!managedActions.has(action))throw Error('Managed mail operation not admitted');const result=await api('rfc-cm03-'+action,args);if(action==='enroll'){inventoryJob=null;location='';destination=null;}return result;}
  return Object.freeze({managedCall,credentialAccount,credentialAccounts,stageCredentials,clearCredential,chooseAttachments,profileProjection:()=>projectionId,authorize:async r=>admitted(r)&&!busy,invoke,preferred,preferredFolder,validFolder,navRows,setLocation,isBusy:()=>busy,isWriting:()=>busy&&!activeRead,cancelRead,hasPending:()=>!!mailJob,hasInventoryPending:()=>!!inventoryJob,mailPollDue:()=>mailJob?Date.now()>=(mailJob.due||0):destination?.account!=null&&nextMailboxRefresh>0&&Date.now()>=nextMailboxRefresh,inventoryPollDue:()=>!!inventoryJob&&Date.now()>=(inventoryJob.due||0),mailNotice:()=>mailNotice,emptyMessage:()=>!mailObserved?(mailJob?'Loading messages…':mailNotice?'Mailbox unavailable — refresh to retry':'Mailbox not yet loaded'):mailNotice?'No messages in responding sources':'No messages to display',inventoryNotice:()=>inventoryNotice,takeSubmittedDraft:()=>{const draft=submittedDraft;submittedDraft=null;return draft;}});
 }
 global.McelSemanticEmailPorts=Object.freeze({create,admitted});
})(typeof window==='undefined'?globalThis:window);
