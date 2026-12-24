from pathlib import Path
import tempfile
from main_computer.mcel_dsl_compiler import compile_dsl_application
from main_computer.mcel_knowledge.semantic_composition import P3_POLICY,synthesize_composition,verify_composition
STATIC='''"use strict";const mcel=require("@mcel/app");
module.exports=mcel.defineApp({id:"mth-fixture",title:"MTH",semanticVersion:"2"},dsl=>{
 const text=dsl.field.text();const message=dsl.state.rendererLocal("message",text,{initial:"hello"});
 const region=dsl.surface.region("main",{role:"main-workarea",priority:"primary",children:[dsl.surface.text("message",{value:message,label:"Message"})]});
 const surface=dsl.surface.define("mth-fixture",{purpose:"manage",root:dsl.surface.region("source",{children:[region]})});
 return {states:[message],capabilities:[],intents:[],surfaces:[surface]};});'''
def compose(src):
 with tempfile.TemporaryDirectory() as d:
  p=Path(d)/"application.js";p.write_text(src)
  r=compile_dsl_application(p);assert r.valid,r.diagnostics
  c=synthesize_composition(r.normalized_ir,policy=P3_POLICY);verify_composition(r.normalized_ir,c);return c
def test_a_static_collection_free(): compose(STATIC)
FORM='''"use strict";const mcel=require("@mcel/app");
module.exports=mcel.defineApp({id:"mth-form",title:"MTH Form",semanticVersion:"2"},dsl=>{
 const text=dsl.field.text();const result=dsl.state.derived("result",text);
 const cap=dsl.capability.external("fixture-control",{risk:"consequential",description:"fixture"});
 cap.operation("submit","submitFixture",{inputs:{name:text},result:text});
 const submit=dsl.intent.capabilityRequest("submit",cap,{operation:"submit",inputs:{name:text},resultTo:result});
 const region=dsl.surface.region("main",{role:"main-workarea",priority:"primary",children:[
  dsl.surface.form("fixture-form",{label:"Fixture",fields:{name:text},defaults:{name:""},resetControl:false,submitLabel:"Submit",intent:submit}),
  dsl.surface.text("result",{value:result,label:"Result"})]});
 const surface=dsl.surface.define("mth-form",{purpose:"manage",root:dsl.surface.region("source",{children:[region]})});
 return {states:[result],capabilities:[cap],intents:[submit],surfaces:[surface]};});'''
def test_b_authentic_form_only():
 with tempfile.TemporaryDirectory() as d:
  p=Path(d)/"application.js";p.write_text(FORM)
  r=compile_dsl_application(p);assert r.valid,r.diagnostics
  ir=r.normalized_ir
  nodes=[n for surf in ir["surfaces"] for n in surf["nodes"]]
  form=next(n for n in nodes if n["id"].endswith("fixture-form"))
  assert form["nodeKind"]=="form" and form["fields"]["name"]["kind"]=="string"
  assert form["intent"]["ref"]=="intent:submit"
  intent=next(i for i in ir["intents"] if i["id"]=="intent:submit")
  assert intent["operation"]=="submit" and intent["runtimeMethod"]=="submitFixture"
  assert intent["resultBindings"][0]["target"]["ref"]=="state:result"
  effect=next(e for e in ir["effects"] if e["owner"]["ref"]=="intent:submit")
  assert effect["authority"]["ref"]=="capability:fixture-control"
  cap=next(c for c in ir["capabilities"] if c["id"]=="capability:fixture-control")
  assert cap["operations"][0]["runtimeMethod"]=="submitFixture"
  assert not any(n["nodeKind"] in {"collection","record-notebook","operation-notebook"} for n in nodes)
  c=synthesize_composition(r.normalized_ir,policy=P3_POLICY);verify_composition(r.normalized_ir,c)
