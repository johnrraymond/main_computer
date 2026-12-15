"use strict";
/* Canonical project workspace orchestration; MCEL owns forms and presentation. */
var McelWebStudioBootstrap = (() => {
  async function start(){
    const root=document.getElementById('mcel-workbench'),status=document.getElementById('mcel-workbench-status');
    let app,port,address,owner,closed=false,restoring=false,acceptedHref='/applications/web-studio',chain=Promise.resolve();
    const notice=text=>{status.textContent=text;};
    const control=()=>root.querySelector('form[data-intent="intent:save-file"] textarea[name="body"]');
    const readDraft=()=>control()?.value||'';
    const restoreDraft=value=>{const el=control();if(el){el.value=value;el.dispatchEvent(new Event('input',{bubbles:true}));}};
    try{
      const read=id=>JSON.parse(document.getElementById(id).textContent),nav=McelResourceNavigation;
      const path='/applications/web-studio',href=site=>nav.buildWorkspaceAddress('web-studio',path,site?{site}:{});
      let shell=null;try{if(parent!==window)shell=parent.__mcelApplicationsShell;}catch(_){}
      const design=McelWebStudioDesign.create({host:()=>root.querySelector('[data-mcel-region="interface-region:web-studio.source"]'),notice,onChange:()=>notice('Unsaved visual draft · stage and save or discard before leaving')});
      const preview=McelWebStudioPreview.create({host:()=>root.querySelector('[data-mcel-region="interface-region:web-studio.preview"]'),release:token=>port.releasePreview(token),notice,draftKey:()=>port.previewRefreshKey(),refresh:async device=>(await app.execute('intent:open-preview',{mode:'draft',device})).disposition==='completed'});
      const chat=McelWebStudioChat.create({layoutIr:read('mcel-web-studio-chat-ir'),cancel:()=>port.cancelAi(),invalidate:()=>port.invalidateAi(),canSwitch:()=>port.aiThreadSwitchAllowed(),execute:async(site,prompt)=>{
        if(closed||restoring||app.readState('state:site')!==site||app.readState('state:source')?.site!==site)throw Error('Website chat context changed');
        const receipt=await app.execute('intent:propose-ai',{prompt});
        if(receipt?.disposition!=='completed')throw Error(String(receipt?.reason||'Website proposal refused'));
        if(closed||app.readState('state:site')!==site)throw Error('Website chat result superseded');
        return app.readState('state:ai-report');
      }});
      port=McelWebStudioPorts.create({readDraft,restoreDraft,notice,design,preview,chat});
      app=McelSemanticOperationalRuntime.mount(root,read('mcel-workbench-ir'),{expectedAppId:'web-studio',presentation:'expert',workspacePlan:read('mcel-workbench-plan'),labelGeneratedNodes:true,capabilities:port,recordPresentation:{'repository-report':{empty:'Refresh repository state to inspect the selected website.',metrics:['owner','branch','worktree','registration','total','staged','unstaged','untracked','conflicted','crossScope'],labels:{owner:'Repository owner',branch:'Branch',worktree:'Working tree',registration:'Revision Control registration',total:'Scoped changed files',staged:'Staged',unstaged:'Unstaged',untracked:'Untracked',conflicted:'Conflicted',crossScope:'Cross-scope changes (not admitted)',head:'HEAD commit',headState:'HEAD state',observedAt:'Observed at (UTC)',revision:'Saved website revision',scope:'Git path scope'},detailFields:['site','revision','repository','scope','head','headState'],omitEmpty:true},'runtime-report':{empty:'Inspect a selected website to load saved runtime evidence.',metrics:['applicationRuntimeSummary','compositionExecution','contentRuntime','configuration','sqlite','directus','blogFiles'],labels:{applicationRuntimeSummary:'Application runtimes',compositionExecution:'Application runtime evidence',contentRuntime:'Content runtime',configuration:'Configuration state',sqlite:'SQLite database',directus:'Directus binding',blogFiles:'Blog runtime files',databaseLocation:'Database location',storageMode:'Storage mode',service:'Directus service',port:'Local port',databaseVolume:'Database volume',uploadsVolume:'Uploads volume',serviceEvidence:'Directus service',schemaEvidence:'CMS schema',permissionsEvidence:'CMS permissions',publicReadEvidence:'Public content access',draftProtectionEvidence:'Draft protection',studioUrl:'Directus Studio address',configRaw:'Saved backend declaration',evidenceRaw:'Raw runtime evidence'},detailFields:['site','revision','fastapi','express','worker','greatLibrary','canConfigureRuntimes','canSelectBlog','canPrepareSqlite','canBind','canPrepareBlog','canStart','canOpenStudio'],omitEmpty:true}},formPresentation:{'configure-runtimes':{style:'stacked',order:['fastapi','express','worker','greatLibrary','config'],labels:{fastapi:'FastAPI — Python backend',express:'Express — Node.js backend',worker:'Background worker',greatLibrary:'Great Library — packaged publication backend'}},'bind-directus':{style:'stacked',order:['mode','port','database_volume','uploads_volume'],labels:{mode:'Storage mode',port:'Local Directus port',database_volume:'Database volume',uploads_volume:'Uploads volume'}}},collectionSelectionResets:{'intent:choose-site':['state:source','state:runtime-report','state:publish-report','state:ai-report','state:repository-report']}});
      window.__mcelWorkbench=Object.freeze({app,appId:'web-studio'});
      const run=(id,args={})=>app.execute('intent:'+id,args);
      const state=id=>app.readState('state:'+id);
      const report=receipt=>{if(receipt?.disposition!=='completed'&&receipt?.disposition!=='selected')notice('Web Studio · '+String(receipt?.reason||receipt?.disposition||'Operation refused'));return receipt;};
      const configuration=McelWebStudioConfiguration.mount({root,state,run,port,notice});
      const canDepart=()=>!restoring&&port.canDepart();
      const refreshSource=()=>{chat.sync();const v=state('source');if(control())control().readOnly=!v?.editable||port.active();if(v)notice(v.status+(v.revision?' · revision '+v.revision.slice(0,12):'')+(port.dirty()?' · unsaved draft':''));};
      refreshSource();
      const updateDirty=()=>{if(port.dirty())notice('Unsaved source draft · save or discard before leaving');};
      root.addEventListener('input',updateDirty);
      const chatTabClick=()=>queueMicrotask(()=>chat.sync());root.addEventListener('click',chatTabClick);
      async function resolve(site){
        if(closed)return;
        restoring=true;root.inert=true;
        try{const listed=report(await run('list-sites'));if(closed||listed.disposition!=='completed')return;
          if(site&&!(state('sites')||[]).some(v=>v.id===site)){if(state('site'))await run('choose-site',{key:''});await run('open-site');notice('Addressed website unavailable: '+site);return;}
          if((state('site')||'')!==site){const chosen=report(await run('choose-site',{key:site}));if(chosen.disposition!=='selected')return;}
          const result=report(await run('open-site'));if(result.disposition==='completed')refreshSource();
        }finally{restoring=false;if(!closed)root.inert=false;}
      }
      function restore(target){if(!canDepart()){notice('Navigation refused: save or discard draft first.');if(!shell)address.commit(acceptedHref,'replace');return false;}const site=new URL(target,'https://mcel.invalid').searchParams.get('site')||'';acceptedHref=target;restoring=true;root.inert=true;chain=chain.catch(()=>{}).then(()=>resolve(site));return true;}
      address=nav.bindWorkspaceAddress('web-studio',restore,()=>acceptedHref);
      port.setAddressCommit(site=>{if(restoring)return true;const next=href(site);if(!address.commit(next))return false;acceptedHref=next;return true;});
      function selection(e){if(closed||e.detail?.intentId!=='intent:choose-site')return;for(const id of ['bind-directus','register-glr-package','configure-backend','configure-runtimes','discover-controller','configure-target'])root.querySelector('form[data-intent="intent:'+id+'"]')?.reset();if(restoring)return;const site=e.detail.value;chat.sync();if(control())control().readOnly=true;root.inert=true;restoring=true;chain=chain.catch(()=>{}).then(async()=>{try{const result=report(await run('open-site'));if(result.disposition==='completed')refreshSource();}finally{restoring=false;if(!closed)root.inert=false;}});}
      function settled(e){if(closed||e.detail?.disposition!=='completed')return;const id=e.detail.intentId;if(id==='intent:manage-local'){queueMicrotask(()=>{if(!closed&&state('source')?.site===state('site'))void run('inspect-runtime');});return;}if(id==='intent:open-revisions'){const v=port.takeRevision();if(!v)return;const dest=nav.buildWorkspaceAddress('revision-control','/applications/revision-control/'+v.view,{project:v.project,site:v.site});const current=()=>!closed&&!restoring&&port.revisionCurrent(v);queueMicrotask(()=>{if(!current()){notice('Revision handoff refused: website or draft changed.');return;}if(shell){if(!shell.requestWorkspaceOpen(window,'revision-control',dest,current))notice('Revision Control navigation refused.');}else if(location.protocol.startsWith('http'))location.assign(dest);else notice('Revision handoff observed · '+dest);});return;}if(['intent:open-site','intent:open-file','intent:open-design','intent:stage-design','intent:discard-draft','intent:save-file','intent:register-glr-package','intent:configure-runtimes','intent:configure-backend','intent:select-blog','intent:prepare-sqlite','intent:bind-directus','intent:prepare-blog','intent:start-directus','intent:publish-site','intent:configure-target','intent:configure-controller','intent:stage-ai'].includes(id)){refreshSource();if(['intent:open-site','intent:discard-draft','intent:save-file','intent:register-glr-package','intent:configure-runtimes','intent:configure-backend','intent:select-blog','intent:prepare-sqlite','intent:bind-directus','intent:prepare-blog','intent:start-directus','intent:publish-site','intent:configure-target','intent:open-file'].includes(id)&&state('source')?.site){if(state('runtime-report')?.revision!==state('source')?.revision||['intent:open-site','intent:discard-draft','intent:configure-runtimes'].includes(id)){port.invalidateRuntimeEvidence();root.querySelector('form[data-intent="intent:configure-runtimes"]')?.reset();}queueMicrotask(async()=>{if(!closed&&state('source')?.site===state('site'))report(await run('inspect-runtime'));});}return;}if(id!=='intent:create-site'&&id!=='intent:archive-site')return;const created=port.takeCreated(),archived=port.takeArchived();if(!created&&!archived)return;const target=created||'';const next=href(target);if(!address.commit(next)){notice('Project mutation completed; refresh inventory to reconcile the address.');return;}acceptedHref=next;restoring=true;root.inert=true;chain=chain.catch(()=>{}).then(()=>resolve(target));}
      root.addEventListener('mcel:collection-selection',selection);root.addEventListener('mcel:parity-operation',settled);
      if(shell){owner=shell.registerResourceNavigation(window,{bindingId:'web-studio-workspace',isCurrent:()=>!closed&&root.isConnected,isDirty:()=>!canDepart(),authorize:()=>false,deliver:()=>({status:'refused',effect:'none'}),dispose:()=>{},workspaceAddress:()=>acceptedHref});if(!owner)throw Error('Web Studio departure guard enrollment refused');}
      const unload=e=>{if(!canDepart()){e.preventDefault();e.returnValue='';}};window.addEventListener('beforeunload',unload);
      app.onDispose(()=>{closed=true;window.removeEventListener('beforeunload',unload);root.removeEventListener('input',updateDirty);root.removeEventListener('click',chatTabClick);chat.destroy();configuration.dispose();root.removeEventListener('mcel:collection-selection',selection);root.removeEventListener('mcel:parity-operation',settled);owner?.release();address.release();port.dispose();});
      const u=new URL(location.href);u.searchParams.delete('mcel-shell-child');u.searchParams.delete('mcel-task');
      acceptedHref=u.protocol.startsWith('http')?nav.workspaceAddress('web-studio',path+u.search):href('');
      if(!address.commit(acceptedHref,'replace'))throw Error('Initial Web Studio address refused');
      await resolve(new URL(acceptedHref,'https://mcel.invalid').searchParams.get('site')||'');return true;
    }catch(error){try{app?.unmount();}catch(_){}if(!app){port?.dispose();address?.release();owner?.release();}status.dataset.error='true';notice('Web Studio unavailable: '+String(error.message||error));return false;}
  }
  return Object.freeze({start});
})();
