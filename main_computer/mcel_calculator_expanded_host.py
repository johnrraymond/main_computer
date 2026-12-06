"""Canonical paired semantic Calculator route.

All controls, data and authority originate in the paired authored DSL/HTML.
The host only chooses the already-existing Calculator engines and provides
shared purpose-based styling (no authored fixed layout tree).
"""
from __future__ import annotations
import json
from pathlib import Path

from main_computer.mcel_applications_registry import attach_inert_presentation, CONTROLLER_JS
from main_computer.mcel_dsl_compiler import compile_dsl_application
from main_computer.mcel_phase2c_candidate_host import ROOT, CandidateHostError

SOURCE = Path('mcel_apps/calculator/application.js')
ROUTE = '/applications/calculator'
ASSETS = [
    'main_computer/web/applications/scripts/calculator-core.js',
    'main_computer/web/applications/scripts/calculator-capabilities.js',
    'main_computer/web/applications/scripts/calculator-view-model.js',
    'main_computer/web/applications/scripts/dom-bindings/chat-console.js',
    'main_computer/web/applications/scripts/chat-thread-store.js',
    'main_computer/web/applications/scripts/chat-thread-controller.js',
    'main_computer/web/applications/scripts/chat-console-state.js',
    'main_computer/web/applications/scripts/mcel-resource-navigation.js',
    'main_computer/web/applications/scripts/chat-console.js',
    # The calculator embeds the *shared* semantic Chat Console. The promoted
    # standalone HTML must load the same composition runtime as the main SPA.
    'main_computer/web/applications/scripts/mcel-semantic-layout-inference.js',
    'main_computer/web/applications/scripts/mcel-semantic-chat-console.js',
    'main_computer/web/applications/scripts/mcel-contract.js',
    'main_computer/web/applications/scripts/mcel-law-registry.js',
    'main_computer/web/applications/scripts/mcel-style-law.js',
    'main_computer/web/applications/scripts/mcel-semantic-color-presentation.js',
    'main_computer/web/applications/scripts/mcel-semantic-operational-runtime.js',
    'main_computer/web/applications/scripts/mcel-diagnostic-early-bootstrap.js',
    'main_computer/web/applications/scripts/mcel-diagnostic-plugins.js',
    'main_computer/web/applications/scripts/mcel-reactivity-shadow-plugin.js',
    'main_computer/web/applications/scripts/mcel-self-diagnosis.js',
    'main_computer/web/applications/scripts/mcel-diagnostic-evidence.js',
    'main_computer/web/applications/scripts/mcel-diagnostics-counter-widget.js',
    'main_computer/web/applications/scripts/mcel-calculator-expanded-port.js',
]
INTENT_OPS = {
    'evaluate':('calculator-core','evaluate','evaluateCalculatorExpression'),
    'draw-graph':('calculator-core','graph','sampleGraphExpression'),
    'evaluate-symbolic':('calculator-service','mathics','evaluateMathics'),
    'edit-graph-expression':('calculator-core','edit-graph','editGraphExpression'),
    'clear-symbolic':('calculator-core','clear-symbolic','clearSymbolic'),
    'calculator-chat':('calculator-service','chat','calculatorEmbeddedChat'),
}

def compile_expanded(repo: Path = ROOT) -> dict:
    report=compile_dsl_application(repo/SOURCE)
    if not report.valid or not report.normalized_ir:
        raise CandidateHostError(f'Expanded paired source invalid: {report.diagnostics}')
    ir=report.normalized_ir
    if ir.get('application',{}).get('appId') != 'calculator' or ir.get('layouts'):
        raise CandidateHostError('expanded candidate identity/layout invalid')
    sf=ir.get('surfaces',[])
    if len(sf)!=1 or not sf[0].get('interfaceIntent',{}).get('hierarchy'):
        raise CandidateHostError('expanded candidate missing authored semantic hierarchy')
    intents={i['id']:i for i in ir.get('intents',[])}
    if set(intents)!={*(f'intent:{k}' for k in INTENT_OPS), 'intent:switch-mode'}:
        raise CandidateHostError('expanded candidate intents changed')
    caps={c['id']:c for c in ir.get('capabilities',[])}
    effects={e['id']:e for e in ir.get('effects',[])}
    if set(caps) != {'capability:calculator-core','capability:calculator-service'} or len(effects)!=len(INTENT_OPS):
        raise CandidateHostError('expanded candidate capability set changed')
    for cap in caps.values():
        if cap.get('risk')!='external-read':raise CandidateHostError('expanded capability authority changed')
    for name,(cap_name,op_name,method) in INTENT_OPS.items():
        intent=intents[f'intent:{name}']
        effect=effects.get(f'effect:{name}.request')
        cap=caps[f'capability:{cap_name}']
        operation=next((o for o in cap['operations'] if o['name']==op_name),None)
        if not effect or not operation or (intent.get('operationKind'), intent.get('operation'), intent.get('runtimeMethod'), intent.get('risk')) != ('capability',op_name,method,'external-read'):
            raise CandidateHostError(f'expanded operation changed: {name}')
        if effect.get('owner')!={'ref':intent['id']} or effect.get('authority')!={'ref':cap['id']} or effect.get('target')!={'ref':cap['id']} or effect.get('risk')!='external-read' or operation.get('risk')!='external-read' or operation.get('runtimeMethod')!=method:
            raise CandidateHostError(f'expanded operation authority changed: {name}')
    return ir

