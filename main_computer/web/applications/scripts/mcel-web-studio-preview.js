"use strict";
/* Specialized execution viewport. All project actions and controls are MCEL intents. */
(function(global){
 const sizes={desktop:[1440,900],tablet:[768,1024],mobile:[390,844]};
 function create({host,release,notice=()=>{},draftKey=()=>null,refresh=async()=>false}){
   let current=null,closed=false,generation=0;
   const categories={'script-error':'JavaScript error','promise-rejection':'Promise rejection','resource-error':'Resource failure','policy-violation':'Content policy'};
   function stopAuto(v){if(!v)return;v.auto=false;clearTimeout(v.autoTimer);v.autoTimer=null;if(v.autoStatus)v.autoStatus.textContent='Automatic draft refresh: off';}
   function close(){const old=current;current=null;++generation;if(!old)return;stopAuto(old);old.container.remove();if(old.message)global.removeEventListener('message',old.message);clearTimeout(old.timer);if(old.token){try{Promise.resolve(release(old.token)).catch(()=>{if(!closed)notice('Preview release could not be confirmed; session expires automatically');});}catch(_){if(!closed)notice('Preview release could not be confirmed; session expires automatically');}}}
   function schedule(v){if(current===v&&v.auto&&!closed)v.autoTimer=setTimeout(()=>void tick(v),250);}
   async function tick(v){
     if(current!==v||!v.auto||closed)return;
     let key;try{key=draftKey();}catch(_){key=null;}
     if(key===null||key===v.key){v.candidate=null;schedule(v);return;}
     if(key!==v.candidate){v.candidate=key;v.since=performance.now();schedule(v);return;}
     if(performance.now()-v.since<750){schedule(v);return;}
     v.autoStatus.textContent='Automatic draft refresh: refreshing';
     try{if(!await refresh(v.device))throw Error('Refresh refused');if(current===v)throw Error('Snapshot was not replaced');}
     catch(_){if(current===v){stopAuto(v);v.autoStatus.textContent='Automatic draft refresh paused after refusal; reopen or enable again';}}
   }
   function setAutoRefresh(enabled){const v=current;if(!enabled){stopAuto(v);return 'Automatic draft refresh off';}if(closed||!v||v.mode!=='draft'||typeof v.key!=='string')throw Error('Open an isolated draft preview before enabling automatic refresh');if(!v.auto){v.auto=true;v.candidate=null;v.autoStatus.textContent='Automatic draft refresh: on';schedule(v);}return 'Automatic draft refresh on · changes debounced';}
   function resize(device){if(!current||!sizes[device])throw Error('Open a preview and select a valid device');if(!current.frame)throw Error('Embedded viewing unavailable; use the direct website link');const [w,h]=sizes[device];current.frame.style.width=w+'px';current.frame.style.height=h+'px';current.frame.width=String(w);current.frame.height=String(h);current.device=device;return w+' × '+h+' CSS pixels';}
   function open(v,site,revision,mode,device,key){
     if(closed||!v||v.site!==site||v.revision!==revision||v.mode!==mode||!sizes[device]||!(/^[a-f0-9]{48}$/).test(v.token)||!(/^[a-f0-9]{64}$/).test(v.digest)||!new RegExp('^http://'+v.token+'\\.localhost:[0-9]{1,5}$').test(v.origin)||!Number.isInteger(v.expires_in)||v.expires_in<=0||v.expires_in>900)throw Error('Invalid isolated preview receipt');
     const mount=host();if(!mount?.isConnected)throw Error('Canonical preview host unavailable');
     const keepAuto=mode==='draft'&&current?.mode==='draft'&&current.site===site&&current.revision===revision&&current.auto;
     close();const container=document.createElement('div');container.dataset.webStudioPreview='';
     const status=document.createElement('p');status.setAttribute('role','status');status.textContent=mode+' snapshot '+v.digest.slice(0,12)+' · static resources only · loading';
     const link=document.createElement('a');link.href=v.origin+'/__ws04/viewer';link.target='_blank';link.rel='noopener noreferrer';link.textContent='Open isolated preview in separate window';
     const scroll=document.createElement('div');scroll.style.overflow='auto';scroll.style.maxWidth='100%';
     const frame=document.createElement('iframe');frame.title='Isolated website preview';frame.setAttribute('sandbox','allow-scripts allow-same-origin');frame.setAttribute('credentialless','');frame.referrerPolicy='no-referrer';frame.style.border='0';scroll.append(frame);container.append(status,link,scroll);
     const autoStatus=document.createElement('p');autoStatus.dataset.previewAutoStatus='';autoStatus.textContent='Automatic draft refresh: off';if(mode==='draft')container.append(autoStatus);
     const diagnostics=document.createElement('section');diagnostics.dataset.previewDiagnostics='';diagnostics.setAttribute('aria-label','Preview diagnostics');
     const heading=document.createElement('p');heading.textContent='Preview document diagnostics (untrusted) · 0';const entries=document.createElement('ol');diagnostics.append(heading,entries);container.append(diagnostics);
     let count=0;
     const message=e=>{
       if(current?.frame!==frame||e.source!==frame.contentWindow||e.origin!==v.origin||e.data?.session!==v.token)return;
       if(e.data.kind==='ws04-session-closed'&&['expired-or-released','unavailable'].includes(e.data.reason)){close();notice('Preview session '+(e.data.reason==='unavailable'?'unavailable':'expired or released')+'; refresh to reopen');return;}
       if(e.data.kind!=='ws04-diagnostic'||!Object.hasOwn(categories,e.data.category)||typeof e.data.message!=='string'||count>=200)return;
       count++;const item=document.createElement('li');item.textContent=categories[e.data.category]+': '+e.data.message.slice(0,500).split(v.token).join('[session]');entries.append(item);if(entries.children.length>50)entries.firstElementChild.remove();heading.textContent='Preview document diagnostics (untrusted) · '+count+(count>50?' · latest 50':'')+(count===200?' · session limit reached':'');
     };
     current={token:v.token,site,revision,mode,key,container,frame,message,autoStatus,auto:false,timer:setTimeout(()=>{close();notice('Preview session expired; refresh to reopen');},v.expires_in*1000)};
     global.addEventListener('message',message);frame.addEventListener('load',()=>{if(current?.frame===frame)status.textContent=mode+' snapshot '+v.digest.slice(0,12)+' · frame loaded (runtime not certified)';});resize(device);frame.src=v.origin+'/__ws04/embedded';mount.append(container);if(keepAuto)setAutoRefresh(true);
     return mode+' preview snapshot '+v.digest.slice(0,12)+' · '+v.resources+' resources';
   }
   function openPublished(v,site,revision,lane,device){
     const names={local:'Local',dev:'Dev','remote-prod':'Production'};
     const kinds=['configured','recorded-verified','recorded-unverified'];
     if(closed||!v||v.site_id!==site||v.revision!==revision||v.lane!==lane||!['local','dev','remote-prod'].includes(lane)||!sizes[device]||v.read_only!==true||v.live_verified!==false||!kinds.includes(v.evidence)||typeof v.recorded_at!=='string'||typeof v.url!=='string'||!/^https?:\/\//.test(v.url)||/[\\%@?#\s]/.test(v.url))throw Error('Invalid published website receipt');
     const url=new URL(v.url);
     if(!['http:','https:'].includes(url.protocol)||url.username||url.password||url.pathname!=='/'||url.search||url.hash||url.origin===global.location.origin)throw Error('Unsafe published website address');
     if(lane==='remote-prod'){
       if(v.port!==null||v.evidence!=='configured'||v.recorded_at||!url.hostname.includes('.')||!/^[a-z][a-z0-9-]*$/.test(url.hostname.split('.').pop())||['localhost','local','internal','lan','home'].includes(url.hostname.split('.').pop()))throw Error('Invalid production visit evidence');
     }else{
       const loopback=['localhost','127.0.0.1','[::1]'];
       if(!loopback.includes(url.hostname)||!Number.isInteger(v.port)||Number(url.port||(url.protocol==='https:'?443:80))!==v.port||(v.evidence==='configured')!==(!v.recorded_at))throw Error('Invalid local lane address or evidence');
       if(loopback.includes(global.location.hostname)&&Number(global.location.port||(global.location.protocol==='https:'?443:80))===v.port)throw Error('Website lane overlaps application host');
     }
     const mount=host();if(!mount?.isConnected)throw Error('Canonical preview host unavailable');
     close();const container=document.createElement('div');container.dataset.webStudioPreview='';container.dataset.publishedLane=lane;
     const status=document.createElement('p');status.setAttribute('role','status');
     const evidence=v.evidence==='recorded-verified'?'Last recorded deployment verified at '+v.recorded_at:v.evidence==='recorded-unverified'?'Last recorded deployment not verified at '+v.recorded_at:'Configured address only';
     const prefix=names[lane]+' · '+site+' · '+evidence+' · Current reachability and content not verified';
     status.textContent=prefix;
     const link=document.createElement('a');link.href=url.href;link.target='_blank';link.rel='noopener noreferrer';link.referrerPolicy='no-referrer';link.textContent='Visit '+names[lane]+' website in separate window ('+url.href+')';
     const warning=document.createElement('p');warning.textContent='Published content can make network requests. This is not an isolated draft or saved snapshot. If the embedded page is blocked, unavailable or needs sign-in, visit the website directly.';
     container.append(status,link,warning);
     const frame=document.createElement('iframe');
     // Without credentialless support, use the explicit direct visit instead
     // of silently embedding a potentially authenticated live application.
     if(!('credentialless' in frame)){current={container,frame:null};status.textContent=prefix+' · Embedded viewing unavailable in this browser';mount.append(container);return status.textContent;}
     const scroll=document.createElement('div');scroll.style.overflow='auto';scroll.style.maxWidth='100%';
     frame.title=names[lane]+' published website';frame.setAttribute('sandbox','allow-scripts');frame.setAttribute('credentialless','');frame.referrerPolicy='no-referrer';frame.style.border='0';scroll.append(frame);container.append(scroll);
     current={container,frame};status.textContent=prefix+' · Loading embedded view';
     frame.addEventListener('load',()=>{if(current?.frame===frame)status.textContent=prefix+' · Frame load signal only (embedding or rendering may be blocked); use direct visit if needed';});
     resize(device);mount.append(container);frame.src=url.href;return prefix;
   }
   return Object.freeze({open,openPublished,resize,close,setAutoRefresh,generation:()=>generation,active:()=>!!current,dispose:()=>{closed=true;close();}});
 }
 global.McelWebStudioPreview=Object.freeze({create});
})(globalThis);
