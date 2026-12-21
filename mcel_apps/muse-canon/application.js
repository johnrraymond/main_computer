"use strict";
// Muse Canon MCEL app: rewrite of the hand-rolled canon seat (v27-v45).
// Operations first; layout through tools/mcel_muse_canon_layout_oracle.py.
// Source assumed/canon/fallback/rag never blurred. Click mode starts test.
const mcel=require('@mcel/app');
module.exports=mcel.defineApp({id:'muse-canon',title:'Muse Canon'},dsl=>{
 const text=dsl.field.text(), bool=dsl.field.boolean();
 const row=dsl.field.record({id:text,title:text,detail:text,value:text,
   status:text,source:text,strength:text,scope:text});
 const rows=dsl.field.list(row,{key:'id'});
 const view=dsl.state.rendererLocal('view',
   text.oneOf(['conversation','checkpoints','audit','modes']),{initial:'conversation'});
 const switchView=dsl.intent.selectView('switch-workspace',view);
 const conversation=dsl.state.derived('conversation',rows,{initial:[]});
 const checkpoints=dsl.state.derived('checkpoints',rows,{initial:[]});
 const audit=dsl.state.derived('audit',rows,{initial:[]});
 const result=dsl.state.derived('results',rows,{initial:[]});

 const read=dsl.capability.external('canon-seat',
   {risk:'external-read',description:'Read canon seat status, checkpoints, audit deviation. Source labeled assumed/canon/fallback/rag, never blurred.'});
 const statusFields={mode:text};
 read.operation('status','canonSeatStatus',{inputs:statusFields,result:rows});
 read.operation('checkpoints','canonCheckpoints',{inputs:statusFields,result:rows});
 read.operation('audit','canonAuditDeviation',{inputs:statusFields,result:rows});

 const write=dsl.capability.external('canon-control',
   {risk:'consequential',description:'Select mode (click starts test, queues pending mode), save/clear API key (masked, never echoed), run consumability. Live AI only on explicit mode selection.'});
 const modeFields={mode:text};
 write.operation('select-mode','selectCanonMode',{inputs:modeFields,result:rows,risk:'consequential'});
 const keyFields={apiKey:text};
 write.operation('save-key','saveCanonApiKey',{inputs:keyFields,result:rows,risk:'consequential'});
 write.operation('clear-key','clearCanonApiKey',{inputs:{},result:rows,risk:'consequential'});
 write.operation('run','runCanonConsumability',{inputs:modeFields,result:rows,risk:'consequential'});

 const status=dsl.intent.capabilityRequest('seat-status',read,{operation:'status',inputs:statusFields,resultTo:conversation});
 const checkpointList=dsl.intent.capabilityRequest('list-checkpoints',read,{operation:'checkpoints',inputs:statusFields,resultTo:checkpoints});
 const auditList=dsl.intent.capabilityRequest('audit-deviation',read,{operation:'audit',inputs:statusFields,resultTo:audit});
 const selectMode=dsl.intent.capabilityRequest('select-mode',write,{operation:'select-mode',inputs:modeFields,resultTo:result});
 const saveKey=dsl.intent.capabilityRequest('save-api-key',write,{operation:'save-key',inputs:keyFields,resultTo:result});
 const clearKey=dsl.intent.capabilityRequest('clear-api-key',write,{operation:'clear-key',inputs:{},resultTo:result});
 const run=dsl.intent.capabilityRequest('run-consumability',write,{operation:'run',inputs:modeFields,resultTo:result});

 const collection=(name,state)=>dsl.surface.collection(name,{state,key:'id',fields:['title','detail','value']});
 const surface=dsl.surface.bindHtml('application',{bindings:{
  views:[dsl.surface.action('choose-workspace',{intent:switchView})],
  conversation:[dsl.surface.form('status-query',{fields:statusFields,defaults:{mode:'deterministic'},intent:status}),collection('conversation-list',conversation)],
  checkpoints:[dsl.surface.form('checkpoints-query',{fields:statusFields,defaults:{mode:'deterministic'},intent:checkpointList}),collection('checkpoints-list',checkpoints)],
  audit:[dsl.surface.form('audit-query',{fields:statusFields,defaults:{mode:'deterministic'},intent:auditList}),collection('audit-list',audit)],
  modes:[dsl.surface.form('mode-form',{fields:modeFields,defaults:{mode:'deterministic'},intent:selectMode,submitLabel:'Start mode test'})],
  key:[dsl.surface.form('key-form',{fields:keyFields,defaults:{apiKey:''},intent:saveKey,submitLabel:'Save API key'})],
  run:[dsl.surface.form('run-form',{fields:modeFields,defaults:{mode:'deterministic'},intent:run,submitLabel:'Run consumability'})],
  results:[collection('operation-results',result)],
  status:[dsl.surface.receipt('receipts',{})]
 }});
 return {states:[view,conversation,checkpoints,audit,result],
   capabilities:[read,write],
   intents:[switchView,status,checkpointList,auditList,selectMode,saveKey,clearKey,run],
   surfaces:[surface]};
});
