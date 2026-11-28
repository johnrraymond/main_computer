"use strict";
(function(global){
 const folders={inbox:'Inbox',starred:'Starred',sent:'Sent',drafts:'Drafts',all:'All mail',spam:'Spam',trash:'Trash'};
 const text=v=>v==null?'':String(v);
 const specs={inventory:[],navigation:[],reconnect:[],'load-mailbox':['location','query'],view:['mode'],list:['location','query'],next:[],previous:[],refresh:[],page:[],read:['selected'],attachments:['selected'],download:['selected','file'],back:[],compose:[],reply:['selected'],'prepare-draft':[],sync:[],flag:['kind','selected'],enroll:['provider','email','password'],'create-atomic':['username'],'enroll-other':['email','password','username','imap_host','imap_port','imap_tls_mode','smtp_host','smtp_port','smtp_tls_mode'],send:['from_email','to','subject','body']};
 const writes=new Set(['sync','flag','enroll','enroll-other','create-atomic','send']);
 function admitted(r){const name=r?.intentId?.slice(7);return !!name&&Object.hasOwn(specs,name)&&r.appId==='email'&&r.intentId==='intent:'+name&&r.effectId==='effect:'+name+'.request'&&r.capabilityId==='capability:mail-'+(writes.has(name)?'writer':'reader')&&r.operation===name&&r.runtimeMethod===name.replace(/-([a-z])/g,(_,c)=>c.toUpperCase())&&r.risk===(writes.has(name)?'consequential':'external-read')&&r.arguments&&Object.keys(r.arguments).sort().join(',')===specs[name].slice().sort().join(',')&&Object.entries(r.arguments).every(([k,v])=>k.endsWith('_port')?Number.isInteger(v):typeof v==='string');}
 async function api(action,args={},signal){
  let response;try{response=await global.fetch('/api/applications/email',{method:'POST',signal,credentials:'same-origin',cache:'no-store',headers:{'Content-Type':'application/json'},body:JSON.stringify({action,...args})});}catch(e){if(signal?.aborted)throw Error('Mail read superseded');throw Error('Email service unavailable');}
  let data;try{data=await response.json();}catch(_){throw Error('Invalid mail service response');}
  if(!response.ok||data?.ok!==true){const error=text(data?.error);throw Error(/^[A-Z][A-Z_0-9]{1,100}$/.test(error)?error:'Mail operation refused');}return data;
 }
 function create(){
  let senders={}, expanded='', location='', query='',offset=0,available=0,total=0,size=20,truncated=false,rows=[],message=null,reply=false,busy=false,inventoryKnown=false;
  let destinations=new Map(), activeRead=null, mailJob=null, inventoryJob=null, mailNotice='', inventoryNotice='', submittedDraft=null;
  function cancelRead(){activeRead?.abort();}
  function assertCurrent(signal){if(signal?.aborted)throw Error('Mail read superseded');}
  async function readApi(action,args,signal){
   assertCurrent(signal);
   // Race abort even when a transport does not implement AbortSignal (e.g. tests).
   let abort;
   const cancelled=new Promise((_,reject)=>{abort=()=>reject(Error('Mail read superseded'));signal.addEventListener('abort',abort,{once:true});});
   try{return await Promise.race([api(action,args,signal),cancelled]);}
   finally{signal.removeEventListener('abort',abort);}
  }
  async function snapshot(request,job,signal){
   const deadline=Date.now()+450000;
   let d=job?await readApi('read-poll',{job:job.id},signal):await readApi('read-start',{request},signal);
   while(!d.done&&!d.result){
    if(Date.now()>deadline)throw Error('EMAIL_READ_TIMEOUT');
    await new Promise(resolve=>global.setTimeout(resolve,400));assertCurrent(signal);
    d=await readApi('read-poll',{job:d.job},signal);
   }
   assertCurrent(signal);
   if(!d.result)throw Error(Object.values(d.errors||{}).join(', ')||'EMAIL_READ_UNAVAILABLE');
   return d;
  }
  function progress(d){const pending=d.pending||[], errors=Object.entries(d.errors||{});return [pending.length?'Loading remaining sources: '+pending.length:'',errors.length?'Unavailable sources: '+errors.map(([k,v])=>k+' ('+v+')').join(', '):''].filter(Boolean).join(' · ');}
  async function loadInventory(signal){
   let d;try{d=await snapshot({action:'status'},inventoryJob,signal);}catch(error){if(!signal.aborted){inventoryJob=null;inventoryNotice='Account inventory unavailable';}throw error;}
   inventoryJob=d.done?null:{id:d.job};inventoryNotice=progress(d);
   const observed=d.result.observed_sources||[];
   // Replace only inventories actually observed; an unavailable backend does not remove accounts.
   const retained=Object.fromEntries(Object.entries(senders).filter(([id])=>!observed.includes(id.startsWith('atomic:')?'atomic':'gofer')));
   return acceptInventory({...retained,...d.result.senders});
  }
  function navRows(){const result=[];destinations=new Map();const add=(id,label,description,account,folder)=>{destinations.set(id,{account,folder});result.push({id,label:description?label+' · '+description:label});};
   const ids=Object.keys(senders);if(ids.length>1)add('unified','Unified Inbox','','','inbox');
   for(const id of ids){const key='account:'+id;add(key,senders[id].email,'',id,'inbox');if(expanded===id)for(const [folder,label] of Object.entries(folders))add('folder:'+JSON.stringify([id,folder]),label,senders[id].email,id,folder);}
   add('add','Add Account','',null,null);return result;
  }
  function acceptInventory(data){if(!data||typeof data!=='object'||Array.isArray(data)||Object.entries(data).some(([id,v])=>!id||typeof v?.email!=='string'||!v.email))throw Error('Invalid account inventory');senders=Object.fromEntries(Object.entries(data));inventoryKnown=true;if(!Object.hasOwn(senders,expanded))expanded='';return navRows();}
  function preferred(current){if(!inventoryKnown)return '';const ids=Object.keys(senders);if(!ids.length)return 'add';if(current&&current!=='add'&&destinations.has(current))return current;if(current==='add'&&location==='add')return current;return ids.length>1?'unified':'account:'+ids[0];}
  function setLocation(key){const d=destinations.get(key);if(!d)throw Error('Select an observed mailbox');if(key!==location){location=key;query='';offset=0;available=0;total=0;rows=[];message=null;mailJob=null;mailNotice='';}if(d.account)expanded=d.account;return d;}
  async function list(a,name,signal){const d=setLocation(a.location||location);if(d.account===null)throw Error('Select a mailbox');if(name==='list'||name==='load-mailbox'){query=a.query;offset=0;mailJob=null;}let requested=offset;
   if(mailJob&&['next','previous'].includes(name))throw Error('Wait for remaining mailbox sources before paging');
   if(name==='next')requested=offset+size;if(name==='previous')requested=Math.max(0,offset-size);if(name==='next'&&requested>=available)return rows.map(({accountId,...r})=>r);
   const request={action:'list',folder:d.folder,query,account:d.account,offset:requested};
   let snap;try{snap=await snapshot(request,name==='refresh'?mailJob:null,signal);}catch(error){if(!signal.aborted){mailJob=null;mailNotice='Mailbox read unavailable';}throw error;}const data=snap.result;
   if(!Array.isArray(data.messages))throw Error('Invalid message inventory');
   assertCurrent(signal);mailJob=snap.done?null:{id:snap.job};mailNotice=progress(snap);
   offset=requested;available=data.available;total=data.total;size=data.page_size;truncated=data.truncated;
   rows=data.messages.map(r=>({id:text(r.id),sender:text(r.sender||'Message unavailable'),subject:text(r.subject||'(No subject)'),preview:text(r.snippet),date:text(r.date),account:text(senders[r.account]?.email||r.account),accountId:text(r.account)}));return rows.map(({accountId,...r})=>r);
  }
  function currentMessage(id){if(!message||message.id!==id)throw Error('Open the selected message first');return message;}
  function senderFor(email){const entries=Object.entries(senders).filter(([,v])=>v.email===email&&!v.default_identity);if(entries.length!==1)throw Error('Choose an exact connected sending address');return entries[0];}
  function suggestedSender(){const id=destinations.get(location)?.account;return text((senders[id]&&!senders[id].default_identity?senders[id].email:'')||(Object.keys(senders).length===1&&!Object.values(senders)[0].default_identity?Object.values(senders)[0].email:''));}
  async function invoke(r){if(!admitted(r)||busy)throw Error('Mail operation not admitted');busy=true;const a=r.arguments;const controller=writes.has(r.operation)?null:new AbortController();if(controller)activeRead=controller;const signal=controller?.signal;try{switch(r.operation){
   case 'inventory':case 'reconnect':return await loadInventory(signal);
   case 'navigation':return navRows();
   case 'view':if(!['connecting','add','mail','reader','compose'].includes(a.mode))throw Error('Invalid view');return a.mode;
   case 'load-mailbox':case 'list':case 'next':case 'previous':case 'refresh':return await list(a,r.operation,signal);
   case 'page':return available?`${offset+1}–${Math.min(offset+rows.length,available)} of ${truncated?available+'+':total}${mailNotice?' (responding sources)':''}`:mailNotice?'No messages in responding sources':'No messages';
   case 'read':{const row=rows.find(x=>x.id===a.selected);if(!row)throw Error('Select an observed message');const d=(await snapshot({action:'detail',id:a.selected},null,signal)).result;assertCurrent(signal);message={...d,id:a.selected,accountId:row.accountId};return {subject:text(d.subject),from:text(d.sender),to:text(d.to),date:text(d.date),body:text(d.body)};}
   case 'attachments':return (currentMessage(a.selected).files||[]).map(x=>({id:String(x.index),name:text(x.name)}));
   case 'download':{const m=currentMessage(a.selected);const f=(m.files||[]).find(x=>String(x.index)===a.file);if(!f)throw Error('Select an attachment');const d=(await snapshot({action:'attachment',id:m.id,index:f.index},null,signal)).result;const bytes=Uint8Array.from(global.atob(d.data),x=>x.charCodeAt(0));const url=global.URL.createObjectURL(new Blob([bytes],{type:'application/octet-stream'}));const link=global.document.createElement('a');link.href=url;link.download=text(d.name).replace(/[\\/\x00-\x1f]/g,'_');global.document.body.append(link);link.click();link.remove();global.setTimeout(()=>global.URL.revokeObjectURL(url),30000);return 'Attachment downloaded';}
   case 'back':reply=false;return 'mail';
   case 'compose':reply=false;return 'compose';
   case 'reply':currentMessage(a.selected);reply=true;return 'compose';
   case 'prepare-draft':return reply&&message?{from_email:text(senders[message.accountId]?.email),to:text(message.reply_to),subject:/^re:/i.test(message.subject)?text(message.subject):'Re: '+text(message.subject),body:''}:{from_email:suggestedSender(),to:'',subject:'',body:''};
   case 'sync':await api('sync');return 'Synchronization requested';
   case 'flag':currentMessage(a.selected);await api('flag',{id:a.selected,kind:a.kind});return 'Flag change requested';
   case 'create-atomic':{const provider='atomicmail';const username=text(a.username).trim().toLowerCase();if(provider==='atomicmail'&&username&&!/^[a-z][a-z0-9]{4,20}$/.test(username))throw Error('Choose 5–21 lowercase letters or digits, starting with a letter');let d=await api('create-account',{provider,username,agent_mailbox_consent:true});const deadline=Date.now()+1200000;while(d.state==='running'&&Date.now()<deadline){await new Promise(resolve=>global.setTimeout(resolve,2500));d=await api('provision-status',{provider,username:d.username});}if(d.state!=='ready')throw Error(d.error||'EMAIL_PROVISION_PENDING_REOPEN_CREATE');inventoryJob=null;location='';return 'Address created: '+text(d.email);}
   case 'enroll':case 'enroll-other':{if(r.operation==='enroll'&&!['gmail','yahoo'].includes(a.provider))throw Error('Choose Gmail or Yahoo');const d=await api('enroll',r.operation==='enroll-other'?{...a,provider:'other'}:a);acceptInventory({...senders,...d.senders});inventoryJob=null;location='';return 'Account connected';}
   case 'send':{const [account_id]=senderFor(a.from_email);if(reply&&message&&account_id!==message.accountId)throw Error('Reply must use the original account');await api('send',{...a,account_id,in_reply_to:reply?text(message?.message_id):'',references:reply?text(message?.message_id):''});submittedDraft={...a};reply=false;return 'Submitted; delivery not independently verified';}
   default:throw Error('Mail operation not admitted');
  }}finally{if(activeRead===controller)activeRead=null;busy=false;}}
  return Object.freeze({authorize:async r=>admitted(r)&&!busy,invoke,preferred,navRows,setLocation,isBusy:()=>busy,cancelRead,hasPending:()=>!!mailJob,hasInventoryPending:()=>!!inventoryJob,mailNotice:()=>mailNotice,inventoryNotice:()=>inventoryNotice,takeSubmittedDraft:()=>{const draft=submittedDraft;submittedDraft=null;return draft;},markAdd:()=>{location='add';}});
 }
 global.McelSemanticEmailPorts=Object.freeze({create,admitted});
})(typeof window==='undefined'?globalThis:window);