OPERATIONAL='''"use strict";const mcel=require("@mcel/app");
module.exports=mcel.defineApp({id:"mth-operational",title:"MTH Operational",semanticVersion:"2"},dsl=>{
 const text=dsl.field.text();const status=dsl.state.derived("status",text);
 const observer=dsl.capability.external("fixture-observer",{risk:"external-read",description:"observe"});
 observer.operation("observe","observeFixture",{result:text});
 const observe=dsl.intent.capabilityRequest("observe",observer,{operation:"observe",resultTo:status});
 const control=dsl.capability.external("fixture-control",{risk:"consequential",description:"command"});
 control.operation("run","runFixture",{result:text});
 const run=dsl.intent.capabilityRequest("run",control,{operation:"run",resultTo:status});
 const region=dsl.surface.region("main",{role:"operational",priority:"primary",children:[
  dsl.surface.action("observe",{label:"Observe",intent:observe}),
  dsl.surface.action("run",{label:"Run",intent:run,enabledWhen:{state:status,equals:"ready"}}),
  dsl.surface.text("status",{value:status,label:"Status"})]});
 const surface=dsl.surface.define("mth-operational",{purpose:"manage",root:dsl.surface.region("source",{children:[region]})});
 return {states:[status],capabilities:[observer,control],intents:[observe,run],surfaces:[surface]};});'''
def test_c_operational_collection_free():
 with tempfile.TemporaryDirectory() as d:
  p=Path(d)/"application.js";p.write_text(OPERATIONAL)
  r=compile_dsl_application(p);assert r.valid,r.diagnostics
  ir=r.normalized_ir;nodes=[n for surf in ir["surfaces"] for n in surf["nodes"]]
  assert not any(n["nodeKind"] in {"collection","record-notebook","operation-notebook"} for n in nodes)
  region=ir["surfaces"][0]["interfaceIntent"]["regions"][0]
  assert region["role"]=="operational"
  run_node=next(n for n in nodes if n["id"].endswith(".run"))
  assert run_node["intent"]["ref"]=="intent:run"
  assert run_node["enabledWhen"]=={"equals":"ready","state":{"ref":"state:status"}}
  status_node=next(n for n in nodes if n["id"].endswith(".status"))
  assert status_node["value"]["state"]["ref"]=="state:status"
  for intent_id,cap_id,method in [("intent:observe","capability:fixture-observer","observeFixture"),("intent:run","capability:fixture-control","runFixture")]:
   intent=next(i for i in ir["intents"] if i["id"]==intent_id)
   assert intent["runtimeMethod"]==method
   assert intent["resultBindings"][0]["target"]["ref"]=="state:status"
   effect=next(e for e in ir["effects"] if e["owner"]["ref"]==intent_id)
   assert effect["authority"]["ref"]==cap_id
  c=synthesize_composition(ir,policy=P3_POLICY);verify_composition(ir,c)

COLL=FORM.replace('const result=dsl.state.derived("result",text);',
'''const result=dsl.state.derived("result",text);
 const row=dsl.field.record({id:text,name:text});const rows=dsl.state.derived("rows",dsl.field.list(row,{key:"id"}));''').replace(
'dsl.surface.text("result",{value:result,label:"Result"})',
'''dsl.surface.text("result",{value:result,label:"Result"}),
  dsl.surface.collection("rows",{key:"id",fields:["id","name"],state:rows,label:"Rows"})''').replace(
'states:[result]','states:[result,rows]').replace('mth-form','mth-collection')
def test_d_valid_collection(): compose(COLL)
def test_e_invalid_collection():
 bad=COLL.replace('key:"id",fields:["id","name"]','key:"missing",fields:["id","name"]')
 with tempfile.TemporaryDirectory() as d:
  p=Path(d)/"application.js";p.write_text(bad)
  r=compile_dsl_application(p)
  assert not r.valid
  assert r.diagnostics[0]["code"]=="MCEL_DSL_COLLECTION_STATE_REQUIRED"
  assert r.diagnostics[0]["summary"]=="Surface collection state must match key."

def test_f_p1_qualification_requires_collection():
 from main_computer.mcel_knowledge.semantic_composition import POLICY
 with tempfile.TemporaryDirectory() as d:
  p=Path(d)/"application.js";p.write_text(STATIC)
  r=compile_dsl_application(p);assert r.valid
  try:
   synthesize_composition(r.normalized_ir,policy=POLICY);assert False
  except ValueError as e:
   assert "P1 vertical slice requires an authentic keyed collection" in str(e)
