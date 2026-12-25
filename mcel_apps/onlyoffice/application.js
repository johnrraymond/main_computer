"use strict";
const mcel=require('@mcel/app');
module.exports=mcel.defineApp({id:'onlyoffice',title:'ONLYOFFICE'},dsl=>{
  const text=dsl.field.text();
  const rows=dsl.field.list(dsl.field.record({path:text,size:text}),{key:'path'});
  const files=dsl.state.derived('workbooks',rows);
  const selected=dsl.state.rendererLocal('selected-workbook',text,{initial:''});
  const active=dsl.state.derived('active-workbook',text,{initial:'No workbook open'});
  const status=dsl.state.derived('server-status',text,{initial:'Checking Document Server'});
  const result=dsl.state.derived('operation-result',text,{initial:'Ready'});
  const read=dsl.capability.external('workbook-reader',{risk:'external-read',description:'Authenticated workbook inventory, status and isolated editor configuration'});
  read.operation('list','listWorkbooks',{result:rows});
  read.operation('status','serverStatus',{result:text});
  read.operation('open','openWorkbook',{inputs:{path:text},result:text});
  read.operation('reload','reloadWorkbook',{result:text});
  const write=dsl.capability.external('workbook-writer',{risk:'source-write',description:'Explicit workbook creation, upload and force-save'});
  write.operation('create','createWorkbook',{inputs:{name:text},result:rows});
  write.operation('upload','uploadWorkbook',{result:rows});
  write.operation('save','forceSave',{result:text});
  const comment=dsl.capability.external('workbook-comment',{risk:'consequential',description:'Attach code as a comment, never execute it in Main Computer'});
  const language=text.oneOf(['javascript','python','basic']);
  comment.operation('attach','attachComment',{inputs:{language,code:text},result:text});
  const liveResult=dsl.state.derived('workbook-capability-result',text,{initial:''});
  const liveRead=dsl.capability.external('workbook-live-reader',{risk:'external-read',description:'Bounded live workbook selection, range and snapshot reads'});
  const readOperation=text.oneOf(['getSelection','getWorksheets','getCell','getRange','getWorkbookSnapshot']);
  liveRead.operation('read','readWorkbook',{inputs:{operation:readOperation,query:text},result:text});
  const liveWrite=dsl.capability.external('workbook-live-writer',{risk:'consequential',description:'Explicit approved and conflict-checked writes to admitted live workbook'});
  liveWrite.operation('apply','applyWorkbookWrites',{inputs:{request:text},result:text});
  const liveReadIntent=dsl.intent.capabilityRequest('read-workbook',liveRead,{operation:'read',inputs:{operation:readOperation,query:text},resultTo:liveResult});
  const liveWriteIntent=dsl.intent.capabilityRequest('apply-workbook-writes',liveWrite,{operation:'apply',inputs:{request:text},resultTo:liveResult});
  const programResult=dsl.state.derived('program-result',text,{initial:''});
  const programRead=dsl.capability.external('program-reader',{risk:'external-read',description:'Read native code definitions for the admitted workbook'});
  programRead.operation('read','readProgram',{result:text});
  const programWrite=dsl.capability.external('program-writer',{risk:'source-write',description:'Save code definitions and linked thread with optimistic revision checks'});
  programWrite.operation('save','saveProgram',{inputs:{request:text},result:text});
  write.operation('import-file','importFile',{inputs:{root:text,path:text},result:rows});
  const importFile=dsl.intent.capabilityRequest('import-file',write,{operation:'import-file',inputs:{root:text,path:text},resultTo:files,confirmationRequired:false});
  read.operation('import-chat','importChatVariables',{inputs:{blob:text},result:rows});
  const readProgram=dsl.intent.capabilityRequest('read-program',programRead,{operation:'read',resultTo:programResult});
  const saveProgram=dsl.intent.capabilityRequest('save-program',programWrite,{operation:'save',inputs:{request:text},resultTo:programResult,confirmationRequired:false});
  const importChat=dsl.intent.capabilityRequest('import-chat-variables',read,{operation:'import-chat',inputs:{blob:text},resultTo:files,confirmationRequired:false});
  const refresh=dsl.intent.capabilityRequest('refresh-workbooks',read,{operation:'list',resultTo:files});
  const probe=dsl.intent.capabilityRequest('refresh-server-status',read,{operation:'status',resultTo:status});
  const choose=dsl.intent.selectFromCollection('select-workbook',files,selected);
  const open=dsl.intent.capabilityRequest('open-workbook',read,{operation:'open',arguments:{path:selected},resultTo:active});
  const reload=dsl.intent.capabilityRequest('reload-editor',read,{operation:'reload',resultTo:active});
  const create=dsl.intent.capabilityRequest('create-workbook',write,{operation:'create',inputs:{name:text},resultTo:files,confirmationRequired:false});
  const upload=dsl.intent.capabilityRequest('upload-workbook',write,{operation:'upload',resultTo:files,confirmationRequired:false});
  const save=dsl.intent.capabilityRequest('save-now',write,{operation:'save',resultTo:result,confirmationRequired:false});
  const attach=dsl.intent.capabilityRequest('attach-code',comment,{operation:'attach',inputs:{language,code:text},resultTo:result,confirmationRequired:false});
  const revisionStatus=dsl.state.derived('revision-status',text,{initial:'Open a saved file and inspect revision history.'});
  const revisionReader=dsl.capability.external('editor-revision-reader',{risk:'external-read',description:'Group membership and saved history of the active editor file'});
  revisionReader.operation('history','editorRevisionHistory',{result:text});
  const revisionWriter=dsl.capability.external('editor-revision-writer',{risk:'consequential',description:'Explicit group checkpoint and non-overwriting historical copy'});
  revisionWriter.operation('checkpoint','editorRevisionCheckpoint',{result:text});
  revisionWriter.operation('copy','editorRevisionCopy',{inputs:{revision:text},result:text});
  const revisionHistory=dsl.intent.capabilityRequest('editor-revision-history',revisionReader,{operation:'history',resultTo:revisionStatus});
  const revisionCheckpoint=dsl.intent.capabilityRequest('editor-revision-checkpoint',revisionWriter,{operation:'checkpoint',resultTo:revisionStatus,confirmationRequired:true});
  const revisionCopy=dsl.intent.capabilityRequest('editor-revision-copy',revisionWriter,{operation:'copy',inputs:{revision:text},resultTo:revisionStatus,confirmationRequired:true});
  const surface=dsl.surface.bindHtml('workspace',{bindings:{
    "revision-history":[dsl.surface.action("editor-revision-history",{intent:revisionHistory,label:"Inspect saved revision history"}),dsl.surface.action("editor-revision-checkpoint",{intent:revisionCheckpoint,label:"Queue saved group checkpoint"}),dsl.surface.form("editor-revision-copy",{fields:{revision:text},defaults:{revision:""},intent:revisionCopy,submitLabel:"Restore revision as new copy"}),dsl.surface.text("revision-status",{value:revisionStatus,label:"Saved revision evidence"})],
    header:[],
    library:[dsl.surface.action('refresh-workbooks',{intent:refresh,label:'Refresh'}),dsl.surface.action('refresh-server-status',{intent:probe,label:'Server status'}),dsl.surface.form('import-file',{fields:{root:text,path:text},defaults:{root:'',path:''},intent:importFile,submitLabel:'Import file'}),dsl.surface.form('import-chat-variables',{fields:{blob:text},defaults:{blob:''},intent:importChat,submitLabel:'Import chat variables'}),dsl.surface.collection('workbooks',{key:'path',fields:['path','size'],state:files,select:choose,clearable:false,label:'XLSX workbooks'}),dsl.surface.form('new-workbook',{fields:{name:text},defaults:{name:''},placeholders:{name:'Automatic workbook name'},resetControl:false,intent:create,submitLabel:'New XLSX'})],
    editor:[],
    advanced:[dsl.surface.form('selected-cell-code',{fields:{language,code:text},defaults:{language:'javascript',code:''},intent:attach,submitLabel:'Attach code to selected cells'})],
    activity:[dsl.surface.text('active-workbook',{value:active}),dsl.surface.text('operation-result',{value:result}),dsl.surface.receipt('receipts')]
  }});
  return {states:[revisionStatus,files,selected,active,status,result,liveResult,programResult],capabilities:[revisionReader,revisionWriter,read,write,comment,liveRead,liveWrite,programRead,programWrite],intents:[revisionHistory,revisionCheckpoint,revisionCopy,importFile,readProgram,saveProgram,importChat,refresh,probe,choose,open,reload,create,upload,save,attach,liveReadIntent,liveWriteIntent],surfaces:[surface]};
});
