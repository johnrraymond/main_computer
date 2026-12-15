"use strict";
const mcel=require("@mcel/app");
module.exports=mcel.defineApp({id:"web-studio",title:"Web Studio"},dsl=>{
  const t=dsl.field.text(), b=dsl.field.boolean(), file=t.oneOf(["html","css","js","builder","runtime_js"]);
  const rows=dsl.field.list(dsl.field.record({id:t,name:t,kind:t}),{key:"id"});
  const snapshot=dsl.field.record({site:t,revision:t,file:t,body:t,editable:b,designOpen:b,status:t});
  const sites=dsl.state.derived("sites",rows), selected=dsl.state.rendererLocal("site",t,{initial:""});
  const source=dsl.state.derived("source",snapshot), activity=dsl.state.derived("activity",t);
  const runtimeShape=dsl.field.record({summary:t,site:t,revision:t,contentRuntime:t,configuration:t,sqlite:t,databaseLocation:t,directus:t,storageMode:t,service:t,port:t,databaseVolume:t,uploadsVolume:t,blogFiles:t,serviceEvidence:t,schemaEvidence:t,permissionsEvidence:t,publicReadEvidence:t,draftProtectionEvidence:t,studioUrl:t,configRaw:t,evidenceRaw:t,applicationRuntimeSummary:t,compositionExecution:t,packageLocation:t,fastapi:b,express:b,worker:b,greatLibrary:b,canConfigureRuntimes:b,canManageLocal:b,canSelectBlog:b,canPrepareSqlite:b,canBind:b,canPrepareBlog:b,canStart:b,canOpenStudio:b});
  const runtimeReport=dsl.state.derived("runtime-report",runtimeShape);
  const gate=path=>({state:runtimeReport,path,equals:true});
  const aiReport=dsl.state.derived("ai-report",t);
  const publishReport=dsl.state.derived("publish-report",t);
  const choose=dsl.intent.selectFromCollection("choose-site",sites,selected);
  const reader=dsl.capability.external("project-reader",{risk:"external-read",description:"Observe saved website inventory, exact source revision and repository state"});
  const writer=dsl.capability.external("project-writer",{risk:"consequential",description:"Explicit project create, revision-checked save and archive"});
  function op(id,cap,inputs,args,result,type,risk){
    cap.operation(id,id.replace(/-([a-z])/g,(_,c)=>c.toUpperCase()),{inputs:{...inputs,...Object.fromEntries(Object.keys(args).map(k=>[k,t]))},result:type,risk});
    return dsl.intent.capabilityRequest(id,cap,{operation:id,inputs,arguments:args,resultTo:result,...(risk==="consequential"?{confirmationRequired:id==="create-site"}:{})});
  }
  const mode=t.oneOf(["draft","saved","local","dev","remote-prod"]), device=t.oneOf(["desktop","tablet","mobile"]);
  const previewOpen=op("open-preview",reader,{mode,device},{site:selected},activity,t,"external-read");
  const previewResize=op("resize-preview",reader,{device},{site:selected},activity,t,"external-read");
  const refreshEnabled=t.oneOf(["off","on"]);
  const previewRefresh=op("set-preview-refresh",reader,{enabled:refreshEnabled},{site:selected},activity,t,"external-read");
  const previewClose=op("close-preview",reader,{}, {site:selected},activity,t,"external-read");
  const list=op("list-sites",reader,{}, {},sites,rows,"external-read");
  const open=op("open-site",reader,{}, {site:selected},source,snapshot,"external-read");
  const openFile=op("open-file",reader,{file}, {site:selected},source,snapshot,"external-read");
  const design=op("open-design",reader,{}, {site:selected},source,snapshot,"external-read");
  const stageDesign=op("stage-design",reader,{}, {site:selected},source,snapshot,"external-read");
  const discard=op("discard-draft",reader,{}, {site:selected},source,snapshot,"external-read");
  const create=op("create-site",writer,{id:t,name:t},{},activity,t,"consequential");
  const save=op("save-file",writer,{body:t},{site:selected},source,snapshot,"consequential");
  const archive=op("archive-site",writer,{}, {site:selected},activity,t,"consequential");
  const inspectRuntime=op("inspect-runtime",reader,{}, {site:selected},runtimeReport,runtimeShape,"external-read");
  const openStudio=op("open-directus",reader,{}, {site:selected},activity,t,"external-read");
  const config=op("configure-backend",writer,{config:t},{site:selected},source,snapshot,"consequential");
  const registerPackage=op("register-glr-package",writer,{package_path:t},{site:selected},source,snapshot,"consequential");
  const runtimeChoices={fastapi:b,express:b,worker:b,greatLibrary:b,config:t};
  const configureRuntimes=op("configure-runtimes",writer,runtimeChoices,{site:selected},source,snapshot,"consequential");
  const blogIntent=op("select-blog",writer,{}, {site:selected},source,snapshot,"consequential");
  const sqlite=op("prepare-sqlite",writer,{}, {site:selected},source,snapshot,"consequential");
  const directusMode=t.oneOf(["use_existing","create_new"]);
  const bind=op("bind-directus",writer,{mode:directusMode,port:t,database_volume:t,uploads_volume:t},{site:selected},source,snapshot,"consequential");
  const prepare=op("prepare-blog",writer,{}, {site:selected},source,snapshot,"consequential");
  const start=op("start-directus",writer,{}, {site:selected},source,snapshot,"consequential");
  const lane=t.oneOf(["local","dev","remote-prod"]);
  const inspectPublish=op("inspect-publishing",reader,{}, {site:selected},publishReport,t,"external-read");
  const lifecycleAction=t.oneOf(["start","stop","restart"]);
  const manageLocal=op("manage-local",writer,{action:lifecycleAction},{site:selected},publishReport,t,"consequential");
  const reconcilePublish=op("reconcile-publishing",reader,{receipt_id:t},{site:selected},publishReport,t,"external-read");
  const planPublish=op("plan-publishing",reader,{lane}, {site:selected},publishReport,t,"external-read");
  const executePublish=op("publish-site",writer,{lane}, {site:selected},source,snapshot,"consequential");
  const targetConfig=op("configure-target",writer,{config:t}, {site:selected},source,snapshot,"consequential");
  const controllerConfig=op("discover-controller",reader,{config:t}, {site:selected},publishReport,t,"external-read");
  const repositoryShape=dsl.field.record({summary:t,site:t,revision:t,owner:t,repository:t,scope:t,registration:t,branch:t,head:t,headState:t,worktree:t,total:t,staged:t,unstaged:t,untracked:t,conflicted:t,crossScope:t,observedAt:t});
  const repositoryReport=dsl.state.derived("repository-report",repositoryShape);
  const inspectRepository=op("inspect-repository",reader,{}, {site:selected},repositoryReport,repositoryShape,"external-read");
  const revisionView=t.oneOf(["changes","history"]);
  const revisions=op("open-revisions",reader,{view:revisionView},{site:selected},activity,t,"external-read");
  const proposeAI=op("propose-ai",reader,{prompt:t},{site:selected},aiReport,t,"external-read");
  const batchAI=op("propose-ai-batch",reader,{tasks:t},{site:selected},aiReport,t,"external-read");
  const cancelAI=op("cancel-ai",reader,{}, {site:selected},activity,t,"external-read");
  const stageAI=op("stage-ai",reader,{}, {site:selected},source,snapshot,"external-read");
  const surface=dsl.surface.bindHtml("application",{bindings:{
    projects:[dsl.surface.action("list-sites",{intent:list,label:"Refresh websites"}),dsl.surface.collection("site-list",{state:sites,key:"id",fields:["name","id","kind"],select:choose,clearable:true,label:"Saved websites",rowLayout:{identity:["name"],description:"id",metadata:["kind"],selectOnRow:true}})],
    source:[dsl.surface.action("open-design",{intent:design,label:"Open visual design",enabledWhen:{state:source,path:"designOpen",equals:false}}),dsl.surface.action("stage-design",{intent:stageDesign,label:"Stage visual changes and return to source",enabledWhen:{state:source,path:"designOpen",equals:true}}),dsl.surface.action("open-site",{intent:open,label:"Reload selected website"}),dsl.surface.form("open-file",{label:"Source file",fields:{file},defaults:{file:"html"},intent:openFile,submitLabel:"Open file",resetControl:false,when:{state:source,path:"designOpen",equals:false}}),dsl.surface.text("source-context",{value:selected,label:"Selected website"}),dsl.surface.form("save-file",{label:"Source draft",fields:{body:t},defaults:{body:""},resetControl:false,intent:save,submitLabel:"Save project draft",when:{state:source,path:"designOpen",equals:false},acceptResult:{body:{state:source,field:"body",pick:"body"}},enabledWhen:{state:source,path:"editable",equals:true}}),dsl.surface.action("discard-draft",{intent:discard,label:"Discard draft and reload"})],
    preview:[dsl.surface.form("open-preview",{label:"View source: draft, saved, local, dev or remote-prod (production)",fields:{mode,device},defaults:{mode:"draft",device:"desktop"},intent:previewOpen,submitLabel:"Open or refresh preview",resetControl:false}),dsl.surface.form("resize-preview",{label:"Preview device",fields:{device},defaults:{device:"desktop"},intent:previewResize,submitLabel:"Resize preview",resetControl:false}),dsl.surface.form("set-preview-refresh",{label:"Automatic refresh (current draft preview only; off by default)",fields:{enabled:refreshEnabled},defaults:{enabled:"off"},intent:previewRefresh,submitLabel:"Set automatic refresh",resetControl:true}),dsl.surface.action("close-preview",{intent:previewClose,label:"Close preview"})],
    backend:[dsl.surface.action("inspect-runtime",{intent:inspectRuntime,label:"Inspect runtime"})],
    "application-runtimes":[dsl.surface.form("register-glr-package",{label:"Register external Great Library package (installation-wide, trusted local directory)",fields:{package_path:t},defaults:{package_path:""},intent:registerPackage,submitLabel:"Register Great Library package",resetControl:false,enabledWhen:gate("canConfigureRuntimes")}),dsl.surface.form("configure-runtimes",{label:"Saved runtime selection",fields:runtimeChoices,defaults:{fastapi:false,express:false,worker:false,greatLibrary:false,config:""},intent:configureRuntimes,submitLabel:"Save runtime selection",resetControl:false,enabledWhen:gate("canConfigureRuntimes"),acceptResult:Object.fromEntries(["fastapi","express","worker","greatLibrary"].map(k=>[k,{state:runtimeReport,pick:k,whenIntent:inspectRuntime}]))})],
    "cms-content":[
      dsl.surface.text("runtime-report",{value:runtimeReport,label:"Saved configuration and readiness evidence (not a live probe)"}),
      dsl.surface.action("select-blog",{intent:blogIntent,label:"Select Blog",enabledWhen:gate("canSelectBlog")})
    ],
    "cms-sqlite":[dsl.surface.action("prepare-sqlite",{intent:sqlite,label:"Prepare or preserve SQLite",enabledWhen:gate("canPrepareSqlite")})],
    "cms-directus":[dsl.surface.form("bind-directus",{label:"Directus storage configuration (save only)",fields:{mode:directusMode,port:t,database_volume:t,uploads_volume:t},defaults:{mode:"use_existing",port:"28200",database_volume:"",uploads_volume:""},placeholders:{database_volume:"Blank: website-specific database volume",uploads_volume:"Blank: website-specific uploads volume"},intent:bind,submitLabel:"Save Directus binding",resetControl:false,enabledWhen:gate("canBind")})],
    "cms-blog":[dsl.surface.action("prepare-blog",{intent:prepare,label:"Prepare Blog runtime files",enabledWhen:gate("canPrepareBlog")})],
    "cms-verify":[dsl.surface.action("start-directus",{intent:start,label:"Start and verify local dedicated Directus",enabledWhen:gate("canStart")}),dsl.surface.action("open-directus",{intent:openStudio,label:"Open Directus Studio",enabledWhen:gate("canOpenStudio")})],
    "backend-advanced":[dsl.surface.form("configure-backend",{label:"Advanced backend declaration JSON",fields:{config:t},defaults:{config:""},intent:config,submitLabel:"Save backend declaration",resetControl:false,acceptResult:{config:{state:runtimeReport,pick:"configRaw",whenIntent:inspectRuntime}}})],
    publishing:[dsl.surface.form("manage-local",{label:"Persistent local Great Library lifecycle",fields:{action:lifecycleAction},defaults:{action:"start"},intent:manageLocal,submitLabel:"Execute local lifecycle action",resetControl:false,enabledWhen:gate("canManageLocal")}),dsl.surface.action("inspect-publishing",{intent:inspectPublish,label:"Inspect publishing targets and controllers"}),dsl.surface.text("publish-report",{value:publishReport,label:"Publishing evidence (plan expires after five minutes)"}),dsl.surface.form("discover-controller",{label:"Registered Mother controller (read-only discovery)",fields:{config:t},defaults:{config:""},intent:controllerConfig,submitLabel:"Discover registered controller",resetControl:false}),dsl.surface.form("configure-target",{label:"Remote Coolify placement (configuration only)",fields:{config:t},defaults:{config:""},intent:targetConfig,submitLabel:"Save remote target",resetControl:false}),dsl.surface.form("reconcile-publishing",{label:"Recheck unresolved remote receipt (no redeployment)",fields:{receipt_id:t},defaults:{receipt_id:""},intent:reconcilePublish,submitLabel:"Reconcile remote deployment",resetControl:false}),dsl.surface.form("plan-publishing",{label:"Read-only plan for saved website",fields:{lane},defaults:{lane:"local"},intent:planPublish,submitLabel:"Plan deployment",resetControl:false}),dsl.surface.form("publish-site",{label:"Execute matching plan (explicit confirmation required)",fields:{lane},defaults:{lane:"local"},intent:executePublish,submitLabel:"Publish saved website",resetControl:false})],
    revisions:[dsl.surface.action("inspect-repository",{intent:inspectRepository,label:"Refresh repository state"}),dsl.surface.text("repository-report",{value:repositoryReport,label:"Repository ownership and working-tree observation"}),dsl.surface.form("open-revisions",{label:"Open saved website in Revision Control",fields:{view:revisionView},defaults:{view:"changes"},intent:revisions,submitLabel:"Open scoped Revision Control",resetControl:false})],
    ai:[dsl.surface.embeddedChat("website-chat",{intent:proposeAI,title:"Website Chat",targetKind:"website-project",targetId:"selected-website"}),dsl.surface.form("propose-ai",{label:"AI-assisted authoring (saved HTML, CSS and JavaScript only; configured inference model)",fields:{prompt:t},defaults:{prompt:""},intent:proposeAI,submitLabel:"Generate proposal or answer",resetControl:false}),dsl.surface.form("propose-ai-batch",{label:"Multi-file proposal — JSON array of field (html/css/js/builder) and prompt; each file is validated independently",fields:{tasks:t},defaults:{tasks:""},intent:batchAI,submitLabel:"Generate multi-file proposal",resetControl:false}),dsl.surface.action("cancel-ai",{intent:cancelAI,label:"Cancel active proposal"}),dsl.surface.text("ai-report",{value:aiReport,label:"AI result — review the full before/after source; nothing has been saved"}),dsl.surface.action("stage-ai",{intent:stageAI,label:"Stage reviewed AI proposal into source draft"})],
    management:[dsl.surface.form("create-site",{label:"Create website",fields:{id:t,name:t},defaults:{id:"",name:""},intent:create,submitLabel:"Create website"}),dsl.surface.action("archive-site",{intent:archive,label:"Archive selected website"})],
    activity:[dsl.surface.text("project-activity",{value:activity,label:"Project operation result"}),dsl.surface.receipt("activity")]
  }});
  return {states:[sites,selected,source,activity,runtimeReport,publishReport,aiReport,repositoryReport],capabilities:[reader,writer],intents:[list,choose,open,openFile,design,stageDesign,discard,create,save,archive,previewOpen,previewResize,previewClose,previewRefresh,inspectRuntime,registerPackage,openStudio,config,configureRuntimes,blogIntent,sqlite,bind,prepare,start,inspectPublish,manageLocal,reconcilePublish,planPublish,executePublish,targetConfig,controllerConfig,inspectRepository,revisions,proposeAI,batchAI,cancelAI,stageAI],surfaces:[surface]};
});
