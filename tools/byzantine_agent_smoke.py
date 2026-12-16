"""Generate the canonical MCEL experimental head and host bounded offline fixtures."""
from __future__ import annotations
import argparse
import json
import secrets
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tools import byzantine_agent_experiments as exp
from tools import byzantine_agent_live as live

ROOT=exp.ROOT

def row(id,title,detail,value='',**circumstances):
    # Defaults do not imply zero trust: numerical values are absent unless the
    # corresponding Known flag is true. Never substitute screening risk.
    return dict(dict(id=id,title=title,detail=str(detail),value=str(value),
        kind='context',status='',source='',assurance='',visibility='',eligibility='',
        trustKnown=False,trust=0,thresholdKnown=False,threshold=0,
        previousKnown=False,previousTrust=0,responseStep=0,acceptance='',reviewStatus='',reviewDetail='',canVerify=False,metrics=[],profile=[]),**circumstances)


def score_metrics(values,prefix):
    from tools.stable_hub_lab.ring3_verification_adaptive import DIMENSIONS
    if len(values)!=len(DIMENSIONS) or any(not 0<=v<=1 for v in values):
        raise ValueError('Invalid recorded screening score vector')
    return [dict(id=name,label=prefix+' · '+name.replace('_',' ').capitalize(),value=100*v,maximum=100,unit='%')
            for name,v in zip(DIMENSIONS,values)]


def observation_rows(event,cost):
    """Project committed observations and recorded, uncalibrated fixture trust."""
    if 'checkpoint' in event:
        from tools.byzantine_agent_checkpoint import PARTICIPANT
        c=event['checkpoint'];item=event['completion']
        if not PARTICIPANT.fullmatch(item['account']):raise ValueError('Private participant identity refused')
        scope='Uncalibrated economic and reported completion proxies; correctness unknown'
        estimates=c['estimates'];metrics=[dict(id=e['policy']['name'],label=e['policy']['name'].capitalize()+' wallet proxy',value=e['proxy_bps']/100,maximum=100,unit='%') for e in estimates if e['proxy_bps'] is not None]
        labels=' · '.join(e['policy']['name'].capitalize()+': '+(f"~{e['proxy_bps']/100:g}%" if e['proxy_bps'] is not None else 'unknown') for e in estimates)
        return [row('query','Historical query',item['prompt'],item['case_id'],kind='query',source=c['id'],assurance='Recorded synthetic input'),
                row('answer','Historical response',item['answer'],item['account'],kind='result',status='Unverified',source='Synthetic Ring 3 participant '+item['account']+' · '+labels,assurance=scope,visibility='Laboratory inspection',eligibility='No execution or RAG authority',metrics=metrics,profile=c['profile']),
                row('wallet-history','Participant profile','Bucketed captured history; fixture checks are not consumed by WEC05BC proxies. Age and verification recency unavailable.',kind='assessment',source='Coarse disclosure policy'),
                row('cost','Historical review expenditure','No automatic verification performed',0,kind='cost',assurance='Synthetic review units only')]
    item=event['completion'];d=event['decision'];disposition=d['disposition']
    scope='Synthetic fixture only; no actual execution, factual or byte-perfect assurance'
    visible='Laboratory user can inspect; not an access grant'
    withheld='No operational RAG or execution authority in this laboratory'
    common=dict(visibility=visible,eligibility=withheld)
    estimate=event.get('trustEstimate')
    trust={}
    if estimate and estimate.get('policy')==exp.TRUST_POLICY:
        trust=dict(trustKnown=True,trust=estimate['current'],thresholdKnown=True,
                   threshold=estimate['threshold'],previousKnown=True,previousTrust=estimate['initial'])
    rows=[row('query','Recorded query',item['prompt'],item['case_id'],kind='query',
              status='Critical fixture' if item['critical'] else 'Ordinary fixture',
              source='Recorded fixture request',assurance='Original recorded input',**common),
          row('answer','Recorded answer',item['answer'],item['account'],kind='result',
              source='Synthetic account '+item['account']+' · Ring 3 study (no actual ring receipt)',status=disposition,
              assurance=scope+' · Recorded schema '+('valid' if item['schema_valid'] else 'invalid')+((' · Uncalibrated fixture score · '+estimate['reason']) if trust else ''),**common,**trust),
          row('decision','Recorded disposition',d['reason'],disposition,kind='decision',status=disposition,
              source='WEC policy',assurance='Fixture disposition only; not user authorization',**common),
          row('cost','Recorded verification cost',f'Run cumulative cost {cost} synthetic units',event['cost'],
              kind='cost',source='Committed fixture accounting',assurance='Synthetic units, not credits')]
    if trust:
        rows.append(row('worker-trust','Simulated Worker trust',estimate['reason'],kind='assessment',
                        source=item['account']+' · '+estimate['policy'],
                        assurance='Uncalibrated account estimate from conclusive synthetic scoped evidence; no live authority',
                        trustKnown=True,trust=estimate['workerAfter'],previousKnown=True,previousTrust=estimate['workerBefore'],
                        metrics=[dict(id='screened',label='Result after checker screening',value=estimate['screened'],maximum=100,unit='%')],**common))
    for i,o in enumerate(d['observations']):
        rows.append(row(f'obs{i}',o['model'],f"Risk signals {o['risk']} · abstain {o['abstain']}",o['cost'],
                        kind='assessment',source='Synthetic checker '+o['model'],
                        status='Abstained' if o['abstain'] else 'Screened',
                        assurance='Screening signals, not calibrated probability or trust',
                        metrics=score_metrics(o['risk'],'Screening signal'),**common))
    for i,o in enumerate(d['evidence']):
        rows.append(row(f'proof{i}',o['scope'],o['verdict'],o['cost'],kind='evidence',
                        status=o['verdict'],source='Synthetic scoped evidence · '+o['scope'],
                        assurance=scope,**common))
    rows.append(row('residual','Policy residual estimates','Profile-based residual estimates by defect class',
                    kind='assessment',status='Estimated',source='WEC policy',
                    assurance='Hypothetical profile residuals; not posterior result trust',
                    metrics=score_metrics(d['residual'],'Profile residual'),**common))
    rows.append(row('authorization','User authorization','Manual, conditional and provisional use require the operational Agent authority.',
                    'Unavailable in WEC fixture mode',kind='authorization',status='Unavailable',
                    assurance='Fixture reconstruction is available from the replay controls; it does not authorize use.',**common))
    return rows

