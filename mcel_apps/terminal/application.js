"use strict";
const mcel=require('@mcel/app');
module.exports=mcel.defineApp({id:'terminal',title:'Terminal'},dsl=>{
  const terminal=dsl.surface.terminalSurface('session',{label:'Terminal'});
  const surface=dsl.surface.bindHtml('workspace',{bindings:{navigation:[dsl.surface.terminalNavigation('sessions',{terminal})],terminal:[terminal]}});
  return {states:[],capabilities:[],intents:[],surfaces:[surface]};
});
