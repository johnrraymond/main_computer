import json,tempfile
from pathlib import Path
import pytest
from main_computer.mcel_dsl_compiler import compile_dsl_application
from main_computer.mcel_knowledge.semantic_composition import P3_POLICY,synthesize_composition,verify_composition
import tests.test_slv01b_composition as slv
from tests.test_slv01d_number import SRC as NUMBER_SRC
ROOT=Path(__file__).resolve().parents[1]
G=Path(__file__).with_name('mth02').joinpath('g.py').read_text().split("G='''",1)[1].split("'''",1)[0]
H=Path(__file__).with_name('mth02').joinpath('h1.py').read_text().split("H='''",1)[1].split("'''",1)[0]
def make_page(src,roots=('root',)):
 with tempfile.TemporaryDirectory() as d:
  p=Path(d)/'application.js';p.write_text(src);r=compile_dsl_application(p);assert r.valid,r.diagnostics
  c=synthesize_composition(r.normalized_ir,policy=P3_POLICY);verify_composition(r.normalized_ir,c)
  payload=json.dumps({'ir':r.normalized_ir,'composition':c}).replace('<','\\u003c')
  base=ROOT/'main_computer/web/applications';css=(base/'styles/mcel-semantic-workbench.css').read_text()
  scripts=''.join('<script>\n'+(base/'scripts'/n).read_text()+'\n</script>' for n in ('mcel-semantic-layout-inference.js','mcel-semantic-value-updaters.js','mcel-semantic-operational-runtime.js'))
  mounts=''
  for i,root in enumerate(roots):
   mounts+=f'''window.__apps=window.__apps||[];window.__inv{i}=[];window.__auth{i}=[];let obs{i}=0;window.__apps[{i}]=McelSemanticOperationalRuntime.mount(document.getElementById("{root}"),data.ir,{{capabilities:{{authorize:async req=>{{window.__auth{i}.push(req);return true}},invoke:async req=>{{window.__inv{i}.push(req);return req.operation==="observe"?(window.__obsValue!==undefined?{{value:window.__obsValue}}:(obs{i}++,obs{i}%2?"ready":"busy")):"Accepted: "+(req.arguments.name||"")}}}},composition:data.composition,presentation:"expert"}});'''
  return f'''<!doctype html><html><head><meta charset=utf-8><style>{css}</style></head><body class=mcel-workbench-page>{''.join(f'<div id={r}></div>' for r in roots)}<script type="application/json" id=data>{payload}</script>{scripts}<script>const data=JSON.parse(document.getElementById("data").textContent);{mounts}</script></body></html>'''
@pytest.fixture()
def browser():
 pw=pytest.importorskip('playwright.sync_api')
 with pw.sync_playwright() as p:
  b=p.chromium.launch(headless=True);yield b;b.close()
def open_page(browser,html):
 page=browser.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)));page.on('dialog',lambda d:d.accept())
 page.route('http://127.0.0.1:8765/mth',lambda r:r.fulfill(content_type='text/html',body=html));page.goto('http://127.0.0.1:8765/mth')
 page.wait_for_selector('button');return page,errors
def test_g_truth_table(browser):
 page,errors=open_page(browser,make_page(G));submit=page.get_by_role('button',name='Submit')
 assert submit.is_disabled();page.get_by_role('button',name='Observe').click();page.wait_for_function("document.body.innerText.includes('ready')");assert submit.is_disabled()
 page.locator('input').fill('Alice');page.wait_for_function("!document.querySelector('button[type=submit]').disabled");assert not submit.is_disabled()
 page.get_by_role('button',name='Observe').click();page.wait_for_function("document.body.innerText.includes('busy')");assert submit.is_disabled();page.locator('input').fill('');page.wait_for_function("document.querySelector('button[type=submit]').disabled");assert submit.is_disabled();page.get_by_role('button',name='Observe').click();page.wait_for_function("document.body.innerText.includes('ready')");assert submit.is_disabled();page.locator('input').fill('Alice');page.wait_for_function("!document.querySelector('button[type=submit]').disabled");assert errors==[];page.close()
def test_h1_integer(browser):
 page,errors=open_page(browser,make_page(H));page.locator('input[name=name]').fill('Alice');submit=page.get_by_role('button',name='Submit')
 for q,disabled in [('5',False),('1.5',True),('0',True),('1',False)]:
  page.locator('input[name=quantity]').fill(q);page.wait_for_function(f"document.querySelector('button[type=submit]').disabled==={str(disabled).lower()}");assert submit.is_disabled()==disabled
 assert errors==[];page.close()
