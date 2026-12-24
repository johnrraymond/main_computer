from pathlib import Path
import tempfile
from main_computer.mcel_dsl_compiler import compile_dsl_application
SRC='"use strict";const mcel=require("@mcel/app");\nmodule.exports=mcel.defineApp({id:"mth-form",title:"MTH Form",semanticVersion:"2"},dsl=>{\n const text=dsl.field.text();const quantity=dsl.field.number().minimum(0.5).maximum(2.5);const result=dsl.state.derived("result",text);\n const cap=dsl.capability.external("fixture-control",{risk:"consequential",description:"fixture"});\n cap.operation("submit","submitFixture",{inputs:{quantity},result:text});\n const submit=dsl.intent.capabilityRequest("submit",cap,{operation:"submit",inputs:{quantity},resultTo:result});\n const region=dsl.surface.region("main",{role:"main-workarea",priority:"primary",children:[\n  dsl.surface.form("fixture-form",{label:"Fixture",fields:{quantity},resetControl:false,submitLabel:"Submit",intent:submit}),\n  dsl.surface.text("result",{value:result,label:"Result"})]});\n const surface=dsl.surface.define("mth-form",{purpose:"manage",root:dsl.surface.region("source",{children:[region]})});\n return {states:[result],capabilities:[cap],intents:[submit],surfaces:[surface]};});'
def test_number_declaration_compiles():
 with tempfile.TemporaryDirectory() as d:
  p=Path(d)/'application.js';p.write_text(SRC);r=compile_dsl_application(p);assert r.valid,r.diagnostics
import pytest
def compile_src(src):
 with tempfile.TemporaryDirectory() as d:
  p=Path(d)/'application.js';p.write_text(src);return compile_dsl_application(p)
@pytest.mark.parametrize('expr,valid',[
 ('dsl.field.number().minimum(0.5).maximum(2.5)',True),
 ('dsl.field.integer().minimum(1).maximum(3)',True),
 ('dsl.field.integer().minimum(0.5)',False),
 ('dsl.field.number().minimum(Infinity)',False),
 ('dsl.field.number().maximum(NaN)',False),
 ('dsl.field.number().minimum(3).maximum(2)',False),
 ('dsl.field.number().maximum(2).minimum(3)',False),
])
def test_builder_battery(expr,valid):
 src=SRC.replace('dsl.field.number().minimum(0.5).maximum(2.5)',expr);r=compile_src(src);assert r.valid==valid,r.diagnostics
@pytest.mark.parametrize('default,valid',[('',True),('defaults:{quantity:""},',False),('defaults:{quantity:1.5},',True),('defaults:{quantity:3},',False)])
def test_defaults(default,valid):
 src=SRC.replace('fields:{quantity},','fields:{quantity},'+default);r=compile_src(src);assert r.valid==valid,r.diagnostics
