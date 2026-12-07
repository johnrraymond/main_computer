"use strict";
/* Website domain capability admission; no native application dependencies. */
(function(global){
 const base='/api/applications/web-studio/projects';
 const fields=['html','css','js','builder','runtime_js'],editable=fields.slice(0,-1);
 const specs={"open-preview":["external-read",["device","mode","site"]],"resize-preview":["external-read",["device","site"]],"close-preview":["external-read",["site"]],"list-sites":["external-read",[]],"open-site":["external-read",["site"]],"open-file":["external-read",["file","site"]],"open-design":["external-read",["site"]],"stage-design":["external-read",["site"]],"discard-draft":["external-read",["site"]],"create-site":["consequential",["id","name"]],"save-file":["consequential",["body","site"]],"archive-site":["consequential",["site"]]};
 const check=(v,m)=>{if(!v)throw Error(m);};
 const validId=v=>typeof v==='string'&&/^[a-z0-9][a-z0-9-]{1,62}[a-z0-9]$/.test(v);
 const normalized=v=>v.replace(/\r\n?/g,'\n');
 function admitted(r){const n=r?.operation,s=specs[n];return !!s&&r.appId==='web-studio'&&r.intentId==='intent:'+n&&r.effectId==='effect:'+n+'.request'&&r.capabilityId==='capability:project-'+(s[0]==='consequential'?'writer':'reader')&&r.runtimeMethod===n.replace(/-([a-z])/g,(_,c)=>c.toUpperCase())&&r.risk===s[0]&&r.arguments&&Object.keys(r.arguments).sort().join(',')===s[1].join(',')&&Object.values(r.arguments).every(v=>typeof v==='string');}
 function create({fetcher=global.fetch.bind(global),readDraft=()=>'',restoreDraft=()=>{},confirm=msg=>global.confirm(msg),notice=()=>{},design,preview}={}){
   let selected='',snapshot=null,file='html',busy=false,closed=false,epoch=0,created='',archived='',addressCommit=()=>true;
   let drafts={};
   const controllers=new Set();
   const active=()=>!!design?.active();
   const currentValue=f=>drafts[f]??snapshot?.[f]??'';
   function capture(){if(snapshot&&!active()&&editable.includes(file)){
     const text=readDraft();
     // The textarea normalizes line endings; don't manufacture an edit.
     if(normalized(text)===normalized(snapshot[file]))delete drafts[file];
     else drafts[file]=text;
   }}
   function dirty(){capture();try{return Object.keys(drafts).length>0||!!design?.changed();}catch(_){return true;}}
   const canDepart=()=>!closed&&!busy&&!dirty();
   const stage=(s,fn)=>s?s.stageCommit(fn):fn();
   async function api(path='',body){const controller=new AbortController();controllers.add(controller);try{
     const r=await fetcher(base+path,{credentials:'same-origin',cache:'no-store',signal:controller.signal,...(body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)})});
     const v=await r.json();check(r.ok&&v.ok===true,v.error||'Website request failed');return v;
   }finally{controllers.delete(controller);}}
   async function releasePreview(token){try{const r=await fetcher(base+'/preview/release',{method:'POST',credentials:'same-origin',cache:'no-store',keepalive:true,headers:{'Content-Type':'application/json'},body:JSON.stringify({token})});check(r.ok,'Preview release failed');}catch(e){notice('Preview release unconfirmed; session expires automatically');}}
   function observed(v,id){check(v.site?.id===id&&/^[0-9a-f]{64}$/.test(v.revision)&&fields.every(f=>typeof v[f]==='string'),'Website response identity or source mismatch');return v;}
   function display(v,f,status,body=v?.[f]||'',designOpen=false){return {site:v?.site.id||'',revision:v?.revision||'',file:f,body,editable:!!v&&editable.includes(f)&&!designOpen,designOpen,status};}
   function beforeCollectionSelection(intent,next){if(intent!=='intent:choose-site')return false;if(!canDepart()){notice('Save or discard the current draft and finish pending work before changing websites.');return false;}if(next&&!validId(next))return false;if(!addressCommit(next))return false;preview?.close();design?.close();selected=next;snapshot=null;drafts={};file='html';restoreDraft('');++epoch;return true;}
   async function invoke(r,settlement){check(!closed&&admitted(r),'Website operation not admitted');const n=r.operation,a=r.arguments;
     if(n==='list-sites'){const v=await api();check(Array.isArray(v.sites)&&v.sites.every(s=>validId(s.id)&&typeof s.name==='string'&&typeof s.kind==='string'),'Invalid website inventory');return v.sites.map(({id,name,kind})=>({id,name,kind}));}
     check(!busy,'Website operation already pending');
     if('site' in a)check(a.site===selected,'Selected website changed');
     const unsaved=dirty();
     if(active()&&['open-site','archive-site','create-site'].includes(n))throw Error('Stage visual changes or discard the design before this operation');
     if(!['save-file','discard-draft','open-file','open-design','stage-design','open-preview','resize-preview','close-preview'].includes(n))check(!unsaved,'Save or discard the current source draft first');
     if(n==='discard-draft'&&unsaved)check(confirm('Discard all unsaved website changes and reload the selected website?'),'Discard cancelled');
     if(n==='save-file')check(snapshot&&snapshot.site.id===selected&&!active()&&editable.includes(file)&&a.body===readDraft(),'Stage visual changes and open an editable source file first');
     if(n==='archive-site'){check(snapshot&&snapshot.site.id===selected&&selected!=='hub-site','Open a non-protected website before archiving');check(confirm('Archive website '+selected+'? This removes it from active websites.'),'Archive cancelled');}
     busy=true;const ticket=epoch,prior=readDraft(),visualBefore=active()?design.fingerprint():null;
     try{
       if(n==='close-preview'){preview?.close();return 'Preview closed';}
       if(n==='resize-preview'){check(snapshot&&preview?.active(),'Open a preview first');return preview.resize(a.device);}
       if(n==='open-preview'){
         check(snapshot&&preview&&['draft','saved'].includes(a.mode)&&['desktop','tablet','mobile'].includes(a.device),'Open a website and select a preview source and device');
         const overlay={};if(a.mode==='draft'){for(const f of ['html','css','js'])if(f in drafts)overlay[f]=drafts[f];if(active())Object.assign(overlay,design.serialize(selected));}
         const v=await api('/preview',{site_id:selected,revision:snapshot.revision,overlay,mode:a.mode});
         try{check(!closed&&ticket===epoch&&readDraft()===prior&&(!active()||design.fingerprint()===visualBefore),'Preview superseded by a source edit or changed selection');const result=preview.open(v,selected,snapshot.revision,a.mode,a.device);settlement?.stageDiscard(()=>preview.close());return result;}
         catch(e){if(typeof v.token==='string')await releasePreview(v.token);throw e;}
       }
       preview?.close();
       if(n==='create-site'){check(validId(a.id),'Enter a canonical 3–64 character website id');const v=await api('/create',{site_id:a.id,name:a.name});check(validId(v.site?.id),'Creation response missing website identity');observed(v,v.site.id);created=v.site.id;return 'Created '+created+'; refresh and open the allocated website.';}
       if(n==='archive-site'){const v=await api('/archive',{site_id:selected,revision:snapshot.revision,confirm:true});check(v.archive?.site_id===selected,'Archive response identity mismatch');archived=selected;design?.close();snapshot=null;drafts={};restoreDraft('');return 'Archived '+archived;}
       if(n==='open-design'){
         check(snapshot&&design&&!active(),'Open a website before starting visual design');
         const original={...drafts};
         await design.open({site:selected,html:currentValue('html'),css:currentValue('css')});
         if(closed||ticket!==epoch||readDraft()!==prior){design.close();throw Error('Visual opening superseded by a source edit or changed selection');}
         settlement?.stageDiscard(()=>design.close());
         // The form remains available for inspection but is read-only while
         // the engine owns the draft. The stage operation transfers ownership.
         return display(snapshot,file,'Visual design open · stage changes before saving',original[file]??snapshot[file],true);
       }
       if(n==='stage-design'){
         check(snapshot&&active(),'No visual design is open');
         const changes=design.serialize(selected),next={...drafts};
         for(const f of ['html','css']){if(normalized(changes[f])===normalized(snapshot[f]))delete next[f];else next[f]=changes[f];}
         stage(settlement,()=>{design.close();drafts=next;file='html';restoreDraft(currentValue(file));});
         return display(snapshot,'html','Visual changes staged · review HTML and CSS before saving',next.html??snapshot.html);
       }
       if(n==='save-file'){
         const pending={...drafts};
         if(!Object.keys(pending).length)return display(snapshot,file,'No unsaved project changes');
         const v=observed(await api('/save',{site_id:selected,revision:snapshot.revision,files:pending}),selected);
         check(!closed&&ticket===epoch,'Saved website but workspace changed; reopen to verify');
         const latest=readDraft();snapshot=v;drafts={};
         // New typing during a save belongs to the new revision, not the
         // already-admitted payload. Leave that text intact.
         if(latest===prior)restoreDraft(v[file]);else capture();
         return display(v,file,'Saved '+selected+' · '+Object.keys(pending).join(', '));
       }
       if(n==='open-file'){
         check(fields.includes(a.file)&&snapshot&&!active(),'Stage visual changes or open the selected website first');
         if(unsaved){const f=a.file;stage(settlement,()=>{file=f;restoreDraft(currentValue(f));});return display(snapshot,f,'Opened local project draft · '+f,currentValue(f));}
       }
       const f=n==='open-file'?a.file:n==='discard-draft'?file:'html';
       const v=selected?observed(await api('/open?site='+encodeURIComponent(selected)),selected):null;
       check(!closed&&ticket===epoch&&readDraft()===prior&&(!active()||design.fingerprint()===visualBefore),'Source read superseded by a changed draft or selection');
       stage(settlement,()=>{design?.close();snapshot=v;drafts={};file=f;restoreDraft(v?.[f]||'');});
       return display(v,f,v?'Opened '+selected+' · '+f:'No website selected');
     }catch(e){notice(String(e.message||e));throw e;}finally{busy=false;}
   }
   return Object.freeze({authorize:async r=>!closed&&admitted(r),invoke,beforeCollectionSelection,canDepart,dirty,active,setAddressCommit:fn=>{addressCommit=fn;},releasePreview,takeCreated:()=>{const v=created;created='';return v;},takeArchived:()=>{const v=archived;archived='';return v;},dispose:()=>{closed=true;++epoch;preview?.dispose();design?.dispose();for(const c of controllers)c.abort();controllers.clear();}});
 }
 global.McelWebStudioPorts=Object.freeze({create,admitted});
})(globalThis);