def test_direct_positive_negative(browser):
 html=make_page(slv.FORM,('root-a','root-b'))
 page,errors=open_page(browser,html);root=page.locator('#root-b');root.locator('input').fill('Alice');root.get_by_role('button',name='Submit').click();page.wait_for_function("window.__inv1.length===1");root.locator('output').filter(has_text='Accepted: Alice').wait_for()
 assert page.evaluate('window.__inv0.length')==0 and page.evaluate('window.__auth1.length')==1 and 'Accepted: Alice' in root.inner_text();assert errors==[];page.close()
 page,errors=open_page(browser,html);root=page.locator('#root-b');before=root.inner_text();assert root.get_by_role('button',name='Submit').is_disabled()
 page.evaluate("document.querySelector('#root-b form').dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}))");page.evaluate("new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))");assert page.evaluate('window.__inv1.length')==0 and page.evaluate('window.__auth1.length')==0 and root.inner_text()==before;assert errors==[];page.close()
def test_two_instances_both_orders(browser):
 for roots in [('root-a','root-b'),('root-b','root-a')]:
  page,errors=open_page(browser,make_page(slv.FORM,roots));a=page.locator('#root-a');b=page.locator('#root-b')
  a.locator('input').fill('Alice');page.wait_for_function("!document.querySelector('#root-a button[type=submit]').disabled");assert not a.get_by_role('button',name='Submit').is_disabled();assert b.get_by_role('button',name='Submit').is_disabled()
  b.locator('input').fill('Bob');page.wait_for_function("!document.querySelector('#root-b button[type=submit]').disabled");assert not b.get_by_role('button',name='Submit').is_disabled();assert a.locator('input').input_value()=='Alice';a.locator('input').fill('');page.wait_for_function("document.querySelector('#root-a button[type=submit]').disabled");assert not b.get_by_role('button',name='Submit').is_disabled() and b.locator('input').input_value()=='Bob'
  assert errors==[];page.close()

def test_confirmation_rejected(browser):
 page=browser.new_page();errors=[];dialogs=[];page.on('pageerror',lambda e:errors.append(str(e)));page.on('dialog',lambda d:(dialogs.append(d.message),d.dismiss()))
 html=make_page(slv.FORM,('root-a','root-b'));page.route('http://127.0.0.1:8765/mth',lambda r:r.fulfill(content_type='text/html',body=html));page.goto('http://127.0.0.1:8765/mth');page.wait_for_selector('button')
 root=page.locator('#root-b');before=root.inner_text();root.locator('input').fill('Alice');root.get_by_role('button',name='Submit').click();page.wait_for_function("window.__inv1.length===0")
 assert dialogs and page.evaluate('window.__inv1.length')==0 and page.evaluate('window.__auth1.length')==0 and root.inner_text()==before;assert errors==[];page.close()
def test_observation_isolation(browser):
 page,errors=open_page(browser,make_page(slv.OPERATIONAL,('root-a','root-b')));a=page.locator('#root-a');b=page.locator('#root-b')
 a.get_by_role('button',name='Observe').click();a.locator('output').filter(has_text='ready').wait_for();assert 'ready' in a.inner_text() and 'ready' not in b.inner_text();assert errors==[];page.close()

def test_execution_isolation_and_disposal(browser):
 for first,second in [(0,1),(1,0)]:
  page,errors=open_page(browser,make_page(slv.FORM,('root-a','root-b')));roots=[page.locator('#root-a'),page.locator('#root-b')]
  roots[0].locator('input').fill('Alice');roots[1].locator('input').fill('Bob')
  for root in roots: assert not root.get_by_role('button',name='Submit').is_disabled()
  names=['Alice','Bob'];roots[first].get_by_role('button',name='Submit').click();page.wait_for_function(f"window.__inv{first}.length===1");roots[first].locator('output').filter(has_text=f'Accepted: {names[first]}').wait_for()
  assert page.evaluate(f'window.__inv{second}.length')==0 and page.evaluate(f'window.__auth{second}.length')==0
  assert roots[second].locator('input').input_value()==names[second] and not roots[second].get_by_role('button',name='Submit').is_disabled() and 'Accepted' not in roots[second].inner_text()
  page.evaluate(f'window.__apps[{first}].unmount()')
  assert roots[second].locator('input').input_value()==names[second] and not roots[second].get_by_role('button',name='Submit').is_disabled()
  refused=page.evaluate(f"window.__apps[{first}].execute('intent:submit',{{name:'Mallory'}}).then(r=>({{resolved:r}})).catch(e=>({{rejected:String(e.message||e)}}))")
  assert refused=={'rejected':'MCEL_OPERATIONAL_REFUSED:disposed'} and page.evaluate(f'window.__inv{first}.length')==1 and page.evaluate(f'window.__auth{first}.length')==1
  roots[second].get_by_role('button',name='Submit').click();page.wait_for_function(f"window.__inv{second}.length===1");roots[second].locator('output').filter(has_text=f'Accepted: {names[second]}').wait_for()
  assert errors==[];page.close()

