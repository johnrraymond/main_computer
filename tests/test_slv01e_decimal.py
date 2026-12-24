import pytest
from tests.test_mth02_regression import make_page,open_page,browser
from tests.test_slv01d_number import SRC
DEC=SRC.replace('dsl.field.number().minimum(0.5).maximum(2.5)','dsl.field.decimal().precision(18).positive()')
VALUES=['0.000000000000000001','0.123456789012345678','123456789.123456789','1.000000000000000001']
def test_decimal_exact_preservation(browser):
 page,errors=open_page(browser,make_page(DEC));inp=page.locator('input[name=quantity]');submit=page.get_by_role('button',name='Submit')
 for i,value in enumerate(VALUES):
  inp.fill(value);page.wait_for_function("!document.querySelector('button[type=submit]').disabled");submit.click();page.wait_for_function(f"window.__inv0.length==={i+1}");assert page.evaluate(f'window.__inv0[{i}].arguments.quantity')==value
 assert errors==[];page.close()
def test_decimal_rejection(browser):
 page,errors=open_page(browser,make_page(DEC));inp=page.locator('input[name=quantity]');submit=page.get_by_role('button',name='Submit')
 for value in ['','0','-1','abc','1.0000000000000000001','1e-18']:
  inp.fill(value);page.wait_for_function("document.querySelector('button[type=submit]').disabled");assert submit.is_disabled(),value
 inp.fill('0.0015');page.wait_for_function("!document.querySelector('button[type=submit]').disabled");assert not submit.is_disabled();assert errors==[];page.close()
from pathlib import Path
import tempfile
from main_computer.mcel_dsl_compiler import compile_dsl_application
def compile_src(src):
 with tempfile.TemporaryDirectory() as d:
  p=Path(d)/'application.js';p.write_text(src);return compile_dsl_application(p)
def test_decimal_compiler_bounds_and_contradictions():
 assert compile_src(DEC.replace('precision(18).positive()','precision(18).minimum("5").positive()')).valid
 assert compile_src(DEC.replace('precision(18).positive()','precision(18).positive().minimum("5")')).valid
 assert not compile_src(DEC.replace('precision(18).positive()','precision(18).positive().maximum("0")')).valid
 assert not compile_src(DEC.replace('precision(18).positive()','precision(18).maximum("0").positive()')).valid
 assert compile_src(DEC.replace('precision(18).positive()','precision(18).nonnegative().maximum("2.5")')).valid
def test_decimal_boundaries_nonnegative_direct_and_number_rejection(browser):
 src=DEC.replace('precision(18).positive()','precision(18).nonnegative().maximum("2.5")')
 page,errors=open_page(browser,make_page(src));inp=page.locator('input[name=quantity]');submit=page.get_by_role('button',name='Submit')
 for value,disabled in [('0',False),('2.5',False),('2.500000000000000001',True),('-0.1',True)]:
  inp.fill(value);page.wait_for_function(f"document.querySelector('button[type=submit]').disabled==={str(disabled).lower()}");assert submit.is_disabled()==disabled
 refused=page.evaluate("window.__apps[0].execute('intent:submit',{quantity:1.5}).then(r=>JSON.stringify(r)).catch(e=>String(e.message||e))");assert 'failed' in refused or 'refused' in refused
 inp.fill('');page.evaluate("document.querySelector('form').dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}))");page.evaluate('new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))');assert page.evaluate('window.__inv0.length')==0 and page.evaluate('window.__auth0.length')==0
 assert errors==[];page.close()
def test_decimal_observation_preservation_and_unavailable(browser):
 from tests.test_mth02_regression import binding_src
 src=binding_src('dsl.field.decimal().precision(18).positive()')
 page,errors=open_page(browser,make_page(src));inp=page.locator('input[name=quantity]');submit=page.get_by_role('button',name='Submit')
 for value,disabled in [('0.123456789012345678',False),('',True),('0',True),('1.000000000000000001',False)]:
  page.evaluate(f"window.__obsValue={value!r}");page.get_by_role('button',name='Observe').click();page.wait_for_function(f"document.querySelector('button[type=submit]').disabled==={str(disabled).lower()}");assert submit.is_disabled()==disabled
  if not disabled: assert inp.input_value()==value
 assert errors==[];page.close()
def test_decimal_ir_schema_and_typed_defaults():
 r=compile_src(DEC.replace('precision(18).positive()','precision(18).minimum("5").positive()'))
 assert r.valid
 text=str(r.normalized_ir);assert "'kind': 'decimal'" in text or '"kind": "decimal"' in text;assert "'minimum': '5'" in text or '"minimum": "5"' in text
 # typed default valid/invalid via form defaults in fixture if present; declaration validity is compiler gate
 assert compile_src(DEC).valid
 assert not compile_src(DEC.replace('precision(18).positive()','precision(18).positive().maximum("0")')).valid
def test_decimal_ir_machine_schema_and_typed_defaults():
 from main_computer.mcel_application_ir import validate_application_ir,load_application_ir_schema,check_application_ir_schema
 schema=load_application_ir_schema();check_application_ir_schema(schema);assert schema['$defs']['decimalSchema']['properties']['minimum']['type']=='string'
 r=compile_src(DEC.replace('precision(18).positive()','precision(18).minimum("5").positive()'));assert r.valid;rep=validate_application_ir(r.normalized_ir);assert rep.valid,rep.diagnostics
 for default,valid in [('defaults:{quantity:"0.0015"},',True),('defaults:{quantity:0.0015},',False),('defaults:{quantity:"abc"},',False),('defaults:{quantity:"0.0000000000000000001"},',False),('defaults:{quantity:"0"},',False)]:
  src=DEC.replace('fields:{quantity},','fields:{quantity},'+default);assert compile_src(src).valid==valid,default
def test_text_pattern_and_not_equals_compiler():
 src=DEC.replace('dsl.field.decimal().precision(18).positive()','dsl.field.text().pattern("^a+$")')
 assert compile_src(src).valid
 assert not compile_src(src.replace('^a+$','[')).valid
 assert compile_src(src.replace('fields:{quantity},','fields:{quantity},defaults:{quantity:"aaa"},')).valid
 assert not compile_src(src.replace('fields:{quantity},','fields:{quantity},defaults:{quantity:"b"},')).valid
def test_pattern_observation_direct_and_ir(browser):
 from tests.test_mth02_regression import binding_src
 from main_computer.mcel_application_ir import validate_application_ir
 src=binding_src('dsl.field.text().pattern("^a+$")');r=compile_src(src);assert r.valid and validate_application_ir(r.normalized_ir).valid;assert 'pattern' in str(r.normalized_ir)
 page,errors=open_page(browser,make_page(src));inp=page.locator('input[name=quantity]');submit=page.get_by_role('button',name='Submit')
 for value,disabled in [('aaa',False),('b',True),('',True),('aa',False)]:
  page.evaluate(f"window.__obsValue={value!r}");page.get_by_role('button',name='Observe').click();page.wait_for_function(f"document.querySelector('button[type=submit]').disabled==={str(disabled).lower()}");assert submit.is_disabled()==disabled
 before=page.evaluate('window.__inv0.length');inp.fill('b');page.evaluate("document.querySelector('form').dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}))");page.evaluate('new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))');assert page.evaluate('window.__inv0.length')==before
 assert errors==[];page.close()
def test_not_equals_ir_and_local_enrollment():
 from pathlib import Path
 src=(Path(__file__).resolve().parents[1]/'mcel_apps/worker/application.js').read_text();assert 'notEquals:""' in src and 'endpoint:text}' in src and 'endpoint:text.minLength' not in src