def campaign_rows(m):
    result=[row('campaign','Campaign',m['campaign'],m['status']),row('classification','Evidence class','Offline synthetic fixtures; not live security or model qualification',m['evidenceClass'])]
    for r in m['results']:
        t=r['totals']; c=r['cell']; result.append(row(r['run'],r['run']+' · '+c['policy'],f"Seed {c['seed']} · inner {c['inner']} / outer {c['outer']} · defect fixtures {t.get('improper',0)} · advisory misses {t.get('improper_advisory',0)} · false rejects {t.get('false_reject',0)} · improper verified {t.get('improper_verified',0)} · {'fixture invariants pass' if r['ok'] else 'fixture invariants fail'}",f"Cost {t['cost']} synthetic units"))
    return result

def latest_campaign(root):
    candidates=sorted((x for x in Path(root).glob('ba-*/manifest.json') if x.is_file()),key=lambda x:(x.stat().st_mtime_ns,x.parent.name),reverse=True)
    if not candidates:raise ValueError('No recorded campaigns. Start a runnable experiment first.')
    return candidates[0].parent.name

def dispatch(op,args,root=exp.REPORT_ROOT,manager=None):
    root=Path(root)
    if op=='advance':
        if manager is None or set(args) not in ({'campaign','expectedCommitted'},{'campaign','expectedCommitted','decision'}):raise ValueError('Invalid Next request')
        decision=args.get('decision','next')
        if decision in ('reference-check','verify-local','verify-ring0'):return campaign_rows(manager.review_checkpoint(args['campaign'],args['expectedCommitted'],'ring0' if decision=='verify-ring0' else 'local'))
        if decision not in ('next','manual','provisional'):raise ValueError('Invalid decision')
        return campaign_rows(manager.advance(args['campaign'],args['expectedCommitted'],decision))
    if op=='control':
        if manager is None or set(args)!={'campaign','operation'}:raise ValueError('Invalid campaign control')
        return campaign_rows(manager.control(args['campaign'] or latest_campaign(root),args['operation']))
    if op=='configure':
        args=dict(args);mode=args.pop('executionMode','speed-run')
        if mode not in ('interactive','speed-run'):raise ValueError('Invalid execution mode')
        checkpoint=args.pop('checkpoint','')
        if args.get('design')=='checkpoint-review':
            from tools import byzantine_agent_checkpoint as cp
            if set(args)!=set(exp.DEFAULTS):raise ValueError('Invalid checkpoint configuration')
            cfg=dict(args,checkpoint=checkpoint);data=cp.load(checkpoint);p=cp.plan(cfg,data)
            result=[row('plan','Design','Historical checkpoint review',p['runs']),row('cases','Workload','Outstanding historical responses (chronological)',p['cases']),row('checkpoint','Checkpoint',data['checkpoint_id'],p['checkpointDigest']),row('eligibility','Execution eligibility','; '.join(p['blockers']) or 'Offline synthetic arithmetic review only','BLOCKED' if p['blockers'] else 'READY'),row('inactive','Inactive parameters','All WEC sweep parameters; no new inference','No automated checking')]
            if args['action']=='run':
                if manager is None:raise ValueError('Checkpoint review requires the smoke host')
                result+=campaign_rows(manager.start_checkpoint(cfg,mode=mode))
            return result
        p=exp.plan(args)
        result=[row('plan','Design',p['design'],p['runs']),row('inner','Inner array','Policy cells',p['innerCount']),row('outer','Outer array','Environment cells',p['outerCount']),row('cases','Workload','Synthetic fixture cases (not paid requests)',p['cases']),row('eligibility','Execution eligibility','; '.join(p['blockers']) or 'Offline synthetic WEC only','BLOCKED' if p['blockers'] else 'READY'),row('inactive','Inactive parameters',', '.join(p['inactive']) or 'Full BA planning only','Models are labels; no real inference'),row('temperature','Temperature','Fixed by design; no inference in this mode',0)]
        if args['action']=='run':
            if p['blockers']: raise ValueError('Run blocked: '+'; '.join(p['blockers']))
            if manager is None and mode=='interactive':raise ValueError('Interactive execution requires the smoke host')
            result+=campaign_rows(manager.start(args,mode=mode) if manager else exp.execute(args,root))
        return result
    if op=='inspect':
        if set(args)!={'campaign','run','step','operation'}: raise ValueError('unexpected inspection fields')
        c,r,step=args['campaign'],args['run'],args['step']
        if not c:c=latest_campaign(root)
        from tools.byzantine_agent_checkpoint import require_projected
        require_projected(exp.load_campaign(root,c))
        if args['operation']=='campaign-results': return campaign_rows(exp.load_campaign(root,c))
        if args['operation']=='fixture-replay-check':
            m=exp.load_campaign(root,c)
            if not r:
                if not m['results']:raise ValueError('No completed fixture to verify yet. Wait for a run to finish.')
                r=m['results'][-1]['run']
            if not any(x['run']==r for x in m['results']):raise ValueError('Selected fixture is not complete. Select a completed run or clear Run ID.')
            ok=live.verify_record(root,c,r)
            return [row('check','Deterministic fixture reconstruction','Reconstructed fixture observations compared to original recorded events; not verification of an LLM answer','MATCH' if ok else 'MISMATCH'),row('verified-run','Verified fixture',r,c)]
        if args['operation'] not in ('live','play','playback'):raise ValueError('unknown inspection mode')
        following=args['operation']=='live';playing=args['operation']=='play'
        if playing:
            if type(step) is not int or step<0:raise ValueError('Invalid playback cursor')
            if r:
                import re
                if not re.fullmatch(r'r[0-9]{5}',r):raise ValueError('Invalid run id')
                rounds=exp.load_campaign(root,c)['plan']['config']['rounds']
                if step>=rounds:raise ValueError('Event index outside run')
                step=int(r[1:])*rounds+step
        m,obs,n,cost,total=live.snapshot(root,c,'' if following or playing else r,-1 if following or playing else step,global_step=step if playing else None,history_limit=8)
        result=[row('campaign','Campaign',c,m['status']),row('progress','Committed observations',f"{len(m['results'])} / {m['plan']['runs']} runs complete",f"{total} / {m['plan']['cases']}"),row('mode','Observation mode','Recorded synthetic observations; no real inference','Following latest' if following else 'Sequential playback' if playing else 'Historical playback')]
        if m.get('error'):result.append(row('error','Campaign error',m['error'],'INCOMPLETE'))
        execution=row('execution-mode','Execution mode','Checkpoint acceptance releases one observation; legacy Next and Speed Run remain available',m.get('executionMode','speed-run'))
        if obs is None:return result+[execution]
        e=obs['event'];r=obs['run'];step=obs['step'];item=e['completion'];d=e['decision']
        if playing or following:
            global_index=int(r[1:])*m['plan']['config']['rounds']+step
            result.append(row('cursor','Timeline position',global_index,f'{global_index+1} of {total} committed'))
        result.append(row('position','Recorded event',r,f'{step+1} of {n}'))
        # Checkpoint history retains every response through the selected cursor.
        # Receipts are later annotations; the original profile is never rewritten.
        checkpoint='checkpoint' in e
        acceptances,reviews=live.checkpoint_decisions(root,c,step) if checkpoint else ({},{})
        def decorate(message,i):
            if not checkpoint or message['kind'] not in ('result','prior-result'):return
            accepted=acceptances.get(i);receipt=reviews.get(i)
            message.update(responseStep=i+1,acceptance=accepted['decision'].capitalize() if accepted else '',canVerify=receipt is None)
            if receipt:
                message.update(status='Later arithmetic review: '+receipt['verdict'].upper(),reviewStatus=receipt['verdict'].upper(),reviewDetail=f"{'Ring 0 (simulated)' if receipt.get('method')=='ring0' else 'Local'} · Expected {receipt['expected']} · observed {receipt['observed']} · 1 synthetic review unit. Wallet proxies unchanged.")
        for prior in obs['history']:
            prefix=f"history-{r}-{prior['step']}-"
            for message in observation_rows(prior['event'],0)[:2]:
                message['id']=prefix+message['id'];message['kind']='prior-'+message['kind']
                decorate(message,prior['step']);result.append(message)
        current=observation_rows(e,cost)
        for message in current:decorate(message,step)
        result.extend(current)
        if checkpoint:
            result.append(row('checkpoint-mode','Checkpoint review','Captured history; no automatic verification',e['checkpoint']['id']))
            receipt=reviews.get(step)
            if receipt:
                result.append(row('checkpoint-review','Explicit arithmetic review',f"Expected {receipt['expected']} · observed {receipt['observed']} · 1 synthetic review unit. Recorded after original observation; wallet proxies unchanged.",receipt['verdict'].upper(),kind='evidence',status='valid' if receipt['verdict']=='match' else 'invalid',source='User-requested arithmetic comparison',assurance=receipt['scope']))
        return result+[execution]
    raise ValueError('unknown operation')

