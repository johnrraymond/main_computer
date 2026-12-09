"use strict";
const mcel=require("@mcel/app");
module.exports=mcel.defineApp({id:"revision-control",title:"Revision Control"},dsl=>{
 const t=dsl.field.text();const row=dsl.field.record({id:t,title:t,detail:t,status:t});const rows=dsl.field.list(row,{key:"id"});
 const UNIT=Object.freeze({"preserve-selected":"changes-preview","preserve-precise":"changes-advanced","shelf-selected":"changes-advanced","archive-selected":"changes-advanced","restore-file":"history-content","reverse-revision":"history-content","checkpoint":"history-content","create-branch":"branches","rename-branch":"branches","switch-branch":"branches","retire-branch":"branches","integrate-revision":"integrate","integrate-branch":"integrate","materialize-file":"integrate","materialize-absence":"integrate","preserve-changeset":"change-sets","create-shelf":"shelves","restore-shelf-file":"shelves","retire-shelf":"shelves","apply-patch":"patches","apply-portable":"patches","apply-exported":"patches","create-archive":"archives","remove-archived":"archives","restore-archived":"archives","fetch-remote":"remote","publish-origin":"remote-publish","publish-local-gitea":"remote-publish","publish-all":"remote-publish","edit-ignore":"exclusions","stop-tracking":"exclusions","recover-revision":"recovery","publish-revision":"remote-advanced","publish-tag":"remote-advanced","provision-remote":"remote-advanced","create-release":"remote-advanced"});
 const DIRECT=Object.freeze({"create-changeset":"change-sets","update-changeset":"change-sets","close-changeset":"change-sets","bind-target":"remote","create-group":"groups","add-member":"groups","rename-group":"groups","group-policy":"groups-policy","pause-group":"groups-policy","resume-group":"groups-policy","group-checkpoint":"groups-policy","archive-group":"groups-policy","retry-job":"groups-jobs","finish-local-job":"groups-jobs","cancel-operation":"operations-detail","reconcile-operation":"operations-detail","register-project":"repositories","initialize-project":"repositories","lock-project":"repository-context","unlock-project":"repository-context","archive-project":"repositories","restore-project":"repositories","set-identity":"repositories"});
 const SCOPES=["none","operations","changes-preview","changes-advanced","history-content","branches","integrate","change-sets","shelves","patches","archives","remote","remote-publish","exclusions","recovery","remote-advanced"],PHASES=["none","queued","running","verifying","succeeded","partial","failed","cancelled","recovery","unknown"];
 const contextShape=dsl.field.record({repository:t,branch:t,revision:t,lock:t.oneOf(["unknown","locked","unlocked","archived"]),authority:t,status:t});
 const binaryShape=dsl.field.record({autoUpdate:dsl.field.boolean(),manual:dsl.field.boolean(),publisherAvailable:dsl.field.boolean(),preparationAvailable:dsl.field.boolean(),remote:t,active:t,status:t,installed:t});
 const reviewShape=dsl.field.record({status:t.oneOf(["NO PLAN","REVIEWED","SUBMITTED"]),scope:t.oneOf(SCOPES),effect:t,objective:t,revision:t,targets:t,message:t,source:t,hook:t,origin:t,gitea:t,changes:t,expires:t,operation:t,scopeRaw:t,evidenceRaw:t,approval:t});
 const progressShape=dsl.field.record({phase:t.oneOf(PHASES),scope:t.oneOf(SCOPES),operation:t,objective:t,origin:t,gitea:t,revision:t,files:t,hook:t,outcome:t,observation:t,evidenceRaw:t});
 const directShape=dsl.field.record({scope:t.oneOf(["none",...new Set(Object.values(DIRECT))]),action:t,subject:t,outcome:t,observation:t,evidenceRaw:t});
 const emptyDirect={scope:"none",action:"",subject:"",outcome:"",observation:"",evidenceRaw:""};
 const emptyReview={status:"NO PLAN",scope:"none",effect:"",objective:"",revision:"",targets:"",message:"",source:"",hook:"",origin:"",gitea:"",changes:"",expires:"",operation:"",scopeRaw:"",evidenceRaw:"",approval:""};
 const emptyProgress={phase:"none",scope:"none",operation:"",objective:"",origin:"",gitea:"",revision:"",files:"",hook:"",outcome:"",observation:"",evidenceRaw:""};
 const views=["overview","changes","history","branches","integrate","change-sets","shelves","patches","archives","remote","groups","operations","repositories","exclusions","recovery","binaries"];const view=dsl.state.rendererLocal("view",t.oneOf(views),{initial:"overview"});
 const definitions={"configured-remotes":"text","origin-preflight-result":"text","gitea-preflight-result":"text","projects":"rows","context":"context","review":"review","result":"direct","operation-progress":"progress","overview-history":"rows","overview-operations":"rows","overview-copy":"constant","changes":"rows","basket":"rows","diff":"text","history":"rows","revision-detail":"text","comparison":"text","file-comparison":"text","historical-content":"text","branches":"rows","integration-copy":"constant","changesets":"rows","shelves":"rows","patch-result":"text","archives":"rows","binding":"text","remote-status":"text","gitea-health":"text","remote-inventory":"text","groups":"rows","group-detail":"text","members":"rows","scheduler":"text","group-history":"rows","group-content":"text","group-jobs":"rows","operations":"rows","operation-detail":"text","identity":"text","exclusion-info":"text","ignore-info":"text","recovery":"rows","binary-state":"binary","binary-history":"rows"};const state={},shape={},allStates=[view],intents=[];
 for(const [id,kind] of Object.entries(definitions)){const type=kind==="direct"?directShape:kind==="binary"?binaryShape:kind==="rows"?rows:kind==="progress"?progressShape:kind==="review"?reviewShape:kind==="context"?contextShape:t;shape[id]=type;
 state[id]=kind==="constant"?dsl.state.rendererLocal(id,t,{initial:id==="overview-copy"?"Select an enrolled repository. Local saves, preservation and remote publication are separate. Production writes require explicit exact-project authorization.":"Integration creates a verified commit without replacing working files. Materialize selected historical bytes separately. Conflicting paths are refused."}):dsl.state.derived(id,type,kind==="direct"?{initial:emptyDirect}:kind==="review"?{initial:emptyReview}:kind==="progress"?{initial:emptyProgress}:{});allStates.push(state[id]);}
 const selections={"project":"projects","file":"changes","revision":"history","branch":"branches","changeset":"changesets","shelf":"shelves","archive":"archives","group":"groups","member":"members","group-revision":"group-history","job":"group-jobs","operation":"operations","lost":"recovery"};const choose={};for(const [id,source] of Object.entries(selections)){state[id]=dsl.state.rendererLocal(id,t,{initial:""});allStates.push(state[id]);choose[id]=dsl.intent.selectFromCollection("choose-"+id,state[source],state[id]);intents.push(choose[id]);}
 const nav=dsl.intent.selectView("switch-view",view);intents.push(nav);
 const reader=dsl.capability.external("revision-observer",{risk:"external-read",description:"Bounded revision registry, history, evidence and immutable planning"});
 const writer=dsl.capability.external("revision-executor",{risk:"consequential",description:"Explicitly confirmed revision-service effects; server authority remains decisive"});
 const byId={};function schema(fields){return Object.fromEntries(Object.entries(fields).map(([k,v])=>[k,Array.isArray(v)?t.oneOf(v):v==="boolean"?dsl.field.boolean():t]));}
 for(const o of [{"id":"load-projects","target":"projects","inputs":{},"args":{},"risk":"external-read"},{"id":"more-projects","target":"projects","inputs":{},"args":{},"risk":"external-read"},{"id":"read-context","target":"context","inputs":{},"args":{"project":"project"},"risk":"external-read"},{"id":"refresh-operation-result","target":"operation-progress","inputs":{},"args":{"project":"project"},"risk":"external-read"},{"id":"approve-plan","target":"review","inputs":{},"args":{"project":"project"},"risk":"consequential"},{"id":"observe-review","target":"review","inputs":{},"args":{"project":"project"},"risk":"external-read"},{"id":"discard-plan","target":"review","inputs":{},"args":{"project":"project"},"risk":"external-read"},{"id":"overview-history","target":"overview-history","inputs":{},"args":{"project":"project"},"risk":"external-read"},{"id":"overview-operations","target":"overview-operations","inputs":{},"args":{"project":"project"},"risk":"external-read"},{"id":"load-changes","target":"changes","inputs":{},"args":{"project":"project"},"risk":"external-read"},{"id":"more-changes","target":"changes","inputs":{},"args":{"project":"project"},"risk":"external-read"},{"id":"toggle-file","target":"basket","inputs":{},"args":{"project":"project","file":"file"},"risk":"external-read"},{"id":"clear-basket","target":"basket","inputs":{},"args":{"project":"project"},"risk":"external-read"},{"id":"preview-diff","target":"diff","inputs":{},"args":{"project":"project","file":"file"},"risk":"external-read"},{"id":"preserve-selected","target":"review","inputs":{"message":"text","source":["worktree","index"]},"args":{"project":"project"},"risk":"external-read"},{"id":"preserve-precise","target":"review","inputs":{"message":"text","choices":"text"},"args":{"project":"project","file":"file"},"risk":"external-read"},{"id":"shelf-selected","target":"review","inputs":{"name":"text","message":"text","source":["worktree","index"]},"args":{"project":"project"},"risk":"external-read"},{"id":"archive-selected","target":"review","inputs":{"name":"text","message":"text","source":["worktree","index"]},"args":{"project":"project"},"risk":"external-read"},{"id":"load-history","target":"history","inputs":{"path":"text","search":"text"},"args":{"project":"project"},"risk":"external-read"},{"id":"more-history","target":"history","inputs":{},"args":{"project":"project"},"risk":"external-read"},{"id":"inspect-revision","target":"revision-detail","inputs":{},"args":{"project":"project","revision":"revision"},"risk":"external-read"},{"id":"compare-revisions","target":"comparison","inputs":{"before":"text","after":"text"},"args":{"project":"project"},"risk":"external-read"},{"id":"compare-file","target":"file-comparison","inputs":{"before":"text","after":"text","path":"text"},"args":{"project":"project"},"risk":"external-read"},{"id":"read-content","target":"historical-content","inputs":{"path":"text","offset":"text"},"args":{"project":"project","revision":"revision"},"risk":"external-read"},{"id":"restore-file","target":"review","inputs":{"path":"text","historical_path":"text"},"args":{"project":"project","revision":"revision"},"risk":"external-read"},{"id":"reverse-revision","target":"review","inputs":{"paths":"text","message":"text"},"args":{"project":"project","revision":"revision"},"risk":"external-read"},{"id":"checkpoint","target":"review","inputs":{"name":"text"},"args":{"project":"project","revision":"revision"},"risk":"external-read"},{"id":"load-branches","target":"branches","inputs":{},"args":{"project":"project"},"risk":"external-read"},{"id":"create-branch","target":"review","inputs":{"name":"text","revision":"text"},"args":{"project":"project"},"risk":"external-read"},{"id":"rename-branch","target":"review","inputs":{"new_name":"text"},"args":{"project":"project","branch":"branch"},"risk":"external-read"},{"id":"switch-branch","target":"review","inputs":{},"args":{"project":"project","branch":"branch"},"risk":"external-read"},{"id":"retire-branch","target":"review","inputs":{},"args":{"project":"project","branch":"branch"},"risk":"external-read"},{"id":"integrate-revision","target":"review","inputs":{"revision":"text","message":"text"},"args":{"project":"project"},"risk":"external-read"},{"id":"integrate-branch","target":"review","inputs":{"revision":"text","message":"text"},"args":{"project":"project"},"risk":"external-read"},{"id":"materialize-file","target":"review","inputs":{"revision":"text","path":"text","expected_sha256":"text"},"args":{"project":"project"},"risk":"external-read"},{"id":"materialize-absence","target":"review","inputs":{"revision":"text","path":"text","expected_sha256":"text"},"args":{"project":"project"},"risk":"external-read"},{"id":"load-changesets","target":"changesets","inputs":{},"args":{"project":"project"},"risk":"external-read"},{"id":"create-changeset","target":"result","inputs":{"name":"text","paths":"text"},"args":{"project":"project"},"risk":"consequential"},{"id":"update-changeset","target":"result","inputs":{"name":"text","paths":"text"},"args":{"project":"project","changeset":"changeset"},"risk":"consequential"},{"id":"close-changeset","target":"result","inputs":{},"args":{"project":"project","changeset":"changeset"},"risk":"consequential"},{"id":"preserve-changeset","target":"review","inputs":{"source":["worktree","index"],"message":"text"},"args":{"project":"project","changeset":"changeset"},"risk":"external-read"},{"id":"load-shelves","target":"shelves","inputs":{},"args":{"project":"project"},"risk":"external-read"},{"id":"create-shelf","target":"review","inputs":{"name":"text","paths":"text","source":["worktree","index"],"message":"text"},"args":{"project":"project"},"risk":"external-read"},{"id":"restore-shelf-file","target":"review","inputs":{"path":"text"},"args":{"project":"project","shelf":"shelf"},"risk":"external-read"},{"id":"retire-shelf","target":"review","inputs":{},"args":{"project":"project","shelf":"shelf"},"risk":"external-read"},{"id":"export-patch","target":"patch-result","inputs":{"before":"text","after":"text","paths":"text","format":["git","portable"]},"args":{"project":"project"},"risk":"external-read"},{"id":"apply-patch","target":"review","inputs":{"data":"text","paths":"text","reverse":["false","true"],"message":"text"},"args":{"project":"project"},"risk":"external-read"},{"id":"apply-portable","target":"review","inputs":{"patch":"text","message":"text"},"args":{"project":"project"},"risk":"external-read"},{"id":"apply-exported","target":"review","inputs":{"message":"text","reverse":["false","true"]},"args":{"project":"project"},"risk":"external-read"},{"id":"load-archives","target":"archives","inputs":{},"args":{"project":"project"},"risk":"external-read"},{"id":"create-archive","target":"review","inputs":{"name":"text","paths":"text","source":["worktree","index"],"message":"text"},"args":{"project":"project"},"risk":"external-read"},{"id":"remove-archived","target":"review","inputs":{"path":"text","expected_sha256":"text"},"args":{"project":"project","archive":"archive"},"risk":"external-read"},{"id":"restore-archived","target":"review","inputs":{"path":"text"},"args":{"project":"project","archive":"archive"},"risk":"external-read"},{"id":"load-binding","target":"binding","inputs":{},"args":{"project":"project"},"risk":"external-read"},{"id":"bind-target","target":"result","inputs":{"target":"text"},"args":{"project":"project"},"risk":"consequential"},{"id":"remote-status","target":"remote-status","inputs":{"branch":"text"},"args":{"project":"project"},"risk":"external-read"},{"id":"fetch-remote","target":"review","inputs":{"branch":"text"},"args":{"project":"project"},"risk":"external-read"},{"id":"discover-remotes","target":"configured-remotes","inputs":{},"args":{"project":"project"},"risk":"external-read"},{"id":"origin-preflight","target":"origin-preflight-result","inputs":{},"args":{"project":"project"},"risk":"external-read"},{"id":"publish-all","target":"review","inputs":{},"args":{"project":"project"},"risk":"external-read"},{"id":"publish-origin","target":"review","inputs":{},"args":{"project":"project"},"risk":"external-read"},{"id":"gitea-preflight","target":"gitea-preflight-result","inputs":{},"args":{"project":"project"},"risk":"external-read"},{"id":"publish-local-gitea","target":"review","inputs":{},"args":{"project":"project"},"risk":"external-read"},{"id":"publish-revision","target":"review","inputs":{"branch":"text","revision":"text"},"args":{"project":"project"},"risk":"external-read"},{"id":"publish-tag","target":"review","inputs":{"tag":"text","revision":"text"},"args":{"project":"project"},"risk":"external-read"},{"id":"provision-remote","target":"review","inputs":{},"args":{"project":"project"},"risk":"external-read"},{"id":"create-release","target":"review","inputs":{"tag":"text","revision":"text","title":"text","draft":["true","false"]},"args":{"project":"project"},"risk":"external-read"},{"id":"gitea-health","target":"gitea-health","inputs":{},"args":{},"risk":"external-read"},{"id":"remote-inventory","target":"remote-inventory","inputs":{"kind":["branches","tags","releases","push_mirrors","branch_protections","hooks"],"page":"text"},"args":{"project":"project"},"risk":"external-read"},{"id":"load-groups","target":"groups","inputs":{},"args":{},"risk":"external-read"},{"id":"group-detail","target":"group-detail","inputs":{},"args":{"group":"group"},"risk":"external-read"},{"id":"load-members","target":"members","inputs":{},"args":{"group":"group"},"risk":"external-read"},{"id":"create-group","target":"result","inputs":{"name":"text","kind":["document","spreadsheet"],"source":"text","path":"text"},"args":{"project":"project"},"risk":"consequential"},{"id":"add-member","target":"result","inputs":{"kind":["document","spreadsheet"],"source":"text","path":"text"},"args":{"group":"group"},"risk":"consequential"},{"id":"rename-group","target":"result","inputs":{"name":"text"},"args":{"group":"group"},"risk":"consequential"},{"id":"group-policy","target":"result","inputs":{"commit":["manual","on_save","debounced","interval"],"quiet_seconds":"text","max_delay_seconds":"text","publication":["manual","after_commit"],"branch":"text"},"args":{"group":"group"},"risk":"consequential"},{"id":"pause-group","target":"result","inputs":{},"args":{"group":"group"},"risk":"consequential"},{"id":"resume-group","target":"result","inputs":{},"args":{"group":"group"},"risk":"consequential"},{"id":"group-checkpoint","target":"result","inputs":{},"args":{"group":"group"},"risk":"consequential"},{"id":"archive-group","target":"result","inputs":{},"args":{"group":"group"},"risk":"consequential"},{"id":"group-scheduler","target":"scheduler","inputs":{},"args":{},"risk":"external-read"},{"id":"group-history","target":"group-history","inputs":{},"args":{"group":"group","member":"member"},"risk":"external-read"},{"id":"group-content","target":"group-content","inputs":{"offset":"text"},"args":{"group":"group","member":"member","revision":"group-revision"},"risk":"external-read"},{"id":"group-jobs","target":"group-jobs","inputs":{},"args":{"group":"group"},"risk":"external-read"},{"id":"retry-job","target":"result","inputs":{},"args":{"group":"group","job":"job"},"risk":"consequential"},{"id":"finish-local-job","target":"result","inputs":{},"args":{"group":"group","job":"job"},"risk":"consequential"},{"id":"load-operations","target":"operations","inputs":{},"args":{"project":"project"},"risk":"external-read"},{"id":"more-operations","target":"operations","inputs":{},"args":{"project":"project"},"risk":"external-read"},{"id":"inspect-operation","target":"operation-detail","inputs":{},"args":{"project":"project","operation":"operation"},"risk":"external-read"},{"id":"cancel-operation","target":"result","inputs":{},"args":{"project":"project","operation":"operation"},"risk":"consequential"},{"id":"reconcile-operation","target":"result","inputs":{},"args":{"project":"project","operation":"operation"},"risk":"consequential"},{"id":"register-project","target":"result","inputs":{"path":"text","name":"text"},"args":{},"risk":"consequential"},{"id":"initialize-project","target":"result","inputs":{},"args":{"project":"project"},"risk":"consequential"},{"id":"lock-project","target":"result","inputs":{},"args":{"project":"project"},"risk":"consequential"},{"id":"unlock-project","target":"result","inputs":{},"args":{"project":"project"},"risk":"consequential"},{"id":"archive-project","target":"result","inputs":{},"args":{"project":"project"},"risk":"consequential"},{"id":"restore-project","target":"result","inputs":{},"args":{"project":"project"},"risk":"consequential"},{"id":"read-identity","target":"identity","inputs":{},"args":{"project":"project"},"risk":"external-read"},{"id":"set-identity","target":"result","inputs":{"field":["user.name","user.email"],"value":"text"},"args":{"project":"project"},"risk":"consequential"},{"id":"inspect-exclusions","target":"exclusion-info","inputs":{"paths":"text"},"args":{"project":"project"},"risk":"external-read"},{"id":"read-ignore","target":"ignore-info","inputs":{"path":"text"},"args":{"project":"project"},"risk":"external-read"},{"id":"edit-ignore","target":"review","inputs":{"path":"text","lines":"text","newline":["lf","crlf"],"terminal_newline":["true","false"]},"args":{"project":"project"},"risk":"external-read"},{"id":"stop-tracking","target":"review","inputs":{"paths":"text","message":"text"},"args":{"project":"project"},"risk":"external-read"},{"id":"load-recovery","target":"recovery","inputs":{},"args":{"project":"project"},"risk":"external-read"},{"id":"recover-revision","target":"review","inputs":{"name":"text"},"args":{"project":"project","lost":"lost"},"risk":"external-read"},{"id":"binary-status","target":"binary-state","inputs":{},"args":{},"risk":"external-read"},{"id":"binary-auto-update","target":"binary-state","inputs":{"autoUpdate":"boolean"},"args":{},"risk":"consequential"},{"id":"binary-pull-latest","target":"binary-state","inputs":{},"args":{},"risk":"consequential"},{"id":"binary-history","target":"binary-history","inputs":{},"args":{},"risk":"external-read"},{"id":"binary-select","target":"binary-state","inputs":{"revision":"text"},"args":{},"risk":"consequential"},{"id":"binary-prepare","target":"binary-state","inputs":{},"args":{},"risk":"consequential"},{"id":"binary-publish","target":"binary-state","inputs":{},"args":{},"risk":"consequential"}]){const cap=o.risk==="consequential"?writer:reader;const inputs=schema(o.inputs),args=Object.fromEntries(Object.entries(o.args).map(([k,v])=>[k,state[v]]));
 cap.operation(o.id,o.id.replace(/-([a-z])/g,(_,c)=>c.toUpperCase()),{inputs:{...inputs,...Object.fromEntries(Object.keys(args).map(k=>[k,t]))},result:shape[o.target],risk:o.risk});
 byId[o.id]=dsl.intent.capabilityRequest(o.id,cap,{operation:o.id,inputs,arguments:args,resultTo:state[o.target],...(o.risk==="consequential"?{confirmationRequired:true}:{})});intents.push(byId[o.id]);}
 const cond=(state,path,equals)=>({state,path,equals});
 const all=(...conditions)=>({all:conditions}),any=(...conditions)=>({any:conditions});
 const P=state["operation-progress"],R=state.review;
 const locked=cond(state.context,"lock","locked"),unlocked=cond(state.context,"lock","unlocked");
 const active=any(...["queued","running","verifying"].map(p=>cond(P,"phase",p)));
 const idle=any(...PHASES.filter(p=>!["queued","running","verifying"].includes(p)).map(p=>cond(P,"phase",p)));
 const approveLabels={...{"restore-file":"Approve: restore selected historical file","reverse-revision":"Approve: compensating revision","checkpoint":"Approve: local checkpoint","create-branch":"Approve: new branch","rename-branch":"Approve: branch rename","switch-branch":"Approve: clean branch switch","retire-branch":"Approve: merged branch retirement","integrate-revision":"Approve: revision integration","integrate-branch":"Approve: branch integration","materialize-file":"Approve: materialize exact historical file","materialize-absence":"Approve: materialize historical absence","preserve-changeset":"Approve: selected change-set commit","create-shelf":"Approve: new shelf","restore-shelf-file":"Approve: restore shelved file","retire-shelf":"Approve: incorporated shelf retirement","apply-patch":"Approve: standard Git patch","apply-portable":"Approve: portable patch","apply-exported":"Approve: last exported patch","create-archive":"Approve: preserve / extend archive","remove-archived":"Approve: verified archived file removal","restore-archived":"Approve: restore archived file","fetch-remote":"Approve: fetch exact remote branch","edit-ignore":"Approve: ignore file edit","stop-tracking":"Approve: stop tracking selected files","recover-revision":"Approve: new recovery branch","publish-revision":"Approve: push to bound Gitea target","publish-tag":"Approve: checkpoint publication","provision-remote":"Approve: private Gitea provisioning","create-release":"Approve: Gitea release"},"push-both":"Approve and push to both destinations","push-origin":"Approve and push to GitHub","push-gitea":"Approve and push to Gitea","commit-selected":"Approve and commit selected files","commit-precise":"Approve and commit selected edits","shelf-selected":"Approve and shelve selected files","archive-selected":"Approve and archive selected files"};
 const approveDefault="Approve and execute exact plan";
 const awaiting=u=>all(cond(R,"scope",u),cond(R,"status","REVIEWED"));
 const progressHere=u=>all(cond(P,"scope",u),cond(R,"status","NO PLAN"));
 const commitUnit=v=>v==="changes-preview"||v==="changes-advanced";
 const canPrepareCommit=all(unlocked,idle,cond(R,"status","NO PLAN"));
 const canPrepare=(v,n)=>UNIT[n.id]?(commitUnit(v)?canPrepareCommit:all(idle,any(cond(R,"status","NO PLAN"),awaiting(v)))):null;
 const bindings={binaries:[
 dsl.surface.form("binary-auto-update",{label:"Auto Update",fields:{autoUpdate:dsl.field.boolean()},defaults:{autoUpdate:true},resetControl:false,submitLabel:"Apply Auto Update",intent:byId["binary-auto-update"],acceptResult:{autoUpdate:{state:state["binary-state"],field:"autoUpdate",pick:"autoUpdate",whenIntent:byId["binary-status"]}}}),
 dsl.surface.action("binary-pull-latest",{intent:byId["binary-pull-latest"],label:"Pull Latest"}),
 dsl.surface.action("binary-status",{intent:byId["binary-status"],label:"Verify installed binaries"}),
 dsl.surface.text("binary-state",{value:state["binary-state"],label:"Official SEH and SLH revisions"}),
 dsl.surface.action("binary-history",{intent:byId["binary-history"],label:"Revision history"}),
 dsl.surface.collection("binary-history-list",{state:state["binary-history"],key:"id",fields:["title","status","detail"],label:"Verified cached releases"}),
 dsl.surface.form("binary-select",{label:"Select or roll back revision",fields:{revision:t},defaults:{revision:""},resetControl:false,submitLabel:"Select verified revision",intent:byId["binary-select"],enabledWhen:{state:state["binary-state"],path:"manual",equals:true}}),
 dsl.surface.action("binary-prepare",{intent:byId["binary-prepare"],label:"Publish Preparation (no build)",enabledWhen:{state:state["binary-state"],path:"preparationAvailable",equals:true}}),
 dsl.surface.action("binary-publish",{intent:byId["binary-publish"],label:"Review and publish official GitHub release",enabledWhen:{state:state["binary-state"],path:"publisherAvailable",equals:true}})
 ],context:[dsl.surface.action("load-projects",{intent:byId["load-projects"],label:"Refresh repositories"}),dsl.surface.action("more-projects",{intent:byId["more-projects"],label:"More repositories"}),dsl.surface.collection("repository-list",{state:state.projects,key:"id",fields:["title","status","detail"],select:choose.project,clearable:true,label:"Repositories",rowLayout:{identity:["title"],description:"detail",metadata:["status"],selectOnRow:true}}),dsl.surface.action("select-view",{intent:nav})],
 "repository-context":[dsl.surface.text("repository-context",{value:state.context}),dsl.surface.action("unlock-project",{intent:byId["unlock-project"],label:"Unlock repository",when:locked}),dsl.surface.action("lock-project",{intent:byId["lock-project"],label:"Lock repository",when:unlocked})],
 activity:[dsl.surface.text("activity-progress",{value:P,label:"Operation in progress",when:active}),dsl.surface.receipt("activity")]};
 const itemsByUnit={
  "overview": [
    {
      "kind": "action",
      "id": "overview-history",
      "label": "Refresh recent revisions",
      "inputs": {},
      "defaults": {}
    },
    {
      "kind": "collection",
      "id": "recent-history",
      "target": "overview-history",
      "label": "Recent revisions",
      "select": null
    },
    {
      "kind": "action",
      "id": "overview-operations",
      "label": "Refresh recent operations",
      "inputs": {},
      "defaults": {}
    }
  ],
  "overview-activity": [
    {
      "kind": "collection",
      "id": "recent-operations",
      "target": "overview-operations",
      "label": "Recent durable operations",
      "select": null
    },
    {
      "kind": "text",
      "id": "overview-help",
      "target": "overview-copy",
      "label": "Scope and workflow"
    }
  ],
  "changes": [
    {
      "kind": "action",
      "id": "load-changes",
      "label": "Refresh changed files",
      "inputs": {},
      "defaults": {}
    },
    {
      "kind": "action",
      "id": "more-changes",
      "label": "More changed files",
      "inputs": {},
      "defaults": {}
    },
    {
      "kind": "collection",
      "id": "working-changes",
      "target": "changes",
      "label": "Changed files",
      "select": "file"
    },
    {
      "kind": "action",
      "id": "toggle-file",
      "label": "Toggle highlighted file in commit selection",
      "inputs": {},
      "defaults": {}
    },
    {
      "kind": "action",
      "id": "clear-basket",
      "label": "Clear selected files",
      "inputs": {},
      "defaults": {}
    },
    {
      "kind": "collection",
      "id": "selected-files",
      "target": "basket",
      "label": "Files selected for commit",
      "select": null
    }
  ],
  "changes-preview": [
    {
      "kind": "action",
      "id": "preview-diff",
      "label": "Inspect highlighted file",
      "inputs": {},
      "defaults": {}
    },
    {
      "kind": "text",
      "id": "diff-preview",
      "target": "diff",
      "label": "Highlighted file diff"
    },
    {
      "kind": "form",
      "id": "preserve-selected",
      "label": "Review commit",
      "inputs": {
        "message": "text",
        "source": [
          "worktree",
          "index"
        ]
      },
      "defaults": {
        "message": "",
        "source": "worktree"
      }
    }
  ],
  "changes-advanced": [
    {
      "kind": "form",
      "id": "preserve-precise",
      "label": "Review selected lines / edit blocks",
      "inputs": {
        "message": "text",
        "choices": "text"
      },
      "defaults": {
        "message": "",
        "choices": "[{\"edit\":0}]"
      }
    },
    {
      "kind": "form",
      "id": "shelf-selected",
      "label": "Review shelf selected files",
      "inputs": {
        "name": "text",
        "message": "text",
        "source": [
          "worktree",
          "index"
        ]
      },
      "defaults": {
        "name": "",
        "message": "",
        "source": "worktree"
      }
    },
    {
      "kind": "form",
      "id": "archive-selected",
      "label": "Review archive selected files",
      "inputs": {
        "name": "text",
        "message": "text",
        "source": [
          "worktree",
          "index"
        ]
      },
      "defaults": {
        "name": "",
        "message": "",
        "source": "worktree"
      }
    }
  ],
  "history": [
    {
      "kind": "form",
      "id": "load-history",
      "label": "Find revisions",
      "inputs": {
        "path": "text",
        "search": "text"
      },
      "defaults": {
        "path": "",
        "search": ""
      }
    },
    {
      "kind": "action",
      "id": "more-history",
      "label": "Older revisions",
      "inputs": {},
      "defaults": {}
    },
    {
      "kind": "collection",
      "id": "history-list",
      "target": "history",
      "label": "Revision history",
      "select": "revision"
    },
    {
      "kind": "action",
      "id": "inspect-revision",
      "label": "Inspect selected revision",
      "inputs": {},
      "defaults": {}
    },
    {
      "kind": "text",
      "id": "revision-evidence",
      "target": "revision-detail",
      "label": "Revision evidence"
    }
  ],
  "history-compare": [
    {
      "kind": "form",
      "id": "compare-revisions",
      "label": "Compare revisions",
      "inputs": {
        "before": "text",
        "after": "text"
      },
      "defaults": {}
    },
    {
      "kind": "text",
      "id": "comparison-result",
      "target": "comparison",
      "label": "Changed paths"
    },
    {
      "kind": "form",
      "id": "compare-file",
      "label": "Compare one file",
      "inputs": {
        "before": "text",
        "after": "text",
        "path": "text"
      },
      "defaults": {}
    },
    {
      "kind": "text",
      "id": "file-comparison-result",
      "target": "file-comparison",
      "label": "Text diff or binary metadata"
    }
  ],
  "history-content": [
    {
      "kind": "form",
      "id": "read-content",
      "label": "Open historical content (bounded chunk)",
      "inputs": {
        "path": "text",
        "offset": "text"
      },
      "defaults": {
        "path": "",
        "offset": "0"
      }
    },
    {
      "kind": "text",
      "id": "historical-content-result",
      "target": "historical-content",
      "label": "Historical content / encoding"
    },
    {
      "kind": "form",
      "id": "restore-file",
      "label": "Review restore selected historical file",
      "inputs": {
        "path": "text",
        "historical_path": "text"
      },
      "defaults": {
        "path": "",
        "historical_path": ""
      }
    },
    {
      "kind": "form",
      "id": "reverse-revision",
      "label": "Review compensating revision",
      "inputs": {
        "paths": "text",
        "message": "text"
      },
      "defaults": {}
    },
    {
      "kind": "form",
      "id": "checkpoint",
      "label": "Review local checkpoint",
      "inputs": {
        "name": "text"
      },
      "defaults": {}
    }
  ],
  "branches": [
    {
      "kind": "action",
      "id": "load-branches",
      "label": "Refresh branches",
      "inputs": {},
      "defaults": {}
    },
    {
      "kind": "collection",
      "id": "branch-list",
      "target": "branches",
      "label": "Local branches",
      "select": "branch"
    },
    {
      "kind": "form",
      "id": "create-branch",
      "label": "Review new branch",
      "inputs": {
        "name": "text",
        "revision": "text"
      },
      "defaults": {}
    },
    {
      "kind": "form",
      "id": "rename-branch",
      "label": "Review branch rename",
      "inputs": {
        "new_name": "text"
      },
      "defaults": {}
    },
    {
      "kind": "action",
      "id": "switch-branch",
      "label": "Review clean branch switch",
      "inputs": {},
      "defaults": {}
    },
    {
      "kind": "action",
      "id": "retire-branch",
      "label": "Review merged branch retirement",
      "inputs": {},
      "defaults": {}
    }
  ],
  "integrate": [
    {
      "kind": "form",
      "id": "integrate-revision",
      "label": "Review revision integration",
      "inputs": {
        "revision": "text",
        "message": "text"
      },
      "defaults": {}
    },
    {
      "kind": "form",
      "id": "integrate-branch",
      "label": "Review branch integration",
      "inputs": {
        "revision": "text",
        "message": "text"
      },
      "defaults": {}
    },
    {
      "kind": "form",
      "id": "materialize-file",
      "label": "Review materialize exact historical file",
      "inputs": {
        "revision": "text",
        "path": "text",
        "expected_sha256": "text"
      },
      "defaults": {}
    },
    {
      "kind": "form",
      "id": "materialize-absence",
      "label": "Review materialize historical absence",
      "inputs": {
        "revision": "text",
        "path": "text",
        "expected_sha256": "text"
      },
      "defaults": {}
    },
    {
      "kind": "text",
      "id": "integration-note",
      "target": "integration-copy",
      "label": "Integration behavior"
    }
  ],
  "change-sets": [
    {
      "kind": "action",
      "id": "load-changesets",
      "label": "Refresh named change sets",
      "inputs": {},
      "defaults": {}
    },
    {
      "kind": "collection",
      "id": "changeset-list",
      "target": "changesets",
      "label": "Persistent change sets",
      "select": "changeset"
    },
    {
      "kind": "form",
      "id": "create-changeset",
      "label": "Create named selection",
      "inputs": {
        "name": "text",
        "paths": "text"
      },
      "defaults": {}
    },
    {
      "kind": "form",
      "id": "update-changeset",
      "label": "Update selected change set",
      "inputs": {
        "name": "text",
        "paths": "text"
      },
      "defaults": {}
    },
    {
      "kind": "action",
      "id": "close-changeset",
      "label": "Close selected change set",
      "inputs": {},
      "defaults": {}
    },
    {
      "kind": "form",
      "id": "preserve-changeset",
      "label": "Review selected change-set commit",
      "inputs": {
        "source": [
          "worktree",
          "index"
        ],
        "message": "text"
      },
      "defaults": {
        "source": "worktree",
        "message": ""
      }
    }
  ],
  "shelves": [
    {
      "kind": "action",
      "id": "load-shelves",
      "label": "Refresh shelves",
      "inputs": {},
      "defaults": {}
    },
    {
      "kind": "collection",
      "id": "shelf-list",
      "target": "shelves",
      "label": "Named shelves",
      "select": "shelf"
    },
    {
      "kind": "form",
      "id": "create-shelf",
      "label": "Review new shelf",
      "inputs": {
        "name": "text",
        "paths": "text",
        "source": [
          "worktree",
          "index"
        ],
        "message": "text"
      },
      "defaults": {
        "name": "",
        "paths": "",
        "source": "worktree",
        "message": ""
      }
    },
    {
      "kind": "form",
      "id": "restore-shelf-file",
      "label": "Review restore shelved file",
      "inputs": {
        "path": "text"
      },
      "defaults": {}
    },
    {
      "kind": "action",
      "id": "retire-shelf",
      "label": "Review incorporated shelf retirement",
      "inputs": {},
      "defaults": {}
    }
  ],
  "patches": [
    {
      "kind": "form",
      "id": "export-patch",
      "label": "Generate patch",
      "inputs": {
        "before": "text",
        "after": "text",
        "paths": "text",
        "format": [
          "git",
          "portable"
        ]
      },
      "defaults": {
        "before": "",
        "after": "",
        "paths": "",
        "format": "git"
      }
    },
    {
      "kind": "text",
      "id": "patch-output",
      "target": "patch-result",
      "label": "Exported patch (encoded exact payload)"
    },
    {
      "kind": "form",
      "id": "apply-patch",
      "label": "Review standard Git patch",
      "inputs": {
        "data": "text",
        "paths": "text",
        "reverse": [
          "false",
          "true"
        ],
        "message": "text"
      },
      "defaults": {
        "data": "",
        "paths": "",
        "reverse": "false",
        "message": ""
      }
    },
    {
      "kind": "form",
      "id": "apply-portable",
      "label": "Review portable patch",
      "inputs": {
        "patch": "text",
        "message": "text"
      },
      "defaults": {}
    },
    {
      "kind": "form",
      "id": "apply-exported",
      "label": "Review last exported patch",
      "inputs": {
        "message": "text",
        "reverse": [
          "false",
          "true"
        ]
      },
      "defaults": {
        "message": "",
        "reverse": "false"
      }
    }
  ],
  "archives": [
    {
      "kind": "action",
      "id": "load-archives",
      "label": "Refresh archive branches",
      "inputs": {},
      "defaults": {}
    },
    {
      "kind": "collection",
      "id": "archive-list",
      "target": "archives",
      "label": "Archive branches",
      "select": "archive"
    },
    {
      "kind": "form",
      "id": "create-archive",
      "label": "Review preserve / extend archive",
      "inputs": {
        "name": "text",
        "paths": "text",
        "source": [
          "worktree",
          "index"
        ],
        "message": "text"
      },
      "defaults": {
        "name": "",
        "paths": "",
        "source": "worktree",
        "message": ""
      }
    },
    {
      "kind": "form",
      "id": "remove-archived",
      "label": "Review verified archived file removal",
      "inputs": {
        "path": "text",
        "expected_sha256": "text"
      },
      "defaults": {}
    },
    {
      "kind": "form",
      "id": "restore-archived",
      "label": "Review restore archived file",
      "inputs": {
        "path": "text"
      },
      "defaults": {}
    }
  ],
  "remote": [
    {
      "kind": "action",
      "id": "discover-remotes",
      "label": "Discover configured Git remotes",
      "inputs": {},
      "defaults": {}
    },
    {
      "kind": "text",
      "id": "configured-remotes-info",
      "target": "configured-remotes",
      "label": "Configured Git destinations"
    },
    {
      "kind": "action",
      "id": "origin-preflight",
      "label": "Test GitHub origin access (no push)",
      "inputs": {},
      "defaults": {}
    },
    {
      "kind": "text",
      "id": "origin-preflight-info",
      "target": "origin-preflight-result",
      "label": "GitHub authentication preflight"
    },
    {
      "kind": "action",
      "id": "gitea-preflight",
      "label": "Test configured local Gitea access (no push)",
      "inputs": {},
      "defaults": {}
    },
    {
      "kind": "text",
      "id": "gitea-preflight-info",
      "target": "gitea-preflight-result",
      "label": "Local Gitea authentication preflight"
    },
    {
      "kind": "action",
      "id": "load-binding",
      "label": "Refresh remote binding",
      "inputs": {},
      "defaults": {}
    },
    {
      "kind": "text",
      "id": "binding-info",
      "target": "binding",
      "label": "Configured targets and binding"
    },
    {
      "kind": "form",
      "id": "bind-target",
      "label": "Bind approved target alias",
      "inputs": {
        "target": "text"
      },
      "defaults": {}
    },
    {
      "kind": "form",
      "id": "remote-status",
      "label": "Observe divergence",
      "inputs": {
        "branch": "text"
      },
      "defaults": {
        "branch": "main"
      }
    },
    {
      "kind": "text",
      "id": "remote-status-info",
      "target": "remote-status",
      "label": "Remote observation"
    },
    {
      "kind": "form",
      "id": "fetch-remote",
      "label": "Review fetch exact remote branch",
      "inputs": {
        "branch": "text"
      },
      "defaults": {
        "branch": "main"
      }
    }
  ],
  "remote-publish": [
    {
      "kind": "action",
      "id": "publish-origin",
      "label": "Review push to GitHub",
      "inputs": {},
      "defaults": {}
    },
    {
      "kind": "action",
      "id": "publish-local-gitea",
      "label": "Review push to Gitea",
      "inputs": {},
      "defaults": {}
    },
    {
      "kind": "action",
      "id": "publish-all",
      "label": "Review Push All",
      "inputs": {},
      "defaults": {}
    }
  ],
  "remote-host": [
    {
      "kind": "action",
      "id": "gitea-health",
      "label": "Inspect existing Gitea health",
      "inputs": {},
      "defaults": {}
    },
    {
      "kind": "text",
      "id": "gitea-health-result",
      "target": "gitea-health",
      "label": "Incumbent service"
    },
    {
      "kind": "form",
      "id": "remote-inventory",
      "label": "Inspect remote inventory",
      "inputs": {
        "kind": [
          "branches",
          "tags",
          "releases",
          "push_mirrors",
          "branch_protections",
          "hooks"
        ],
        "page": "text"
      },
      "defaults": {
        "kind": "branches",
        "page": "1"
      }
    },
    {
      "kind": "text",
      "id": "remote-inventory-result",
      "target": "remote-inventory",
      "label": "Remote inventory"
    }
  ],
  "groups": [
    {
      "kind": "action",
      "id": "load-groups",
      "label": "Refresh revision groups",
      "inputs": {},
      "defaults": {}
    },
    {
      "kind": "collection",
      "id": "group-list",
      "target": "groups",
      "label": "Document and spreadsheet groups",
      "select": "group"
    },
    {
      "kind": "action",
      "id": "group-detail",
      "label": "Refresh selected group",
      "inputs": {},
      "defaults": {}
    },
    {
      "kind": "text",
      "id": "group-info",
      "target": "group-detail",
      "label": "Group policy and pending saves"
    },
    {
      "kind": "action",
      "id": "load-members",
      "label": "Refresh members",
      "inputs": {},
      "defaults": {}
    },
    {
      "kind": "collection",
      "id": "group-members",
      "target": "members",
      "label": "Saved editor files",
      "select": "member"
    },
    {
      "kind": "form",
      "id": "create-group",
      "label": "Create group in selected dedicated repository",
      "inputs": {
        "name": "text",
        "kind": [
          "document",
          "spreadsheet"
        ],
        "source": "text",
        "path": "text"
      },
      "defaults": {
        "name": "",
        "kind": "document",
        "source": "",
        "path": ""
      }
    },
    {
      "kind": "form",
      "id": "add-member",
      "label": "Add member",
      "inputs": {
        "kind": [
          "document",
          "spreadsheet"
        ],
        "source": "text",
        "path": "text"
      },
      "defaults": {
        "kind": "document",
        "source": "",
        "path": ""
      }
    },
    {
      "kind": "form",
      "id": "rename-group",
      "label": "Rename selected group",
      "inputs": {
        "name": "text"
      },
      "defaults": {}
    }
  ],
  "groups-policy": [
    {
      "kind": "form",
      "id": "group-policy",
      "label": "Save explicit group policy",
      "inputs": {
        "commit": [
          "manual",
          "on_save",
          "debounced",
          "interval"
        ],
        "quiet_seconds": "text",
        "max_delay_seconds": "text",
        "publication": [
          "manual",
          "after_commit"
        ],
        "branch": "text"
      },
      "defaults": {
        "commit": "manual",
        "quiet_seconds": "0",
        "max_delay_seconds": "0",
        "publication": "manual",
        "branch": "main"
      }
    },
    {
      "kind": "action",
      "id": "pause-group",
      "label": "Pause selected group",
      "inputs": {},
      "defaults": {}
    },
    {
      "kind": "action",
      "id": "resume-group",
      "label": "Resume selected group",
      "inputs": {},
      "defaults": {}
    },
    {
      "kind": "action",
      "id": "group-checkpoint",
      "label": "Queue manual checkpoint",
      "inputs": {},
      "defaults": {}
    },
    {
      "kind": "action",
      "id": "archive-group",
      "label": "Archive selected group",
      "inputs": {},
      "defaults": {}
    },
    {
      "kind": "action",
      "id": "group-scheduler",
      "label": "Inspect scheduler status",
      "inputs": {},
      "defaults": {}
    },
    {
      "kind": "text",
      "id": "scheduler-info",
      "target": "scheduler",
      "label": "Scheduler configuration"
    }
  ],
  "groups-history": [
    {
      "kind": "action",
      "id": "group-history",
      "label": "Read selected member history",
      "inputs": {},
      "defaults": {}
    },
    {
      "kind": "collection",
      "id": "group-history-list",
      "target": "group-history",
      "label": "Member-specific revisions",
      "select": "group-revision"
    },
    {
      "kind": "form",
      "id": "group-content",
      "label": "Read historical member / restore preparation",
      "inputs": {
        "offset": "text"
      },
      "defaults": {
        "offset": "0"
      }
    },
    {
      "kind": "text",
      "id": "group-content-info",
      "target": "group-content",
      "label": "Read-only restore contract"
    }
  ],
  "groups-jobs": [
    {
      "kind": "action",
      "id": "group-jobs",
      "label": "Refresh durable group jobs",
      "inputs": {},
      "defaults": {}
    },
    {
      "kind": "collection",
      "id": "group-jobs-list",
      "target": "group-jobs",
      "label": "Group jobs",
      "select": "job"
    },
    {
      "kind": "action",
      "id": "retry-job",
      "label": "Retry selected group job",
      "inputs": {},
      "defaults": {}
    },
    {
      "kind": "action",
      "id": "finish-local-job",
      "label": "Finish selected job locally only",
      "inputs": {},
      "defaults": {}
    }
  ],
  "operations": [
    {
      "kind": "action",
      "id": "load-operations",
      "label": "Refresh durable operations",
      "inputs": {},
      "defaults": {}
    },
    {
      "kind": "action",
      "id": "more-operations",
      "label": "Older operations",
      "inputs": {},
      "defaults": {}
    },
    {
      "kind": "collection",
      "id": "operation-list",
      "target": "operations",
      "label": "Operation queue / durable receipts",
      "select": "operation"
    }
  ],
  "operations-detail": [
    {
      "kind": "action",
      "id": "inspect-operation",
      "label": "Inspect selected operation and events",
      "inputs": {},
      "defaults": {}
    },
    {
      "kind": "text",
      "id": "operation-info",
      "target": "operation-detail",
      "label": "Operation evidence and failure details"
    },
    {
      "kind": "action",
      "id": "cancel-operation",
      "label": "Cancel before publication boundary",
      "inputs": {},
      "defaults": {}
    },
    {
      "kind": "action",
      "id": "reconcile-operation",
      "label": "Reconcile original operation",
      "inputs": {},
      "defaults": {}
    }
  ],
  "repositories": [
    {
      "kind": "form",
      "id": "register-project",
      "label": "Register repository or directory",
      "inputs": {
        "path": "text",
        "name": "text"
      },
      "defaults": {}
    },
    {
      "kind": "action",
      "id": "initialize-project",
      "label": "Initialize selected empty directory",
      "inputs": {},
      "defaults": {}
    },
    {
      "kind": "action",
      "id": "archive-project",
      "label": "Archive selected project",
      "inputs": {},
      "defaults": {}
    },
    {
      "kind": "action",
      "id": "restore-project",
      "label": "Restore selected project registry entry",
      "inputs": {},
      "defaults": {}
    },
    {
      "kind": "action",
      "id": "read-identity",
      "label": "Inspect local Git identity",
      "inputs": {},
      "defaults": {}
    },
    {
      "kind": "text",
      "id": "identity-info",
      "target": "identity",
      "label": "Repository-local identity"
    },
    {
      "kind": "form",
      "id": "set-identity",
      "label": "Set repository-local identity",
      "inputs": {
        "field": [
          "user.name",
          "user.email"
        ],
        "value": "text"
      },
      "defaults": {
        "field": "user.name",
        "value": ""
      }
    }
  ],
  "exclusions": [
    {
      "kind": "form",
      "id": "inspect-exclusions",
      "label": "Inspect paths against ignore rules",
      "inputs": {
        "paths": "text"
      },
      "defaults": {}
    },
    {
      "kind": "text",
      "id": "exclusion-result",
      "target": "exclusion-info",
      "label": "Ignore decisions"
    },
    {
      "kind": "form",
      "id": "read-ignore",
      "label": "Read exact ignore rules",
      "inputs": {
        "path": "text"
      },
      "defaults": {
        "path": ".gitignore"
      }
    },
    {
      "kind": "text",
      "id": "ignore-result",
      "target": "ignore-info",
      "label": "Ordered ignore rules"
    },
    {
      "kind": "form",
      "id": "edit-ignore",
      "label": "Review ignore file edit",
      "inputs": {
        "path": "text",
        "lines": "text",
        "newline": [
          "lf",
          "crlf"
        ],
        "terminal_newline": [
          "true",
          "false"
        ]
      },
      "defaults": {
        "path": ".gitignore",
        "lines": "",
        "newline": "lf",
        "terminal_newline": "true"
      }
    },
    {
      "kind": "form",
      "id": "stop-tracking",
      "label": "Review stop tracking selected files",
      "inputs": {
        "paths": "text",
        "message": "text"
      },
      "defaults": {}
    }
  ],
  "recovery": [
    {
      "kind": "action",
      "id": "load-recovery",
      "label": "Read recent reflog evidence",
      "inputs": {},
      "defaults": {}
    },
    {
      "kind": "collection",
      "id": "reflog-list",
      "target": "recovery",
      "label": "Recovery candidates",
      "select": "lost"
    },
    {
      "kind": "form",
      "id": "recover-revision",
      "label": "Review new recovery branch",
      "inputs": {
        "name": "text"
      },
      "defaults": {}
    }
  ],
  "remote-advanced": [
    {
      "kind": "form",
      "id": "publish-revision",
      "label": "Review push to bound Gitea target",
      "inputs": {
        "branch": "text",
        "revision": "text"
      },
      "defaults": {
        "branch": "main",
        "revision": ""
      }
    },
    {
      "kind": "form",
      "id": "publish-tag",
      "label": "Review checkpoint publication",
      "inputs": {
        "tag": "text",
        "revision": "text"
      },
      "defaults": {}
    },
    {
      "kind": "action",
      "id": "provision-remote",
      "label": "Review private Gitea provisioning",
      "inputs": {},
      "defaults": {}
    },
    {
      "kind": "form",
      "id": "create-release",
      "label": "Review Gitea release",
      "inputs": {
        "tag": "text",
        "revision": "text",
        "title": "text",
        "draft": [
          "true",
          "false"
        ]
      },
      "defaults": {
        "tag": "",
        "revision": "",
        "title": "",
        "draft": "true"
      }
    }
  ]
};
 for(const [v,items] of Object.entries(itemsByUnit))bindings[v]=items.map(n=>{
 if(n.kind==="text")return dsl.surface.text(n.id,{value:state[n.target],label:n.label});
 if(n.kind==="collection")return dsl.surface.collection(n.id,{state:state[n.target],key:"id",fields:["title","status","detail"],...(n.select?{select:choose[n.select],clearable:true,rowLayout:{identity:["title"],description:"detail",metadata:["status"],selectOnRow:true}}:{}),label:n.label});
 if(n.kind==="form")return dsl.surface.form(n.id,{label:n.label,fields:schema(n.inputs),defaults:Object.fromEntries(Object.entries(n.inputs).map(([k,v])=>[k,n.defaults[k]??(Array.isArray(v)?v[0]:"")])),resetControl:false,submitLabel:n.label,intent:byId[n.id],...(canPrepare(v,n)?{enabledWhen:canPrepare(v,n)}:{}),...(n.id==="preserve-selected"?{placeholders:{message:"Describe the selected changes"}}:{})});
 return dsl.surface.action(n.id,{intent:byId[n.id],label:n.label,...(v==="remote-publish"?{when:all(unlocked,canPrepare(v,n))}:canPrepare(v,n)?{enabledWhen:canPrepare(v,n)}:{})});});
 // Every existing plan producer must retain an accessible approval surface.
 // Publication is the first fully redesigned unit; other forms keep their existing ordering.
 for(const u of new Set(Object.values(UNIT))){
   bindings[u]=[dsl.surface.action(u+"-unlock",{intent:byId["unlock-project"],label:"Unlock repository to continue",when:locked}),...bindings[u],
    dsl.surface.text(u+"-review",{value:R,label:u==="changes-preview"?"Review commit":u==="changes-advanced"?"Review selected work":"Review operation",when:awaiting(u)}),
    dsl.surface.action(u+"-approve",{intent:byId["approve-plan"],label:approveDefault,labelByState:{state:R,path:"effect",labels:Object.fromEntries(Object.entries(approveLabels).filter(([key])=>UNIT[key]===u||(["remote-publish","changes-preview","changes-advanced"].includes(u)&&["push-both","push-origin","push-gitea","commit-selected","commit-precise","shelf-selected","archive-selected"].includes(key)))),fallback:approveDefault},when:all(awaiting(u),idle)}),
    dsl.surface.action(u+"-discard",{intent:byId["discard-plan"],label:"Discard plan",when:awaiting(u)}),
    dsl.surface.text(u+"-submission",{value:R,label:"Operation submitted",when:all(cond(R,"scope",u),cond(R,"status","SUBMITTED"))}),
    dsl.surface.text(u+"-run",{value:P,label:u==="changes-preview"?"Commit result":u==="remote-publish"?"Publication status":"Operation result",when:progressHere(u)})];
 }
 for(const u of new Set(Object.values(DIRECT)))bindings[u].push(dsl.surface.text(u+"-direct-result",{value:state.result,label:"Last action",when:cond(state.result,"scope",u)}));
 bindings["operations-detail"].push(dsl.surface.text("operations-progress",{value:P,label:"Latest operation",when:any(...PHASES.filter(p=>p!=="none").map(p=>cond(P,"phase",p)))}));
 const surface=dsl.surface.bindHtml("application",{bindings});return {states:allStates,capabilities:[reader,writer],intents,surfaces:[surface]};
});