def test_observation_disposal(browser):
 for first,second in [(0,1),(1,0)]:
  page,errors=open_page(browser,make_page(slv.OPERATIONAL,('root-a','root-b')));roots=[page.locator('#root-a'),page.locator('#root-b')]
  roots[first].get_by_role('button',name='Observe').click();roots[first].locator('output').filter(has_text='ready').wait_for();assert 'ready' not in roots[second].inner_text()
  page.evaluate(f'window.__apps[{first}].unmount()');refused=page.evaluate(f"window.__apps[{first}].execute('intent:observe',{{}}).then(r=>({{resolved:r}})).catch(e=>({{rejected:String(e.message||e)}}))")
  assert refused=={'rejected':'MCEL_OPERATIONAL_REFUSED:disposed'} and page.evaluate(f'window.__inv{first}.length')==1
  roots[second].get_by_role('button',name='Observe').click();roots[second].locator('output').filter(has_text='ready').wait_for();assert errors==[];page.close()

def test_number_runtime(browser):
 page,errors=open_page(browser,make_page(NUMBER_SRC));submit=page.get_by_role('button',name='Submit');inp=page.locator('input[name=quantity]')
 assert submit.is_disabled()
 for value,disabled in [('0.4',True),('0.5',False),('2.5',False),('2.6',True),('1.5',False)]:
  inp.fill(value);page.wait_for_function(f"document.querySelector('button[type=submit]').disabled==={str(disabled).lower()}");assert submit.is_disabled()==disabled
 inp.fill('');page.wait_for_function("document.querySelector('button[type=submit]').disabled");inp.press_sequentially('abc');assert submit.is_disabled();inp.fill('1.5');page.wait_for_function("!document.querySelector('button[type=submit]').disabled");submit.click();page.wait_for_function("window.__inv0.length===1");page.locator('output').filter(has_text='Accepted:').wait_for();assert page.evaluate('window.__inv0[0].arguments.quantity')==1.5;assert errors==[];page.close()
 page,errors=open_page(browser,make_page(NUMBER_SRC));before=page.locator('body').inner_text();page.evaluate("document.querySelector('form').dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}))");page.evaluate('new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))');assert page.evaluate('window.__inv0.length')==0 and page.evaluate('window.__auth0.length')==0 and page.locator('body').inner_text()==before;assert errors==[];page.close()
def test_number_operational_observation(browser):
 src=G.replace('const text=dsl.field.text();','const text=dsl.field.text();const quantity=dsl.field.number().minimum(0.5).maximum(2.5);').replace('inputs:{name:text}','inputs:{quantity}').replace('fields:{name:text},intent:submit,defaults:{name:""}','fields:{quantity},intent:submit')
 page,errors=open_page(browser,make_page(src));submit=page.get_by_role('button',name='Submit');inp=page.locator('input[name=quantity]')
 page.get_by_role('button',name='Observe').click();page.wait_for_function("document.body.innerText.includes('ready')");assert submit.is_disabled()
 inp.fill('1.5');page.wait_for_function("!document.querySelector('button[type=submit]').disabled")
 page.get_by_role('button',name='Observe').click();page.wait_for_function("document.body.innerText.includes('busy')");assert submit.is_disabled()
 page.get_by_role('button',name='Observe').click();page.wait_for_function("document.body.innerText.includes('ready')");assert not submit.is_disabled();assert errors==[];page.close()

def test_string_observation_to_number(browser):
 src=NUMBER_SRC.replace('const result=dsl.state.derived("result",text);','const result=dsl.state.derived("result",text);const observed=dsl.state.derived("observed",dsl.field.record({value:text}));const observer=dsl.capability.external("fixture-observer",{risk:"external-read",description:"observe"});observer.operation("observe","observeFixture",{result:dsl.field.record({value:text})});const observe=dsl.intent.capabilityRequest("observe",observer,{operation:"observe",resultTo:observed});')
 src=src.replace('submitLabel:"Submit",intent:submit}','submitLabel:"Submit",intent:submit,acceptResult:{quantity:{state:observed,field:"quantity",pick:"value",whenIntent:observe}}}')
 src=src.replace('dsl.surface.text("result"','dsl.surface.action("observe",{label:"Observe",intent:observe}),dsl.surface.text("result"')
 src=src.replace('states:[result],capabilities:[cap],intents:[submit]','states:[result,observed],capabilities:[cap,observer],intents:[submit,observe]')
 page,errors=open_page(browser,make_page(src));submit=page.get_by_role('button',name='Submit');inp=page.locator('input[name=quantity]')
 for value,disabled in [('1.5',False),('',True),('abc',True),('0.4',True),('2.6',True),('0.5',False),('2.5',False)]:
  page.evaluate(f"window.__obsValue={value!r}");page.get_by_role('button',name='Observe').click();page.wait_for_function(f"document.querySelector('button[type=submit]').disabled==={str(disabled).lower()}");assert submit.is_disabled()==disabled and inp.input_value()==(value if value not in ('','abc') else ''),(value,inp.input_value())
 page.evaluate("window.__obsValue='1.5'");page.get_by_role('button',name='Observe').click();page.wait_for_function("!document.querySelector('button[type=submit]').disabled");submit.click();page.wait_for_function("window.__inv0.filter(r=>r.operation==='submit').length===1");assert page.evaluate("window.__inv0.find(r=>r.operation==='submit').arguments.quantity") == 1.5;assert errors==[];page.close()
