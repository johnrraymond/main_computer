import json,sys,tempfile
from pathlib import Path
ROOT=Path.home()/'workspace/main_computer/fresh-1439/main_computer_test';sys.path.insert(0,str(ROOT))
from main_computer.mcel_dsl_compiler import compile_dsl_application
from main_computer.mcel_knowledge.semantic_composition import P3_POLICY,synthesize_composition,verify_composition
G='''"use strict";const mcel=require("@mcel/app");
module.exports=mcel.defineApp({id:"mth-g",title:"MTH G",semanticVersion:"2"},dsl=>{
 const text=dsl.field.text();const status=dsl.state.derived("status",text);const result=dsl.state.derived("result",text);
 const observer=dsl.capability.external("fixture-observer",{risk:"external-read",description:"observe"});
 observer.operation("observe","observeFixture",{result:text});
 const observe=dsl.intent.capabilityRequest("observe",observer,{operation:"observe",resultTo:status});
 const control=dsl.capability.external("fixture-control",{risk:"consequential",description:"submit"});
 control.operation("submit","submitFixture",{inputs:{name:text},result:text});
 const submit=dsl.intent.capabilityRequest("submit",control,{operation:"submit",inputs:{name:text},resultTo:result});
 const region=dsl.surface.region("main",{role:"operational",priority:"primary",children:[
  dsl.surface.action("observe",{label:"Observe",intent:observe}),
  dsl.surface.form("fixture-form",{label:"Fixture",fields:{name:text},intent:submit,defaults:{name:""},resetControl:false,submitLabel:"Submit",enabledWhen:{state:status,equals:"ready"}}),
  dsl.surface.text("status",{value:status,label:"Status"}),
  dsl.surface.text("result",{value:result,label:"Result"})]});
 const surface=dsl.surface.define("mth-g",{purpose:"manage",root:dsl.surface.region("source",{children:[region]})});
 return {states:[status,result],capabilities:[observer,control],intents:[observe,submit],surfaces:[surface]};});'''
with tempfile.TemporaryDirectory() as d:
 p=Path(d)/'application.js';p.write_text(G);r=compile_dsl_application(p);print('valid',r.valid,r.diagnostics)
 c=synthesize_composition(r.normalized_ir,policy=P3_POLICY);verify_composition(r.normalized_ir,c);print([x['recipe'] for x in c['regions']])
 payload=json.dumps({'ir':r.normalized_ir,'composition':c}).replace('<','\\u003c')
 base=ROOT/'main_computer/web/applications';css=(base/'styles/mcel-semantic-workbench.css').read_text()
 scripts=''.join('<script>\n'+(base/'scripts'/n).read_text()+'\n</script>' for n in ('mcel-semantic-layout-inference.js','mcel-semantic-value-updaters.js','mcel-semantic-operational-runtime.js'))
 html=f'''<!doctype html><html><head><meta charset=utf-8><style>{css}</style></head><body class=mcel-workbench-page><div id=root></div><script type="application/json" id=data>{payload}</script>{scripts}<script>const data=JSON.parse(document.getElementById("data").textContent);let obs=0;window.__inv=[];McelSemanticOperationalRuntime.mount(document.getElementById("root"),data.ir,{{capabilities:{{authorize:async()=>true,invoke:async req=>{{window.__inv.push(req);return req.operation==="observe"?(obs++,obs%2?"ready":"busy"):"Accepted: "+req.arguments.name}}}},composition:data.composition,presentation:"expert"}});</script></body></html>'''
 Path('/tmp/g.html').write_text(html)
