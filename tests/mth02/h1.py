import json,sys,tempfile
from pathlib import Path
ROOT=Path.home()/'workspace/main_computer/fresh-1439/main_computer_test';sys.path.insert(0,str(ROOT))
from main_computer.mcel_dsl_compiler import compile_dsl_application
from main_computer.mcel_knowledge.semantic_composition import P3_POLICY,synthesize_composition,verify_composition
H='''"use strict";const mcel=require("@mcel/app");
module.exports=mcel.defineApp({id:"mth-h1",title:"MTH H1",semanticVersion:"2"},dsl=>{
 const text=dsl.field.text();const quantity=dsl.field.integer().minimum(1);const result=dsl.state.derived("result",text);
 const cap=dsl.capability.external("fixture-control",{risk:"consequential",description:"submit"});
 cap.operation("submit","submitFixture",{inputs:{name:text,quantity},result:text});
 const submit=dsl.intent.capabilityRequest("submit",cap,{operation:"submit",inputs:{name:text,quantity},resultTo:result});
 const region=dsl.surface.region("main",{role:"main-workarea",priority:"primary",children:[
  dsl.surface.form("fixture-form",{label:"Fixture",fields:{name:text,quantity},defaults:{name:"",quantity:5},resetControl:false,submitLabel:"Submit",intent:submit}),
  dsl.surface.text("result",{value:result,label:"Result"})]});
 const surface=dsl.surface.define("mth-h1",{purpose:"manage",root:dsl.surface.region("source",{children:[region]})});
 return {states:[result],capabilities:[cap],intents:[submit],surfaces:[surface]};});'''
with tempfile.TemporaryDirectory() as d:
 p=Path(d)/'application.js';p.write_text(H);r=compile_dsl_application(p);print('valid',r.valid,r.diagnostics)
 nodes=[n for s in r.normalized_ir['surfaces'] for n in s['nodes']];print([n.get('fields') for n in nodes if n.get('fields')])
 c=synthesize_composition(r.normalized_ir,policy=P3_POLICY);verify_composition(r.normalized_ir,c)
 payload=json.dumps({'ir':r.normalized_ir,'composition':c}).replace('<','\\u003c')
 base=ROOT/'main_computer/web/applications';css=(base/'styles/mcel-semantic-workbench.css').read_text()
 scripts=''.join('<script>\n'+(base/'scripts'/n).read_text()+'\n</script>' for n in ('mcel-semantic-layout-inference.js','mcel-semantic-value-updaters.js','mcel-semantic-operational-runtime.js'))
 html=f'''<!doctype html><html><head><meta charset=utf-8><style>{css}</style></head><body class=mcel-workbench-page><div id=root></div><script type="application/json" id=data>{payload}</script>{scripts}<script>const data=JSON.parse(document.getElementById("data").textContent);window.__inv=[];McelSemanticOperationalRuntime.mount(document.getElementById("root"),data.ir,{{capabilities:{{authorize:async()=>true,invoke:async req=>{{window.__inv.push(req);return "Accepted"}}}},composition:data.composition,presentation:"expert"}});</script></body></html>'''
 Path('/tmp/h1.html').write_text(html)