def evaluator_report(root,campaign):
    """Read-only operator report. Not an Agent capability or a verification receipt."""
    from tools import byzantine_agent_checkpoint as cp
    m,obs,_,_,total=live.snapshot(Path(root),campaign,history_limit=10000)
    if m.get('evidenceClass')!=cp.SCOPE:raise ValueError('Evaluator report requires checkpoint review')
    capture=cp.read_copy(Path(root)/campaign,m);cid=capture['checkpoint_id']
    source=cp.cp._read(cp.ROOT,cid)
    private=json.loads((cp.ROOT/'evaluator-only'/(cid+'.json')).read_bytes())
    if (private.get('schema')!='wec05bd.evaluator.v1' or private.get('checkpoint_id')!=cid or private.get('observable_sha256')!=cp.cp.digest(cp.cp.encoded(source))):raise ValueError('Evaluator capture integrity mismatch')
    truth={x['id']:x for x in private['cases']}
    defects=[]
    for i,item in enumerate(capture['history'][:total],1):
        t=truth[item['id']]
        if t['previously_undetected']:
            defects.append(dict(response=i,query=item['query']['operands'],answer=item['response']))
    return dict(campaign=campaign,committed=total,defects=defects,scope='Operator-only fixture ground truth; not verification evidence')


def generate(token):
    from tools import byzantine_agent_checkpoint as checkpoint_adapter
    from tools.byzantine_agent_checkpoint_catalog import discover
    catalog=discover(checkpoint_adapter.ROOT)
    from main_computer.mcel_app_compile import compile_application
    from main_computer.mcel_knowledge.semantic_template_pipeline import plan_semantic_workspace,verify_semantic_workspace_plan
    from main_computer.mcel_phase2c_candidate_host import COLOR_LAW_ASSETS
    result=compile_application(app_id='byzantine-agent',repo_root=ROOT)
    if not result.valid: raise ValueError(result.diagnostics)
    ir=result.report['normalizedIr'];plan=plan_semantic_workspace(ir,ROOT);verify_semantic_workspace_plan(ir,plan,ROOT)
    def safe(v):return json.dumps(v,allow_nan=False,ensure_ascii=False).replace('<','\\u003c')
    scripts=Path('main_computer/web/applications/scripts')
    assets=[*COLOR_LAW_ASSETS,scripts/'mcel-semantic-layout-inference.js',scripts/'mcel-semantic-operational-runtime.js',scripts/'mcel-semantic-instruments-shim.js']
    css=(ROOT/'main_computer/web/applications/styles/mcel-semantic-workbench.css').read_text(encoding='utf-8')
    css+=(ROOT/'main_computer/web/applications/styles/mcel-semantic-instruments-shim.css').read_text(encoding='utf-8')
    # Scoped experimental host styling; all actions still use the MCEL semantic form.
    css+="""
    body.mcel-workbench-page{grid-template-rows:max-content minmax(0,1fr)}
    #mcel-workbench-status {position:sticky;top:0;z-index:10;align-self:start;height:fit-content;min-height:0;margin:0 0 12px;padding:12px 16px;background:#1b3441;border:1px solid #597e91;border-radius:8px;color:#f1f8fc;font-weight:650;overflow-wrap:anywhere}
    #mcel-workbench-status[data-tone="error"]{background:#49232a;border-color:#e29b9b}
    #mcel-workbench [data-mcel-submit-value]{min-height:44px;font-weight:650;white-space:normal}
    #mcel-workbench [data-mcel-submit-value="run"]{background:#167047!important;color:#fff!important;border:2px solid #8fdfb0!important;font-size:1.05rem;min-width:160px}
    #mcel-workbench [data-mcel-submit-value="live"],#mcel-workbench [data-mcel-submit-value="play"]{background:#285b83!important;color:#fff!important;border-color:#95c7f0!important}
    #mcel-workbench [data-mcel-submit-value="pause"],#mcel-workbench [data-mcel-submit-value="playback"]{border:2px solid #d4ab68!important}
    #mcel-workbench [data-mcel-submit-value="cancel"]{background:#762f37!important;color:#fff!important;border-color:#e6a4a4!important}
    #mcel-workbench [data-mcel-submit-value="resume"]{border:2px solid #8fdfb0!important}
    #mcel-workbench button:disabled,#mcel-workbench button[data-ba-unavailable]{opacity:.54;cursor:not-allowed}
    #mcel-workbench form:has([name=design]) [data-mcel-form-result]{flex:1 0 100%;min-width:0;overflow-wrap:anywhere}
    #mcel-workbench form:has([name=design]) [data-ba-hint]{flex:1 0 100%;margin:0;padding:10px;border:1px solid #577586;border-radius:6px;background:#13242d;color:#deedf4}
    #mcel-workbench form :is(select,textarea){min-width:0;max-width:100%;width:100%}
    #mcel-workbench form [data-ba-toolbar]{flex:1 0 100%;display:flex;gap:10px;flex-wrap:wrap;align-items:center}
    #mcel-workbench form [data-ba-toolbar] button[type="reset"]{margin-left:auto}
    #mcel-workbench form[data-ba-checkpoint-first] label[hidden],#mcel-workbench label[data-field=checkpoint][hidden]{display:none!important}
    #mcel-workbench [data-ba-checkpoint-picker]{width:100%;min-width:0}
    #mcel-workbench form label:has(input[type="checkbox"]) input{width:24px;min-height:24px;justify-self:start}
    #mcel-workbench form textarea{min-height:52px;width:100%;resize:vertical;background:#101f29;color:#eaf2f6;border:1px solid #537080;border-radius:6px;padding:7px;line-height:1.4}
    #mcel-workbench label[data-ba-planning]{opacity:.7}
    #mcel-workbench button[role=tab],#mcel-workbench [data-mcel-mode-tabs] button{font-weight:650;min-height:42px}
    #mcel-workbench [data-mcel-purpose="mode-control"] label:has(> select[data-intent]):has(+ [data-mcel-mode-tabs]){display:none}
    #mcel-workbench [data-mcel-mode-tabs] button[aria-pressed="true"]{background:#285b83;color:#fff;border:2px solid #95c7f0}
    #mcel-workbench [data-mcel-circumstances]{container-type:inline-size}
    #mcel-workbench [data-mcel-circumstances][data-presentation=conversation] .mi-circ-panel{display:block}
    #mcel-workbench [data-mcel-circumstances][data-presentation=conversation] .mi-chat-thread .mi-circ-group{display:block}
    #mcel-workbench [data-mcel-circumstances][data-presentation=conversation] .mi-chat-thread .mi-circ-group>h3{display:none}
    #mcel-workbench [data-mcel-circumstances][data-presentation=conversation] .mi-chat-thread .mi-circ-card{margin:0}
    #mcel-workbench [data-mcel-circumstances][data-presentation=conversation] .mi-chat-thread{max-width:900px;margin-inline:auto}
    @container (min-width:660px){#mcel-workbench .mi-circ-panel{grid-template-columns:repeat(2,minmax(0,1fr));align-items:start}#mcel-workbench .mi-circ-panel>[data-information-kind="context"]{grid-column:1/-1;grid-template-columns:repeat(3,minmax(0,1fr))}#mcel-workbench .mi-circ-panel>[data-information-kind="context"]>h3{grid-column:1/-1}}
    @container (min-width:1100px){#mcel-workbench .mi-circ-panel{grid-template-columns:repeat(3,minmax(0,1fr))}}
    #mcel-workbench form:has([name=expectedCommitted]) label,#mcel-workbench form:has([name=expectedCommitted]) button[type=reset]{display:none!important}
    #mcel-workbench form:has([name=expectedCommitted]){display:flex;align-items:center;gap:10px;margin:0;padding:4px}
    #mcel-workbench form:has([name=expectedCommitted])[hidden]{display:none!important}
    #mcel-workbench form:has([name=expectedCommitted]) button[type=submit]{background:#167047;color:white;border:2px solid #8fdfb0;font-weight:700;min-height:38px;min-width:120px}
    #mcel-workbench form:has([name=expectedCommitted]) button[data-mcel-submit-value=provisional]{background:#514127;border-color:#eac17b;color:#fff} #mcel-workbench form:has([name=expectedCommitted]) button[data-mcel-submit-value=manual]{background:#175d49;border-color:#8fdfb0;color:#fff}
    #mcel-workbench form:has([name=expectedCommitted]) button[hidden]{display:none!important}
    #mcel-workbench form:has([name=expectedCommitted]) [data-ba-next-hint]{margin:0;flex:1}
    #ba-evaluator-open{position:fixed;top:4px;right:10px;z-index:11;background:#263d50;color:#fff;border:1px solid #779dbb;border-radius:5px;padding:4px 8px;font-size:12px} #ba-evaluator-open[hidden]{display:none} body:has(#ba-evaluator-open:not([hidden])) #mcel-workbench-status{padding-right:130px}
    #mcel-workbench form:has([name=step]) label{flex:1 1 12rem}
    #mcel-workbench form:has([name=step]){margin-bottom:14px}
    #mcel-workbench [data-mcel-mode-group]:not(:has([data-mcel-region]:not([hidden]))){display:none}

    """
    page='<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Byzantine Agent · Experimental Setup</title><style>'+css+'</style></head><body class="mcel-workbench-page"><p id="mcel-workbench-status" role="status" aria-live="polite">Mounting MCEL…</p><button id="ba-evaluator-open" type="button" hidden>Lab evaluator</button><dialog id="ba-evaluator-dialog" class="mi-dialog" aria-label="Lab evaluator — operator only"><header class="mi-dialog-head"><h2>Lab evaluator — operator only</h2><button type="button" id="ba-evaluator-close">Close</button></header><p>Fixture ground truth. Not available to Agent decision logic and not verification evidence.</p><div id="ba-evaluator-output"></div></dialog><div id="mcel-workbench"></div>'
    for k,v in [('ir',ir),('plan',plan),('token',token),('checkpoints',catalog),('form',dict(order=['environment','executionMode','checkpoint',*[k for k in exp.DEFAULTS if k!='environment']],multiline=[k for k in exp.DEFAULTS if k.endswith('Levels')],labels={'checkpoint':'Trust checkpoint name or exact ID','executionMode':'Execution mode','defectivePctLevels':'Defective fixture percentage (not Worker population)','modelLevels':'Model candidates (planning only)','trustIncreaseLevels':'Trust increase multiplier (BA plan only)','trustReductionLevels':'Trust reduction multiplier (BA plan only)','discrepancyPriorityLevels':'Discrepancy priority (BA plan only)','ragThresholdLevels':'RAG threshold (BA plan only)','checkerTrustLevels':'Checker threshold (BA plan only)','retrospectivePctLevels':'Retrospective sampling (BA plan only)','budgetPctLevels':'Verification budget (BA plan only)'}))]:
        page+=f'<script type="application/json" id="ba-{k}">{safe(v)}</script>'
    for path in assets:
        source=(ROOT/path).read_text(encoding='utf-8');assert '</script' not in source.lower();page+='<script>\n'+source+'\n</script>'
    page+='''<script>
const load=k=>JSON.parse(document.getElementById('ba-'+k).textContent);
const variants=(field,actions)=>({field,actions:actions.map(([value,label])=>({value,label}))});
const allowed={configure:['experiment-lab','configure-experiment','configureExperiment','consequential'],inspect:['recorded-experiments','inspect-experiment','inspectExperiment','external-read'],control:['campaign-lifecycle','control-campaign','controlCampaign','consequential'],advance:['campaign-lifecycle','advance-experiment','advanceExperiment','consequential']};
const permitted=r=>{const a=allowed[r.operation];return r.appId==='byzantine-agent'&&a&&r.capabilityId==='capability:'+a[0]&&r.intentId==='intent:'+a[1]&&r.effectId==='effect:'+a[1]+'.request'&&r.runtimeMethod===a[2]&&r.risk===a[3];};
let following=false,campaign='',timer=null,polling=false,revision=0,followMode='live',cursor=0,atFrontier=false;
const status=document.getElementById('mcel-workbench-status');
const root=document.getElementById('mcel-workbench');
const replayForm=()=>root.querySelector('form:has([name=step])');
const controlForm=()=>root.querySelector('form:has([name=campaign]):not(:has([name=step])):not(:has([name=expectedCommitted]))');
const nextForm=()=>root.querySelector('form:has([name=expectedCommitted])');
let interactive=false,nextAllowed=false,checkpointMode=false,lastInspect='live';
function nextState(enabled,count=0,reviewed=false){nextAllowed=enabled;const f=nextForm();if(!f)return;f.elements.campaign.value=campaign;f.elements.expectedCommitted.value=count;for(const button of f.querySelectorAll('button[type=submit]')){const action=button.dataset.mcelSubmitValue;button.hidden=checkpointMode?action==='next':action!=='next';button.disabled=!enabled;button.setAttribute('aria-disabled',String(button.disabled));}f.hidden=!interactive||checkpointMode;f.querySelector('[data-ba-next-hint]').textContent=enabled?('Review the response, then advance one query.'):'Waiting for the current observation, or campaign is not at a decision boundary.';}
function setCampaign(c){campaign=c;document.getElementById('ba-evaluator-open').hidden=!c;for(const f of [replayForm(),controlForm()])if(f)f.elements.campaign.value=c;}
const evaluatorDialog=document.getElementById('ba-evaluator-dialog');
const evaluatorOutput=document.getElementById('ba-evaluator-output');
document.getElementById('ba-evaluator-close').onclick=()=>evaluatorDialog.close();
document.getElementById('ba-evaluator-open').onclick=async()=>{
 const selected=campaign;if(!selected)return;evaluatorOutput.textContent='Loading committed fixture labels…';evaluatorDialog.showModal();
 try{const response=await fetch('/api/lab-evaluator',{method:'POST',headers:{'Content-Type':'application/json','X-BA-Token':load('token')},body:JSON.stringify({campaign:selected})});const data=await response.json();if(!response.ok)throw Error(data.error);if(!evaluatorDialog.open||campaign!==selected)return;
 evaluatorOutput.textContent=`${data.defects.length} defective responses among ${data.committed} committed observations.`;
 const list=document.createElement('ul');for(const item of data.defects){const li=document.createElement('li');li.textContent=`Response #${item.response}: ${item.query.join(' + ')} → ${item.answer}`;list.append(li);}evaluatorOutput.append(list);
 }catch(e){evaluatorOutput.textContent='Evaluator unavailable: '+e.message;}
};
const showView=choice=>window.__baApp.execute('intent:switch-workspace',{choice});
// Change modes only after the capability result has settled, so the runtime
// can commit its result bindings before the renderer-local context changes.
let nextView=null;
function afterOperation(intentId,view,start=null){nextView={intentId,view,start};}
function report(message,error=false){if(status.textContent!==message)status.textContent=message;status.dataset.tone=error?'error':'normal';}
function stopFollow(){following=false;revision++;clearTimeout(timer);}
function schedule(){clearTimeout(timer);if(following)timer=setTimeout(tick,atFrontier?750:followMode==='play'?150:300);}
async function tick(){if(!following)return;if(polling){schedule();return;}polling=true;try{await window.__baApp.execute('intent:inspect-experiment',{campaign,run:'',step:cursor,operation:followMode},'observation-follow');}finally{polling=false;schedule();}}
function begin(c,mode='play'){setCampaign(c);nextState(false);const f=replayForm();if(f&&mode==='play'){f.elements.run.value='';f.elements.step.value=0;}followMode=mode;cursor=0;atFrontier=false;following=true;revision++;schedule();}
window.__baReady=(async()=>{try{
  window.__baApp=McelSemanticOperationalRuntime.mount(root,load('ir'),{expectedAppId:'byzantine-agent',presentation:'expert',workspacePlan:load('plan'),observationRefreshIntents:['intent:inspect-experiment'],formPresentation:{
    'experiment-setup':{...load('form'),submitVariants:variants('action',[['preview','Preview design'],['run','Run experiment']]),resultMessageRows:['campaign','eligibility']},
    'experiment-replay':{labels:{campaign:'Campaign ID (blank = latest recorded campaign)',run:'Run ID (blank = latest)',step:'Event index (zero-based)'},submitVariants:variants('operation',[['playback','Inspect event / pause display'],['live','Follow latest'],['play','Play from selected event'],['campaign-results','Campaign results'],['fixture-replay-check','Verify completed fixture']])},
    'experiment-next':{submitVariants:variants('decision',[['next','Next query'],['provisional','Provisional'],['manual','Manual']])},
    'campaign-control':{submitVariants:variants('operation',[['pause','Pause campaign'],['resume','Resume campaign'],['cancel','Cancel campaign']])}},
    capabilities:{authorize:async r=>Boolean(permitted(r)),invoke:async r=>{
      if(!permitted(r))throw Error('Denied capability');const args=r.arguments;const auto=following&&polling&&r.operation==='inspect'&&args.operation===followMode&&args.campaign===campaign&&args.run==='';
      if(r.operation==='inspect'&&!auto)stopFollow();if(r.operation==='inspect')lastInspect=args.operation;
      const epoch=revision;
      if(!auto)report('Processing '+(args.action||args.operation||r.operation)+'…');
      try{
        const response=await fetch('/api/experiment',{method:'POST',headers:{'Content-Type':'application/json','X-BA-Token':load('token')},body:JSON.stringify({operation:r.operation,arguments:args})});
        const data=await response.json();if(!response.ok)throw Error(data.error);
        const entry=data.find(x=>x.id==='campaign');
        if(auto&&epoch!==revision)throw Error('Historical view selected; live read superseded');
        if(r.operation==='configure'&&args.action==='run'&&entry){checkpointMode=args.design==='checkpoint-review';report('Campaign started: '+entry.detail);afterOperation(r.intentId,'live-observation-and-replay',()=>{interactive=args.executionMode==='interactive';begin(entry.detail,interactive?'live':'play');});}
        else if(r.operation==='configure'){const eligible=data.find(x=>x.id==='eligibility');report('Preview only · '+eligible.value+' · '+eligible.detail,eligible.value==='BLOCKED');afterOperation(r.intentId,'design-preview');}
        else if(r.operation==='advance'&&entry){if(['verify-local','verify-ring0','reference-check'].includes(args.decision)){report('Arithmetic review recorded…');}else{nextState(false);report('Acceptance recorded · advancing…');afterOperation(r.intentId,'live-observation-and-replay',()=>begin(entry.detail,'live'));}}
        else if(r.operation==='control'&&entry){report('Campaign control requested: '+args.operation);afterOperation(r.intentId,'live-observation-and-replay',()=>begin(entry.detail,'live'));}
        else if(r.operation==='inspect'&&['live','play'].includes(args.operation)&&entry){setCampaign(entry.detail);const position=data.find(x=>x.id==='position');const f=replayForm();if(position&&f){f.elements.run.value=position.detail;f.elements.step.value=Number(position.value.split(' ')[0])-1;}const timeline=data.find(x=>x.id==='cursor');const progress=data.find(x=>x.id==='progress')?.value||'';const terminal=['COMPLETE','CANCELLED','PAUSED','INCOMPLETE'].includes(entry.value);const end=timeline?Number(timeline.detail)+1>=Number(progress.split(' ')[0]):true;
          interactive=data.find(x=>x.id==='execution-mode')?.value==='interactive';
          checkpointMode=Boolean(data.find(x=>x.id==='checkpoint-mode'));const review=data.find(x=>x.id==='checkpoint-review');nextState(interactive&&entry.value==='WAITING_INPUT'&&end&&Boolean(timeline),Number(progress.split(' ')[0]),Boolean(review));
          report('Campaign '+entry.value+' · '+progress+(entry.value==='WAITING_INPUT'&&end?(checkpointMode?' · Choose acceptance':' · Review response and click Next query')+(review?' · Arithmetic '+review.value:''):args.operation==='play'&&!end?' · replay '+timeline.value:''));
          followMode=args.operation;cursor=timeline?Number(timeline.detail)+1:args.step;atFrontier=end;
          if((terminal&&(args.operation==='live'||end))||(interactive&&entry.value==='WAITING_INPUT'&&end))stopFollow();else if(!auto){following=true;schedule();}}
        else {nextState(false);if(entry)setCampaign(entry.detail);const check=data.find(x=>x.id==='check');const selected=data.find(x=>x.id==='verified-run');if(selected){setCampaign(selected.value);replayForm().elements.run.value=selected.detail;}report(check?'Fixture verification: '+check.value:args.operation==='campaign-results'?'Campaign results loaded · '+entry.value:'Historical event displayed · live following paused',check?.value==='MISMATCH');}
        return data;
      }catch(e){if(!auto||epoch===revision){report(e.message,true);if(auto)stopFollow();}throw e;}
    }}});
  root.addEventListener('mcel:parity-operation',event=>{
    if(event.detail?.phase!=='settled'||!nextView||nextView.intentId!==event.detail.intentId)return;
    const pending=nextView;nextView=null;
    if(event.detail.disposition!=='completed')return;
    // Defer beyond the current result/receipt commit.
    setTimeout(async()=>{try{const receipt=await showView(pending.view);if(receipt.disposition!=='completed')throw Error('Workspace transition refused');pending.start?.();}catch(e){report(e.message,true);}},0);
  });
  root.addEventListener('mcel:view-transition',event=>{
    if(event.detail?.stateId==='state:view'&&event.detail.value!=='live-observation-and-replay')stopFollow();
  });
  const evidenceNode=load('ir').surfaces.flatMap(s=>s.nodes||[]).find(n=>n.sourceName==='recorded-evidence'&&n.nodeKind==='collection');
  if(!evidenceNode)throw Error('Missing semantic evidence collection');
  // The response card delegates to the existing typed MCEL acceptance form.
  // Only the current live checkpoint decision boundary is actionable.
  const canAcceptResponse=(step,observedCampaign)=>checkpointMode&&interactive&&nextAllowed&&observedCampaign===campaign&&Number(nextForm()?.elements.expectedCommitted.value)===step;
  const acceptResponse=(step,observedCampaign,decision)=>{
    if(!canAcceptResponse(step,observedCampaign)||!['manual','provisional'].includes(decision))return;
    const f=nextForm(),button=f.querySelector(`[data-mcel-submit-value="${decision}"]`);
    if(button&&!button.disabled)f.requestSubmit(button);
  };
  const circumstances=McelSemanticInstrumentsShim.mountCircumstances(root,load('ir'),window.__baApp,{schema:'mcel.semantic-circumstances.v1',collection:evidenceNode.id,presentation:'conversation',canAcceptResponse,onResponseAccept:acceptResponse,onResponseVerify:async (step,method,observedCampaign)=>{if(!campaign||polling||campaign!==observedCampaign||!['local','ring0'].includes(method))return;const c=campaign;const f=replayForm();const selected=Number(f.elements.step.value);const run=f.elements.run.value;const wasFollowing=following;const wasMode=followMode;const viewMode=lastInspect;stopFollow();const result=await window.__baApp.execute('intent:advance-experiment',{campaign:c,expectedCommitted:step,decision:method==='ring0'?'verify-ring0':'verify-local'});if(result.disposition!=='completed')return;if(viewMode==='live'||viewMode==='play'&&atFrontier){await window.__baApp.execute('intent:inspect-experiment',{campaign:c,run:'',step:0,operation:'live'});}else{await window.__baApp.execute('intent:inspect-experiment',{campaign:c,run,step:selected,operation:'playback'});if(wasFollowing)begin(c,wasMode);}}});
  window.__baApp.onDispose(()=>{stopFollow();circumstances.dispose();});
  // Presentation-only annotations on generated semantic controls. The backend
  // still validates every operation and owns all execution eligibility.
  const nf=nextForm();
  const nh=document.createElement('p');nh.dataset.baNextHint='';nh.setAttribute('role','note');nf.prepend(nh);
  nf.addEventListener('submit',e=>{if(!nextAllowed){e.preventDefault();e.stopImmediatePropagation();return;}stopFollow();nextAllowed=false;for(const b of nf.querySelectorAll('button[type=submit]'))b.setAttribute('aria-disabled','true');},true);
  nextState(false);
  const setup=root.querySelector('form:has([name=design])');
  const hint=document.createElement('p');hint.dataset.baHint='';hint.setAttribute('role','note');setup.prepend(hint);
  const toolbar=document.createElement('div');toolbar.dataset.baToolbar='';toolbar.setAttribute('role','group');toolbar.setAttribute('aria-label','Experiment actions');
  toolbar.append(...setup.querySelectorAll('button[data-mcel-submit-value],button[type=reset]'));hint.after(toolbar);
  const design=setup.elements.design,environment=setup.elements.environment;
  const labels={'interactive':'Interactive — wait for acceptance','speed-run':'Speed Run — continuous','checkpoint-review':'Trust checkpoint — historical review','wec-single':'WEC Single — quick run','wec-taguchi':'WEC Taguchi — executable','wec-factorial':'WEC Factorial — executable','ba-taguchi':'BA Taguchi — preview only','ba-factorial':'BA Factorial — preview only','simulation':'Simulation — available','hub-mock':'Hub Lab mock — not implemented','hub-real':'Hub Lab real — not implemented','mixed':'Mixed — not implemented'};
  for(const field of [design,environment,setup.elements.executionMode])for(const option of field.options)option.textContent=labels[option.value]||option.textContent;
  function refreshSetup(){
    const full=design.value.startsWith('ba-'),remote=environment.value!=='simulation',retention=!setup.elements.recordReplay.checked;
    const checkpoint=design.value==='checkpoint-review';const missing=checkpoint&&!setup.elements.checkpoint.value.trim();const blocked=full||remote||retention||missing;
    const run=setup.querySelector('[data-mcel-submit-value="run"]');
    if(blocked){run.dataset.baUnavailable='';run.setAttribute('aria-disabled','true');run.title='Preview only: '+(full?'BA trust/repair engine not implemented':remote?'Hub Lab adapter not implemented':retention?'Recorded replay is required':'Enter a checkpoint name or ID');}
    else {delete run.dataset.baUnavailable;run.removeAttribute('aria-disabled');run.title='Start an offline synthetic WEC experiment and open replay';}
    hint.textContent=checkpoint?(missing?'Enter the trust checkpoint name or exact ID.':'Review outstanding historical arithmetic responses; other WEC parameters are inactive.'):full?'BA planning only — select WEC Single, Taguchi or Factorial to run now.':remote?'This environment is not implemented. Select Simulation to execute.':retention?'Enable Record Replay to execute.':'Ready to configure an offline WEC experiment. WEC Single uses the first level of each list. Interactive waits after each response; Speed Run continuously processes cases.';
    for(const key of ['trustIncreaseLevels','trustReductionLevels','discrepancyPriorityLevels','ragThresholdLevels','checkerTrustLevels','retrospectivePctLevels','budgetPctLevels','modelLevels']){
      const label=setup.elements[key].closest('label');label.toggleAttribute('data-ba-planning',!full||key==='modelLevels');
    }
  }
  setup.addEventListener('input',refreshSetup);setup.addEventListener('change',refreshSetup);setup.addEventListener('reset',()=>setTimeout(refreshSetup,0));
  // BA05UI02: present the catalog through the existing typed checkpoint input.
  // The visible select is presentation only; MCEL retains the canonical field.
  const catalog=load('checkpoints');
  const checkpointField=setup.elements.checkpoint;
  const checkpointLabel=checkpointField.closest('label');
  checkpointField.hidden=true;
  const checkpointPicker=document.createElement('select');
  checkpointPicker.dataset.baCheckpointPicker='';
  checkpointPicker.setAttribute('aria-label','Trust checkpoint');
  checkpointLabel.append(checkpointPicker);
  checkpointPicker.append(new Option(catalog.entries.length?'Select a captured economy':'No usable checkpoints',''));
  for(const entry of catalog.entries)checkpointPicker.append(new Option(entry.name+' · '+entry.workers+' wallets · '+entry.outstanding+' outstanding · '+entry.id.split('--').pop(),entry.id));
  checkpointField.defaultValue=catalog.selected;checkpointField.value=catalog.selected;
  for(const option of checkpointPicker.options)option.defaultSelected=option.value===catalog.selected;
  checkpointPicker.value=catalog.selected;
  const advanced=document.createElement('optgroup');advanced.label='Advanced · legacy statistical experiments';
  const primary=Array.from(design.options).find(o=>o.value==='checkpoint-review');
  primary.textContent='Trust checkpoint — historical review';
  for(const option of Array.from(design.options))if(option!==primary)advanced.append(option);
  design.replaceChildren(primary,advanced);design.value='checkpoint-review';
  const visibleFields=new Set(['environment','executionMode','design','checkpoint','rounds','recordReplay','action']);
  function refreshCheckpointSetup(){
    const active=design.value==='checkpoint-review';
    setup.toggleAttribute('data-ba-checkpoint-first',active);
    checkpointPicker.value=checkpointField.value;
    for(const label of setup.querySelectorAll('label[data-field]')){
      const name=label.dataset.field;
      label.hidden=active?!visibleFields.has(name):name==='checkpoint';
    }
    const run=setup.querySelector('[data-mcel-submit-value="run"]');
    const preview=setup.querySelector('[data-mcel-submit-value="preview"]');
    const selected=catalog.entries.find(e=>e.id===checkpointField.value);
    const unavailable=active&&!selected;
    preview.disabled=unavailable;
    run.disabled=unavailable;
    if(unavailable){
      run.dataset.baUnavailable='';run.setAttribute('aria-disabled','true');
      hint.textContent=catalog.entries.length?'Select a captured economy before starting.':'No usable trust checkpoint. Initialize one and restart the smoke host: '+catalog.initialize;
      run.title=hint.textContent;
    }else if(active){
      hint.textContent=selected.workers+' wallets · '+selected.outstanding+' outstanding responses. Review the unverified response before requesting a check.'+(catalog.rejected.length?' '+catalog.rejected.length+' invalid capture(s) excluded.':'');
    }
  }
  checkpointPicker.addEventListener('change',()=>{checkpointField.value=checkpointPicker.value;refreshSetup();refreshCheckpointSetup();});
  setup.addEventListener('change',()=>{refreshSetup();refreshCheckpointSetup();});
  setup.addEventListener('input',refreshCheckpointSetup);
  setup.addEventListener('reset',()=>setTimeout(()=>{refreshSetup();refreshCheckpointSetup();},0));
  setup.addEventListener('submit',e=>{
    if(design.value==='checkpoint-review'&&!catalog.entries.some(x=>x.id===checkpointField.value)){
      e.preventDefault();e.stopImmediatePropagation();report('Select a usable trust checkpoint; no fallback experiment was started.',true);
    }
  },true);

  setup.addEventListener('submit',e=>{stopFollow();if(e.submitter?.dataset.mcelSubmitValue==='run'&&e.submitter.hasAttribute('data-ba-unavailable')){e.preventDefault();e.stopImmediatePropagation();report(e.submitter.title,true);}},true);
  // A manual inspection supersedes a pending automatic observation. Capture
  // this before the runtime dispatches the canonical intent.
  replayForm().addEventListener('submit',()=>stopFollow(),true);
  controlForm().addEventListener('submit',()=>stopFollow(),true);
  replayForm().addEventListener('reset',()=>{stopFollow();setTimeout(()=>{campaign='';report('Replay selection reset. Blank campaign selects latest recorded campaign.');},0);});
  const tips={preview:'Calculate workload only; never start computation',playback:'Pause display and inspect the selected event',live:'Jump to newest committed event and follow new observations',play:'Play sequentially from the selected event', 'campaign-results':'Display committed campaign summaries','fixture-replay-check':'Reconstruct selected completed fixture (blank run: latest completed)',pause:'Pause computation at an observation boundary',resume:'Resume a paused campaign',cancel:'Cancel computation; preserve committed observations'};
  for(const button of root.querySelectorAll('[data-mcel-submit-value]'))if(tips[button.dataset.mcelSubmitValue])button.title=tips[button.dataset.mcelSubmitValue];
  refreshSetup();refreshCheckpointSetup();report('Ready · Checkpoint-first interactive review.');return true;
}catch(e){status.textContent='MCEL mount refused: '+e.message;throw e;}})();
</script></body></html>'''
    return page.encode('utf-8'),result.report

