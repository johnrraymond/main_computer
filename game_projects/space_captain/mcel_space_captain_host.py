"""Isolated MCEL Space Captain candidate. Only observes verified SC28A journals."""
from __future__ import annotations
import json
from pathlib import Path
from main_computer.mcel_app_compile import compile_application
from main_computer.mcel_knowledge.semantic_template_pipeline import plan_semantic_workspace, verify_semantic_workspace_plan
from main_computer.mcel_phase2c_candidate_host import COLOR_LAW_ASSETS

ROOT=Path(__file__).resolve().parents[2]
GAME_ROOT=ROOT/'game_projects/webgl-demo'
SCRIPTS=Path('main_computer/web/applications/scripts')
STYLE=Path('main_computer/web/applications/styles/mcel-semantic-workbench.css')
VIS=Path('game_projects/webgl-demo/web/scripts/mcel-space-captain-visualization.js')
INSTRUMENTS=SCRIPTS/'mcel-semantic-instruments-shim.js'
INSTRUMENT_STYLE=Path('main_computer/web/applications/styles/mcel-semantic-instruments-shim.css')
INSTRUMENT_SPEC=Path('mcel_apps/space-captain/instruments.json')

def read_replay(report_path:Path):
    report_path=report_path.resolve(); folder=report_path.parent
    report=json.loads(report_path.read_text(encoding='utf-8'))
    if report.get('schema')!='nanojev.sc28a.captain-smoke.v1' or report.get('status')!='SMOKE_COMPLETE':
        raise ValueError('Requires a completed SC28A native smoke report')
    world_map=json.loads((folder/'astrometric.json').read_text(encoding='utf-8'))
    worlds={}
    initial=json.loads((folder/'initial.json').read_text(encoding='utf-8'))
    ids={n['systemId'] for n in world_map['systems']}
    if ids!={n['id'] for n in initial['systems']}:raise ValueError('Map identity mismatch')
    for w in report['worlds']:
        name=w['arm']
        if name not in ('control','captain-fixture') or name in worlds:raise ValueError('Unexpected replay world')
        frames=[json.loads(l) for l in (folder/name/'surface.jsonl').read_text(encoding='utf-8').splitlines()]
        if len(frames)!=w['replayTransitions']+1 or frames[0]['state']!=initial:raise ValueError('Replay coverage/initial-state mismatch')
        records=[json.loads(l) for l in (folder/name/'trajectory.jsonl').read_text(encoding='utf-8').splitlines()]
        # SC28A itself verifies native replay; independently bind event sequence and post-state below.
        if len(records)!=len(frames)-1:raise ValueError('Native trajectory receipt count mismatch')
        for i,f in enumerate(frames):
            if f['step']!=i or {n['id'] for n in f['state']['systems']}!=ids:raise ValueError('Frame identity mismatch')
            if i:
                native=records[i-1]
                if native['state']!=f['state'] or native['kind']!=f['kind'] or any(native.get(k)!=f['event'].get(k) for k in ('actor','key','receipt','summary')):raise ValueError('Frame/native receipt mismatch')
        worlds[name]=frames
    if set(worlds)!= {'control','captain-fixture'}:raise ValueError('Missing matched world')
    return {'schema':'space-captain.observation.v1','map':world_map,'worlds':worlds,'status':report['status']}

def safe_json(value):return json.dumps(value,ensure_ascii=False,allow_nan=False,separators=(',',':')).replace('<','\\u003c')

