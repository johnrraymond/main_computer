"""MCEL operational presentation: explicit causal order, never role heuristics."""
from pathlib import Path
import shutil
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[1]
PLANNER = ROOT / 'main_computer/web/applications/scripts/mcel-semantic-layout-inference.js'


def test_operational_planner_orders_explicit_edges_and_rejects_invalid_contracts():
    node = shutil.which('node')
    assert node, 'Node is required to exercise the actual production planner'
    script = r'''
const assert=require('node:assert/strict');
require(process.argv[1]);
const p=globalThis.McelSemanticLayoutInference.planOperationalPresentation;
const steps=[
  {id:'receipt',role:'result',after:['authorize']},
  {id:'authorize',role:'command',after:['review']},
  {id:'review',role:'review',after:['quote']},
  {id:'quote',role:'command',after:['target']},
  {id:'target',role:'context'}];
const groups=[{id:'transfer',steps}, {id:'setup',steps:[
  {id:'connect',role:'command'}, {id:'blocked',role:'prerequisite',remediation:['quote']}]}];
const before=JSON.stringify(groups);
assert.deepEqual(p(groups)[0].order,['target','quote','review','authorize','receipt']);
assert.equal(JSON.stringify(groups),before);
assert.deepEqual(p([]),[]);
const check=(mutate,expected)=>{const copy=JSON.parse(before);mutate(copy);assert.throws(()=>p(copy),expected);};
check(g=>g[0].steps[4].after=['receipt'],/cyclic/);
check(g=>g[0].steps[4].after=['missing'],/invalid local ordering/);
check(g=>g[0].steps[4].after=['connect'],/invalid local ordering/);
check(g=>g[1].steps[1].remediation=['receipt'],/invalid remediation/);
check(g=>g[1].steps[1].remediation=['missing'],/invalid remediation/);
check(g=>g[1].steps[1].id='target',/duplicate operational step/);
check(g=>g[1].steps[1].role='unknown',/invalid or duplicate/);
check(g=>g[1].id='transfer',/invalid operational group/);
// Stable authored order is retained when no causal edge exists. A result
// may precede a command if it is review evidence for a separate operation.
assert.deepEqual(p([{id:'independent',steps:[{id:'a',role:'result'},
  {id:'b',role:'command'}]}])[0].order,['a','b']);
console.log('operational graph verified: review between commands; cycles, missing refs, cross-group local edges and bad roles refused');
'''
    result = subprocess.run([node, '-e', script, str(PLANNER)], capture_output=True, text=True)
    assert result.returncode == 0, f'{result.stdout}\n{result.stderr}'


def test_operational_dom_mount_preserves_identity_and_refuses_invalid_graph():
    pw = pytest.importorskip('playwright.sync_api')
    executable = shutil.which('chromium') or shutil.which('chromium-browser')
    with pw.sync_playwright() as driver:
        browser = driver.chromium.launch(headless=True, **({'executable_path': executable} if executable else {}))
        try:
            page = browser.new_page()
            page.set_content('''<main id="root"><section data-mcel-operation-group="generic">
              <output data-mcel-operation-step="result" data-mcel-operation-role="result" data-mcel-operation-after="run">Result</output>
              <button id="run" data-mcel-operation-step="run" data-mcel-operation-role="command">Run</button>
              </section></main>''')
            page.add_script_tag(path=str(PLANNER))
            result = page.evaluate('''() => {
              const root=document.querySelector('#root'),button=document.querySelector('#run');
              let clicks=0;button.addEventListener('click',()=>clicks++);
              const first=McelSemanticLayoutInference.mountOperationalPresentation(root);
              const same=button===document.querySelector('#run');
              button.click();button.focus();
              const second=McelSemanticLayoutInference.mountOperationalPresentation(root);
              const focus=document.activeElement===button;
              const out=root.querySelector('output');out.dataset.mcelOperationAfter='missing';
              let refused=false;try{McelSemanticLayoutInference.mountOperationalPresentation(root)}catch(e){refused=/invalid local ordering/.test(e.message)}
              return {first,second,same,focus,clicks,refused,order:[...root.querySelector('section').children].map(e=>e.dataset.mcelOperationStep)};
            }''')
            assert result['first'] == result['second'] == [{'id':'generic','order':['run','result']}]
            assert result['same'] and result['focus'] and result['refused']
            assert result['clicks'] == 1 and result['order'] == ['run','result']
        finally:
            browser.close()


def test_native_regions_use_shared_causal_planner():
    node = shutil.which('node')
    assert node
    script = r'''
const assert=require('node:assert/strict');
require(process.argv[1]);
const p=globalThis.McelSemanticLayoutInference.planNativeOperationalPresentation;
const ref=ref=>({ref});
const nodes=new Map([
 ['review',{id:'review',nodeKind:'state-value',value:{state:ref('quote-state')}}],
 ['receipt',{id:'receipt',nodeKind:'state-value',value:{state:ref('receipt-state')}}],
 ['quote',{id:'quote',nodeKind:'control',intent:ref('quote-intent')}],
 ['submit',{id:'submit',nodeKind:'control',intent:ref('submit-intent'),enabledWhen:{state:ref('quote-state'),equals:true}}]
]);
const intents=new Map([
 ['quote-intent',{resultBindings:[{target:ref('quote-state')}]}],
 ['submit-intent',{resultBindings:[{target:ref('receipt-state')}]}]
]);
const regions=new Map(['one','two'].map(id=>[id,{id,members:['receipt','submit','review','quote'].map(ref)}]));
const result=p(regions,nodes,intents);
assert.deepEqual(result.plan,['one','two'].map(id=>({id,order:['quote','review','submit','receipt']})));
assert.deepEqual(result.ambiguous,[]);
'''
    result = subprocess.run([node, '-e', script, str(PLANNER)], capture_output=True, text=True)
    assert result.returncode == 0, f'{result.stdout}\n{result.stderr}'


def test_worker_uses_native_common_boundary():
    from main_computer.mcel_worker_application import compile_worker_application
    runtime = (PLANNER.parent / 'mcel-semantic-operational-runtime.js').read_text()
    worker = (ROOT / 'main_computer/mcel_worker_application.py').read_text()
    assert 'for (const m of operationalMembers(r))' in runtime
    assert 'app.attachPresentationSurface(' not in worker
    assert 'mountOperationalPresentation(walletPanel)' not in worker
    ir,_=compile_worker_application(ROOT)
    assert any(n['id']=='surface-node:worker.wallet-connect' for n in ir['surfaces'][0]['nodes'])
    assert all(n['id']!='surface-node:worker.wallet-compat-anchor' for n in ir['surfaces'][0]['nodes'])
