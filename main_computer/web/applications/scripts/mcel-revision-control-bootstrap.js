"use strict";
/* Domain orchestration only. MCEL owns composition, controls, navigation and presentation. */
(function(global){
 async function start(){
  const root=document.getElementById("mcel-workbench"),status=document.getElementById("mcel-workbench-status");
  const data=id=>JSON.parse(document.getElementById(id).textContent);
  try{
   const ir=data("mcel-workbench-ir"),nav=data("mcel-revision-navigation"),port=McelRevisionControlPorts.create();
   const codec=global.McelResourceNavigation;
   let shell=null;try{if(global.parent!==global)shell=global.parent.__mcelApplicationsShell;}catch(_){}
   const initial=new URL(global.location.href);
   initial.searchParams.delete('mcel-shell-child');initial.searchParams.delete('mcel-task');
   const initialHref=codec.workspaceAddress('revision-control',Object.values(nav.routes).includes(initial.pathname)?initial.pathname+initial.search:nav.initialPath);
   let wanted=new URL(initialHref,'https://mcel.invalid').searchParams.get('project')||'',websiteSite=new URL(initialHref,'https://mcel.invalid').searchParams.get('site')||'',address=null,owner=null,restoring=false,acceptedHref=initialHref,historyKey=null,changesStale=false,automaticChangeLoad=false;
   const projectView=path=>codec.buildWorkspaceAddress('revision-control',path,wanted?{project:wanted,...(websiteSite?{site:websiteSite}:{})}:{});
   const remember=()=>{try{historyKey=global.navigation?.currentEntry?.key||null;}catch(_){historyKey=null;}};
   port.setAddressProject(wanted);port.setWebsiteSite(websiteSite);
   const all=ir.states.filter(s=>s.id!=="state:view"&&s.id!=="state:project"&&s.id!=="state:projects"&&!s.id.endsWith("-copy")).map(s=>s.id);
   const ids=(...names)=>names.map(n=>"state:"+n);
   const resets={"intent:choose-project":all,"intent:choose-file":ids("diff","review"),"intent:choose-group":ids("group-detail","members","member","group-history","group-revision","group-content","group-jobs","job","review","result"),"intent:choose-member":ids("group-history","group-revision","group-content","review"),"intent:choose-revision":ids("revision-detail","historical-content","review"),"intent:choose-operation":ids("operation-detail")};
   const app=McelSemanticOperationalRuntime.mount(root,ir,{capabilities:port,presentation:"expert",workspacePlan:data("mcel-workbench-plan"),labelGeneratedNodes:true,...McelRevisionControlPorts.presentationOptions(ir),expectedAppId:"revision-control",navigationContextLabel:"Revision Control",navigationRoutes:nav.routes,initialNavigationPath:nav.initialPath,collectionSelectionResets:resets,
    workspaceViewAddress:projectView,commitWorkspaceView:path=>{const href=projectView(path);if(!address?.commit(href))return false;acceptedHref=href;remember();return true;},
    beforeAddressableView:()=>port.canDepart(),addressableViewGroups:nav.groups});
   global.__mcelWorkbench=Object.freeze({app,appId:"revision-control"});
   let refreshedCommit="";
   let closed=false,epoch=0,chain=Promise.resolve(),timer=null,refreshingOperation=false,refreshingLifecycle=false,lastLifecycle=0;
   const read=name=>app.readState("state:"+name);
   const run=async (name,args={})=>{if(closed)return;const out=await app.execute("intent:"+name,args);if(out?.disposition==="failed"||out?.disposition?.startsWith("refused"))status.textContent="Revision Control · "+name+": "+(out.reason||out.disposition);return out;};
   async function refreshOperation(force=false){
    if(closed||restoring||refreshingOperation||document.hidden||!read("project")||(!force&&!port.needsOperationRefresh())||app.workspaceOperationPending())return;
    refreshingOperation=true;try{await run("refresh-operation-result");}finally{refreshingOperation=false;}
   }
   const load=async (ticket,context=false)=>{
    if(closed||ticket!==epoch)return;
    const project=read("project"),view=read("view");
    if(context&&project){const result=await run("read-context");if(ticket!==epoch)return;
      if(result?.disposition==='completed')status.textContent="Revision Control · "+read("context").status;
    }
    if(context&&project&&ticket===epoch){await run("observe-review");if(ticket!==epoch)return;await refreshOperation(true);lastLifecycle=Date.now();}
    if(websiteSite&&!["changes","history","overview"].includes(view)){status.textContent="Website scope: "+websiteSite+" · Exit website scope for repository-wide operations.";return;}
    if(view==="binaries"){await run("binary-status");return;}
    if(view==="groups"){await run("load-groups");return;}
    if(!project||!read("context")?.status?.startsWith("Repository observed"))return;
    if(view==="overview"){await run("overview-history");if(ticket===epoch)if(!websiteSite)await run("overview-operations");}
    else if(view==="changes"){
      if(!changesStale&&Array.isArray(read('changes')))port.resumeChanges();
      changesStale=false;automaticChangeLoad=true;let result;try{result=await run('load-changes');}finally{automaticChangeLoad=false;}if(ticket!==epoch||result?.disposition!=='completed')return;
      if(!port.compatibleChanges()){await run('clear-basket');if(ticket===epoch&&read('file'))await run('choose-file',{key:''});}
      else if(read('file'))await run('preview-diff');
    }
    else if(view==="history")await run("load-history",{path:"",search:""});
    else if(view==="remote"){await run("discover-remotes");if(ticket===epoch)await run("load-binding");}
    else{const names={branches:"load-branches","change-sets":"load-changesets",shelves:"load-shelves",archives:"load-archives",operations:"load-operations",recovery:"load-recovery"};if(names[view])await run(names[view]);}
   };
   function schedule(context=false){const ticket=++epoch;chain=chain.catch(()=>{}).then(()=>load(ticket,context)).catch(e=>{status.textContent="Revision Control · "+String(e?.message||e);});}
   function selection(e){const name=e.detail.intentId;
    if(name==="intent:choose-project"){changesStale=false;status.textContent=e.detail.value?"Revision Control · observing selected repository…":"Revision Control ready · select a repository";if(!restoring)schedule(true);}
    else if(name!=="intent:choose-operation"&&read("project"))queueMicrotask(()=>{if(!closed&&!port.hasReview()&&port.lifecycleIdle())run("observe-review").catch(()=>{});});
    if(name==="intent:choose-group"&&e.detail.value){queueMicrotask(async()=>{if(closed||read("group")!==e.detail.value)return;await run("group-detail");if(read("group")===e.detail.value)await run("load-members");});}
    if(name==="intent:choose-file"&&e.detail.value)queueMicrotask(()=>{if(!closed&&read("file")===e.detail.value&&read("view")==="changes")run("preview-diff").catch(()=>{});});
   }
   function transition(){port.invalidateReview();if(!restoring){if(shell)acceptedHref=projectView(nav.routes[read('view')]);if(read('project'))queueMicrotask(()=>run('observe-review').catch(()=>{}));schedule();}}
   root.addEventListener("mcel:collection-selection",selection);root.addEventListener("mcel:view-transition",transition);
   function settled(e){const {intentId,phase,disposition}=e.detail||{};if(phase!=="settled")return;
    if(intentId==="intent:choose-project" && (disposition==="failed"||disposition?.startsWith("refused"))){
      const last=app.receipts().at(-1);status.textContent="Repository selection refused · "+(last?.reason||disposition)+" · finish pending work or discard the reviewed plan, then retry.";
    }
    if(disposition!=="completed"){if(intentId!=="intent:observe-review"&&read("project")&&!port.hasReview())queueMicrotask(()=>run("observe-review").catch(()=>{}));return;}
    if(intentId==="intent:approve-plan")changesStale=true;
    if(intentId!=="intent:approve-plan"&&read("review")?.status==="REVIEWED"&&!port.hasReview())queueMicrotask(()=>run("observe-review").catch(()=>{}));
    if(intentId==="intent:refresh-operation-result"){
      const result=read("operation-progress"),project=read("project");
      if(result?.phase==="succeeded"&&["changes-preview","changes-advanced"].includes(result.scope)&&result.revision&&result.files&&result.operation!==refreshedCommit&&result.observation?.startsWith("Observed ")){
        refreshedCommit=result.operation;changesStale=true;
        const ticket=epoch;queueMicrotask(()=>{if(!closed&&epoch===ticket&&read("project")===project&&read("view")==="changes"&&!port.hasReview())schedule(true);});
      }
    }
    if(intentId==="intent:refresh-operation-result"&&read("review")?.status==="SUBMITTED")queueMicrotask(()=>{if(!closed&&read("review")?.status==="SUBMITTED")run("observe-review").catch(()=>{});});
    if(["intent:lock-project","intent:unlock-project","intent:archive-project","intent:restore-project","intent:initialize-project"].includes(intentId)&&read("project"))queueMicrotask(()=>run("observe-review").catch(()=>{}));
    if(["intent:approve-plan","intent:cancel-operation","intent:reconcile-operation","intent:read-context"].includes(intentId))queueMicrotask(()=>refreshOperation().catch(()=>{}));
    if(intentId==='intent:load-changes'&&!automaticChangeLoad&&!port.compatibleChanges()){
      const ticket=epoch,project=read('project');queueMicrotask(async()=>{if(closed||epoch!==ticket||read('project')!==project)return;await run('clear-basket');if(epoch===ticket&&read('file'))await run('choose-file',{key:''});});
    }
    if(["intent:toggle-file","intent:clear-basket","intent:load-changes","intent:create-changeset","intent:update-changeset","intent:close-changeset","intent:bind-target"].includes(intentId)){queueMicrotask(()=>{if(!closed&&read("project"))run("observe-review").catch(()=>{});});}
    if(["intent:create-changeset","intent:update-changeset","intent:close-changeset"].includes(intentId))queueMicrotask(()=>run("load-changesets").catch(()=>{}));
    if(intentId==="intent:bind-target")queueMicrotask(()=>run("load-binding").catch(()=>{}));
    if(intentId==="intent:register-project")queueMicrotask(()=>run("load-projects").catch(()=>{}));
    if(["intent:initialize-project","intent:lock-project","intent:unlock-project","intent:archive-project","intent:restore-project"].includes(intentId)){
      // Re-observe both the registry row and its versioned workspace authority.
      const ticket=++epoch;chain=chain.catch(()=>{}).then(async()=>{if(closed||ticket!==epoch)return;await run("load-projects");if(ticket===epoch)await load(ticket,true);});
    }
    if(["intent:create-group","intent:add-member","intent:rename-group","intent:group-policy","intent:pause-group","intent:resume-group","intent:group-checkpoint","intent:archive-group","intent:retry-job","intent:finish-local-job"].includes(intentId))queueMicrotask(async()=>{if(closed)return;await run("load-groups");if(read("group")){await run("group-detail");await run("load-members");await run("group-jobs");}});
   }
   root.addEventListener("mcel:parity-operation",settled);
   // The shared shell owns history. The child only admits an exact workspace
   // and restores its local observation context; no mutation is replayed.
   const canDepart=()=>!restoring&&!app.workspaceOperationPending()&&port.canDepart();
   const activePath=()=>nav.routes[read('view')];
   async function resolveProject(ticket){
    try{
      const listed=await run('load-projects');if(closed||ticket!==epoch)return;
      if(listed?.disposition!=='completed')throw Error('Repository inventory unavailable');
      if(wanted){
        if(!(read('projects')||[]).some(v=>v.id===wanted))throw Error('Addressed repository unavailable: '+wanted);
        const chosen=await run('choose-project',{key:wanted});if(chosen?.disposition!=='selected')throw Error('Addressed repository selection refused');
      }
      status.textContent=wanted?'Revision Control · repository restored':'Revision Control ready · select a repository';
    }catch(e){if(!closed&&ticket===epoch)status.textContent='Revision Control · '+String(e.message||e);}
    finally{if(!closed&&ticket===epoch){restoring=false;root.inert=false;schedule(true);}}
   }
   function refuseTraversal(){
    status.textContent='Navigation refused: approve or discard the reviewed plan, or finish the pending operation.';
    if(!shell&&historyKey&&global.navigation?.currentEntry?.key!==historyKey&&typeof global.navigation?.traverseTo==='function'){
      try{global.navigation.traverseTo(historyKey).finished.catch(()=>{status.textContent='Navigation restoration uncertain; address may not match workspace.';});}catch(_){}
    }return false;
   }
   function restore(href){
    if(closed)return false;
    if(href===acceptedHref){remember();return true;}
    if(!canDepart())return refuseTraversal();
    const u=new URL(href,'https://mcel.invalid'),target=u.searchParams.get('project')||'';
    if(!Object.values(nav.routes).includes(u.pathname))return false;
    restoring=true;const ticket=++epoch;
    if(!app.restoreAddressableView(u.pathname)){restoring=false;return false;}
    const site=u.searchParams.get('site')||'';const changed=target!==read('project')||site!==websiteSite;wanted=target;websiteSite=site;port.setAddressProject(wanted);port.setWebsiteSite(websiteSite);updateScopeLink();acceptedHref=href;remember();
    if(!changed){restoring=false;schedule();return true;}
    root.inert=true;
    // Clear the departed scope synchronously, before resolving the new one.
    // execute() applies declared collection selection synchronously; the
    // following read-only restoration observes the exact registry identity.
    if(read('project'))void run('choose-project',{key:''});
    chain=chain.catch(()=>{}).then(()=>resolveProject(ticket));
    return true;
   }
   address=codec.bindWorkspaceAddress('revision-control',restore,projectView);
   const scopeLink=document.createElement('a');scopeLink.textContent='Exit website scope — open full repository';scopeLink.addEventListener('click',e=>{if(e.button!==0||e.ctrlKey||e.metaKey||e.shiftKey||e.altKey)return;e.preventDefault();if(!canDepart()||!address.navigate(scopeLink.getAttribute('href')))status.textContent='Finish pending work or discard review before leaving website scope.';});status.after(scopeLink);
   function updateScopeLink(){scopeLink.hidden=!websiteSite;scopeLink.href=codec.buildWorkspaceAddress('revision-control','/applications/revision-control/changes',wanted?{project:wanted}:{});}
   updateScopeLink();
   port.setAddressCommit(value=>{
    if(restoring)return true;
    if(!canDepart()||websiteSite&&value!==wanted)return false;
    const href=codec.buildWorkspaceAddress('revision-control',activePath(),value?{project:value,...(websiteSite?{site:websiteSite}:{})}:{});
    if(!address.commit(href))return false;
    wanted=value;port.setAddressProject(wanted);acceptedHref=href;remember();return true;
   });
   if(shell){owner=shell.registerResourceNavigation(global,{bindingId:'revision-control-workspace',isCurrent:()=>!closed&&root.isConnected,isDirty:()=>!canDepart(),authorize:()=>false,deliver:()=>({status:'refused',effect:'none'}),dispose:()=>{},workspaceAddress:()=>acceptedHref});if(!owner)throw Error('Revision Control departure guard enrollment refused');}
   const unload=e=>{if(!canDepart()){e.preventDefault();e.returnValue='';}};
   global.addEventListener('beforeunload',unload);
   async function refreshLifecycle(){
    if(closed||restoring||document.hidden||!read("project")||app.workspaceOperationPending()||refreshingLifecycle||!port.lifecycleIdle()||Date.now()-lastLifecycle<20000)return;
    refreshingLifecycle=true;const ticket=epoch,p=read("project");try{
      await run("read-context");if(closed||ticket!==epoch||read("project")!==p)return;
      await run("observe-review");if(closed||ticket!==epoch||read("project")!==p)return;
      await refreshOperation(true);lastLifecycle=Date.now();
    }finally{refreshingLifecycle=false;}
   }
   timer=setInterval(async()=>{await refreshLifecycle().catch(()=>{});await refreshOperation().catch(()=>{});if(!closed&&!restoring&&!document.hidden&&!websiteSite&&read("view")==="operations"&&read("project")&&!app.workspaceOperationPending())run("load-operations").catch(()=>{});},3000);
   app.onDispose(()=>{closed=true;++epoch;clearInterval(timer);global.removeEventListener('beforeunload',unload);owner?.release();address.release();root.removeEventListener("mcel:collection-selection",selection);root.removeEventListener("mcel:view-transition",transition);root.removeEventListener("mcel:parity-operation",settled);scopeLink.remove();port.dispose();});
   if(!address.commit(initialHref,'replace'))throw Error('Initial Revision Control address refused');remember();
   restoring=true;root.inert=true;await resolveProject(++epoch);
   return true;
  }catch(e){try{if(global.__mcelWorkbench?.appId==="revision-control")global.__mcelWorkbench.app.unmount();}catch(_){}root.inert=true;status.dataset.error="true";status.textContent="Revision Control refused: "+String(e?.message||e);return false;}
 }
 global.McelRevisionControlBootstrap=Object.freeze({start});
})(globalThis);
