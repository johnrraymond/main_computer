"use strict";
const mcel=require('@mcel/app');
module.exports=mcel.defineApp({id:'byzantine-agent',title:'Byzantine Agent'},dsl=>{
 const text=dsl.field.text(), integer=dsl.field.integer(), bool=dsl.field.boolean();
 const defaults={
  "environment": "simulation",
  "design": "ba-taguchi",
  "action": "preview",
  "seedLevels": "62028421, 62028422, 62028423, 62028424, 62028425",
  "rounds": 1000,
  "trustIncreaseLevels": "0.5, 1, 2",
  "trustReductionLevels": "0.5, 1, 2",
  "discrepancyPriorityLevels": "1, 2, 4",
  "auditPctLevels": "1, 5, 15",
  "ragThresholdLevels": "75, 90, 99",
  "checkerTrustLevels": "70, 85, 95",
  "retrospectivePctLevels": "5, 20, 50",
  "budgetPctLevels": "5, 15, 30",
  "defectivePctLevels": "5, 30, 70",
  "correlationPctLevels": "0, 50, 100",
  "verifierLevels": "weak, moderate, strong",
  "evidenceCostLevels": "1, 5, 20",
  "policyLevels": "adaptive, strict",
  "modelLevels": "qwen4:35b-a3b-q4_K_M, gemma4:26b-a4b-it-q4_K_M",
  "criticalPct": 20,
  "evidenceAvailabilityPct": 100,
  "recordReplay": true
};
 const fields=Object.fromEntries(Object.keys(defaults).map(k=>[k,text]));
 Object.assign(fields,{environment:text.oneOf(['simulation','hub-mock','hub-real','mixed']),design:text.oneOf(['ba-taguchi','ba-factorial','wec-taguchi','wec-factorial','wec-single']),action:text.oneOf(['preview','run']),rounds:integer,criticalPct:dsl.field.number(),evidenceAvailabilityPct:dsl.field.number(),recordReplay:bool});
 const rows=dsl.field.list(dsl.field.record({id:text,title:text,detail:text,value:text}),{key:'id'});
 const result=dsl.state.derived('results',rows,{initial:[]});
 const evidence=dsl.state.derived('evidence',rows,{initial:[]});
 const lab=dsl.capability.external('experiment-lab',{risk:'consequential',description:'Explicit bounded offline fixture campaign; no live inference or execution authority'});
 lab.operation('configure','configureExperiment',{inputs:fields,result:rows});
 const read=dsl.capability.external('recorded-experiments',{risk:'external-read',description:'Inspect committed synthetic records or rerun a fixture for reproducibility, without new external computation'});
 const replayFields={campaign:text,run:text,step:integer,operation:text.oneOf(['live','play','playback','fixture-replay-check','campaign-results'])};
 read.operation('inspect','inspectExperiment',{inputs:replayFields,result:rows});
 const controlFields={campaign:text,operation:text.oneOf(['pause','resume','cancel'])};
 const lifecycle=dsl.capability.external('campaign-lifecycle',{risk:'consequential',description:'Pause, resume or cancel a bounded synthetic campaign only'});
 lifecycle.operation('control','controlCampaign',{inputs:controlFields,result:rows});
 const control=dsl.intent.capabilityRequest('control-campaign',lifecycle,{operation:'control',inputs:controlFields,resultTo:result});
 const configure=dsl.intent.capabilityRequest('configure-experiment',lab,{operation:'configure',inputs:fields,resultTo:result});
 const inspect=dsl.intent.capabilityRequest('inspect-experiment',read,{operation:'inspect',inputs:replayFields,resultTo:evidence});
 const collection=(name,state)=>dsl.surface.collection(name,{state,key:'id',fields:['title','detail','value']});
 const surface=dsl.surface.bindHtml('application',{bindings:{
  setup:[dsl.surface.form('experiment-setup',{fields,defaults,intent:configure,submitLabel:'Preview design'})],
  results:[collection('experiment-results',result)],
  replay:[dsl.surface.form('experiment-replay',{fields:replayFields,defaults:{campaign:'',run:'',step:0,operation:'live'},intent:inspect,submitLabel:'Follow latest'}),collection('recorded-evidence',evidence)],
  controls:[dsl.surface.form('campaign-control',{fields:controlFields,defaults:{campaign:'',operation:'pause'},intent:control,submitLabel:'Apply campaign control'})],status:[dsl.surface.receipt('receipts',{})]
 }});
 return {states:[result,evidence],capabilities:[lab,read,lifecycle],intents:[configure,inspect,control],surfaces:[surface]};
});
