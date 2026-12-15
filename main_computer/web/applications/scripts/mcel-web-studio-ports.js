"use strict";
/* Website domain capability admission; no native application dependencies. */
(function(global){
 const base='/api/applications/web-studio/projects';
 const fields=['html','css','js','builder','runtime_js'],editable=fields.slice(0,-1);
 const runtimeWrites=["register-glr-package","configure-runtimes","configure-backend","select-blog","prepare-sqlite","bind-directus","prepare-blog","start-directus"];
 const publishWrites=["publish-site","configure-target"];
 const specs={"inspect-repository":["external-read",["site"]],"register-glr-package":["consequential",["package_path","site"]],"manage-local":["consequential",["action","site"]],"reconcile-publishing":["external-read",["receipt_id","site"]],"cancel-ai":["external-read",["site"]],"propose-ai-batch":["external-read",["site","tasks"]],"propose-ai":["external-read",["prompt","site"]],"stage-ai":["external-read",["site"]],"open-revisions":["external-read",["site","view"]],"inspect-publishing":["external-read",["site"]],"plan-publishing":["external-read",["lane","site"]],"publish-site":["consequential",["lane","site"]],"configure-target":["consequential",["config","site"]],"discover-controller":["external-read",["config","site"]],"inspect-runtime":["external-read",["site"]],"open-directus":["external-read",["site"]],"configure-runtimes":["consequential",["config","express","fastapi","greatLibrary","site","worker"]],"configure-backend":["consequential",["config","site"]],"select-blog":["consequential",["site"]],"prepare-sqlite":["consequential",["site"]],"bind-directus":["consequential",["database_volume","mode","port","site","uploads_volume"]],"prepare-blog":["consequential",["site"]],"start-directus":["consequential",["site"]],"open-preview":["external-read",["device","mode","site"]],"resize-preview":["external-read",["device","site"]],"close-preview":["external-read",["site"]],"set-preview-refresh":["external-read",["enabled","site"]],"list-sites":["external-read",[]],"open-site":["external-read",["site"]],"open-file":["external-read",["file","site"]],"open-design":["external-read",["site"]],"stage-design":["external-read",["site"]],"discard-draft":["external-read",["site"]],"create-site":["consequential",["id","name"]],"save-file":["consequential",["body","site"]],"archive-site":["consequential",["site"]]};
 const check=(v,m)=>{if(!v)throw Error(m);};
 const validId=v=>typeof v==='string'&&/^[a-z0-9][a-z0-9-]{1,62}[a-z0-9]$/.test(v);
 const normalized=v=>v.replace(/\r\n?/g,'\n');
 function admitted(r){const n=r?.operation,s=specs[n];return !!s&&r.appId==='web-studio'&&r.intentId==='intent:'+n&&r.effectId==='effect:'+n+'.request'&&r.capabilityId==='capability:project-'+(s[0]==='consequential'?'writer':'reader')&&r.runtimeMethod===n.replace(/-([a-z])/g,(_,c)=>c.toUpperCase())&&r.risk===s[0]&&r.arguments&&Object.keys(r.arguments).sort().join(',')===s[1].join(',')&&Object.entries(r.arguments).every(([k,v])=>typeof v===(n==='configure-runtimes'&&['fastapi','express','worker','greatLibrary'].includes(k)?'boolean':'string'));}
 const runtimeKinds={fastapi:"fastapi",express:"node-express",worker:"worker",greatLibrary:"great-library"};
 function compositionEvidence(v){
   const c=v.runtime_composition;
   if(!c||!["legacy","composition"].includes(c.format)||!Array.isArray(c.runtimes)||c.execution==="legacy_review_required")return null;
   const rows=c.runtimes;
   if(!rows.every(row=>row&&Object.values(runtimeKinds).includes(row.runtime))||new Set(rows.map(row=>row.runtime)).size!==rows.length)return null;
   return c;
 }
 function create({fetcher=global.fetch.bind(global),readDraft=()=>'',restoreDraft=()=>{},confirm=msg=>global.confirm(msg),notice=()=>{},openStudio=url=>global.open(url,"_blank","noopener,noreferrer"),design,preview,chat}={}){
   let selected='',snapshot=null,file='html',busy=false,closed=false,epoch=0,created='',archived='',addressCommit=()=>true;
   let drafts={}, assetDraft={}, publishPlan=null,revisionHandoff=null,aiProposal=null,aiRun=null,runtimeEvidence=null,publishingEvidence=null,placementEvidence=null;
   const controllers=new Set();
   const active=()=>!!design?.active();
   const isExternal=v=>v?.site?.kind==="glr-local-existing";
   const currentValue=f=>drafts[f]??snapshot?.[f]??'';
   function capture(){if(snapshot&&!isExternal(snapshot)&&!active()&&editable.includes(file)){
     const text=readDraft();
     // The textarea normalizes line endings; don't manufacture an edit.
     if(normalized(text)===normalized(snapshot[file]))delete drafts[file];
     else drafts[file]=text;
   }}
   function previewKey(){
     if(!snapshot)return null;
     capture();if(active())design.pendingAssets(); // defer while an import is pending
     return JSON.stringify([selected,snapshot.revision,...['html','css','js'].map(currentValue),Object.keys(assetDraft).sort(),active()?design.fingerprint():null]);
   }
   function dirty(){capture();try{return Object.keys(drafts).length>0||Object.keys(assetDraft).length>0||!!design?.changed();}catch(_){return true;}}
   const canDepart=()=>!closed&&!busy&&!dirty()&&!chat?.navigationBusy();
   const stage=(s,fn)=>s?s.stageCommit(fn):fn();
   async function api(path='',body,absolute=false,controller=new AbortController()){controllers.add(controller);try{
     const r=await fetcher(absolute?path:base+path,{credentials:'same-origin',cache:'no-store',signal:controller.signal,...(body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)})});
     const v=await r.json();check(r.ok&&v.ok===true,v.error||v.message||'Website request failed');return v;
   }finally{controllers.delete(controller);}}
   function invalidateAi(){aiProposal=null;}
   function cancelAi(){
     const run=aiRun;if(!run)return false;
     aiProposal=null;run.cancelled=true;run.controller.abort();
     // Stop future server stages if the request was admitted. An in-flight
     // provider request may finish; its result can never be staged.
     void fetcher(base+'/ai/propose',{method:'POST',credentials:'same-origin',cache:'no-store',keepalive:true,headers:{'Content-Type':'application/json'},body:JSON.stringify({site_id:run.site,cancel_request_id:run.id})}).then(async r=>{const v=await r.json();if(!closed)notice(r.ok&&v.cancel_requested?'AI cancellation requested; provider may still be running':'AI result discarded; server cancellation not confirmed');}).catch(()=>{if(!closed)notice('AI result discarded; server cancellation not confirmed');});
     return true;
   }
   async function releasePreview(token){try{const r=await fetcher(base+'/preview/release',{method:'POST',credentials:'same-origin',cache:'no-store',keepalive:true,headers:{'Content-Type':'application/json'},body:JSON.stringify({token})});check(r.ok,'Preview release failed');}catch(e){notice('Preview release unconfirmed; session expires automatically');}}
   function observed(v,id){check(v.site?.id===id&&/^[0-9a-f]{64}$/.test(v.revision)&&fields.every(f=>typeof v[f]==='string'),'Website response identity or source mismatch');return v;}
   function display(v,f,status,body=v?.[f]||'',designOpen=false){return {site:v?.site.id||'',revision:v?.revision||'',file:f,body,editable:!!v&&!isExternal(v)&&editable.includes(f)&&!designOpen,designOpen,status};}
   function beforeCollectionSelection(intent,next){if(intent!=='intent:choose-site')return false;if(!canDepart()){notice('Save or discard the current draft and finish pending work before changing websites.');return false;}if(next&&!validId(next))return false;if(!addressCommit(next))return false;preview?.close();design?.close();selected=next;runtimeEvidence=null;publishingEvidence=null;placementEvidence=null;publishPlan=null;aiProposal=null;snapshot=null;drafts={};assetDraft={};file='html';restoreDraft('');++epoch;return true;}
   function studioUrl(value){
     try{const u=new URL(value);return !u.username&&!u.password&&!u.search&&!u.hash&&u.pathname==='/admin/'&&(u.protocol==='https:'||(u.protocol==='http:'&&['localhost','127.0.0.1','[::1]'].includes(u.hostname)))?u.href:'';}catch(_){return '';}
   }
   function runtimeView(v){
     const p=v.runtime_plan||{},c=v.connection||{},d=v.sqlite||{},l=Object.fromEntries((v.layers||[]).map(x=>[x.id,x.status])),g=p.trusted_gates||{};
     const blog=p.selected===true||p.enabled===true, bound=!!c.service_name, prepared=d.connection_configured===true&&d.source_exists===true;
     const safe=c.mode!=='overwrite_existing'&&!c.reset_requested;
     const priorCms=['ready','configured'].includes(l.cms), priorBlog=['ready','pending_deploy','configured'].includes(l.blog);
     const studio=studioUrl(v.studio_url), saved=x=>x===true?'Saved verification evidence':'Not verified';
     const composition=compositionEvidence(v), kinds=new Set(composition?.runtimes.map(r=>r.runtime)||[]);
     const local=v.local_lifecycle;
     const binding=v.great_library_package_binding;
     return {packageLocation:binding?.status==='registered'?binding.path:'Not registered',canManageLocal:!!local&&local.state!=="unavailable",applicationRuntimeSummary:local?.adoption_only?"Great Library · adopted persistent deployment · "+local.state:composition?(composition.runtimes.length?composition.runtimes.map(r=>r.runtime==='great-library'?'Great Library · packaged backend':r.runtime+' · '+r.entry+' · '+r.routes.length+' HTTP routes').join(' | '):'Static application backend'):'Review existing declaration in Advanced before selecting runtimes',compositionExecution:local?.adoption_only?'Existing containers only — no build or replacement':composition?(composition.format==='legacy'&&kinds.size?'Legacy declaration — review and save to convert':composition.execution==='packaged_local_remote_admitted'?'Local and remote publication admitted — plan and publish to provision; development lane blocked':composition.execution==='packaged_provisioning_required'?'Mixed packaged composition not admitted':composition.publication_blocked?'Publication blocked — review private source and routes':kinds.size?'Declared — not deployment verified':'Static application backend; CMS separate'):'Selection unavailable',fastapi:kinds.has('fastapi'),express:kinds.has('node-express'),worker:kinds.has('worker'),greatLibrary:kinds.has('great-library'),canConfigureRuntimes:!!composition,summary:local?.adoption_only?'Observed local Docker and release identity; static source editing not admitted.':'Saved configuration only — inspect does not probe live services. Publication is separate.',site:v.site_id,revision:v.revision,
       contentRuntime:blog?'Blog':'Standard',configuration:String(local?.state||p.state||'Unknown'),sqlite:prepared?'Prepared':'Not prepared',databaseLocation:d.source||'Not configured',
       directus:bound?(v.dedicated_start_scope?'Dedicated binding saved':'Ownership review required; startup blocked'):(v.directus?.configured?'Existing CMS configuration; inspect binding':'Not bound'),
       storageMode:c.mode||'Not configured',service:c.service_name||v.site_id+'-directus (default)',port:c.public_port?String(c.public_port):'28200 (default)',
       databaseVolume:c.database_volume||v.site_id+'_directus_database (default)',uploadsVolume:c.uploads_volume||v.site_id+'_directus_uploads (default)',
       blogFiles:String(l.blog||'Not prepared'),serviceEvidence:saved(g.directus_service),schemaEvidence:saved(g.directus_schema),permissionsEvidence:saved(g.directus_permissions),publicReadEvidence:saved(g.published_read_verification),draftProtectionEvidence:saved(g.draft_protection_verification),studioUrl:studio||'Not configured',
       configRaw:JSON.stringify(v.config,null,2),evidenceRaw:JSON.stringify(v,(key,value)=>key==='openapi'?undefined:value,2),
       canSelectBlog:v.can_select_blog===true,canPrepareSqlite:blog&&safe&&!prepared&&!p.enabled,
       canBind:blog&&safe&&prepared&&!bound&&!priorCms&&!p.enabled,canPrepareBlog:blog&&safe&&bound&&prepared&&!priorBlog&&!p.enabled,
       canStart:blog&&safe&&bound&&prepared&&v.dedicated_start_scope===true&&['configured','ready','failed','blocked','deploying'].includes(l.cms),canOpenStudio:!!studio};
   }
   async function invoke(r,settlement){check(!closed&&admitted(r),'Website operation not admitted');const n=r.operation,a=r.arguments;
     if(n==='list-sites'){const v=await api();check(Array.isArray(v.sites)&&v.sites.every(s=>validId(s.id)&&typeof s.name==='string'&&typeof s.kind==='string'),'Invalid website inventory');return v.sites.map(({id,name,kind})=>({id,name,kind}));}
     if(n==='cancel-ai'){check(a.site===selected&&cancelAi(),'No current AI proposal to cancel');return 'AI result discarded; server cancellation requested, provider may still be running';}
     if(n==='inspect-repository'){
       check(snapshot&&selected&&a.site===selected&&!busy,'Open a website before inspecting its repository');
       const ticket=epoch,rev=snapshot.revision,id=selected;
       const v=await api('/api/revision/website-observation?'+new URLSearchParams({site:id,revision:rev}),undefined,true);
       check(!closed&&ticket===epoch&&selected===id&&v.site_id===id&&v.revision===rev&&snapshot?.revision===rev,'Repository observation superseded; refresh the selected website');
       const keys=['total','staged','unstaged','untracked','conflicted','cross_scope'];
       check(['native','independent','containing','unavailable'].includes(v.ownership)&&['unavailable','not_versioned','clean','changes'].includes(v.change_state)&&['unavailable','unregistered','archived','locked','registered'].includes(v.registration)&&typeof v.observed_at==='string'&&Number.isFinite(Date.parse(v.observed_at))&&v.atomic_snapshot===false,'Invalid repository observation');
       check(v.counts===null?['unavailable','not_versioned'].includes(v.change_state):['clean','changes'].includes(v.change_state)&&keys.every(k=>Number.isSafeInteger(v.counts[k])&&v.counts[k]>=0),'Invalid repository change counts');
       const count=k=>v.counts===null?'Not observed':String(v.counts[k]);
       return {summary:'Last observed Git state — refresh after external edits; unsaved editor drafts are not included.',site:id,revision:rev,
         owner:({native:'Main Computer',independent:'Independent website repository',containing:'Containing repository',unavailable:'No supported repository'})[v.ownership],
         repository:v.repository||'Not available',scope:v.path_prefix===null?'Not available':v.path_prefix||'Repository root',
         registration:({unavailable:'Not available',unregistered:'Not registered',archived:'Archived',locked:'Registered · locked',registered:'Registered · unlocked'})[v.registration],
         branch:v.branch||(v.head_state==='detached'?'Detached HEAD':'Not observed'),head:v.head_oid||'No observed commit',headState:v.head_state||v.boundary_kind,
         worktree:({clean:'Clean',changes:'Uncommitted changes',not_versioned:'No tracked or non-ignored site files',unavailable:'Not observed'})[v.change_state],
         total:count('total'),staged:count('staged'),unstaged:count('unstaged'),untracked:count('untracked'),conflicted:count('conflicted'),crossScope:count('cross_scope'),observedAt:v.observed_at};
     }
     if(n==='inspect-runtime'){
       check(snapshot&&selected&&a.site===selected,'Open a website first');const ticket=epoch,rev=snapshot.revision,id=selected;
       const v=await api('/runtime?site='+encodeURIComponent(id));
       check(!closed&&ticket===epoch&&selected===id&&v.site_id===id&&v.revision===rev&&snapshot?.revision===rev,'Saved website changed; reopen before acting on runtime evidence');
       stage(settlement,()=>{runtimeEvidence={site:id,revision:rev,url:studioUrl(v.studio_url),composition:compositionEvidence(v),packages:v.packaged_runtime_contracts||{},packageBinding:v.great_library_package_binding};});
       return runtimeView(v);
     }
     if(n==='open-directus'){
       check(!busy&&snapshot&&selected===a.site&&runtimeEvidence?.site===selected&&runtimeEvidence.revision===snapshot.revision&&runtimeEvidence.url,'Inspect the current website runtime first');
       openStudio(runtimeEvidence.url);return 'Requested Directus Studio · '+runtimeEvidence.url+' (configured address, not live verification)';
     }
     check(!busy,'Website operation already pending');
     if('site' in a)check(a.site===selected,'Selected website changed');
     if(isExternal(snapshot)&&!['open-site','open-file','discard-draft','open-preview','resize-preview','close-preview','set-preview-refresh','inspect-publishing','manage-local','create-site','open-revisions'].includes(n))throw Error('Adopted Great Library: manage its local lifecycle; edit source in Backend-Frontend');
     if(n==='manage-local'){check((isExternal(snapshot)||runtimeEvidence?.packages?.['great-library']?.local_binding?.deployment_id)&&['start','stop','restart'].includes(a.action),'Inspect the current persistent local runtime first');check(confirm(a.action+' the local Great Library containers? Persistent storage is retained; no rebuild.'),'Local lifecycle cancelled');}
     const unsaved=dirty();
     if(['propose-ai','propose-ai-batch'].includes(n))aiProposal=null;
     if(['propose-ai','propose-ai-batch','stage-ai'].includes(n))check(snapshot&&selected&&!active()&&!unsaved,'Save or discard draft and close visual design before AI authoring');
     if(!['propose-ai','propose-ai-batch','stage-ai','inspect-runtime','inspect-publishing','open-preview','resize-preview','close-preview','set-preview-refresh','open-file'].includes(n))aiProposal=null;
     if(active()&&(['open-site','archive-site','create-site'].includes(n)||runtimeWrites.includes(n)||publishWrites.includes(n)||n==='plan-publishing'))throw Error('Stage visual changes or discard the design before this operation');
     if(!['save-file','discard-draft','open-file','open-design','stage-design','open-preview','resize-preview','close-preview','set-preview-refresh','inspect-runtime','inspect-publishing'].includes(n))check(!unsaved,'Save or discard the current source draft first');
     if(n==='discard-draft'&&unsaved)check(confirm('Discard all unsaved website changes and reload the selected website?'),'Discard cancelled');
     if(n==='save-file')check(snapshot&&snapshot.site.id===selected&&!active()&&editable.includes(file)&&a.body===readDraft(),'Stage visual changes and open an editable source file first');
     if(n==='archive-site'){check(snapshot&&snapshot.site.id===selected&&selected!=='hub-site','Open a non-protected website before archiving');check(confirm('Archive website '+selected+'? This removes it from active websites.'),'Archive cancelled');}
     let selectedConfig=null;
     if(n==='configure-runtimes'){
       check(runtimeEvidence?.site===selected&&runtimeEvidence.revision===snapshot?.revision&&runtimeEvidence.composition,'Inspect the current saved runtime declaration first');
       const prior=runtimeEvidence.composition.runtimes;
       const chosen=new Set(Object.entries(runtimeKinds).filter(([key])=>a[key]).map(([,kind])=>kind));
       const config=JSON.parse(a.config);
       check(config&&Object.keys(config).join(',')==='runtimes'&&Array.isArray(config.runtimes)&&config.runtimes.length===chosen.size&&new Set(config.runtimes.map(row=>row.runtime)).size===chosen.size&&config.runtimes.every(row=>chosen.has(row.runtime)&&(row.runtime==='great-library'?Object.keys(row).length===1:row.entry&&row.base_path&&Array.isArray(row.capabilities)&&Array.isArray(row.routes))),'Review explicit declarations for exactly the selected runtimes');
       selectedConfig=JSON.stringify(config);
       const removed=prior.filter(row=>!chosen.has(row.runtime));
       check(confirm('Save runtime selection for '+selected+'? '+([...chosen].join(', ')||'Static application backend')+'. '+(removed.length?'Remove declarations and routes for '+removed.map(row=>row.runtime).join(', ')+' from the next publication. Source files are retained. ':'')+'No website deployment or source creation.'),'Runtime selection cancelled');
     }
     if(runtimeWrites.includes(n)&&n!=='configure-runtimes'){check(snapshot&&snapshot.site.id===selected,'Open the website before changing runtime configuration');check(confirm((n==='register-glr-package'?'Trust this external runtime package for ALL websites in this installation? '+a.package_path:n+' for '+selected+'? This is a real backend operation; no website deployment.')+(n==='bind-directus'?' Database: '+(a.database_volume||selected+'_directus_database')+'; uploads: '+(a.uploads_volume||selected+'_directus_uploads')+'. Custom/shared storage requires separate startup ownership review. Existing bindings cannot be overwritten.':'')),'Runtime operation cancelled');}
     if(publishWrites.includes(n)||n==='plan-publishing')check(snapshot&&snapshot.site.id===selected,'Open the saved website first');
     if(n==='publish-site'){
       check(publishPlan&&publishPlan.site_id===selected&&publishPlan.revision===snapshot.revision&&publishPlan.target.lane===a.lane,'Plan this saved website and lane first');
       check(confirm('Publish '+selected+' to '+JSON.stringify(publishPlan.target)+'? This executes a real deployment of admitted artifacts.'),'Publishing cancelled');
     }else if(publishWrites.includes(n))check(confirm('Save publishing configuration for '+selected+'?'),'Configuration cancelled');
     busy=true;const ticket=epoch,prior=readDraft(),visualBefore=active()?design.fingerprint():null;
     try{
       if(['propose-ai','propose-ai-batch'].includes(n)){
         const batch=n==='propose-ai-batch';let payload;
         if(batch){
           const tasks=JSON.parse(a.tasks);
           check(Array.isArray(tasks)&&tasks.length>0&&tasks.length<=4&&tasks.every(t=>t&&Object.keys(t).sort().join(',')==='field,prompt'&&editable.includes(t.field)&&typeof t.prompt==='string'&&t.prompt.trim())&&new Set(tasks.map(t=>t.field)).size===tasks.length&&tasks.reduce((n,t)=>n+t.prompt.length,0)<=8000,'Provide distinct admitted file tasks (JSON array, up to 8000 prompt characters)');
           payload={tasks};
         }else{check(a.prompt.trim()&&a.prompt.length<=8000,'Enter a bounded AI prompt');payload={prompt:a.prompt};}
         const id=Array.from(global.crypto.getRandomValues(new Uint8Array(16)),v=>v.toString(16).padStart(2,'0')).join('');
         const run={id,site:selected,controller:new AbortController(),cancelled:false};aiRun=run;
         try{
           const v=await api('/ai/propose',{site_id:selected,revision:snapshot.revision,request_id:id,...payload},false,run.controller);
           check(!run.cancelled&&!closed&&ticket===epoch&&readDraft()===prior&&!dirty()&&v.site_id===selected&&v.revision===snapshot.revision&&v.live_write===false&&/^[a-f0-9]{32}$/.test(v.proposal_id),'AI response superseded or invalid');
           if(v.terminal_state==='promotable_edit_artifact'){
             const changes=batch?v.changes:[v],allowed=batch?payload.tasks.map(t=>t.field):['html','css','js'];
             check(Array.isArray(changes)&&changes.length>0&&(!batch||changes.length===allowed.length)&&new Set(changes.map(c=>c.field)).size===changes.length&&changes.every(c=>allowed.includes(c.field)&&typeof c.before==='string'&&typeof c.after==='string'&&normalized(c.before)===normalized(snapshot[c.field])&&normalized(c.after)!==normalized(c.before)&&c.dry_run===true)&&v.dry_run===true,'AI replacement is invalid or outside saved source');
             stage(settlement,()=>{if(!run.cancelled&&!closed&&ticket===epoch)aiProposal=Object.freeze({...v,changes:changes.map(c=>Object.freeze({field:c.field,before:c.before,after:c.after}))});});
             return 'Proposal '+v.proposal_id+' · '+v.site_id+' · '+v.revision+' · '+v.model+'\n'+changes.map(c=>c.field+'\nBEFORE (JSON text):\n'+JSON.stringify(c.before)+'\nAFTER (JSON text):\n'+JSON.stringify(c.after)).join('\n\n')+'\nReview before staging. No saved files changed.';
           }
           check(!batch&&['grounded_info_answer','non_edit_clarify','non_edit_plan'].includes(v.terminal_state)&&typeof v.answer==='string','Invalid AI answer');
           return v.terminal_state+' · '+v.model+'\n'+v.answer;
         }finally{if(aiRun===run)aiRun=null;}
       }
       if(n==='stage-ai'){
         const p=aiProposal;check(p&&p.site_id===selected&&p.revision===snapshot.revision,'Generate a current AI proposal first');
         const names=p.changes.map(c=>c.field);
         check(confirm('Stage reviewed '+names.join(', ')+' proposal '+p.proposal_id+' for '+selected+'? This changes only the unsaved draft.'),'AI staging cancelled');
         const latest=observed(await api('/open?site='+encodeURIComponent(selected)),selected);
         check(!closed&&ticket===epoch&&readDraft()===prior&&!dirty()&&latest.revision===p.revision&&aiProposal===p,'AI proposal stale; reopen and generate again');
         const first=p.changes[0];
         stage(settlement,()=>{aiProposal=null;publishPlan=null;preview?.close();drafts=Object.fromEntries(p.changes.map(c=>[c.field,c.after]));file=first.field;restoreDraft(first.after);});
         return display(snapshot,first.field,'AI proposal staged · review and save explicitly',first.after);
       }
       if(n==='open-revisions'){
         revisionHandoff=null;check(snapshot&&selected&&!active()&&['changes','history'].includes(a.view),'Open saved website and close visual design first');
         const v=await api('/api/revision/website-scope?'+new URLSearchParams({site:selected,revision:snapshot.revision}),undefined,true);
         check(!closed&&ticket===epoch&&readDraft()===prior&&v.site_id===selected&&v.revision===snapshot.revision&&/^[0-9a-f]{32}$/.test(v.project_id)&&v.project?.id===v.project_id&&typeof v.path_prefix==='string','Revision handoff stale or invalid');
         stage(settlement,()=>{revisionHandoff={site:selected,revision:snapshot.revision,project:v.project_id,view:a.view};});
         return 'Revision Control · '+v.project.name+' · '+(v.path_prefix||'website repository root');
       }
       if(n==='set-preview-refresh'){check(snapshot&&preview&&['on','off'].includes(a.enabled),'Open a website and choose on or off');return preview.setAutoRefresh(a.enabled==='on');}
       if(n==='close-preview'){preview?.close();return 'Preview closed';}
       if(n==='resize-preview'){check(snapshot&&preview?.active(),'Open a preview first');return preview.resize(a.device);}
       if(n==='open-preview'){
         check(snapshot&&preview&&['draft','saved','local','dev','remote-prod'].includes(a.mode)&&['desktop','tablet','mobile'].includes(a.device),'Open a website and select a preview source and device');
         if(['local','dev','remote-prod'].includes(a.mode)){
           // The publication is independent of the draft. Never send source,
           // asset overlays, plan tokens or a mutation request to visit it.
           preview.close();
           const v=await api('/publishing?site='+encodeURIComponent(selected)+'&lane='+encodeURIComponent(a.mode));
           check(!closed&&ticket===epoch&&v.site_id===selected&&v.revision===snapshot.revision&&v.lane===a.mode,'Published view superseded or saved website changed; reopen');
           const result=preview.openPublished(v,selected,snapshot.revision,a.mode,a.device);
           settlement?.stageDiscard(()=>preview.close());return result;
         }
         const key=a.mode==='draft'?previewKey():null,previewGeneration=preview.generation?.();
         const overlay={};if(a.mode==='draft'){for(const f of ['html','css','js'])if(f in drafts)overlay[f]=drafts[f];if(active())Object.assign(overlay,design.serialize(selected));}
         const assets=a.mode==='draft'?{...assetDraft,...(active()?design.pendingAssets():{})}:{};
         const v=await api('/preview',{site_id:selected,revision:snapshot.revision,overlay,mode:a.mode,...(Object.keys(assets).length?{assets}:{})});
         try{check(!closed&&ticket===epoch&&preview.generation?.()===previewGeneration&&readDraft()===prior&&(!active()||design.fingerprint()===visualBefore),'Preview superseded by a source edit or changed selection');const result=preview.open(v,selected,snapshot.revision,a.mode,a.device,key);settlement?.stageDiscard(()=>preview.close());return result;}
         catch(e){if(typeof v.token==='string')await releasePreview(v.token);throw e;}
       }
       if(n==='manage-local'){
         preview?.close();
         const v=await api('/publishing',{site_id:selected,revision:snapshot.revision,operation:n,action:a.action,confirm:true});
         const updated=observed(v.project,selected);
         check(!closed&&ticket===epoch&&updated.revision===snapshot.revision&&v.receipt?.site_id===selected&&v.receipt.operation===n&&v.receipt.lifecycle_action===a.action,'Lifecycle receipt mismatch; inspect before retrying');
         return JSON.stringify(v.receipt,null,2);
       }
       if(n==='inspect-publishing'){
         check(snapshot,'Open a website first');const v=await api('/publishing?site='+encodeURIComponent(selected));
         check(!closed&&ticket===epoch&&v.site_id===selected&&v.revision===snapshot.revision,'Saved website changed; reopen');stage(settlement,()=>{publishingEvidence=v;placementEvidence=null;});return JSON.stringify(v,null,2);
       }
       if(n==='discover-controller'){
         check(snapshot,'Open a website first');const v=await api('/publishing',{site_id:selected,revision:snapshot.revision,operation:n,config:a.config});
         const wanted=JSON.parse(a.config);check(!closed&&ticket===epoch&&v.site_id===selected&&v.revision===snapshot.revision&&v.inventory?.read_only===true&&v.inventory.controller_id===wanted.controller_id&&v.inventory.network===wanted.network,'Invalid controller inventory');stage(settlement,()=>{placementEvidence={site:selected,revision:snapshot.revision,inventory:v.inventory};});return JSON.stringify(v.inventory,null,2);
       }
       if(n==='reconcile-publishing'){
         check(snapshot&&selected&&/^[a-f0-9]{32}$/.test(a.receipt_id),'Open the website and enter an exact remote receipt ID');
         const v=await api('/publishing',{site_id:selected,revision:snapshot.revision,operation:'reconcile',receipt_id:a.receipt_id});
         check(!closed&&ticket===epoch&&v.site_id===selected&&v.revision===snapshot.revision&&v.receipt?.receipt_id===a.receipt_id,'Reconciliation evidence mismatch');
         publishPlan=null;return JSON.stringify(v.receipt,null,2);
       }
       if(n==='plan-publishing'){
         publishPlan=null;const v=await api('/publishing',{site_id:selected,revision:snapshot.revision,operation:'plan',lane:a.lane});
         check(!closed&&ticket===epoch&&readDraft()===prior&&v.site_id===selected&&v.revision===snapshot.revision&&v.target?.lane===a.lane&&v.read_only===true&&typeof v.plan_id==='string','Invalid or superseded plan');publishPlan=v;
         const {plan_id,...report}=v;return JSON.stringify(report,null,2);
       }
       if(publishWrites.includes(n)){
         const payload={site_id:selected,revision:snapshot.revision,confirm:true,operation:n==='publish-site'?'publish':n};
         if(n==='publish-site'){payload.lane=a.lane;payload.plan_id=publishPlan.plan_id;}else payload.config=a.config;
         publishPlan=null;preview?.close();const v=await api('/publishing',payload);const updated=observed(v.project,selected);
         check(v.receipt?.site_id===selected&&v.receipt.operation===payload.operation,'Publishing receipt mismatch; reopen before retrying');
         check(!closed&&ticket===epoch&&readDraft()===prior,'Operation completed while source changed; reopen after reconciliation');
         stage(settlement,()=>{snapshot=updated;drafts={};assetDraft={};restoreDraft(updated[file]);});
         return display(updated,file,v.receipt.action+' · '+(v.receipt.verified?'verified':'not deployment-verified'));
       }
       preview?.close();
       if(runtimeWrites.includes(n)){
         const operation=n==='configure-runtimes'?'configure-backend':n;
         const args=n==='configure-runtimes'?{config:selectedConfig}:{...a};delete args.site;
         const v=await api('/runtime',{site_id:selected,revision:snapshot.revision,operation,confirm:true,...args});
         const updated=observed(v.project,selected);check(v.receipt?.site_id===selected&&v.receipt?.operation===operation&&v.receipt?.source==='backend'&&v.runtime?.site_id===selected&&v.runtime?.revision===updated.revision,'Runtime receipt identity mismatch; reopen before retrying');
         check(!closed&&ticket===epoch,'Runtime operation completed but workspace changed; reopen to verify');
         // Preserve new source typing, but do not rebase it implicitly if the
         // backend changed the very file being edited. A stale CAS then refuses.
         if(readDraft()!==prior){throw Error('Runtime operation completed while source was edited; preserve draft and reopen after explicit reconciliation');}
         stage(settlement,()=>{snapshot=updated;runtimeEvidence=null;publishPlan=null;drafts={};assetDraft={};restoreDraft(updated[file]);});
         return display(updated,file,n+' · '+v.receipt.action+' · '+(v.receipt.verified?'local runtime verified':'configuration only; not deployment-verified'));
       }
       if(n==='create-site'){check(validId(a.id),'Enter a canonical 3–64 character website id');const v=await api('/create',{site_id:a.id,name:a.name});check(validId(v.site?.id),'Creation response missing website identity');observed(v,v.site.id);created=v.site.id;return 'Created '+created+'; refresh and open the allocated website.';}
       if(n==='archive-site'){const v=await api('/archive',{site_id:selected,revision:snapshot.revision,confirm:true});check(v.archive?.site_id===selected,'Archive response identity mismatch');archived=selected;design?.close();snapshot=null;drafts={};assetDraft={};restoreDraft('');return 'Archived '+archived;}
       if(n==='open-design'){
         check(snapshot&&design&&!active(),'Open a website before starting visual design');
         const original={...drafts};
         const library=await api('/assets?site='+encodeURIComponent(selected));
         check(library.site_id===selected&&library.revision===snapshot.revision&&Array.isArray(library.assets),'Website image inventory is stale or invalid; reopen before design');
         check(!closed&&ticket===epoch&&readDraft()===prior,'Visual opening superseded');
         await design.open({site:selected,html:currentValue('html'),css:currentValue('css'),images:library.assets,stagedAssets:assetDraft});
         if(closed||ticket!==epoch||readDraft()!==prior){design.close();throw Error('Visual opening superseded by a source edit or changed selection');}
         settlement?.stageDiscard(()=>design.close());
         // The form remains available for inspection but is read-only while
         // the engine owns the draft. The stage operation transfers ownership.
         return display(snapshot,file,'Visual design open · stage changes before saving',original[file]??snapshot[file],true);
       }
       if(n==='stage-design'){
         check(snapshot&&active(),'No visual design is open');
         const changes=design.serialize(selected),next={...drafts},nextAssets={...assetDraft,...design.pendingAssets()};
         for(const f of ['html','css']){if(normalized(changes[f])===normalized(snapshot[f]))delete next[f];else next[f]=changes[f];}
         stage(settlement,()=>{design.close();drafts=next;assetDraft=nextAssets;file='html';restoreDraft(currentValue(file));});
         return display(snapshot,'html','Visual changes staged · review HTML and CSS before saving',next.html??snapshot.html);
       }
       if(n==='save-file'){
         const pending={...drafts},assets={...assetDraft};
         if(!Object.keys(pending).length&&!Object.keys(assets).length)return display(snapshot,file,'No unsaved project changes');
         const v=observed(await api('/save',{site_id:selected,revision:snapshot.revision,files:pending,...(Object.keys(assets).length?{assets}:{})}),selected);
         check(!closed&&ticket===epoch,'Saved website but workspace changed; reopen to verify');
         const latest=readDraft();snapshot=v;drafts={};assetDraft={};
         // New typing during a save belongs to the new revision, not the
         // already-admitted payload. Leave that text intact.
         if(latest===prior)restoreDraft(v[file]);else capture();
         return display(v,file,'Saved '+selected+' · '+[...Object.keys(pending),...Object.keys(assets)].join(', '));
       }
       if(n==='open-file'){
         check(fields.includes(a.file)&&snapshot&&!active(),'Stage visual changes or open the selected website first');
         if(unsaved){const f=a.file;stage(settlement,()=>{file=f;restoreDraft(currentValue(f));});return display(snapshot,f,'Opened local project draft · '+f,currentValue(f));}
       }
       const f=n==='open-file'?a.file:n==='discard-draft'?file:'html';
       const v=selected?observed(await api('/open?site='+encodeURIComponent(selected)),selected):null;
       check(!closed&&ticket===epoch&&readDraft()===prior&&(!active()||design.fingerprint()===visualBefore),'Source read superseded by a changed draft or selection');
       stage(settlement,()=>{design?.close();snapshot=v;drafts={};assetDraft={};file=f;restoreDraft(v?.[f]||'');});
       return display(v,f,v?'Opened '+selected+' · '+f:'No website selected');
     }catch(e){notice(String(e.message||e));throw e;}finally{busy=false;}
   }
   return Object.freeze({configurationEvidence:()=>({runtime:runtimeEvidence&&runtimeEvidence.site===selected&&runtimeEvidence.revision===snapshot?.revision?runtimeEvidence.composition:null,packages:runtimeEvidence&&runtimeEvidence.site===selected&&runtimeEvidence.revision===snapshot?.revision?runtimeEvidence.packages:null,publishing:publishingEvidence&&publishingEvidence.site_id===selected&&publishingEvidence.revision===snapshot?.revision?publishingEvidence:null,placement:placementEvidence&&placementEvidence.site===selected&&placementEvidence.revision===snapshot?.revision?placementEvidence.inventory:null}),authorize:async r=>!closed&&admitted(r),invoke,previewRefreshKey:()=>closed||busy?null:previewKey(),cancelAi,invalidateAi,aiThreadSwitchAllowed:()=>!closed&&!busy,mountEmbeddedChat:(host,node,read)=>chat.mount(host,node,read),beforeCollectionSelection,canDepart,dirty,active,setAddressCommit:fn=>{addressCommit=fn;},releasePreview,invalidateRuntimeEvidence:()=>{runtimeEvidence=null;},takeRevision:()=>{const v=revisionHandoff;revisionHandoff=null;return v;},revisionCurrent:v=>canDepart()&&!active()&&selected===v.site&&snapshot?.revision===v.revision,takeCreated:()=>{const v=created;created='';return v;},takeArchived:()=>{const v=archived;archived='';return v;},dispose:()=>{cancelAi();closed=true;++epoch;preview?.dispose();design?.dispose();for(const c of controllers)c.abort();controllers.clear();}});
 }
 global.McelWebStudioPorts=Object.freeze({create,admitted});
})(globalThis);