def generate(data,repo=ROOT):
    result=compile_application(app_id='space-captain',repo_root=repo)
    if not result.valid:raise ValueError(result.diagnostics)
    ir=result.report['normalizedIr'];plan=plan_semantic_workspace(ir,repo);verify_semantic_workspace_plan(ir,plan,repo)
    if ir['application']['appId']!='space-captain' or ir['layouts'] or any(e['risk']!='external-read' for e in ir['effects']):raise ValueError('Observation authority changed')
    def script(p):
        s=(repo/p).read_text(encoding='utf-8');assert '</script' not in s.lower();return '<script>\n'+s+'\n</script>'
    assets=[*COLOR_LAW_ASSETS,SCRIPTS/'mcel-semantic-layout-inference.js',SCRIPTS/'mcel-semantic-operational-runtime.js',INSTRUMENTS,VIS]
    css=(repo/STYLE).read_text(encoding='utf-8')+'\n'+(repo/INSTRUMENT_STYLE).read_text(encoding='utf-8')
    instruments=json.loads((repo/INSTRUMENT_SPEC).read_text(encoding='utf-8'))
    assert '</style' not in css.lower()
    # Only the specialized visualization owns its own glyph/toolbar styling.
    css+='''\nbody{margin:0;padding:14px} .sc-map{min-width:0}.sc-map-stage{overflow:hidden;border:1px solid #334b61;border-radius:8px;background:#0b1421}.sc-map-stage svg{display:block;width:100%;height:auto;max-height:54vh;min-height:230px}.sc-toolbar{display:flex;flex-wrap:wrap;align-items:center;gap:7px;margin:8px 0;font-size:13px}.sc-toolbar label{display:flex;align-items:center;gap:5px}.sc-toolbar button,.sc-toolbar select{background:#1d3043;color:#eaf2f6;border:1px solid #45617a;border-radius:5px;font:inherit;padding:6px}.sc-toolbar input{min-width:60px;flex:1}.sc-legend{display:flex;flex-wrap:wrap;gap:12px;font-size:12px;margin:8px 0}.sc-event{border-left:3px solid #f5d28a;padding:8px 10px;background:#1a2a38;margin:4px 0;font-weight:600}.sc-event small{display:block;color:#f5d28a;font-size:12px;margin-top:5px}.sc-toolbar select{max-width:100%;min-width:0}.sc-map-stage [role=button]{cursor:pointer}.sc-map-stage [role=button]:focus{outline:2px solid white}'''
    page='<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Space Captain · MCEL smoke</title><style>'+css+'</style></head><body class="mcel-workbench-page"><div id="mcel-workbench" aria-label="Generated Space Captain"></div><div id="mcel-workbench-status" role="status"></div>'
    for k,v in [('ir',ir),('plan',plan),('replay',data),('instruments',instruments)]:page+=f'<script type="application/json" id="sc-{k}">{safe_json(v)}</script>'
    page+='\n'.join(script(p) for p in assets)
    page+='''<script>
window.__scReady=(async()=>{const root=document.getElementById('mcel-workbench'),status=document.getElementById('mcel-workbench-status');const load=k=>JSON.parse(document.getElementById('sc-'+k).textContent);const ir=load('ir'),plan=load('plan'),data=load('replay');let projected={},revision=0,work=Promise.resolve();const fields=['map-status','system-detail','civilizations','activity'];const permitted=r=>r.appId==='space-captain'&&r.capabilityId==='capability:game-observation'&&r.risk==='external-read'&&fields.includes(r.operation)&&r.intentId==='intent:read-'+r.operation&&r.effectId==='effect:read-'+r.operation+'.request'&&r.runtimeMethod==='read'+r.operation.split('-').map(s=>s[0].toUpperCase()+s.slice(1)).join('')&&Object.keys(r.arguments).length===0;
const app=McelSemanticOperationalRuntime.mount(root,ir,{expectedAppId:'space-captain',presentation:'expert',workspacePlan:plan,capabilities:{authorize:async r=>permitted(r),invoke:async r=>{if(!permitted(r))throw Error('Observation denied');return projected[r.operation];}}});const region=root.querySelector('[data-mcel-region="interface-region:space-captain.galaxy"]');if(!region)throw Error('Missing generated map region');const instruments=McelSemanticInstrumentsShim.mount(root,ir,app,load('instruments'));const visual=McelSpaceCaptainVisualization.mount(region,data,(f,id,previous,mapPerspective)=>{const snapshot=McelSpaceCaptainVisualization.observations(f,id,previous,data.playerPolity??null,mapPerspective),rev=++revision;work=work.then(async()=>{if(rev!==revision)return;projected=snapshot;for(const field of fields){if(rev!==revision)return;const result=await app.execute('intent:read-'+field);if(result?.disposition!=='completed')throw Error('Read '+field+' '+JSON.stringify(result));if(field==='civilizations')instruments.refresh();}});},load('instruments').mapGlyphs);window.__scApp={app,visual,settled:()=>work};await work;status.textContent=data.origins?'MCEL generated origins replay · '+data.sourceMode+' · '+data.replayVerified+' native transitions verified · omniscient observer available with fog off · fog on filters map and readouts · '+(data.activeTechniques.length?data.activeTechniques.join(', ')+' · ':'')+'early intelligence not qualified':'MCEL generated observation surface · replay only · omniscient';return true;})().catch(e=>{document.getElementById('mcel-workbench-status').textContent='MCEL mount refused: '+e.message;throw e;});
</script></body></html>'''
    return page,result.report,plan