class Host:
    def __init__(self,root=exp.REPORT_ROOT):
        self.root=Path(root);self.token=secrets.token_urlsafe(32);self.lock=threading.Lock();self.manager=live.Campaigns(self.root)
        self.html,self.compile_report=generate(self.token);outer=self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args): pass
            def send(self,status,value,kind='application/json'):
                body=value if isinstance(value,bytes) else exp.encode(value).encode('utf-8')
                self.send_response(status);self.send_header('Content-Type',kind);self.send_header('Content-Length',str(len(body)));self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.end_headers();self.wfile.write(body)
            def local(self):return self.headers.get('Host')==f'127.0.0.1:{self.server.server_port}'
            def do_GET(self):
                if self.local() and self.path=='/':return self.send(200,outer.html,'text/html; charset=utf-8')
                self.send(404,{'error':'unknown route'})
            def do_POST(self):
                if not self.local() or self.headers.get('Origin')!=f'http://127.0.0.1:{self.server.server_port}' or self.headers.get('X-BA-Token')!=outer.token:return self.send(403,{'error':'invalid local session authority'})
                if self.path not in ('/api/experiment','/api/lab-evaluator'):return self.send(404,{'error':'unknown route'})
                try:
                    length=int(self.headers.get('Content-Length','0'))
                    if not 0<length<=32768 or self.headers.get('Content-Type')!='application/json':raise ValueError('invalid request body')
                    data=json.loads(self.rfile.read(length))
                    if self.path=='/api/lab-evaluator':
                        if not isinstance(data,dict) or set(data)!={'campaign'}:raise ValueError('Invalid evaluator request')
                        return self.send(200,evaluator_report(outer.root,data['campaign']))
                    if not isinstance(data,dict) or set(data)!={'operation','arguments'} or not isinstance(data['arguments'],dict):raise ValueError('invalid operation envelope')
                    if not outer.lock.acquire(timeout=5):return self.send(409,{'error':'fixture operation already in progress'})
                    try: value=dispatch(data['operation'],data['arguments'],outer.root,outer.manager)
                    finally:outer.lock.release()
                    self.send(200,value)
                except (ValueError,TypeError,KeyError,OSError) as e:self.send(400,{'error':str(e)})
                except Exception:self.send(500,{'error':'fixture operation failed; inspect owned reports'})
        self.server=ThreadingHTTPServer(('127.0.0.1',0),Handler);self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start();self.url=f'http://127.0.0.1:{self.server.server_port}/'
    def close(self):
        # Reject new campaigns and pause the current writer before tearing down
        # the HTTP host. The journal remains available for explicit resume.
        try:self.manager.close()
        finally:
            self.server.shutdown();self.server.server_close();self.thread.join()

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--run',action='store_true',help='host canonical MCEL head');p.add_argument('--open',action='store_true');p.add_argument('--config',type=Path,help='run or preview an explicit JSON configuration');p.add_argument('--defaults',action='store_true',help='print editable default configuration');a=p.parse_args(argv)
    if a.defaults:print(json.dumps(exp.DEFAULTS,indent=2));return 0
    if a.config:
        config=json.loads(a.config.read_text(encoding='utf-8'))
        try:result=dispatch('configure',config)
        except ValueError as e:print(str(e));return 1
        print(json.dumps(result,indent=2));return 0
    if not a.run:p.error('choose --run, --config or --defaults')
    h=Host()
    try:
        print('BYZANTINE AGENT MCEL',h.url,flush=True);print('REPORTS',exp.REPORT_ROOT,flush=True)
        print('Press Ctrl+C to stop the laboratory (active campaigns are paused).',flush=True)
        if a.open:webbrowser.open(h.url)
        # An indefinite threading.Event.wait() can block delivery of SIGINT
        # on Windows. Keep the main thread in a short, interruptible sleep.
        while True:time.sleep(0.2)
    except KeyboardInterrupt:
        print('Stopping laboratory; preserving committed observations...',flush=True)
    finally:h.close()
    print('Laboratory stopped.',flush=True)
    return 0

if __name__=='__main__':raise SystemExit(main())
