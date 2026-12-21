"use strict";
// Byzantine Scheduler MCEL app: Operations learned from BS01 backend
// (main_computer/byzantine_scheduler + byzantine_ledger), mapped through
// tools/mcel_byzantine_scheduler_layout_oracle.py. Meaning only; the
// semantic runtime owns presentation. No hand-rolled HTML/CSS behavior.
const mcel=require('@mcel/app');
module.exports=mcel.defineApp({id:'byzantine-scheduler',title:'Byzantine Scheduler'},dsl=>{
 const text=dsl.field.text(), integer=dsl.field.integer(), bool=dsl.field.boolean();
 const row=dsl.field.record({id:text,title:text,detail:text,value:text,
   status:text,source:text,strength:text,scope:text});
 const rows=dsl.field.list(row,{key:'id'});
 const view=dsl.state.rendererLocal('view',
   text.oneOf(['chats','obligations','findings','remedies','policy']),
   {initial:'chats'});
 const switchView=dsl.intent.selectView('switch-workspace',view);
 const chats=dsl.state.derived('chats',rows,{initial:[]});
 const obligations=dsl.state.derived('obligations',rows,{initial:[]});
 const findings=dsl.state.derived('findings',rows,{initial:[]});
 const remedies=dsl.state.derived('remedies',rows,{initial:[]});
 const result=dsl.state.derived('results',rows,{initial:[]});

 // Operations: the verbs BS01 actually offers. Risk labels are authority:
 // reads never mutate history; consequential ops require consent scope.
 const read=dsl.capability.external('scheduler-ledger',
   {risk:'external-read',description:'Read questionable-history ledger projection: chats, obligations, scoped findings, remedies. Provisional state always visible (AD12).'});
 const listFields={ownerScope:text,preset:text.oneOf(['paranoid','standard','relaxed'])};
 read.operation('list-chats','listSchedulerChats',{inputs:listFields,result:rows});
 read.operation('list-obligations','listSchedulerObligations',{inputs:listFields,result:rows});
 read.operation('list-findings','listSchedulerFindings',{inputs:listFields,result:rows});
 read.operation('list-remedies','listSchedulerRemedies',{inputs:listFields,result:rows});

 const act=dsl.capability.external('scheduler-remedy',
   {risk:'consequential',description:'Marking grants eligibility only (AD06); validation before regeneration; regeneration requires scoped consent with budget and expiry; neural suspicion never blackballs (AD07/BS01N).'});
 const markFields={chatId:text,turnId:text,reason:text};
 act.operation('mark','markChatQuestionable',{inputs:markFields,result:rows,risk:'consequential'});
 const consentFields={chatId:text,remedy:text.oneOf(['validate','regenerate','hold','seal']),
   budgetMinor:text,expiresTick:text,maxUses:text};
 act.operation('consent','grantRemedyConsent',{inputs:consentFields,result:rows,risk:'consequential'});
 const validateFields={chatId:text,turnId:text,property:text,scope:text};
 act.operation('validate','validateQuestionableWork',{inputs:validateFields,result:rows,risk:'consequential'});
 const policyFields={preset:text.oneOf(['paranoid','standard','relaxed']),
   windowDays:text,coveragePct:text,autoValidation:text};
 act.operation('policy','updateSchedulerPolicy',{inputs:policyFields,result:rows,risk:'consequential'});
 const regenerateFields={chatId:text,turnId:text};
 act.operation('regenerate','regenerateQuestionableWork',{inputs:regenerateFields,result:rows,risk:'consequential'});

 const listChats=dsl.intent.capabilityRequest('list-chats',read,{operation:'list-chats',inputs:listFields,resultTo:chats});
 const listObligations=dsl.intent.capabilityRequest('list-obligations',read,{operation:'list-obligations',inputs:listFields,resultTo:obligations});
 const listFindings=dsl.intent.capabilityRequest('list-findings',read,{operation:'list-findings',inputs:listFields,resultTo:findings});
 const listRemedies=dsl.intent.capabilityRequest('list-remedies',read,{operation:'list-remedies',inputs:listFields,resultTo:remedies});
 const mark=dsl.intent.capabilityRequest('mark-questionable',act,{operation:'mark',inputs:markFields,resultTo:result});
 const consent=dsl.intent.capabilityRequest('grant-consent',act,{operation:'consent',inputs:consentFields,resultTo:result});
 const validate=dsl.intent.capabilityRequest('validate-work',act,{operation:'validate',inputs:validateFields,resultTo:result});
 const policy=dsl.intent.capabilityRequest('update-policy',act,{operation:'policy',inputs:policyFields,resultTo:result,confirmationRequired:false});
 const regenerate=dsl.intent.capabilityRequest('regenerate-work',act,{operation:'regenerate',inputs:regenerateFields,resultTo:result});

 const collection=(name,state)=>dsl.surface.collection(name,{state,key:'id',fields:['title','detail','value']});
 const surface=dsl.surface.bindHtml('application',{bindings:{
  views:[dsl.surface.action('choose-workspace',{intent:switchView})],
  chats:[dsl.surface.form('chats-query',{fields:listFields,defaults:{ownerScope:'self',preset:'paranoid'},intent:listChats}),collection('chat-list',chats)],
  obligations:[dsl.surface.form('obligations-query',{fields:listFields,defaults:{ownerScope:'self',preset:'paranoid'},intent:listObligations}),collection('obligation-list',obligations)],
  findings:[dsl.surface.form('findings-query',{fields:listFields,defaults:{ownerScope:'self',preset:'paranoid'},intent:listFindings}),collection('finding-list',findings)],
  remedies:[dsl.surface.form('remedies-query',{fields:listFields,defaults:{ownerScope:'self',preset:'paranoid'},intent:listRemedies}),collection('remedy-list',remedies),dsl.surface.form('regenerate-form',{fields:regenerateFields,defaults:{chatId:'',turnId:''},intent:regenerate,submitLabel:'Regenerate with consent'})],
  mark:[dsl.surface.form('mark-form',{fields:markFields,defaults:{chatId:'',turnId:'',reason:''},intent:mark,submitLabel:'Mark questionable'})],
  consent:[dsl.surface.form('consent-form',{fields:consentFields,defaults:{chatId:'',remedy:'validate',budgetMinor:'0',expiresTick:'0',maxUses:'1'},intent:consent,submitLabel:'Grant scoped consent'})],
  validate:[dsl.surface.form('validate-form',{fields:validateFields,defaults:{chatId:'',turnId:'',property:'answer',scope:'turn'},intent:validate,submitLabel:'Validate before regenerate'})],
  policy:[dsl.surface.form('policy-form',{fields:policyFields,defaults:{preset:'paranoid',windowDays:'7',coveragePct:'100',autoValidation:'true'},intent:policy,submitLabel:'Apply policy'})],
  results:[collection('operation-results',result)],
  status:[dsl.surface.receipt('receipts',{})]
 }});
 return {states:[view,chats,obligations,findings,remedies,result],
   capabilities:[read,act],
   intents:[switchView,listChats,listObligations,listFindings,listRemedies,mark,consent,validate,policy,regenerate],
   surfaces:[surface]};
});
