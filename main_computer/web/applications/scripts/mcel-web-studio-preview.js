"use strict";
/* Specialized execution viewport. All project actions and controls are MCEL intents. */
(function(global){
 const sizes={desktop:[1440,900],tablet:[768,1024],mobile:[390,844]};
 function create({host,release,notice=()=>{}}){
   let current=null,closed=false;
   function close(){const old=current;current=null;if(!old)return;old.container.remove();global.removeEventListener('message',old.message);clearTimeout(old.timer);Promise.resolve(release(old.token)).catch(()=>notice('Preview release could not be confirmed; session expires automatically'));}
   function resize(device){if(!current||!sizes[device])throw Error('Open a preview and select a valid device');const [w,h]=sizes[device];current.frame.style.width=w+'px';current.frame.style.height=h+'px';current.frame.width=String(w);current.frame.height=String(h);current.device=device;return w+' × '+h+' CSS pixels';}
   function open(v,site,revision,mode,device){
     if(closed||!v||v.site!==site||v.revision!==revision||v.mode!==mode||!sizes[device]||!(/^[a-f0-9]{48}$/).test(v.token)||!(/^[a-f0-9]{64}$/).test(v.digest)||!new RegExp('^http://'+v.token+'\\.localhost:[0-9]{1,5}$').test(v.origin)||!Number.isInteger(v.expires_in)||v.expires_in<=0||v.expires_in>900)throw Error('Invalid isolated preview receipt');
     const mount=host();if(!mount?.isConnected)throw Error('Canonical preview host unavailable');
     close();const container=document.createElement('div');container.dataset.webStudioPreview='';
     const status=document.createElement('p');status.setAttribute('role','status');status.textContent=mode+' snapshot '+v.digest.slice(0,12)+' · static resources only · loading';
     const link=document.createElement('a');link.href=v.origin+'/__ws04/viewer';link.target='_blank';link.rel='noopener noreferrer';link.textContent='Open isolated preview in separate window';
     const scroll=document.createElement('div');scroll.style.overflow='auto';scroll.style.maxWidth='100%';
     const frame=document.createElement('iframe');frame.title='Isolated website preview';frame.setAttribute('sandbox','allow-scripts allow-same-origin');frame.setAttribute('credentialless','');frame.referrerPolicy='no-referrer';frame.style.border='0';scroll.append(frame);container.append(status,link,scroll);
     const message=e=>{if(current?.frame!==frame||e.source!==frame.contentWindow||e.origin!==v.origin||e.data?.kind!=='ws04-diagnostic'||typeof e.data.message!=='string')return;status.textContent='Preview document diagnostic (untrusted): '+e.data.message.slice(0,500);};
     current={token:v.token,container,frame,message,timer:setTimeout(()=>{close();notice('Preview session expired; refresh to reopen');},v.expires_in*1000)};
     global.addEventListener('message',message);frame.addEventListener('load',()=>{if(current?.frame===frame)status.textContent=mode+' snapshot '+v.digest.slice(0,12)+' · frame loaded (runtime not certified)';});resize(device);frame.src=v.origin+'/__ws04/embedded';mount.append(container);
     return mode+' preview snapshot '+v.digest.slice(0,12)+' · '+v.resources+' resources';
   }
   return Object.freeze({open,resize,close,active:()=>!!current,dispose:()=>{closed=true;close();}});
 }
 global.McelWebStudioPreview=Object.freeze({create});
})(globalThis);