def test_number_zero_and_direct_string(browser):
 src=NUMBER_SRC.replace('minimum(0.5)','minimum(0)')
 page,errors=open_page(browser,make_page(src));inp=page.locator('input[name=quantity]');submit=page.get_by_role('button',name='Submit')
 inp.fill('0');page.wait_for_function("!document.querySelector('button[type=submit]').disabled");assert inp.input_value()=='0'
 refused=page.evaluate("window.__apps[0].execute('intent:submit',{quantity:'1.5'}).then(r=>JSON.stringify(r)).catch(e=>String(e.message||e))");assert 'failed' in refused or 'refused' in refused,refused
 assert errors==[];page.close()

def binding_src(field_expr):
 src=NUMBER_SRC.replace('dsl.field.number().minimum(0.5).maximum(2.5)',field_expr)
 src=src.replace('const result=dsl.state.derived("result",text);','const result=dsl.state.derived("result",text);const observed=dsl.state.derived("observed",dsl.field.record({value:text}));const observer=dsl.capability.external("fixture-observer",{risk:"external-read",description:"observe"});observer.operation("observe","observeFixture",{result:dsl.field.record({value:text})});const observe=dsl.intent.capabilityRequest("observe",observer,{operation:"observe",resultTo:observed});')
 src=src.replace('submitLabel:"Submit",intent:submit}','submitLabel:"Submit",intent:submit,acceptResult:{quantity:{state:observed,field:"quantity",pick:"value",whenIntent:observe}}}')
 src=src.replace('dsl.surface.text("result"','dsl.surface.action("observe",{label:"Observe",intent:observe}),dsl.surface.text("result"')
 return src.replace('states:[result],capabilities:[cap],intents:[submit]','states:[result,observed],capabilities:[cap,observer],intents:[submit,observe]')
def observe_value(page,value):
 page.evaluate(f"window.__obsValue={value!r}");page.get_by_role('button',name='Observe').click()
def test_observation_zero_vs_unavailable(browser):
 page,errors=open_page(browser,make_page(binding_src('dsl.field.number().minimum(0)')));submit=page.get_by_role('button',name='Submit');inp=page.locator('input[name=quantity]')
 observe_value(page,'0');page.wait_for_function("!document.querySelector('button[type=submit]').disabled");assert inp.input_value()=='0'
 observe_value(page,'');page.wait_for_function("document.querySelector('button[type=submit]').disabled");assert inp.input_value()=='';assert errors==[];page.close()
def test_observation_fractional_integer(browser):
 page,errors=open_page(browser,make_page(binding_src('dsl.field.integer().minimum(0).maximum(3)')));submit=page.get_by_role('button',name='Submit');inp=page.locator('input[name=quantity]')
 observe_value(page,'1.5');page.wait_for_function("document.querySelector('button[type=submit]').disabled");assert inp.input_value()=='1.5' and submit.is_disabled()
 observe_value(page,'2');page.wait_for_function("!document.querySelector('button[type=submit]').disabled");assert inp.input_value()=='2';assert errors==[];page.close()

def test_not_equals_truth_table(browser):
 src=G.replace('enabledWhen:{state:status,equals:"ready"}','enabledWhen:{all:[{state:status,notEquals:"busy"},{state:status,notEquals:""}]}')
 page,errors=open_page(browser,make_page(src));page.locator('input').fill('Alice');submit=page.get_by_role('button',name='Submit')
 assert submit.is_disabled()
 for value,disabled in [('ready',False),('busy',True),('ready',False)]:
  page.get_by_role('button',name='Observe').click();page.wait_for_timeout(300);assert submit.is_disabled()==disabled,(value,page.inner_text('body'))
 assert errors==[];page.close()
