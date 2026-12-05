"use strict";
/* Domain orchestration only. MCEL owns composition, controls, navigation and presentation. */
(function(global){
 async function start(){
  const root=document.getElementById("mcel-workbench"),status=document.getElementById("mcel-workbench-status");
  const data=id=>JSON.parse(document.getElementById(id).textContent);
  try{
   const ir=data("mcel-workbench-ir"),nav=data("mcel-revision-navigation"),port=McelRevisionControlPorts.create();
   const all=ir.states.filter(s=>s.id!=="state:view"&&s.id!=="state:project"&&s.id!=="state:projects"&&!s.id.endsWith("-copy")).map(s=>s.id);
   const ids=(...names)=>names.map(n=>"state:"+n);
   const resets={"intent:choose-project":all,"intent:choose-file":ids("diff","review"),"intent:choose-group":ids("group-detail","members","member","group-history","group-revision","group-content","group-jobs","job","review"),"intent:choose-member":ids("group-history","group-revision","group-content","review"),"intent:choose-revision":ids("revision-detail","historical-content","review"),"intent:choose-operation":ids("operation-detail")};
   const app=McelSemanticOperationalRuntime.mount(root,ir,{capabilities:port,presentation:"expert",workspacePlan:data("mcel-workbench-plan"),labelGeneratedNodes:true,expectedAppId:"revision-control",navigationContextLabel:"Revision Control",navigationRoutes:nav.routes,initialNavigationPath:nav.initialPath,collectionSelectionResets:resets});
   global.__mcelWorkbench=Object.freeze({app,appId:"revision-control"});
   let closed=false,epoch=0,chain=Promise.resolve(),timer=null;
   const read=name=>app.readState("state:"+name);
   const run=async (name,args={})=>{if(closed)return;const out=await app.execute("intent:"+name,args);if(out?.disposition==="failed"||out?.disposition==="refused")status.textContent="Revision Control · "+name+": "+(out.reason||out.disposition);return out;};
   const load=async (ticket,context=false)=>{
    if(closed||ticket!==epoch)return;
    const project=read("project"),view=read("view");
    if(context&&project){await run("read-context");if(ticket!==epoch)return;}
    if(view==="groups"){await run("load-groups");return;}
    if(!project||!read("context")?.status?.startsWith("Repository observed"))return;
    if(view==="overview"){await run("overview-history");if(ticket===epoch)await run("overview-operations");}
    else if(view==="changes"){await run("load-changes");if(ticket===epoch)await run("clear-basket");}
    else if(view==="history")await run("load-history",{path:"",search:""});
    else{const names={branches:"load-branches","change-sets":"load-changesets",shelves:"load-shelves",archives:"load-archives",remote:"load-binding",operations:"load-operations",recovery:"load-recovery"};if(names[view])await run(names[view]);}
   };
   function schedule(context=false){const ticket=++epoch;chain=chain.catch(()=>{}).then(()=>load(ticket,context)).catch(e=>{status.textContent="Revision Control · "+String(e?.message||e);});}
   function selection(e){const name=e.detail.intentId;
    if(name==="intent:choose-project")schedule(true);
    else if(name!=="intent:choose-operation"&&read("project"))queueMicrotask(()=>{if(!closed&&!port.hasReview())run("discard-plan").catch(()=>{});});
    if(name==="intent:choose-group"&&e.detail.value){queueMicrotask(async()=>{if(closed||read("group")!==e.detail.value)return;await run("group-detail");if(read("group")===e.detail.value)await run("load-members");});}
    if(name==="intent:choose-file"&&e.detail.value)queueMicrotask(()=>{if(!closed&&read("file")===e.detail.value&&read("view")==="changes")run("preview-diff").catch(()=>{});});
   }
   function transition(){port.invalidateReview();if(read("project"))queueMicrotask(()=>run("discard-plan").catch(()=>{}));schedule();}
   root.addEventListener("mcel:collection-selection",selection);root.addEventListener("mcel:view-transition",transition);
   function settled(e){const {intentId,phase,disposition}=e.detail||{};if(phase!=="settled"||disposition!=="completed")return;
    if(["intent:approve-plan","intent:toggle-file","intent:clear-basket","intent:load-changes","intent:create-changeset","intent:update-changeset","intent:close-changeset","intent:bind-target","intent:set-policy"].includes(intentId)){queueMicrotask(()=>{if(!closed&&read("project"))run("discard-plan").catch(()=>{});});}
    if(["intent:create-changeset","intent:update-changeset","intent:close-changeset"].includes(intentId))queueMicrotask(()=>run("load-changesets").catch(()=>{}));
    if(intentId==="intent:bind-target")queueMicrotask(()=>run("load-binding").catch(()=>{}));
    if(intentId==="intent:set-policy")queueMicrotask(()=>run("load-policy").catch(()=>{}));
    if(intentId==="intent:register-project")queueMicrotask(()=>run("load-projects").catch(()=>{}));
    if(["intent:initialize-project","intent:lock-project","intent:unlock-project","intent:archive-project","intent:restore-project"].includes(intentId))schedule(true);
    if(["intent:create-group","intent:add-member","intent:rename-group","intent:group-policy","intent:pause-group","intent:resume-group","intent:group-checkpoint","intent:archive-group","intent:retry-job","intent:finish-local-job"].includes(intentId))queueMicrotask(async()=>{if(closed)return;await run("load-groups");if(read("group")){await run("group-detail");await run("load-members");await run("group-jobs");}});
   }
   root.addEventListener("mcel:parity-operation",settled);
   timer=setInterval(()=>{if(!closed&&!document.hidden&&read("view")==="operations"&&read("project"))run("load-operations").catch(()=>{});},5000);
   app.onDispose(()=>{closed=true;++epoch;clearInterval(timer);root.removeEventListener("mcel:collection-selection",selection);root.removeEventListener("mcel:view-transition",transition);root.removeEventListener("mcel:parity-operation",settled);port.dispose();});
   status.textContent="Revision Control ready · select a repository";
   await run("load-projects");if(read("view")==="groups")schedule();
   return true;
  }catch(e){status.dataset.error="true";status.textContent="Revision Control refused: "+String(e?.message||e);return false;}
 }
 global.McelRevisionControlBootstrap=Object.freeze({start});
})(globalThis);
