"""Canonical MCEL Revision Control host. The paired package owns the UI contract."""
from __future__ import annotations
import json
from pathlib import Path
import re
from main_computer.mcel_dsl_compiler import compile_dsl_application
from main_computer.mcel_knowledge.semantic_template_pipeline import plan_semantic_workspace, verify_semantic_workspace_plan
from main_computer.mcel_applications_registry import attach_inert_presentation, CONTROLLER_JS
from main_computer.mcel_navigation_contract import revision_control_navigation_routes
from main_computer.mcel_phase2c_candidate_host import ROOT, CandidateHostError

BASE='main_computer/web/applications/scripts/'
PORT=BASE+'mcel-revision-control-ports.js'
ASSETS=(BASE+'mcel-resource-navigation.js',BASE+'mcel-diagnostic-early-bootstrap.js',
        BASE+'mcel-diagnostic-plugins.js',BASE+'mcel-reactivity-shadow-plugin.js',
        BASE+'mcel-app-parity-trace-plugin.js',BASE+'mcel-semantic-layout-inference.js',
        BASE+'mcel-contract.js',BASE+'mcel-law-registry.js',BASE+'mcel-style-law.js',
        BASE+'mcel-semantic-color-presentation.js',str(CONTROLLER_JS),
        BASE+'mcel-semantic-operational-runtime.js',PORT,BASE+'mcel-revision-control-bootstrap.js')
CSS='main_computer/web/applications/styles/mcel-semantic-workbench.css'


def compile_revision_control(repo: Path=ROOT):
    report=compile_dsl_application(repo/'mcel_apps/revision-control/application.js',write_candidate=False)
    if not report.valid or report.normalized_ir is None:
        raise CandidateHostError(f'Revision Control paired source invalid: {report.diagnostics}')
    ir=report.normalized_ir
    if ir['application']['appId']!='revision-control' or ir['layouts'] or len(ir['surfaces'])!=1:
        raise CandidateHostError('Revision Control identity or authored layout invalid')
    states={s['id']:s for s in ir['states']}; routes=revision_control_navigation_routes()
    if states['state:view']['schema']['enum']!=list(routes):
        raise CandidateHostError('Revision Control view/route mismatch')
    caps={c['id']:c for c in ir['capabilities']}; effects={e['id']:e for e in ir['effects']}
    if set(caps)!={'capability:revision-observer','capability:revision-executor'}:
        raise CandidateHostError('Unexpected Revision Control authority')
    port=(repo/PORT).read_text(encoding='utf-8')
    match=re.search(r'const specs=Object.freeze\((\{.*?\})\);',port,re.S)
    if not match: raise CandidateHostError('Missing exact port allowlist')
    specs=json.loads(match.group(1)); observed={}
    for intent in ir['intents']:
        if intent['operationKind']!='capability':
            if intent['risk']!='local-state' or intent.get('effectRefs'):
                raise CandidateHostError('Invalid local interaction')
            continue
        risk=intent['risk']; name=intent['operation']; ident=intent['id']
        args=sorted([i['sourceName'] for i in intent['input']]+[i['name'] for i in intent['requestArguments']])
        if risk not in ('external-read','consequential') or len(intent['effectRefs'])!=1:
            raise CandidateHostError(f'Invalid capability risk: {ident}')
        cap_id='capability:revision-'+('executor' if risk=='consequential' else 'observer')
        effect=effects[intent['effectRefs'][0]['ref']]
        if effect['owner']!={'ref':ident} or effect['target']!={'ref':cap_id} or effect['authority']!={'ref':cap_id} or effect['risk']!=risk or effect['effectKind']!='capability-request' or caps[cap_id]['risk']!=risk:
            raise CandidateHostError(f'Authority mismatch: {ident}')
        if not any(o['name']==name and o['runtimeMethod']==intent['runtimeMethod'] and o['risk']==risk for o in caps[cap_id]['operations']):
            raise CandidateHostError(f'Invalid runtime operation: {ident}')
        if risk=='consequential' and intent.get('confirmationRequired') is not True:
            raise CandidateHostError(f'Unconfirmed mutation: {ident}')
        observed[name]=[risk,args]
    if observed!=specs or len(effects)!=len(observed):
        raise CandidateHostError('Paired source and revision authority disagree')
    return ir


def render_revision_control_page(repo: Path=ROOT,*,initial_view=None):
    ir=compile_revision_control(repo); plan=plan_semantic_workspace(ir,repo)
    verify_semantic_workspace_plan(ir,plan,repo)
    routes=revision_control_navigation_routes()
    if initial_view is not None and initial_view not in routes:
        raise CandidateHostError('Invalid revision workspace')
    def payload(v): return json.dumps(v,ensure_ascii=False,separators=(',',':')).replace('<','\\u003c')
    def asset(path,tag):
        s=(repo/path).read_text(encoding='utf-8')
        if f'</{tag}' in s.lower(): raise CandidateHostError(f'Unsafe {tag} asset: {path}')
        return f'<{tag}>\n{s}\n</{tag}>'
    scripts='\n'.join(asset(p,'script') for p in ASSETS)
    page=f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Revision Control</title>{asset(CSS,'style')}</head>
<body class="mcel-workbench-page"><div id="mcel-workbench" aria-label="Revision Control"></div><div id="mcel-workbench-status" role="status" aria-live="polite"></div>
<script type="application/json" id="mcel-workbench-ir">{payload(ir)}</script>
<script type="application/json" id="mcel-workbench-plan">{payload(plan)}</script>
<script type="application/json" id="mcel-revision-navigation">{payload({'routes':routes,'initialPath':routes[initial_view or 'overview'],'groups':[{'label':'Repository','values':[v for v in routes if v not in ('repositories','groups','operations','binaries')]},{'label':'Management','values':['repositories','groups','operations','binaries']}]})}</script>
{scripts}
<script>window.__mcelAppMountReady=McelRevisionControlBootstrap.start();</script></body></html>'''
    return attach_inert_presentation(page,repo,'revision-control','mcel-workbench',promoted=True)
