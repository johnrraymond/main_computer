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
   let wanted=new URL(initialHref,'https://mcel.invalid').searchParams.get('project')||'',address=null,owner=null,restoring=false,acceptedHref=initialHref,historyKey=null,changesStale=false,automaticChangeLoad=false;
   const projectView=path=>codec.buildWorkspaceAddress('revision-control',path,wanted?{project:wanted}:{});
   const remember=()=>{try{historyKey=global.navigation?.currentEntry?.key||null;}catch(_){historyKey=null;}};
   port.setAddressProject(wanted);
   const all=ir.states.filter(s=>s.id!=="state:view"&&s.id!=="state:project"&&s.id!=="state:projects"&&!s.id.endsWith("-copy")).map(s=>s.id);
   const ids=(...names)=>names.map(n=>"state:"+n);
   const resets={"intent:choose-project":all,"intent:choose-file":ids("diff","review"),"intent:choose-group":ids("group-detail","members","member","group-history","group-revision","group-content","group-jobs","job","review"),"intent:choose-member":ids("group-history","group-revision","group-content","review"),"intent:choose-revision":ids("revision-detail","historical-content","review"),"intent:choose-operation":ids("operation-detail")};
   const app=McelSemanticOperationalRuntime.mount(root,ir,{capabilities:port,presentation:"expert",workspacePlan:data("mcel-workbench-plan"),labelGeneratedNodes:true,expectedAppId:"revision-control",navigationContextLabel:"Revision Control",navigationRoutes:nav.routes,initialNavigationPath:nav.initialPath,collectionSelectionResets:resets,
    workspaceViewAddress:projectView,commitWorkspaceView:path=>{const href=projectView(path);if(!address?.commit(href))return false;acceptedHref=href;remember();return true;},
    beforeAddressableView:()=>port.canDepart(),addressableViewGroups:nav.groups});
   global.__mcelWorkbench=Object.freeze({app,appId:"revision-control"});
   let closed=false,epoch=0,chain=Promise.resolve(),timer=null;
   const read=name=>app.readState("state:"+name);
   const run=async (name,args={})=>{if(closed)return;const out=await app.execute("intent:"+name,args);if(out?.disposition==="failed"||out?.disposition?.startsWith("refused"))status.textContent="Revision Control · "+name+": "+(out.reason||out.disposition);return out;};
   const load=async (ticket,context=false)=>{
    if(closed||ticket!==epoch)return;
    const project=read("project"),view=read("view");
    if(context&&project){await run("read-context");if(ticket!==epoch)return;}
    if(view==="binaries"){await run("binary-status");return;}
    if(view==="groups"){await run("load-groups");return;}
    if(!project||!read("context")?.status?.startsWith("Repository observed"))return;
    if(view==="overview"){await run("overview-history");if(ticket===epoch)await run("overview-operations");}
    else if(view==="changes"){
      if(!changesStale&&Array.isArray(read('changes')))port.resumeChanges();
      changesStale=false;automaticChangeLoad=true;let result;try{result=await run('load-changes');}finally{automaticChangeLoad=false;}if(ticket!==epoch||result?.disposition!=='completed')return;
      if(!port.compatibleChanges()){await run('clear-basket');if(ticket===epoch&&read('file'))await run('choose-file',{key:''});}
      else if(read('file'))await run('preview-diff');
    }
    else if(view==="history")await run("load-history",{path:"",search:""});
    else{const names={branches:"load-branches","change-sets":"load-changesets",shelves:"load-shelves",archives:"load-archives",remote:"load-binding",operations:"load-operations",recovery:"load-recovery"};if(names[view])await run(names[view]);}
   };
   function schedule(context=false){const ticket=++epoch;chain=chain.catch(()=>{}).then(()=>load(ticket,context)).catch(e=>{status.textContent="Revision Control · "+String(e?.message||e);});}
   function selection(e){const name=e.detail.intentId;
    if(name==="intent:choose-project"){changesStale=false;if(!restoring)schedule(true);}
    else if(name!=="intent:choose-operation"&&read("project"))queueMicrotask(()=>{if(!closed&&!port.hasReview())run("discard-plan").catch(()=>{});});
    if(name==="intent:choose-group"&&e.detail.value){queueMicrotask(async()=>{if(closed||read("group")!==e.detail.value)return;await run("group-detail");if(read("group")===e.detail.value)await run("load-members");});}
    if(name==="intent:choose-file"&&e.detail.value)queueMicrotask(()=>{if(!closed&&read("file")===e.detail.value&&read("view")==="changes")run("preview-diff").catch(()=>{});});
   }
   function transition(){port.invalidateReview();if(!restoring){if(shell)acceptedHref=projectView(nav.routes[read('view')]);if(read('project'))queueMicrotask(()=>run('discard-plan').catch(()=>{}));schedule();}}
   root.addEventListener("mcel:collection-selection",selection);root.addEventListener("mcel:view-transition",transition);
   function settled(e){const {intentId,phase,disposition}=e.detail||{};if(phase!=="settled"||disposition!=="completed")return;
    if(intentId==="intent:approve-plan")changesStale=true;
    if(intentId==='intent:load-changes'&&!automaticChangeLoad&&!port.compatibleChanges()){
      const ticket=epoch,project=read('project');queueMicrotask(async()=>{if(closed||epoch!==ticket||read('project')!==project)return;await run('clear-basket');if(epoch===ticket&&read('file'))await run('choose-file',{key:''});});
    }
    if(["intent:approve-plan","intent:toggle-file","intent:clear-basket","intent:load-changes","intent:create-changeset","intent:update-changeset","intent:close-changeset","intent:bind-target","intent:set-policy"].includes(intentId)){queueMicrotask(()=>{if(!closed&&read("project"))run("discard-plan").catch(()=>{});});}
    if(["intent:create-changeset","intent:update-changeset","intent:close-changeset"].includes(intentId))queueMicrotask(()=>run("load-changesets").catch(()=>{}));
    if(intentId==="intent:bind-target")queueMicrotask(()=>run("load-binding").catch(()=>{}));
    if(intentId==="intent:set-policy")queueMicrotask(()=>run("load-policy").catch(()=>{}));
    if(intentId==="intent:register-project")queueMicrotask(()=>run("load-projects").catch(()=>{}));
    if(["intent:initialize-project","intent:lock-project","intent:unlock-project","intent:archive-project","intent:restore-project"].includes(intentId))schedule(true);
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
    const changed=target!==read('project');wanted=target;port.setAddressProject(wanted);acceptedHref=href;remember();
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
   port.setAddressCommit(value=>{
    if(restoring)return true;
    if(!canDepart())return false;
    const href=codec.buildWorkspaceAddress('revision-control',activePath(),value?{project:value}:{});
    if(!address.commit(href))return false;
    wanted=value;port.setAddressProject(wanted);acceptedHref=href;remember();return true;
   });
   if(shell){owner=shell.registerResourceNavigation(global,{bindingId:'revision-control-workspace',isCurrent:()=>!closed&&root.isConnected,isDirty:()=>!canDepart(),authorize:()=>false,deliver:()=>({status:'refused',effect:'none'}),dispose:()=>{},workspaceAddress:()=>acceptedHref});if(!owner)throw Error('Revision Control departure guard enrollment refused');}
   const unload=e=>{if(!canDepart()){e.preventDefault();e.returnValue='';}};
   global.addEventListener('beforeunload',unload);
   timer=setInterval(()=>{if(!closed&&!restoring&&!document.hidden&&read("view")==="operations"&&read("project"))run("load-operations").catch(()=>{});},5000);
   app.onDispose(()=>{closed=true;++epoch;clearInterval(timer);global.removeEventListener('beforeunload',unload);owner?.release();address.release();root.removeEventListener("mcel:collection-selection",selection);root.removeEventListener("mcel:view-transition",transition);root.removeEventListener("mcel:parity-operation",settled);port.dispose();});
   if(!address.commit(initialHref,'replace'))throw Error('Initial Revision Control address refused');remember();
   restoring=true;root.inert=true;await resolveProject(++epoch);
   return true;
  }catch(e){try{if(global.__mcelWorkbench?.appId==="revision-control")global.__mcelWorkbench.app.unmount();}catch(_){}root.inert=true;status.dataset.error="true";status.textContent="Revision Control refused: "+String(e?.message||e);return false;}
 }
 global.McelRevisionControlBootstrap=Object.freeze({start});
})(globalThis);