def render_expanded_page(repo: Path = ROOT, *, promoted: bool = False) -> str:
    from main_computer.mcel_chat_console_host import compile_chat_console
    ir=compile_expanded(repo)
    payload=json.dumps(ir,ensure_ascii=False,separators=(',',':')).replace('<','\\u003c')
    chat_layout_payload=json.dumps(compile_chat_console(repo),ensure_ascii=False,separators=(',',':')).replace('<','\\u003c')
    def asset(path):
        script=(repo/path).read_text(encoding='utf8')
        if '</script' in script.lower():raise CandidateHostError('asset script termination')
        return '<script>\n'+script+'\n</script>'
    presentation_asset = str(CONTROLLER_JS)
    assets = list(ASSETS)
    if promoted and (repo / CONTROLLER_JS).is_file():
        assets.insert(assets.index('main_computer/web/applications/scripts/mcel-semantic-operational-runtime.js'), presentation_asset)
    scripts='\n'.join(asset(Path(x)) for x in assets)
    background_css=(repo/'main_computer/web/applications/styles/mcel-semantic-workbench.css').read_text(encoding='utf8')
    background_css+='\n'+(repo/'main_computer/web/applications/styles/chat-console.css').read_text(encoding='utf8')
    background_css+='\n'+(repo/'main_computer/web/applications/styles/mcel-semantic-chat-console.css').read_text(encoding='utf8')
    background_css+='\n'+(repo/'main_computer/web/applications/styles/mcel-calculator-graph-inspection.css').read_text(encoding='utf8')
    background_css+='\n'+(repo/'main_computer/web/applications/styles/mcel-semantic-color-diagnostics.css').read_text(encoding='utf8')
    background_css+='\n'+(repo/'main_computer/web/applications/styles/mcel-diagnostics-counter-widget.css').read_text(encoding='utf8')
    if '</style' in background_css.lower():
        raise CandidateHostError('style termination')
    # Declare the host canvas scheme before any runtime executes. Theme and
    # Chrome still own the actual mounted presentation (including light themes).
    page = '''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="color-scheme" content="dark"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>MCEL Semantic Calculator · Expanded</title>
<style>''' + background_css + '''</style></head><body class="mcel-expert-page">
<div id="mcel-expanded-root" aria-label="Generated semantic Calculator"></div><div id="mcel-expanded-diagnostic" role="status" aria-live="polite"></div>
<script id="mcel-expanded-ir" type="application/json">''' + payload + '''</script><script id="mcel-chat-embedded-ir" type="application/json">''' + chat_layout_payload + '</script>\n' + scripts + '''<script>
(function(){"use strict";
 const status=document.getElementById('mcel-expanded-diagnostic');
 try {
   const ir=JSON.parse(document.getElementById('mcel-expanded-ir').textContent);
   const chatLayoutIr=JSON.parse(document.getElementById('mcel-chat-embedded-ir').textContent);
   const port=McelCalculatorExpandedPort.create({core:MainComputerCalculatorCore,
     services:MainComputerCalculatorCapabilities,chatLayoutIr});
   const root=document.getElementById('mcel-expanded-root');
   root.addEventListener('mcel:view-transition',event=>{
     if(event.detail?.stateId!=='state:mode')return;
     port.setCalculatorMode(event.detail?.value);
     if(event.detail?.value!=='symbolic'||event.detail?.workspaceRestore===true)return;
     status.textContent='Loading Mathics…';
     status.removeAttribute('data-error');
     void port.prepareMathics().then(()=>{
       status.textContent='Mathics ready';
     }).catch(error=>{
       status.dataset.error='true';
       status.textContent='Mathics unavailable: '+String(error?.message||error);
     });
   });
   const app=McelSemanticOperationalRuntime.mount(root,ir,{capabilities:port,presentation:'expert',calculatorWorkspaceAddress:location.pathname==='/applications/calculator'});
   window.MCELDiagnosticsCounterWidget?.mountSemantic(ir.application.appId,root,ir,chatLayoutIr);
   window.__mcelExpanded=Object.freeze({app,appId:ir.application.appId});
   status.textContent='Semantic Calculator ready';
 } catch(e){status.dataset.error='true';status.textContent='Calculator refused: '+String(e?.message||e);}
})();
</script></body></html>'''
    if promoted:
        page = page.replace('MCEL Semantic Calculator · Expanded</title>', 'Main Computer Calculator</title>')
    return attach_inert_presentation(page, repo, "calculator", "mcel-expanded-root", promoted=promoted)
