"use strict";
const mcel=require("@mcel/app");
module.exports=mcel.defineApp({id:"web-studio",title:"Web Studio"},dsl=>{
  const t=dsl.field.text(), b=dsl.field.boolean(), file=t.oneOf(["html","css","js","builder","runtime_js"]);
  const rows=dsl.field.list(dsl.field.record({id:t,name:t,kind:t}),{key:"id"});
  const snapshot=dsl.field.record({site:t,revision:t,file:t,body:t,editable:b,designOpen:b,status:t});
  const sites=dsl.state.derived("sites",rows), selected=dsl.state.rendererLocal("site",t,{initial:""});
  const source=dsl.state.derived("source",snapshot), activity=dsl.state.derived("activity",t);
  const choose=dsl.intent.selectFromCollection("choose-site",sites,selected);
  const reader=dsl.capability.external("project-reader",{risk:"external-read",description:"Observe saved website inventory and exact source revision"});
  const writer=dsl.capability.external("project-writer",{risk:"consequential",description:"Explicit project create, revision-checked save and archive"});
  function op(id,cap,inputs,args,result,type,risk){
    cap.operation(id,id.replace(/-([a-z])/g,(_,c)=>c.toUpperCase()),{inputs:{...inputs,...Object.fromEntries(Object.keys(args).map(k=>[k,t]))},result:type,risk});
    return dsl.intent.capabilityRequest(id,cap,{operation:id,inputs,arguments:args,resultTo:result,...(risk==="consequential"?{confirmationRequired:id==="create-site"}:{})});
  }
  const mode=t.oneOf(["draft","saved"]), device=t.oneOf(["desktop","tablet","mobile"]);
  const previewOpen=op("open-preview",reader,{mode,device},{site:selected},activity,t,"external-read");
  const previewResize=op("resize-preview",reader,{device},{site:selected},activity,t,"external-read");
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
  const surface=dsl.surface.bindHtml("application",{bindings:{
    projects:[dsl.surface.action("list-sites",{intent:list,label:"Refresh websites"}),dsl.surface.collection("site-list",{state:sites,key:"id",fields:["name","id","kind"],select:choose,clearable:true,label:"Saved websites",rowLayout:{identity:["name"],description:"id",metadata:["kind"],selectOnRow:true}})],
    source:[dsl.surface.action("open-design",{intent:design,label:"Open visual design",enabledWhen:{state:source,path:"designOpen",equals:false}}),dsl.surface.action("stage-design",{intent:stageDesign,label:"Stage visual changes and return to source",enabledWhen:{state:source,path:"designOpen",equals:true}}),dsl.surface.action("open-site",{intent:open,label:"Reload selected website"}),dsl.surface.form("open-file",{label:"Source file",fields:{file},defaults:{file:"html"},intent:openFile,submitLabel:"Open file",resetControl:false,when:{state:source,path:"designOpen",equals:false}}),dsl.surface.text("source-context",{value:selected,label:"Selected website"}),dsl.surface.form("save-file",{label:"Source draft",fields:{body:t},defaults:{body:""},resetControl:false,intent:save,submitLabel:"Save project draft",when:{state:source,path:"designOpen",equals:false},acceptResult:{body:{state:source,field:"body",pick:"body"}},enabledWhen:{state:source,path:"editable",equals:true}}),dsl.surface.action("discard-draft",{intent:discard,label:"Discard draft and reload"})],
    preview:[dsl.surface.form("open-preview",{label:"Open or refresh preview",fields:{mode,device},defaults:{mode:"draft",device:"desktop"},intent:previewOpen,submitLabel:"Open or refresh preview",resetControl:false}),dsl.surface.form("resize-preview",{label:"Preview device",fields:{device},defaults:{device:"desktop"},intent:previewResize,submitLabel:"Resize preview",resetControl:false}),dsl.surface.action("close-preview",{intent:previewClose,label:"Close preview"})],
    management:[dsl.surface.form("create-site",{label:"Create website",fields:{id:t,name:t},defaults:{id:"",name:""},intent:create,submitLabel:"Create website"}),dsl.surface.action("archive-site",{intent:archive,label:"Archive selected website"})],
    activity:[dsl.surface.text("project-activity",{value:activity,label:"Project operation result"}),dsl.surface.receipt("activity")]
  }});
  return {states:[sites,selected,source,activity],capabilities:[reader,writer],intents:[list,choose,open,openFile,design,stageDesign,discard,create,save,archive,previewOpen,previewResize,previewClose],surfaces:[surface]};
});
