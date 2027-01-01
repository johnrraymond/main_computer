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
from tools.byzantine_agent_monitor import Monitor, DEFAULT_MONITOR_WORKERS, MAX_MONITOR_WORKERS

ROOT=exp.ROOT

def row(id,title,detail,value='',**circumstances):
    # Defaults do not imply zero trust: numerical values are absent unless the
    # corresponding Known flag is true. Never substitute screening risk.
    return dict(dict(id=id,title=title,detail=str(detail),value=str(value),
        kind='context',status='',source='',assurance='',visibility='',eligibility='',
        trustKnown=False,trust=0,thresholdKnown=False,threshold=0,
        previousKnown=False,previousTrust=0,responseStep=0,acceptance='',reviewStatus='',reviewDetail='',canVerify=False,canReportSuspicion=False,responseSuspicious=False,workerSuspicious=False,metrics=[],profile=[]),**circumstances)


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
                row('answer','Historical response',item['answer'],item['case_id'],kind='result',status='Unverified',source='Synthetic Ring 3 response · '+labels,assurance=scope,visibility='Laboratory inspection',eligibility='No execution or RAG authority',metrics=metrics,profile=c['profile']),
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
        if decision=='suspect-response':return campaign_rows(manager.report_suspicion(args['campaign'],args['expectedCommitted'],'response'))
        if decision not in ('next','manual','provisional'):raise ValueError('Invalid decision')
        return campaign_rows(manager.advance(args['campaign'],args['expectedCommitted'],decision))
    if op=='policy':
        if manager is None or set(args)!={'campaign','minimum','maximum','revision'}:raise ValueError('Invalid policy update')
        return campaign_rows(manager.update_policy(args['campaign'],args['minimum'],args['maximum'],args['revision']))
    if op=='control':
        if manager is None or set(args)!={'campaign','operation'}:raise ValueError('Invalid campaign control')
        return campaign_rows(manager.control(args['campaign'] or latest_campaign(root),args['operation']))
    if op=='configure':
        args=dict(args);mode=args.pop('executionMode','speed-run')
        if mode not in ('interactive','speed-run'):raise ValueError('Invalid execution mode')
        checkpoint=args.pop('checkpoint','');unfold=args.pop('unfold',False);fault=args.pop('maliciousResponse',0)
        if type(unfold) is not bool:raise ValueError('Invalid unfolding mode')
        from tools.byzantine_agent_checkpoint import ECONOMIC_DEFAULTS
        economic={k:args.pop(k) for k in ECONOMIC_DEFAULTS if k in args}
        if args.get('design')=='checkpoint-review':
            from tools import byzantine_agent_checkpoint as cp
            if set(args)!=set(exp.DEFAULTS):raise ValueError('Invalid checkpoint configuration')
            cfg=dict(args,checkpoint=checkpoint,**economic);
            if unfold:cfg['unfold']=True
            data=cp.load(checkpoint);p=cp.plan(cfg,data)
            fault=cp.fault_response_number(fault,p['cases'],unfold)
            result=[row('plan','Design','Incremental lab selection' if unfold else 'Historical checkpoint review',p['runs']),row('cases','Workload','Maximum responses; selected one at a time' if unfold else 'Outstanding historical responses (chronological)',p['cases']),row('checkpoint','Checkpoint',data['checkpoint_id'],p['checkpointDigest']),row('eligibility','Execution eligibility','; '.join(p['blockers']) or 'Offline synthetic arithmetic review only','BLOCKED' if p['blockers'] else 'READY'),row('inactive','Inactive parameters','All WEC sweep parameters; no new inference','No automated checking')]
            result.append(row('economic-policy','Economic selection',f"Minimum balance {p['config']['minWorkerBridgeCredits']} credits · maximum Ring 3 price {p['config']['maxRing3Price']} · simulated asking price {p['config']['fixtureRing3Price']}",f"{p['eligibleWorkerCount']} eligible wallets"))
            if args['action']=='run':
                if manager is None:raise ValueError('Checkpoint review requires the smoke host')
                result+=campaign_rows(manager.start_checkpoint(dict(cfg,maliciousResponse=fault),mode=mode))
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
        if m['plan']['config'].get('unfold'):
            rev,policy=live.current_policy(root,c,m)
            result.append(row('live-policy','Current economic selection',policy['minWorkerBridgeCredits'],policy['maxRing3Price'],responseStep=rev,status=m['status']))
            if m['status']=='WAITING_POLICY':result.append(row('policy-blocked','Waiting for eligible Worker','No remaining response satisfies the current constraints. Change policy to continue.','WAITING_POLICY'))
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
        bans={b['participant'] for b in live.checkpoint_blackballs(root,c)} if checkpoint and m.get('blackballPolicy') else set()
        reported,workers=live.checkpoint_suspicions(root,c) if checkpoint and m.get('blackballPolicy') else (set(),set())
        def decorate(message,i,participant):
            if not checkpoint or message['kind'] not in ('result','prior-result'):return
            accepted=acceptances.get(i);receipt=reviews.get(i)
            message.update(responseStep=i+1,acceptance=accepted['decision'].capitalize() if accepted else '',canVerify=receipt is None or bool(receipt.get('method','local')=='local' and m.get('blackballPolicy') and manager and manager.ring0_verifier))
            message.update(canReportSuspicion=bool(m.get('blackballPolicy') and participant not in bans and (not receipt or receipt.get('method')!='ring0-live')),responseSuspicious=i+1 in reported,workerSuspicious=False)
            if receipt:
                method=receipt.get('method','local')
                label={'ring0':'Ring 0 (simulated)','ring0-live':'Ring 0 (live lab)'}.get(method,'Local')
                cost_detail=f"{receipt['hub']['charged_credits']} lab credits" if method=='ring0-live' else '1 synthetic review unit'
                message.update(status='Later arithmetic review: '+receipt['verdict'].upper(),reviewStatus=receipt['verdict'].upper(),reviewDetail=f"{label} · Expected {receipt['expected']} · observed {receipt['observed']} · {cost_detail}. Wallet proxies unchanged." + (' Participant blackballed in lab.' if receipt['participant'] in bans else ''))
        for prior in obs['history']:
            prefix=f"history-{r}-{prior['step']}-"
            for message in observation_rows(prior['event'],0)[:2]:
                message['id']=prefix+message['id'];message['kind']='prior-'+message['kind']
                decorate(message,prior['step'],prior['event']['completion']['account']);result.append(message)
        current=observation_rows(e,cost)
        for message in current:decorate(message,step,item['account'])
        result.extend(current)
        if checkpoint:
            result.append(row('checkpoint-mode','Checkpoint review','Captured history; verification may be user-requested or monitored',e['checkpoint']['id']))
            receipt=reviews.get(step)
            if receipt:
                result.append(row('checkpoint-review','Explicit arithmetic review',f"Expected {receipt['expected']} · observed {receipt['observed']} · {receipt['hub']['charged_credits']+' lab credits' if receipt.get('method')=='ring0-live' else '1 synthetic review unit'}. Recorded after original observation; wallet proxies unchanged.",receipt['verdict'].upper(),kind='evidence',status='valid' if receipt['verdict']=='match' else 'invalid',source='Recorded arithmetic comparison',assurance=receipt['scope']))
        return result+[execution]
    raise ValueError('unknown operation')

def evaluator_report(root,campaign):
    """Read-only operator report. Not an Agent capability or a verification receipt."""
    from tools import byzantine_agent_checkpoint as cp
    m,obs,_,_,total=live.snapshot(Path(root),campaign,history_limit=10000)
    if m.get('evidenceClass')!=cp.SCOPE:raise ValueError('Evaluator report requires checkpoint review')
    dynamic=m['plan']['config'].get('unfold')
    if dynamic:
        source=cp.load(m['plan']['config']['checkpoint']);cid=source['checkpoint_id']
        if cp.cp.digest(cp.cp.encoded(source))!=m['plan']['checkpointDigest']:raise ValueError('Lab source changed')
        events=[x['event'] for x in obs['history']]+[obs['event']] if obs else []
        committed=[dict(id=e['completion']['case_id'],query=e['checkpoint']['query'],response=e['completion']['answer'],selection=e['checkpoint']['selection']) for e in events]
        rev,policy=live.current_policy(root,campaign,m)
        workers,history=cp.economic_population(source,policy);used={x['id'] for x in committed}
        bans=live.checkpoint_blackballs(root,campaign);excluded={b['participant'] for b in bans};key=live.lab_key(root,campaign)
        workers=[w for w in workers if cp.participant_alias(key,w['facts']['wallet']) not in excluded]
        history=[x for x in history if cp.participant_alias(key,x['wallet']) not in excluded]
        fault=live.lab_fault(root,campaign,rounds=m['plan']['cases'])
        activity=dict(blackballs=bans,maliciousResponse=fault,status=m['status'],revision=rev,policy=policy,eligibleWorkers=len(workers),remainingEligible=sum(x['id'] not in used for x in history),remainingPool=len(cp.cp.initial_eligible_population(source)[1])-len(used),selections=[dict(response=i,revision=x['selection']['revision'],minimum=x['selection']['policy']['minWorkerBridgeCredits'],maximum=x['selection']['policy']['maxRing3Price']) for i,x in enumerate(committed,1)])
    else:
        capture=cp.read_copy(Path(root)/campaign,m);cid=capture['checkpoint_id'];source=cp.cp._read(cp.ROOT,cid)
        committed=capture['history'][:total];activity=None;fault=0
    truth_path=cp.ROOT/'evaluator-only'/(cid+'.json')
    def injected(item,i):
        return dict(response=i,query=item['query']['operands'],answer=item['response'],injected=True)
    if dynamic and not truth_path.exists():
        defects=[injected(item,i) for i,item in enumerate(committed,1) if i==fault]
        return dict(campaign=campaign,committed=total,defects=defects,truthAvailable=False,activity=activity,scope='Operator-only lab activity; captured evaluator labels unavailable')
    private=json.loads(truth_path.read_bytes())
    if (private.get('schema')!='wec05bd.evaluator.v1' or private.get('checkpoint_id')!=cid or private.get('observable_sha256')!=cp.cp.digest(cp.cp.encoded(source))):raise ValueError('Evaluator capture integrity mismatch')
    truth={x['id']:x for x in private['cases']}
    defects=[]
    for i,item in enumerate(committed,1):
        t=truth[item['id']]
        if i==fault:
            defects.append(injected(item,i))
        elif t['previously_undetected']:
            defects.append(dict(response=i,query=item['query']['operands'],answer=item['response']))
    return dict(campaign=campaign,committed=total,defects=defects,truthAvailable=True,activity=activity,scope='Operator-only fixture ground truth; not verification evidence')


def _canon_chat(mode,readiness,events=None,probe=None,detail=''):
    chat=[dict(role='user',title='User instruction',status=mode,text='Produce the Main Computer canon smoke consumability results.'),dict(role='system',title='Mode',status=mode,
        text={'deterministic':'Deterministic assumed answers. No AI call, no spend.',
              'api-key':'RAG agent using actual Meta Model API with saved API key.',
              'ollama':'RAG agent using fallback local Ollama.'}[mode]),
        dict(role='system',title='Readiness',status=readiness.get('status','unknown'),
        text=f"model={readiness.get('model')} corpus_missing={readiness.get('corpus',{}).get('missing')} api_key={readiness.get('api_keys',{}).get('muse_canon',{})}")]
    for event in events or []:
        chat.append(dict(role=event.get('kind','activity'),
            title=event.get('title','RAG activity'),
            status=event.get('status','observed'),
            text=event.get('text') or event.get('detail') or ''))
    if probe:
        for task in probe.get('tasks',[]):
            chat.append(dict(role='assistant',title=task.get('name'),
                status=task.get('status'),text=task.get('content_excerpt','')))
    if detail:
        chat.append(dict(role='system',title='Smoke',status='SMOKE',text=detail))
    return chat


def canon_seat_state(*,live_ai=True,mode=None,ring0_available=False,monitor_workers=0,ring0_price=None,refresh=False,agent_live=None):
    """Three-mode Muse canon seat: deterministic / api-key / ollama."""
    mode=mode or ('api-key' if live_ai else 'deterministic')
    if mode not in {'deterministic','api-key','ollama'}:
        raise ValueError('Invalid canon mode')
    hub_join=dict(ring0_available=bool(ring0_available),
        monitor_workers=int(monitor_workers),ring0_price=ring0_price,
        canon_scripts_transit_hub=False,
        boundary=('Disposable Hub economy present: on-demand Ring 0 verifier '
                  'and monitor bank watch Hub work. Canon consumability '
                  'scripts do not transit the Hub with existing worker '
                  'operations; RAG canon seat and Hub monitoring are shown '
                  'side by side, never faked as transit.'
                  if ring0_available else
                  'No disposable Hub in this head run. Start with '
                  '--ring0-worker --monitor-workers 1 for Hub monitoring.'))
    try:
        from tools.stable_hub_lab.canon_smoke_alpha import canon_readiness
        readiness=canon_readiness(ROOT,probe_ollama=bool(refresh))
    except Exception as exc:
        readiness=dict(status='SMOKE',ready=False,detail=str(exc))
    source={'deterministic':'assumed','api-key':'rag','ollama':'fallback'}[mode]
    base=dict(status='not-run',mode=mode,live_ai=mode!='deterministic',
        source=source,canon=False,
        provider={'deterministic':'muse-canon-assumed','api-key':'main-computer-rag','ollama':'main-computer-rag-ollama'}[mode],
        model='assumed' if mode=='deterministic' else readiness.get('model'),
        tasks=[],readiness=readiness,hub_join=hub_join,chat=_canon_chat(mode,readiness),
        monitor_watch=dict(status='not-run',note='Monitor watches Muse too.'))
    if mode=='deterministic':
        if not refresh:return base
        try:
            from tools.stable_hub_lab.canon_smoke_alpha import consumability_probe
            probe=consumability_probe(False)
        except Exception as exc:
            return dict(base,status='SMOKE',failure_kind=type(exc).__name__,detail=str(exc),chat=_canon_chat(mode,readiness,detail=str(exc)))
    else:
        key=readiness.get('api_keys',{}).get('muse_canon',{})
        if mode=='api-key' and refresh and not (key.get('present') and key.get('source') in {'MUSE_CANON_API_KEY','saved-file'}):
            detail='Save a Meta Model API key in the text entry first.'
            return dict(base,status='SMOKE',failure_kind='missing_api_key',detail=detail,chat=_canon_chat(mode,readiness,detail=detail))
        if agent_live is None:
            return dict(base,status='SMOKE',failure_kind='rag_agent_missing',detail='Head has no canon RAG agent bound.')
        try:
            from tools.stable_hub_lab.canon_smoke_alpha import rag_consumability_prompt,rag_consumability_result
            agent_live.mode=mode
            state=agent_live.control('status')
            if refresh and state.get('status')!='running':
                state=agent_live.control('start',rag_consumability_prompt())
            events=state.get('events',[])
            if state.get('status')=='running':
                return dict(base,status='running',rag=dict(run_id=state.get('run_id'),events=events[-20:]),
                    detail='RAG agent is producing smoke results.',chat=_canon_chat(mode,readiness,events))
            if state.get('status')!='review_pending':
                if not refresh and state.get('status')=='idle':return base
                assistant=next((e for e in reversed(events) if e.get('kind')=='assistant'),{})
                detail=assistant.get('text') or state.get('status')
                return dict(base,status='SMOKE',failure_kind='rag_blocked',detail=detail,
                    rag=dict(run_id=state.get('run_id'),state_status=state.get('status')),
                    chat=_canon_chat(mode,readiness,events,detail=detail))
            assistant=next((e for e in reversed(events) if e.get('kind')=='assistant'),{})
            probe=rag_consumability_result(assistant.get('text',''),evidence_paths=assistant.get('evidence_paths') or [],run_id=state.get('run_id'))
            if mode=='ollama':
                probe=dict(probe,status='consumable-fallback' if probe.get('consumable') else probe.get('status'),sources=['fallback'])
                for task in probe.get('tasks',[]):task['source']='fallback'
        except Exception as exc:
            return dict(base,status='SMOKE',failure_kind=type(exc).__name__,detail=str(exc),chat=_canon_chat(mode,readiness,detail=str(exc)))
    sources=probe.get('sources') or [];source=sources[0] if len(sources)==1 else 'mixed'
    audit=next((t for t in probe.get('tasks',[]) if t.get('name')=='audit_deviation'),{})
    monitor_watch=dict(status=audit.get('status','missing'),
        honest_worker_deviation=audit.get('honest_worker_deviation'),
        cheater_worker_deviation=audit.get('cheater_worker_deviation'),
        checks=audit.get('checks',{}),note='Monitor watches Muse too.')
    return dict(base,**probe,mode=mode,source=source,canon=False,readiness=readiness,
                hub_join=hub_join,monitor_watch=monitor_watch,
                chat=_canon_chat(mode,readiness,probe=probe))

def generate(token,ring0_available=False,ring0_price=None,bastion_available=False,*,default_rag=False,default_scheduler=False):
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
    assets=[*COLOR_LAW_ASSETS,scripts/'mcel-diagnostic-plugins.js',scripts/'mcel-app-parity-trace-plugin.js',scripts/'mcel-semantic-layout-inference.js',scripts/'mcel-semantic-operational-runtime.js',scripts/'mcel-semantic-instruments-shim.js']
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
    #ba-lab-sidecar{position:fixed;right:0;top:36px;bottom:0;width:280px;padding:12px;overflow:auto;background:#102236;border-left:1px solid #29445e;z-index:9;color:#e2efff;font-size:13px}
    #ba-lab-sidecar[hidden]{display:none!important} #ba-lab-sidecar h2{font-size:16px;margin:0 0 8px} #ba-lab-sidecar p{margin:6px 0} #ba-lab-sidecar ol{padding-left:24px} #ba-lab-sidecar li{margin:5px 0} #ba-lab-sidecar .defect{color:#ffc08b}
    body:has(#ba-lab-sidecar:not([hidden])) #mcel-workbench{margin-right:280px!important;width:calc(100% - 280px)!important}
    @media(max-width:900px){#ba-lab-sidecar{position:relative;top:auto;width:100%;max-height:240px;grid-column:1/-1}body:has(#ba-lab-sidecar:not([hidden])) #mcel-workbench{margin-right:0!important;width:100%!important}}
    [data-mcel-semantic-operational="byzantine-agent"] [data-mcel-region="interface-region:byzantine-agent.policy"]{grid-area:decision!important;min-width:0!important;padding:10px!important}
    #mcel-workbench form:has([name=revision]) label:is([data-field=campaign],[data-field=revision]),#mcel-workbench form:has([name=revision]) button[type=reset]{display:none!important}
    #mcel-workbench form:has([name=revision]){display:flex;flex-wrap:wrap;gap:8px;align-items:end} #mcel-workbench form:has([name=revision]) label{flex:1 1 9rem} #mcel-workbench [data-mcel-region][data-ba-policy-inactive]{display:none!important}
    #mcel-workbench form:has([name=step]) label{flex:1 1 12rem}
    #mcel-workbench form:has([name=step]){margin-bottom:14px}
    #mcel-workbench [data-mcel-mode-group]:not(:has([data-mcel-region]:not([hidden]))){display:none}

    """
    css+="""
    #ba-primary-nav{position:fixed;right:136px;top:3px;z-index:12;display:flex;gap:4px}
    #ba-primary-nav button,#ba-monitor button,#ba-canon button{background:#20394e;color:#e5f4ff;border:1px solid #52768e;border-radius:5px;padding:5px 12px;font-weight:650;cursor:pointer}
    #ba-primary-nav button[aria-pressed=true]{background:#175d49;border-color:#8fdfb0}
    body #mcel-workbench-status{padding-right:440px!important}
    #mcel-workbench[hidden],#ba-monitor[hidden],#ba-bastion[hidden],#ba-canon[hidden]{display:none!important}
    #ba-bastion{grid-row:2;overflow:auto;min-height:0;padding:16px;background:#101e2e;color:#e5f4ff;border:1px solid #344b60;border-radius:8px} #ba-bastion pre{white-space:pre-wrap;overflow-wrap:anywhere} #ba-bastion li{margin:6px 0}
    #ba-monitor,#ba-canon{grid-row:2;overflow:auto;min-height:0;padding:16px;background:#101e2e;color:#e5f4ff;border:1px solid #344b60;border-radius:8px}
    body:has(#ba-lab-sidecar:not([hidden])) #ba-monitor,body:has(#ba-lab-sidecar:not([hidden])) #ba-canon{margin-right:280px}
    #ba-monitor h2,#ba-canon h2{margin:0 0 8px;font-size:18px} #ba-monitor p,#ba-canon p{margin:6px 0}
    #ba-monitor .ba-monitor-metrics,#ba-canon .ba-monitor-metrics{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:8px;margin:12px 0}
    #ba-monitor .ba-monitor-metrics div,#ba-canon .ba-monitor-metrics div{padding:12px;background:#20374e;border:1px solid #344f66;border-radius:6px}
    #ba-monitor .ba-monitor-metrics strong,#ba-canon .ba-monitor-metrics strong{display:block;font-size:22px;margin-top:4px}
    #ba-monitor input{width:70px;background:#14273d;color:#fff;border:1px solid #52768e;border-radius:4px;padding:6px}
    #ba-monitor button:disabled,#ba-canon button:disabled{opacity:.45;cursor:not-allowed}
    #ba-monitor ul,#ba-canon ul{padding-left:20px} #ba-monitor li,#ba-canon li{padding:5px 0;overflow-wrap:anywhere}
    #ba-monitor-wallets,#ba-monitor-transactions{overflow:auto;max-height:360px}
    #ba-monitor table{border-collapse:collapse;width:100%;font-size:.85rem} #ba-monitor td,#ba-monitor th{padding:6px;text-align:left;border-bottom:1px solid #344f66;overflow-wrap:anywhere} #ba-monitor th{position:sticky;top:0;background:#20374e}

    #ba-canon-body{display:grid;grid-template-columns:minmax(0,1fr) 280px;gap:16px;align-items:start}
    #ba-canon-runbar{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-bottom:12px}
    #ba-canon-chat{display:flex;flex-direction:column;gap:8px;max-width:820px;margin:12px auto;padding:4px 10px 12px;box-sizing:border-box}
    #ba-canon-chat .rag-message{border:1px solid #355571;border-radius:10px;background:#14273d;padding:10px 12px;max-width:96%;overflow-wrap:anywhere}
    #ba-canon-chat .rag-request{align-self:flex-end;background:#183447;max-width:84%}
    #ba-canon-chat .rag-response{align-self:flex-start;border-inline-start:3px solid #526a82;width:min(100%,640px)}
    #ba-canon-chat .rag-notice{align-self:flex-start;border:0;background:transparent;padding:3px 8px}
    #ba-canon-chat .rag-message-head{font-weight:650;font-size:12px;color:#a9c1da;margin-bottom:4px}
    #ba-canon-chat .rag-message-value{font-size:15px;line-height:1.45;white-space:pre-wrap}
    #ba-canon-chat .rag-turn-group{border:1px solid #355571;border-radius:8px;background:#112337;width:100%;box-sizing:border-box}
    #ba-canon-chat .rag-turn-group>summary{padding:9px 12px;cursor:pointer;color:#dcefff}
    #ba-canon-chat .rag-group-body{display:flex;flex-direction:column;gap:8px;padding:8px}

    #ba-canon-mode-choice{display:flex;gap:14px;flex-wrap:wrap;align-items:center;margin:10px 0;padding:10px 12px;border:1px solid #344f66;border-radius:6px;background:#101e2e} #ba-canon-mode-choice legend{padding:0 4px;color:#a9c2d3;font-size:12px} #ba-canon-mode-choice label{display:flex;gap:6px;align-items:center;cursor:pointer}
    #ba-canon-accordion-controls{display:flex;align-items:center;justify-content:flex-end;gap:8px;flex-wrap:wrap;max-width:820px;margin:0 auto 6px;font-size:12px;color:#a9c2d3}
    #ba-canon-accordion-controls label{display:flex;align-items:center;gap:5px;margin-right:auto;cursor:pointer}
    #ba-canon-chat{gap:0}
    #ba-canon-chat .rag-fold{margin:0;padding:0;border:0;border-radius:0;background:transparent;width:100%;min-width:0;box-sizing:border-box}
    #ba-canon-chat .rag-fold>summary{display:block;list-style:none;cursor:pointer;padding:0 3px;line-height:20px;height:20px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-size:12px;color:#dcefff;border:0;border-radius:0;background:transparent}
    #ba-canon-chat .rag-fold>summary::-webkit-details-marker{display:none}
    #ba-canon-chat .rag-fold>summary::before{content:attr(data-marker);display:inline-block;margin-right:6px;color:#a9c2d3;font-family:monospace}
    #ba-canon-chat .rag-fold[open]>summary::before{content:'v'}
    #ba-canon-chat .rag-group-body,#ba-canon-chat .rag-history-body{display:flex;flex-direction:column;gap:0;padding:0 0 0 12px;min-width:0}
    #ba-canon-chat .rag-fold:not([open])>div,#ba-canon-chat .rag-fold:not([open])>article{display:none}
    #ba-canon-chat .rag-widget-fold[open]>article{margin:3px 0 6px}
    #ba-canon-consequences{border-left:1px solid #344b60;padding-left:14px}
    #ba-canon-composer{position:sticky;bottom:0;background:#101e2e;padding:10px 0}
    @media(max-width:900px){#ba-canon-body{grid-template-columns:1fr}#ba-canon-consequences{border-left:0;padding-left:0}}
    @media(max-width:900px){body:has(#ba-lab-sidecar:not([hidden])) #ba-monitor,body:has(#ba-lab-sidecar:not([hidden])) #ba-canon{margin-right:0} }
    """
    page='<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Byzantine Agent · Experimental Setup</title><style>'+css+'</style></head><body class="mcel-workbench-page"><p id="mcel-workbench-status" role="status" aria-live="polite">Mounting MCEL…</p><nav id="ba-primary-nav" aria-label="Agent areas"><button id="ba-agent-nav" type="button" aria-pressed="true">Agent</button><button id="ba-bastion-nav" type="button" aria-pressed="false" hidden>Bastion</button><button id="ba-monitor-nav" type="button" aria-pressed="false">Monitor</button><button id="ba-canon-nav" type="button" aria-pressed="false">Muse</button><button id="ba-scheduler-nav" type="button" aria-pressed="false">Scheduler</button></nav><button id="ba-evaluator-open" type="button" hidden>Lab evaluator</button><dialog id="ba-evaluator-dialog" class="mi-dialog" aria-label="Lab evaluator — operator only"><header class="mi-dialog-head"><h2>Lab evaluator — operator only</h2><button type="button" id="ba-evaluator-close">Close</button></header><p>Fixture ground truth. Not available to Agent decision logic and not verification evidence.</p><div id="ba-evaluator-output"></div></dialog><div id="mcel-workbench"></div><section id="ba-bastion" hidden aria-label="Bastion workspace"><h2>Bastion workspace</h2><p id="ba-bastion-state" role="status">Ready</p><p>Native Btrfs · accepted arithmetic responses and dependent running total · provisional work is not a certified result.</p><pre id="ba-bastion-summary"></pre><h3>Latest recovery</h3><pre id="ba-bastion-recovery"></pre><h3>Transaction assurance</h3><ul id="ba-bastion-assurance"></ul><h3>Checkpoint history</h3><ul id="ba-bastion-checkpoints"></ul></section><section id="ba-monitor" hidden aria-label="Ring 0 Monitor"><h2>Ring 0 Monitor</h2><p id="ba-monitor-state" role="status">Loading Monitor status…</p><p>Separate enrolled Ring 0 Worker bank · lab credits · committed arithmetic observations only</p><div><label>Concurrent verifications <input id="ba-monitor-concurrency" type="number" min="1" step="1" value="1"></label> <button id="ba-monitor-apply" type="button">Apply</button> <button id="ba-monitor-pause" type="button">Pause monitoring</button> <button id="ba-monitor-resume" type="button">Resume monitoring</button></div><div class="ba-monitor-metrics" id="ba-monitor-metrics"></div><h3>Active verifications</h3><ul id="ba-monitor-active"></ul><h3>Verification history</h3><ul id="ba-monitor-history"></ul><h3>Requester intelligence · owner inspection</h3><p id="ba-monitor-reporter"></p><p>Candidate value = confirmed defects / distinct flags × confirmed flagged defects for this wallet. No payouts implemented. Only qualified Ring 0 findings count.</p><h3>Worker identities and value added</h3><div id="ba-monitor-wallets"></div><h3>Transaction report history</h3><div id="ba-monitor-transactions"></div><p id="ba-monitor-error" role="alert"></p></section><section id="ba-canon" hidden aria-label="Muse Canon conversation"><div id="ba-canon-toolbar"><div id="ba-canon-runbar"><button type="button" disabled>Start stepped run</button><button type="button" disabled>Pause</button><button type="button" disabled>Auto-run</button><strong id="ba-canon-run-state">IDLE</strong><span id="ba-canon-settlements">live settlements · Ring 3 0 · Ring 0 0 · invalidated 0 · restarts 0 · credits 0</span></div><h2>Muse Canon conversation</h2><fieldset id="ba-canon-mode-choice"><legend>Canon mode</legend><label><input type="radio" name="ba-canon-mode" value="deterministic" data-canon-mode="deterministic">Deterministic</label><label><input type="radio" name="ba-canon-mode" value="api-key" data-canon-mode="api-key">API key (actual Muse)</label><label><input type="radio" name="ba-canon-mode" value="ollama" data-canon-mode="ollama">Fallback Ollama</label></fieldset><p id="ba-canon-position">Following live observations</p><p id="ba-canon-state" role="status">Canon seat not run yet.</p><p id="ba-canon-boundary">User instruction, Muse activity, RAG retrieval, worker/Hub results, monitor verdict and meter receipt. Choosing a Canon mode starts that mode test; opening Muse Canon does not.</p><div><label>Muse API key <input id="ba-canon-api-key" type="password" autocomplete="off" placeholder="Paste API key; saved between runs"></label> <button id="ba-canon-save-key" type="button">Save API key</button> <button id="ba-canon-clear-key" type="button">Clear saved key</button> <span id="ba-canon-key-state" role="status">API key not loaded yet.</span></div></div><div id="ba-canon-body"><div id="ba-canon-main-column"><div id="ba-canon-center"><div id="ba-canon-accordion-controls" aria-label="Conversation display"><label><input id="ba-canon-auto-shrink" type="checkbox" checked> Auto-shrink completed groups</label><button id="ba-canon-expand-all" type="button">Expand all</button><button id="ba-canon-collapse-all" type="button">Collapse all</button></div><div id="ba-canon-chat" role="region" aria-label="Muse Canon conversation" aria-live="polite"></div></div><form id="ba-canon-composer" class="ba-chat-composer" aria-label="Muse Canon conversation controls"><div class="ba-chat-composer-row"><input id="ba-canon-prompt" type="text" readonly value="Produce the Main Computer canon smoke consumability results."><button id="ba-canon-refresh" type="button">Use example</button><button id="ba-canon-send" class="ba-chat-send" type="submit" aria-label="Send next turn">↑</button></div><p>Choosing a Canon mode starts a fresh test run.</p></form></div><aside id="ba-canon-consequences" aria-label="Consequences"><h2>Consequences</h2><p>Operator observation · not Agent evidence</p><div class="ba-monitor-metrics" id="ba-canon-metrics"></div><h3>Consumability tasks</h3><ul id="ba-canon-tasks"></ul><h3>Monitor watches Muse</h3><p id="ba-canon-audit">Audit deviation not run yet.</p><h3>Hub join</h3><p id="ba-canon-hub">Hub state not loaded yet.</p><p id="ba-canon-error" role="alert"></p><ol id="ba-canon-consequence-events"></ol></aside></div><footer id="ba-canon-timeline" aria-label="Observation timeline"><strong>Observation timeline</strong> <button id="ba-canon-follow" type="button" aria-pressed="true">Follow live</button> <span id="ba-canon-timeline-state">Waiting for the simulation to start</span></footer></section><section id="ba-scheduler" hidden aria-label="Byzantine Scheduler"><header><h2>Byzantine Scheduler</h2><p id="ba-scheduler-state" role="status">Loading scheduler ledger…</p><p class="ba-scheduler-boundary">Questionable history · provisional visible · validation before regeneration · neural suspicion never blackballs</p></header><div class="ba-scheduler-scroll"><div id="ba-scheduler-subchat-view" aria-label="Subchat turns"></div><div id="ba-scheduler-chat" role="region" aria-label="Scheduler conversation"></div><div id="ba-scheduler-events" aria-label="Self-correction events"></div><details class="ba-scheduler-workspace"><summary>MCEL scheduler workspace</summary><iframe id="ba-scheduler-app" title="Byzantine Scheduler MCEL app" src="/scheduler-app"></iframe></details><p id="ba-scheduler-error" role="alert"></p></div></section><aside id="ba-lab-sidecar" aria-label="Stable Hub Lab — operator only" hidden><h2>Stable Hub Lab</h2><p>Operator only · not Agent evidence</p><div id="ba-lab-activity"></div></aside>'
    if bastion_available:page=page.replace('aria-pressed="false" hidden>Bastion','aria-pressed="false">Bastion')
    # The laboratory owns navigation. Keep the original MCEL workbench mounted
    # in its own experiment region; switching views never changes its authority.
    rag_view=(ROOT/'tools/stable_hub_lab/rag_observer_ui.html').read_text(encoding='utf-8')
    if default_rag and not default_scheduler:rag_view=rag_view.replace('id="ba-rag-page"','id="ba-rag-page" data-default-view="true"',1)
    head,legacy=page.split('<body class="mcel-workbench-page">',1)
    nav_start=legacy.index('<nav id="ba-primary-nav"');nav_end=legacy.index('</nav>',nav_start)+len('</nav>')
    nav=legacy[nav_start:nav_end].replace('<nav ','<div ',1).replace('</nav>','</div>')
    legacy=legacy[:nav_start]+legacy[nav_end:]
    evaluator='<button id="ba-evaluator-open" type="button" hidden>Lab evaluator</button>'
    legacy=legacy.replace(evaluator,'',1)
    canon_start=legacy.index('<section id="ba-canon"');canon_end=legacy.index('</section><section id="ba-scheduler"',canon_start)+len('</section>')
    canon=legacy[canon_start:canon_end];legacy=legacy[:canon_start]+legacy[canon_end:]
    sched_start=legacy.index('<section id="ba-scheduler"');sched_end=legacy.index('</section><aside id="ba-lab-sidecar"',sched_start)+len('</section>')
    scheduler=legacy[sched_start:sched_end];legacy=legacy[:sched_start]+legacy[sched_end:]
    scheduler_page='<section id="ba-scheduler-page" aria-label="Byzantine Scheduler"'+('' if default_scheduler else ' hidden')+'>'+scheduler.replace(' hidden aria-label',' aria-label',1)+'</section>'
    canon_page=('<span data-default-scheduler="true" hidden></span>' if default_scheduler else '')+'<section id="ba-canon-page" aria-label="Muse Canon" hidden>'+canon+'</section>'
    page=head+'<body class="mcel-workbench-page">'+rag_view.replace('<!-- BA_LEGACY_NAV -->',nav+evaluator).replace('<!-- BA_LEGACY_VIEW -->',canon_page+scheduler_page+'<section id="ba-legacy-page" aria-label="Arithmetic verification" hidden>'+legacy+'</section>')
    for k,v in [('ir',ir),('plan',plan),('token',token),('checkpoints',catalog),('form',dict(order=['environment','executionMode','checkpoint','minWorkerBridgeCredits','maxRing3Price','fixtureRing3Price','maliciousResponse','unfold',*[k for k in exp.DEFAULTS if k!='environment']],multiline=[k for k in exp.DEFAULTS if k.endswith('Levels')],labels={'maliciousResponse':'Lab only: malicious response number (0 = no forced fault)','minWorkerBridgeCredits':'Minimum Worker bridged balance (credits)','maxRing3Price':'Maximum Ring 3 request price (credits)','fixtureRing3Price':'Simulated Ring 3 asking price (credits)','checkpoint':'Trust checkpoint name or exact ID','executionMode':'Execution mode','defectivePctLevels':'Defective fixture percentage (not Worker population)','modelLevels':'Model candidates (planning only)','trustIncreaseLevels':'Trust increase multiplier (BA plan only)','trustReductionLevels':'Trust reduction multiplier (BA plan only)','discrepancyPriorityLevels':'Discrepancy priority (BA plan only)','ragThresholdLevels':'RAG threshold (BA plan only)','checkerTrustLevels':'Checker threshold (BA plan only)','retrospectivePctLevels':'Retrospective sampling (BA plan only)','budgetPctLevels':'Verification budget (BA plan only)'}))]:
        page+=f'<script type="application/json" id="ba-{k}">{safe(v)}</script>'
    for path in assets:
        source=(ROOT/path).read_text(encoding='utf-8');assert '</script' not in source.lower();page+='<script>\n'+source+'\n</script>'
    page+='''<script>
const load=k=>JSON.parse(document.getElementById('ba-'+k).textContent);
const variants=(field,actions)=>({field,actions:actions.map(([value,label])=>({value,label}))});
const allowed={configure:['experiment-lab','configure-experiment','configureExperiment','consequential'],inspect:['recorded-experiments','inspect-experiment','inspectExperiment','external-read'],control:['campaign-lifecycle','control-campaign','controlCampaign','consequential'],advance:['campaign-lifecycle','advance-experiment','advanceExperiment','consequential'],policy:['campaign-lifecycle','update-economic-policy','updateEconomicPolicy','consequential']};
const permitted=r=>{const a=allowed[r.operation];return r.appId==='byzantine-agent'&&a&&r.capabilityId==='capability:'+a[0]&&r.intentId==='intent:'+a[1]&&r.effectId==='effect:'+a[1]+'.request'&&r.runtimeMethod===a[2]&&r.risk===a[3];};
let following=false,campaign='',timer=null,polling=false,revision=0,followMode='live',cursor=0,atFrontier=false;
const status=document.getElementById('mcel-workbench-status');
const root=document.getElementById('mcel-workbench');
const replayForm=()=>root.querySelector('form:has([name=step])');
const controlForm=()=>root.querySelector('form:has([name=campaign]):not(:has([name=step])):not(:has([name=expectedCommitted])):not(:has([name=revision]))');
const policyForm=()=>root.querySelector('form:has([name=revision])');
const nextForm=()=>root.querySelector('form:has([name=expectedCommitted])');
let interactive=false,nextAllowed=false,checkpointMode=false,lastInspect='live',policyIdentity='',sidecarEpoch=0,agentBusy=0;
const sidecar=document.getElementById('ba-lab-sidecar');
const sidecarActivity=document.getElementById('ba-lab-activity');
function showPolicy(data,c){
 const form=policyForm(),entry=data.find(x=>x.id==='live-policy');if(!form)return;
 form.closest('[data-mcel-region]').toggleAttribute('data-ba-policy-inactive',!entry);
 sidecar.hidden=!entry;if(!entry)return;
 const identity=c+':'+entry.responseStep;if(identity!==policyIdentity){policyIdentity=identity;form.elements.campaign.value=c;form.elements.revision.value=entry.responseStep;form.elements.minimum.value=entry.detail;form.elements.maximum.value=entry.value;}
 for(const button of form.querySelectorAll('button[type=submit]'))button.disabled=['COMPLETE','PAUSED','CANCELLED','INCOMPLETE'].includes(entry.status);
 refreshSidecar(c);
}
async function refreshSidecar(c){
 const epoch=++sidecarEpoch;try{const response=await fetch('/api/lab-evaluator',{method:'POST',headers:{'Content-Type':'application/json','X-BA-Token':load('token')},body:JSON.stringify({campaign:c})});const data=await response.json();if(!response.ok)throw Error(data.error);if(epoch!==sidecarEpoch||c!==campaign||sidecar.hidden)return;
 const a=data.activity;if(!a)return;const lines=[a.status,`Policy revision ${a.revision} · minimum ${a.policy.minWorkerBridgeCredits} credits · maximum ${a.policy.maxRing3Price} credits`,`Lab asking price ${a.policy.fixtureRing3Price} credits`,`${a.eligibleWorkers} eligible wallets · ${a.remainingEligible} matching unused responses`,`${a.remainingPool} total unused responses`,`${(a.blackballs||[]).length} blackballed wallets`,a.maliciousResponse?`Forced malicious response #${a.maliciousResponse} · ${data.committed>=a.maliciousResponse?'committed':'pending'}`:'No forced malicious response',data.truthAvailable?`${data.defects.length} defective among ${data.committed} committed responses`:'Evaluator truth unavailable'];
 const content=lines.map(x=>{const p=document.createElement('p');p.textContent=x;return p;});const list=document.createElement('ol');const defects=new Set(data.defects.map(x=>x.response));const injected=new Set(data.defects.filter(x=>x.injected).map(x=>x.response));for(const item of a.selections.slice().reverse()){const li=document.createElement('li');li.textContent=`Response #${item.response} · policy ${item.revision}`+(injected.has(item.response)?' · Injected defect':defects.has(item.response)?' · Defective':'');if(defects.has(item.response))li.className='defect';list.append(li);}sidecarActivity.replaceChildren(...content,list);
 }catch(e){if(epoch===sidecarEpoch&&!sidecar.hidden)sidecarActivity.textContent='Lab activity unavailable: '+e.message;}
}
function syncArithmeticComposer(){
 const box=document.getElementById('ba-arithmetic-composer');if(!box)return;
 const chooser=document.getElementById('ba-arithmetic-acceptance'),send=document.getElementById('ba-arithmetic-send');
 chooser.hidden=!checkpointMode;chooser.disabled=!nextAllowed;
 box.hidden=!interactive;
 send.disabled=!nextAllowed||(checkpointMode&&!chooser.value);
 document.getElementById('ba-arithmetic-draft').textContent=!nextAllowed?'Waiting for the current observation…':checkpointMode?'Accept the current response and request the next calculation.':'Request the next calculation.';
 document.getElementById('ba-arithmetic-composer-hint').textContent=checkpointMode?'Choose an acceptance policy. Verification remains available on the response card.':'Send advances one query; historical observations cannot advance execution.';
}
function nextState(enabled,count=0,reviewed=false){nextAllowed=enabled;const f=nextForm();if(!f)return;f.elements.campaign.value=campaign;f.elements.expectedCommitted.value=count;for(const button of f.querySelectorAll('button[type=submit]')){const action=button.dataset.mcelSubmitValue;button.hidden=checkpointMode?action==='next':action!=='next';button.disabled=!enabled;button.setAttribute('aria-disabled',String(button.disabled));}f.hidden=!interactive||checkpointMode;f.querySelector('[data-ba-next-hint]').textContent=enabled?('Review the response, then advance one query.'):'Waiting for the current observation, or campaign is not at a decision boundary.';syncArithmeticComposer();}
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
    'economic-policy':{labels:{minimum:'Minimum bridged credits',maximum:'Maximum Ring 3 price (credits)'}},
    'experiment-next':{submitVariants:variants('decision',[['next','Next query'],['provisional','Provisional'],['manual','Manual']])},
    'campaign-control':{submitVariants:variants('operation',[['pause','Pause campaign'],['resume','Resume campaign'],['cancel','Cancel campaign']])}},
    capabilities:{authorize:async r=>Boolean(permitted(r)),invoke:async r=>{
      if(!permitted(r))throw Error('Denied capability');const args=r.arguments;const auto=following&&polling&&r.operation==='inspect'&&args.operation===followMode&&args.campaign===campaign&&args.run==='';
      if(r.operation==='inspect'&&!auto)stopFollow();if(r.operation==='inspect')lastInspect=args.operation;
      const epoch=revision;
      if(!auto)report('Processing '+(args.action||args.operation||r.operation)+'…');
      agentBusy++;try{
        const response=await fetch('/api/experiment',{method:'POST',headers:{'Content-Type':'application/json','X-BA-Token':load('token')},body:JSON.stringify({operation:r.operation,arguments:args})});
        const data=await response.json();if(!response.ok)throw Error(data.error);
        const entry=data.find(x=>x.id==='campaign');
        if(auto&&epoch!==revision)throw Error('Historical view selected; live read superseded');
        if(r.operation==='configure'&&args.action==='run'&&entry){checkpointMode=args.design==='checkpoint-review';report('Campaign started: '+entry.detail);afterOperation(r.intentId,'live-observation-and-replay',()=>{interactive=args.executionMode==='interactive';begin(entry.detail,interactive?'live':'play');});}
        else if(r.operation==='configure'){const eligible=data.find(x=>x.id==='eligibility');report('Preview only · '+eligible.value+' · '+eligible.detail,eligible.value==='BLOCKED');afterOperation(r.intentId,'design-preview');}
        else if(r.operation==='advance'&&entry){if(['verify-local','verify-ring0','reference-check'].includes(args.decision)){report('Arithmetic review recorded…');}else if(args.decision.startsWith('suspect-')){report('Suspicion recorded · no charge');}else{nextState(false);report('Acceptance recorded · advancing…');afterOperation(r.intentId,'live-observation-and-replay',()=>begin(entry.detail,'live'));}}
        else if(r.operation==='policy'&&entry){report('Economic policy updated for subsequent requests');afterOperation(r.intentId,'live-observation-and-replay',()=>begin(entry.detail,'live'));}
        else if(r.operation==='control'&&entry){report('Campaign control requested: '+args.operation);afterOperation(r.intentId,'live-observation-and-replay',()=>begin(entry.detail,'live'));}
        else if(r.operation==='inspect'&&['live','play'].includes(args.operation)&&entry){setCampaign(entry.detail);const position=data.find(x=>x.id==='position');const f=replayForm();if(position&&f){f.elements.run.value=position.detail;f.elements.step.value=Number(position.value.split(' ')[0])-1;}const timeline=data.find(x=>x.id==='cursor');const progress=data.find(x=>x.id==='progress')?.value||'';const terminal=['COMPLETE','CANCELLED','PAUSED','INCOMPLETE'].includes(entry.value);const end=timeline?Number(timeline.detail)+1>=Number(progress.split(' ')[0]):true;
          interactive=data.find(x=>x.id==='execution-mode')?.value==='interactive';
          showPolicy(data,entry.detail);checkpointMode=Boolean(data.find(x=>x.id==='checkpoint-mode')||data.find(x=>x.id==='live-policy'));const review=data.find(x=>x.id==='checkpoint-review');nextState(interactive&&entry.value==='WAITING_INPUT'&&end&&Boolean(timeline),Number(progress.split(' ')[0]),Boolean(review));
          report('Campaign '+entry.value+' · '+progress+(entry.value==='WAITING_INPUT'&&end?(checkpointMode?' · Choose acceptance':' · Review response and click Next query')+(review?' · Arithmetic '+review.value:''):args.operation==='play'&&!end?' · replay '+timeline.value:''));
          followMode=args.operation;cursor=timeline?Number(timeline.detail)+1:args.step;atFrontier=end;
          if((terminal&&(args.operation==='live'||end))||(interactive&&entry.value==='WAITING_INPUT'&&end))stopFollow();else if(!auto){following=true;schedule();}}
        else {nextState(false);if(entry)setCampaign(entry.detail);const check=data.find(x=>x.id==='check');const selected=data.find(x=>x.id==='verified-run');if(selected){setCampaign(selected.value);replayForm().elements.run.value=selected.detail;}report(check?'Fixture verification: '+check.value:args.operation==='campaign-results'?'Campaign results loaded · '+entry.value:'Historical event displayed · live following paused',check?.value==='MISMATCH');}
        return data;
      }catch(e){if(!auto||epoch===revision){report(e.message,true);if(auto)stopFollow();}throw e;}finally{agentBusy--;}
    }}});
  root.addEventListener('mcel:parity-operation',event=>{
    if(event.detail?.phase!=='settled'||!nextView||nextView.intentId!==event.detail.intentId)return;
    const pending=nextView;nextView=null;
    if(event.detail.disposition!=='completed')return;
    // Defer beyond the current result/receipt commit.
    setTimeout(async()=>{try{const receipt=await showView(pending.view);if(receipt.disposition!=='completed')throw Error('Workspace transition refused');pending.start?.();}catch(e){report(e.message,true);}},0);
  });
  root.addEventListener('mcel:view-transition',event=>{
    if(event.detail?.stateId==='state:view'&&event.detail.value!=='live-observation-and-replay'){stopFollow();sidecar.hidden=true;}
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
  const reviewOrReport=async (step,decision,observedCampaign)=>{if(!campaign||polling||campaign!==observedCampaign)return;const c=campaign;const f=replayForm();const selected=Number(f.elements.step.value);const run=f.elements.run.value;const wasFollowing=following;const wasMode=followMode;const viewMode=lastInspect;stopFollow();const result=await window.__baApp.execute('intent:advance-experiment',{campaign:c,expectedCommitted:step,decision});if(result.disposition!=='completed')return;if(viewMode==='live'||viewMode==='play'&&atFrontier){await window.__baApp.execute('intent:inspect-experiment',{campaign:c,run:'',step:0,operation:'live'});}else{await window.__baApp.execute('intent:inspect-experiment',{campaign:c,run,step:selected,operation:'playback'});if(wasFollowing)begin(c,wasMode);}};
  const circumstances=McelSemanticInstrumentsShim.mountCircumstances(root,load('ir'),window.__baApp,{schema:'mcel.semantic-circumstances.v1',collection:evidenceNode.id,presentation:'conversation',ring0Available:__RING0_AVAILABLE__,ring0Price:__RING0_PRICE__,canAcceptResponse,onResponseAccept:acceptResponse,onResponseVerify:(step,method,c)=>['local','ring0'].includes(method)?reviewOrReport(step,method==='ring0'?'verify-ring0':'verify-local',c):undefined,onResponseSuspicion:(step,scope,c)=>scope==='response'?reviewOrReport(step,'suspect-response',c):undefined});
  window.__baApp.onDispose(()=>{stopFollow();circumstances.dispose();});
  // Presentation-only annotations on generated semantic controls. The backend
  // still validates every operation and owns all execution eligibility.
  policyForm().closest('[data-mcel-region]').setAttribute('data-ba-policy-inactive','');
  const nf=nextForm();
  const nh=document.createElement('p');nh.dataset.baNextHint='';nh.setAttribute('role','note');nf.prepend(nh);
  nf.addEventListener('submit',e=>{if(!nextAllowed){e.preventDefault();e.stopImmediatePropagation();return;}stopFollow();nextAllowed=false;syncArithmeticComposer();for(const b of nf.querySelectorAll('button[type=submit]'))b.setAttribute('aria-disabled','true');},true);
  const conversationRegion=root.querySelector('[data-mcel-region="interface-region:byzantine-agent.observations"] [data-presentation=conversation]');
  const composer=document.createElement('form');composer.id='ba-arithmetic-composer';composer.className='ba-chat-composer';composer.hidden=true;composer.setAttribute('aria-label','Agent conversation controls');
  composer.innerHTML='<div class="ba-chat-composer-row"><div id="ba-arithmetic-draft" class="ba-chat-draft" aria-live="polite"></div><select id="ba-arithmetic-acceptance" aria-label="Acceptance policy"><option value="">Choose acceptance</option><option value="manual">Manual</option><option value="provisional">Provisional</option></select><button id="ba-arithmetic-send" class="ba-chat-send" type="submit" aria-label="Send next turn" title="Send next turn" disabled>↑</button></div><p id="ba-arithmetic-composer-hint" class="ba-chat-composer-hint"></p>';
  if(conversationRegion)conversationRegion.append(composer);
  const chooser=composer.querySelector('select');chooser.onchange=syncArithmeticComposer;
  composer.onsubmit=e=>{e.preventDefault();if(!nextAllowed||!interactive||composer.hidden)return;const decision=checkpointMode?chooser.value:'next';if(!['manual','provisional','next'].includes(decision))return;const f=nextForm(),button=f?.querySelector(`[data-mcel-submit-value="${decision}"]`);if(!button||button.disabled)return;f.requestSubmit(button);syncArithmeticComposer();};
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
  primary.textContent='Trust checkpoint — unfolding lab campaign';
  for(const option of Array.from(design.options))if(option!==primary)advanced.append(option);
  design.replaceChildren(primary,advanced);design.value='checkpoint-review';
  const visibleFields=new Set(['environment','executionMode','design','checkpoint','rounds','minWorkerBridgeCredits','maxRing3Price','fixtureRing3Price','maliciousResponse','recordReplay','action']);
  function refreshCheckpointSetup(){
    const active=design.value==='checkpoint-review';
    setup.toggleAttribute('data-ba-checkpoint-first',active);
    checkpointPicker.value=checkpointField.value;
    for(const label of setup.querySelectorAll('label[data-field]')){
      const name=label.dataset.field;
      label.hidden=active?!visibleFields.has(name):['checkpoint','minWorkerBridgeCredits','maxRing3Price','fixtureRing3Price','maliciousResponse','unfold'].includes(name);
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
      hint.textContent=selected.workers+' wallets · '+selected.outstanding+' outstanding responses. Responses are selected as the campaign unfolds; edit the economic policy during the run.'+(catalog.rejected.length?' '+catalog.rejected.length+' invalid capture(s) excluded.':'');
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
  // Primary navigation is a presentation switch, never a lifecycle command.
  const monitorPane=document.getElementById('ba-monitor');
  const agentNav=document.getElementById('ba-agent-nav'),monitorNav=document.getElementById('ba-monitor-nav');
  const monitorState=document.getElementById('ba-monitor-state'),monitorInput=document.getElementById('ba-monitor-concurrency');
  const monitorError=document.getElementById('ba-monitor-error');
  let monitorPoll=null,monitorBusy=false,monitorSequence=-1,agentMonitorSequence=-1,monitorCampaign='',monitorConfigured=false;
  function renderIntelligence(data){
    const r=data.reporter;
    document.getElementById('ba-monitor-reporter').textContent=r?`${r.identity} · ${r.flags} distinct flags · ${r.confirmedDefects} confirmed defects · ${r.verifiedMatches} matches · ${r.unresolved} unresolved · effectiveness ${r.effectiveness}`:'No active campaign';
    function table(id,headers,rows){const t=document.createElement('table');const head=t.createTHead().insertRow();for(const h of headers){const th=document.createElement('th');th.textContent=h;head.append(th);}const body=t.createTBody();for(const row of rows){const tr=body.insertRow();for(const value of row)tr.insertCell().textContent=String(value);}document.getElementById(id).replaceChildren(t);}
    table('ba-monitor-wallets',['Synthetic wallet','Captured balance (credits)','Transactions','Flags','Confirmed flagged defects','Candidate value','Eligibility'],data.workers.map(w=>[w.wallet,w.availableCredits??'Unknown',w.transactions,w.flags,w.confirmedDefects,w.valueAdded,w.blackballed?'Blackballed':'Eligible']));
    table('ba-monitor-transactions',['Response','Transaction','Synthetic wallet','Reported','Ring 0 outcome','Initiator'],data.transactions.map(t=>[t.response,t.transaction,t.wallet,t.flagged?'Yes':'No',t.verdict,t.initiator??'—']));
  }
  async function monitorRequest(action='status',concurrency=null){
    const response=await fetch('/api/monitor',{method:'POST',headers:{'Content-Type':'application/json','X-BA-Token':load('token')},body:JSON.stringify(action==='configure'?{action,concurrency}:{action})});
    const data=await response.json();if(!response.ok)throw Error(data.error);return data;
  }
  function renderMonitor(data){
    monitorState.textContent=data.state+(data.requesterRing===0?' · Ring 0 requester enrolled':' · Start with --ring0-worker');
    monitorInput.max=String(data.workers||1);if(!monitorConfigured){monitorInput.value=String(data.concurrency||1);monitorConfigured=true;}
    for(const [id,disabled] of [['ba-monitor-apply',!data.workers],['ba-monitor-pause',!data.workers||data.state==='Paused'],['ba-monitor-resume',!data.workers||data.state!=='Paused']])document.getElementById(id).disabled=disabled;
    monitorInput.disabled=!data.workers;
    const metrics=[['Monitoring Workers',data.workers],['On-demand Workers',__RING0_AVAILABLE__?1:0],['In progress',data.active.length],['Outstanding',data.outstanding],['Verified this session',data.completed],['Failed attempts',data.failed],['Wallets blackballed (campaign)',data.blackballs],['Reported responses',data.priorities['Reported response']],['Reported Workers (outstanding responses)',data.priorities['Reported Worker']],['Routine outstanding',data.priorities.Routine]];
    document.getElementById('ba-monitor-metrics').replaceChildren(...metrics.map(([label,value])=>{const d=document.createElement('div'),b=document.createElement('strong');d.textContent=label;b.textContent=value;d.append(b);return d;}));
    function list(id,items){document.getElementById(id).replaceChildren(...(items.length?items:['None']).map(x=>{const li=document.createElement('li');li.textContent=x;return li;}));}
    list('ba-monitor-active',data.active.map(x=>`Worker ${x.worker} · response #${x.response} · ${x.reason} · ${x.campaign.slice(-8)}`));
    list('ba-monitor-history',data.recent.map(x=>`${x.campaign.slice(-8)} · response #${x.response} · Worker ${x.worker} · ${x.reason} · ${x.verdict}${x.charge?' · '+x.charge+' lab credits':''}${x.error?' · '+x.error:''}`));
    monitorError.textContent=data.error||'';monitorSequence=data.sequence;monitorCampaign=data.campaign;
  }
  async function refreshMonitor(action='status',value=null){
    if(monitorBusy){if(action==='status')return;setTimeout(()=>refreshMonitor(action,value),100);return;}monitorBusy=true;
    try{const data=await monitorRequest(action,value);renderMonitor(data);if(!monitorPane.hidden&&data.requesterRing===0){const intelligence=await monitorRequest('intelligence');if(!monitorPane.hidden)renderIntelligence(intelligence);}
      // Refresh only the live frontier, not a historical replay or an open verification modal.
      if(!root.hidden&&monitorCampaign===campaign&&monitorSequence!==agentMonitorSequence&&lastInspect==='live'&&atFrontier&&!agentBusy&&!polling&&!document.querySelector('dialog[open]')&&root.querySelector('[data-mcel-region]:not([hidden]) form:has([name=step])')){
        agentMonitorSequence=monitorSequence;
        await window.__baApp.execute('intent:inspect-experiment',{campaign,run:'',step:0,operation:'live'},'observation-follow');
      }
      if(!monitorPane.hidden&&campaign&&!sidecar.hidden)refreshSidecar(campaign);
    }catch(e){monitorError.textContent=e.message;}finally{monitorBusy=false;}
  }
  const bastionPane=document.getElementById('ba-bastion'),bastionNav=document.getElementById('ba-bastion-nav');
  let bastionBusy=false;
  async function refreshBastion(){
    if(bastionPane.hidden||bastionBusy)return;bastionBusy=true;
    try{
      const response=await fetch('/api/bastion',{method:'POST',headers:{'Content-Type':'application/json','X-BA-Token':load('token')},body:JSON.stringify({action:'status'})});
      const data=await response.json();if(!response.ok)throw Error(data.error||'Workspace unavailable');
      document.getElementById('ba-bastion-state').textContent=data.state+(data.error?' · '+data.error:'');
      document.getElementById('ba-bastion-summary').textContent=`Accepted responses: ${data.accepted??0} · Running total: ${data.total??0} · Checkpoints: ${data.checkpointCount??0} · Rollbacks: ${data.rollbacks??0}\nWorkspace SHA256: ${data.workspaceSha256??'—'}\nPending reassessment: ${(data.pending||[]).join(', ')||'None'}`;
      const recovery=data.lastRecovery;document.getElementById('ba-bastion-recovery').textContent=recovery?`Restored before response #${recovery.beforeResponse} · Replaced: ${recovery.replaced.join(', ')} · Replayed: ${recovery.replayedResponses.join(', ')} · Preserved prefix: ${recovery.preservedPrefix}`:'No rollback yet';
      const list=(id,rows)=>document.getElementById(id).replaceChildren(...rows.map(text=>{const li=document.createElement('li');li.textContent=text;return li;}));
      list('ba-bastion-assurance',(data.assurance||[]).map(x=>`Response #${x.response} · ${x.status}`));
      list('ba-bastion-checkpoints',(data.checkpoints||[]).map(x=>`Checkpoint ${x.checkpoint} · ${x.accepted} accepted · ${(x.seconds*1000).toFixed(1)} ms · ${x.workspaceSha256.slice(0,16)}`));
    }catch(e){document.getElementById('ba-bastion-state').textContent=e.message;}finally{bastionBusy=false;}
  }
  const canonPane=document.getElementById('ba-canon'),canonNav=document.getElementById('ba-canon-nav');
 const schedulerPane=document.getElementById('ba-scheduler'),schedulerNav=document.getElementById('ba-scheduler-nav');
 if(document.querySelector('[data-default-scheduler]')){setTimeout(()=>schedulerNav?.click(),0);}
 function renderSchedulerChat(d){if(d.error){document.getElementById('ba-scheduler-error').textContent=d.error;return;}document.getElementById('ba-scheduler-state').textContent=(d.verdict||'loaded')+' · stage: '+d.stage;
  document.getElementById('ba-scheduler-chat').innerHTML=(d.messages||[]).map((m,i,all)=>'<details class="rag-turn-group rag-fold" data-group="turn:'+m.id+'" data-status="'+(m.status.includes('damaged')||m.status.includes('suspect')?'invalid':'')+'" data-depth="2" '+(i===all.length-1?'open':'')+'><summary><span class="rag-group-title">'+m.title+'</span> <span class="rag-group-meta">'+m.status+'</span></summary><div class="rag-group-body"><details class="rag-widget-fold rag-fold" data-depth="1" open><summary>'+m.title+' · '+m.text+'</summary><article class="rag-message '+(m.role==='user'?'rag-request':'rag-response')+'"><div class="rag-message-head">'+m.title+' · '+m.status+'</div><div class="rag-message-value">'+m.text+'</div><div class="rag-message-meta">'+(m.source||'bs01 lab ledger')+' · provisional visible</div></article></details></div></details>').join('');
  const esc=t=>String(t).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
  document.getElementById('ba-scheduler-backlog-subtitle').textContent='backlog: '+((d.subchats||[]).reduce((n,c)=>n+((c.invalidation_metrics||{}).unvalidated||0),0))+' unvalidated \u00b7 '+((d.subchats||[]).reduce((n,c)=>n+((c.invalidation_metrics||{}).behind||0),0))+' suspect';
  // Signal-style repopulation: buttons/rows are created once per id and
  // their guts updated in place; nodes are never rebuilt, so a click
  // cannot be eaten by a poll replacing the pressed element.
  const subnavEl=document.getElementById('ba-scheduler-subnav');
  for(const c of (d.subchats||[])){const m=c.invalidation_metrics||{behind:0,invalidations:0,checked:0};
   let b=subnavEl.querySelector('[data-subchat="'+c.id+'"]');
   if(!b){b=document.createElement('button');b.type='button';b.dataset.subchat=c.id;b.appendChild(document.createTextNode(''));
    b.addEventListener('click',async()=>{window._baSelectedSubchat=c.id;const r=await fetch('/api/scheduler',{method:'POST',headers:{'Content-Type':'application/json','X-BA-Token':load('token')},body:JSON.stringify({action:'status'})});renderSchedulerChat(await r.json());});
    subnavEl.appendChild(b);}
   let sub=b.querySelector('.ba-nav-subtitle');if(!sub){sub=document.createElement('span');sub.className='ba-nav-subtitle';b.appendChild(sub);}
   b.childNodes[0].nodeValue=c.title+' \u00b7 '+c.status;
   sub.textContent='['+(m.unvalidated||0)+'] -> ('+m.behind+'/'+m.invalidations+'/'+m.checked+')';
   b.className=m.behind?'ba-behind':(m.invalidations?'ba-reconciled':'');
   b.setAttribute('aria-pressed',c.id===window._baSelectedSubchat?'true':'false');}
  const poolEl=document.getElementById('ba-scheduler-pool-nav');
  if(!poolEl.querySelector('h3')){const h=document.createElement('h3');h.textContent='Worker pool';poolEl.appendChild(h);}
  for(const w of (d.worker_pool||[])){let row=poolEl.querySelector('[data-worker="'+w.slug+'"]');
   if(!row){row=document.createElement('p');row.dataset.worker=w.slug;poolEl.appendChild(row);}
   row.textContent=w.slug+' \u00b7 price '+w.base_price+' \u00b7 reliability '+w.reliability+' \u00b7 served '+w.served+' \u00b7 flags '+w.flags+' \u00b7 mismatches '+w.mismatches+(w.suspect_turns?' \u00b7 '+w.suspect_turns+' suspect unchecked':'')+(w.invalidated?' \u00b7 LOCALLY INVALIDATED':'');}

  const renderDashboard=d=>{
   document.getElementById('ba-scheduler-chat').hidden=true;document.getElementById('ba-scheduler-events').hidden=true;
   const chats=d.subchats||[];const pool=d.worker_pool||[];const defs=d.defaults||{};const hist=d.blackball_history||[];
   const unv=chats.reduce((n,c)=>n+((c.invalidation_metrics||{}).unvalidated||0),0);
   const sus=chats.reduce((n,c)=>n+((c.invalidation_metrics||{}).behind||0),0);
   const drainEta=chats.filter(c=>((c.invalidation_metrics||{}).unvalidated||0)>0).length*3.5;
   const eta=c=>{const m=c.invalidation_metrics||{};if(c.status.startsWith('complete'))return 'done';if(c.status==='running')return 'generation ~'+Math.round((12-c.turns.length)*6.5)+'s · validated ~'+Math.round((12-c.turns.length)*6.5+3.5)+'s';return 'validating · ~'+Math.round(Math.max(3.5,(m.unvalidated||0)*1.2))+'s';};
   const bad=pool.filter(w=>w.invalidated||w.mismatches>0);
   const rec=hist.reduce((n,h)=>n+h.recovered_credits,0),cost=hist.reduce((n,h)=>n+h.proof_cost_credits,0);
   document.getElementById('ba-scheduler-subchat-view').innerHTML=
   '<div class="ba-dash-strip"><div>UNVALIDATED BACKLOG<b>'+unv+'</b><span>drain ETA ~'+Math.round(drainEta)+'s</span></div><div>SUSPECT BACKLOG<b>'+sus+'</b></div><div>CHECKER<b>1 batch / 3.5s</b><span>'+chats.length+' chats</span></div></div>'
   +'<div class="ba-dash-strip">'
   +[['Running',chats.filter(c=>c.status.startsWith('running')||c.status.startsWith('validating'))],['Provisional',chats.filter(c=>c.status.startsWith('settled-provisional'))],['Recently completed',chats.filter(c=>c.status.startsWith('complete'))]].map(([label,list])=>'<div>'+label.toUpperCase()+'<b>'+list.length+'</b></div>').join('')
   +'</div>'
   +'<section class="ba-dash"><h3>Run test</h3><p>Monitor subchat test · simulated worker pool · deterministic checker · backlog drain ETA ~'+Math.round(drainEta)+'s</p>'
   +'<button type="button" data-dash-action="add-natural-chat">Add natural chat</button> <button type="button" data-dash-action="add-fault-chat">Add fault chat</button> <button type="button" data-dash-action="add-pristine-chat">Add pristine chat</button> <button type="button" data-dash-action="add-isolated-fault-chat">Add isolated fault chat</button> <button type="button" data-dash-action="reset-run">Reset run</button><p>Live qwen4:35b-a3b-q4_K_M · container guest · real generation + surprisal checking</p><button type="button" data-dash-action="add-live-natural-chat">Add live natural chat</button> <button type="button" data-dash-action="add-live-fault-chat">Add live fault chat</button> <button type="button" data-dash-action="add-live-pristine-chat">Add live pristine chat</button> <button type="button" data-dash-action="add-live-isolated-fault-chat">Add live isolated fault chat</button></section>'
   +'<section class="ba-dash"><h3>Chats</h3><table><tr><th>Chat</th><th>Status</th><th>Unvalidated</th><th>Recycling requeued</th><th>Faulty workers</th><th>Invalidations</th><th>Suspects</th><th>Turns</th><th>ETA</th></tr>'
   +chats.map(c=>{const m=c.invalidation_metrics||{};return '<tr><td>'+esc(c.title)+'</td><td>'+esc(c.status)+'</td><td>'+(m.unvalidated||0)+'</td><td>'+(m.behind||0)+'</td><td>'+(m.invalidations||0)+'</td><td>'+(m.invalidations_caused||0)+'</td><td>'+(m.checked||0)+'</td><td>'+c.turns.length+'</td><td>'+eta(c)+'</td></tr>';}).join('')+'</table></section>'
   +'<section class="ba-dash"><h3 class="ba-flagged-turn">Bad actors</h3>'+(bad.length?'<table><tr><th>Worker</th><th>Status</th><th>Mismatches</th><th>Suspect unchecked</th><th></th></tr>'+bad.map(w=>'<tr><td>'+esc(w.slug)+'</td><td>'+(w.invalidated?'LOCALLY INVALIDATED':'suspect')+'</td><td>'+w.mismatches+'</td><td>'+(w.suspect_turns||0)+'</td><td>'+(w.invalidated&&!hist.some(h=>h.worker===w.slug)?'<button type="button" data-blackball="'+esc(w.slug)+'">Blackball</button>':'')+'</td></tr>').join('')+'</table>':'<p>None caught yet.</p>')
   +'<details><summary>Blackball history · recovered '+rec+' cr · Ring 0 proof cost '+cost+' cr · net '+(rec-cost)+' cr</summary>'
   +(hist.length?'<table><tr><th>Worker</th><th>Proven</th><th>Recovered</th><th>Ring 0 requests</th><th>Proof cost</th><th>Net</th></tr>'+hist.map(h=>'<tr><td>'+esc(h.worker)+'</td><td>'+h.proven_mismatches+'</td><td>'+h.recovered_credits+' cr</td><td>'+h.ring0_requests+'</td><td>'+h.proof_cost_credits+' cr</td><td>'+h.net_credits+' cr</td></tr>').join('')+'</table>':'<p>No blackballs yet. Simulated economics.</p>')+'</details></section>'
   +'<section class="ba-dash"><h3>Worker pool</h3><table><tr><th>Worker</th><th>Price</th><th>Reliability</th><th>Served</th><th>Flags</th><th>Mismatches</th></tr>'
   +pool.map(w=>'<tr><td>'+esc(w.slug)+'</td><td>'+w.base_price+'</td><td>'+w.reliability+'</td><td>'+w.served+'</td><td>'+w.flags+'</td><td>'+w.mismatches+'</td></tr>').join('')+'</table></section>'
   +'<section class="ba-dash"><h3>Defaults</h3>'
   +'<label>Max unvalidated backlog before pausing <input type="number" data-default="max_unvalidated_backlog" value="'+(defs.max_unvalidated_backlog??24)+'"></label> '
   +'<label>Mismatches to locally invalidate <input type="number" data-default="invalidate_at" value="'+(defs.invalidate_at??2)+'"></label> '
   +'<label>Blackball submission <select data-default="blackball_mode"><option'+(defs.blackball_mode==='manual'?' selected':'')+'>manual</option><option'+(defs.blackball_mode==='automatic'?' selected':'')+'>automatic</option></select></label> '
   +'<label>Rewind <select data-default="rewind_mode"><option'+(defs.rewind_mode==='automatic'?' selected':'')+'>automatic</option><option'+(defs.rewind_mode==='consent'?' selected':'')+'>consent</option></select></label> '
   +'<label>Monitor checkers <input type="number" data-default="checkers" value="'+(defs.checkers??1)+'"></label> '
   +'<label>Sidecar verifiers per chat (0-3, cheapest) <input type="number" min="0" max="3" data-default="sidecars" value="'+(defs.sidecars??1)+'"></label> '
   +'<label>Clearance budget (burn rubber) <input type="number" data-default="clearance_budget" value="'+(defs.clearance_budget??10)+'"></label>'
   +'<p>Decision surface: sidecar agreements '+(((d.decision_surface||{}).sidecars||{}).agreements||0)+' \u00b7 disagreements '+(((d.decision_surface||{}).sidecars||{}).disagreements||0)+' \u00b7 caught first '+(((d.decision_surface||{}).sidecars||{}).caught_first||0)+' \u00b7 clearance spent '+((d.decision_surface||{}).clearance_spent_credits||0)+' / '+((d.decision_surface||{}).clearance_budget_credits??10)+' credits \u00b7 receipts '+((d.decision_surface||{}).receipts_total||0)+'</p></section>';
   const post=async body=>{const r=await fetch('/api/scheduler',{method:'POST',headers:{'Content-Type':'application/json','X-BA-Token':load('token')},body:JSON.stringify(body)});renderSchedulerChat(await r.json());};
   document.querySelectorAll('[data-dash-action]').forEach(b=>b.addEventListener('click',()=>post({action:b.dataset.dashAction})));
   document.querySelectorAll('[data-blackball]').forEach(b=>b.addEventListener('click',()=>post({action:'blackball',worker:b.dataset.blackball})));
   document.querySelectorAll('[data-default]').forEach(el=>el.addEventListener('change',()=>post({action:'set-default',key:el.dataset.default,value:isNaN(Number(el.value))?el.value:Number(el.value)})));
  };
  const showSubchat=id=>{const c=(d.subchats||[]).find(x=>x.id===id);if(!c)return;
   document.getElementById('ba-scheduler-chat').hidden=true;document.getElementById('ba-scheduler-events').hidden=true;
   const m=c.invalidation_metrics||{};const xyz='<p class="ba-invalidation-metrics">unvalidated ['+(m.unvalidated||0)+'] -> behind/invalidations/checked: ('+(m.behind||0)+'/'+(m.invalidations||0)+'/'+(m.checked||0)+') · '+(m.suspect_turns||0)+' suspect turns</p>';
   document.getElementById('ba-scheduler-subchat-view').innerHTML='<h3>'+esc(c.title)+'</h3>'+xyz+c.turns.map(t=>'<p'+(t.flagged||t.completion_match===false?' class="ba-flagged-turn"':(t.suspect?' class="ba-suspect-turn"':''))+'>step '+t.step+' · '+esc(t.worker_slug)+' · '+esc(t.text)+' · '+esc(t.status)+'</p>').join('')+c.events.map(e=>'<p>⚙ '+esc(e)+'</p>').join('')+(c.abandoned||[]).map(b=>'<details class="ba-abandoned"><summary>abandoned branch from step '+b.from_step+' ('+b.turns.length+' turns)</summary>'+b.turns.map(t=>'<p class="ba-flagged-turn">step '+t.step+' · '+esc(t.worker_slug)+' · '+esc(t.text)+' · '+esc(t.status)+'</p>').join('')+'</details>').join('');};
  if(window._baSelectedSubchat&&d.subchats.some(c=>c.id===window._baSelectedSubchat))showSubchat(window._baSelectedSubchat);else renderDashboard(d);
  // Standing poll: backlog/subtitle update in realtime whether or not
  // an issue has been seen yet; a failed fetch cannot kill the chain.
  if(!window._baSubchatPoll)window._baSubchatPoll=setInterval(async()=>{try{const r=await fetch('/api/scheduler',{method:'POST',headers:{'Content-Type':'application/json','X-BA-Token':load('token')},body:JSON.stringify({action:'status'})});renderSchedulerChat(await r.json());}catch(e){}},2000);
  document.getElementById('ba-scheduler-events').innerHTML=(d.events||[]).map(e=>'<p>⚙ '+e.kind+' → '+e.stage+': '+e.detail+'</p>').join('');}
 document.querySelectorAll('[data-scheduler-action]').forEach(b=>b.addEventListener('click',async()=>{
  const r=await fetch('/api/scheduler',{method:'POST',headers:{'Content-Type':'application/json','X-BA-Token':load('token')},body:JSON.stringify({action:b.dataset.schedulerAction})});
  const d=await r.json();if(b.dataset.schedulerAction.startsWith('add-')&&(d.subchats||[]).length)window._baSelectedSubchat=d.subchats[d.subchats.length-1].id;renderSchedulerChat(d);}));
 document.getElementById('ba-scheduler-open')?.addEventListener('click',()=>{window._baSelectedSubchat=null;document.querySelectorAll('[data-subchat]').forEach(x=>x.setAttribute('aria-pressed','false'));document.getElementById('ba-scheduler-subchat-view').innerHTML='';document.getElementById('ba-scheduler-chat').hidden=false;document.getElementById('ba-scheduler-events').hidden=false;});
 schedulerNav?.addEventListener('click',async()=>{schedulerPane.hidden=false;schedulerNav.setAttribute('aria-pressed','true');
  try{const r=await fetch('/api/scheduler',{method:'POST',headers:{'Content-Type':'application/json','X-BA-Token':load('token')},body:JSON.stringify({action:'status'})});
  const d=await r.json();renderSchedulerChat(d);
  }catch(e){document.getElementById('ba-scheduler-error').textContent=e.message;}});
  const canonState=document.getElementById('ba-canon-state'),canonError=document.getElementById('ba-canon-error');
  let canonBusy=false,canonPending=null;
  function renderCanon(data,replay=false){
    canonState.textContent=`${data.status} · source=${data.source} · canon=${data.canon} · live_ai=${data.live_ai} · readiness=${data.readiness?.status||'unknown'} · model=${data.readiness?.model||data.model||''}${data.detail?' · '+data.detail:''}`;
    const metrics=[['Status',data.status],['Source',data.source],['Canon',data.canon],['Live AI',data.live_ai],['Tasks',(data.tasks||[]).length],['Hub monitor workers',data.hub_join?.monitor_workers??0]];
    document.getElementById('ba-canon-metrics').replaceChildren(...metrics.map(([label,value])=>{const d=document.createElement('div'),b=document.createElement('strong');d.textContent=label;b.textContent=String(value);d.append(b);return d;}));
    const tasks=(data.tasks||[]).map(t=>`${t.name}: ${t.status} · source=${t.source} · ${t.provider}/${t.model} · latency=${t.latency_s}s · usage=${t.usage?.prompt_tokens}/${t.usage?.completion_tokens} (${t.usage?.usage_source}) · meter=${t.meter?.cost_credits} credits/${t.meter?.standard_units} units · script=${String(t.script?.script_hash||'').slice(0,12)} content=${String(t.content_hash||'').slice(0,12)}${t.failures?.length?' · failures='+t.failures.join(','):''}${t.warnings?.length?' · warnings='+t.warnings.join('; '):''}`);
    document.getElementById('ba-canon-tasks').replaceChildren(...(tasks.length?tasks:['No canon tasks run yet.']).map(x=>{const li=document.createElement('li');li.textContent=x;return li;}));
    const watch=data.monitor_watch||{};
    document.getElementById('ba-canon-audit').textContent=`${watch.status||'not-run'} · honest=${JSON.stringify(watch.honest_worker_deviation||null)} · cheater=${JSON.stringify(watch.cheater_worker_deviation||null)} · ${watch.note||''}`;
    document.getElementById('ba-canon-hub').textContent=data.hub_join?.boundary||'Hub join state unavailable.';
document.querySelectorAll('[data-canon-mode]').forEach(r=>{r.checked=r.dataset.canonMode===data.mode;});window.__canonMode=data.mode;const canonModeLabels={'deterministic':'Deterministic','api-key':'API key (actual Muse)','ollama':'Fallback Ollama'};const canonSubtitle=document.getElementById('ba-canon-mode-subtitle');if(canonSubtitle)canonSubtitle.textContent='Mode: '+(canonModeLabels[data.mode]||data.mode);
    document.getElementById('ba-canon-run-state').textContent=data.status==='running'?'RUNNING':'IDLE';
    const credits=(data.tasks||[]).reduce((n,t)=>n+(t.meter?.cost_credits||0),0);
    document.getElementById('ba-canon-settlements').textContent=`live settlements · Ring 3 ${(data.tasks||[]).length} · Ring 0 ${data.hub_join?.monitor_workers||0} · invalidated 0 · restarts 0 · credits ${credits.toFixed(4)}`;
    document.getElementById('ba-canon-timeline-state').textContent='';
const chat=document.getElementById('ba-canon-chat');
    const autoShrink=document.getElementById('ba-canon-auto-shrink').checked;
    const allMessages=data.chat?.length?data.chat:[{role:'assistant',title:'Muse Canon',status:'waiting',text:'Waiting for the simulation to start'}];
    const replayKey=data.mode+'|'+allMessages.length+'|'+(allMessages.at(-1)?.title||'');
    if(replay&&data.mode==='deterministic'){window.__canonReplay={key:replayKey,step:1};clearInterval(window.__canonReplayTimer);window.__canonReplayTimer=setInterval(()=>{const r=window.__canonReplay;if(!r||r.step>=allMessages.length){clearInterval(window.__canonReplayTimer);return;}r.step++;renderCanon(data);},700);}
    const replayStep=window.__canonReplay?.key===replayKey?window.__canonReplay.step:allMessages.length;
    const messages=allMessages.slice(0,replayStep);
    const folds=messages.map((m,i)=>{
      const key=`${data.mode}|${i}|${m.title}|${m.status}`;
      const fold=document.createElement('details');fold.className='rag-fold rag-widget-fold';fold.dataset.group=key;fold.dataset.status=m.status||'';
      const summary=document.createElement('summary');summary.dataset.marker='>';
      summary.textContent=`${m.title||m.role} · ${m.status||''} · source=${data.source}`;summary.title=summary.textContent;
      const d=document.createElement('article');d.className='rag-message '+(m.role==='user'?'rag-request':m.role==='assistant'?'rag-response':'rag-notice');
      const h=document.createElement('div');h.className='rag-message-head';h.textContent=summary.textContent;
      const v=document.createElement('div');v.className='rag-message-value';v.textContent=m.text||'';
      d.append(h,v);fold.append(summary,d);
      fold.open=window.__canonGroupChoices?.get(key)??(!autoShrink||i===messages.length-1);
      summary.addEventListener('click',()=>{(window.__canonGroupChoices??=new Map()).set(key,!fold.open);});
      return fold;
    });
    chat.replaceChildren(...folds);chat.scrollTop=chat.scrollHeight;
    document.getElementById('ba-canon-timeline-state').textContent=replayStep<allMessages.length?`Following live observations · checkpoint ${replayStep}/${allMessages.length}`:(data.chat?.length?'Run complete':'Waiting for the simulation to start');
    document.getElementById('ba-canon-position').textContent=replayStep<allMessages.length?'Following live observations':'Historical observation · run complete';
    const consequences=[...(data.tasks||[]).map(t=>`${t.name}: ${t.status}, meter ${t.meter?.cost_credits} credits`),data.monitor_watch?.status?`Monitor: ${data.monitor_watch.status}`:'',data.detail||''].filter(Boolean);
    document.getElementById('ba-canon-consequence-events').replaceChildren(...consequences.map(x=>{const li=document.createElement('li');li.textContent=x;return li;}));
    const key=data.readiness?.api_keys?.muse_canon||{};document.getElementById('ba-canon-key-state').textContent=key.present?`API key saved (${key.source} ${key.masked||''})`:'No API key saved.';canonError.textContent=data.detail||'';
  }
  async function refreshCanon(action='status',extra={}){
    if(canonBusy){canonPending=[action,extra];return;}canonBusy=true;
    try{
      const response=await fetch('/api/canon',{method:'POST',headers:{'Content-Type':'application/json','X-BA-Token':load('token')},body:JSON.stringify({action,mode:extra.mode||window.__canonMode,...extra})});
      const data=await response.json();if(!response.ok)throw Error(data.error||'Canon seat unavailable');renderCanon(data,action==='refresh');
    }catch(e){canonError.textContent=e.message;}finally{canonBusy=false;if(canonPending){const [a,x]=canonPending;canonPending=null;refreshCanon(a,x);}}
  }
  document.getElementById('ba-canon-refresh').onclick=()=>refreshCanon('refresh');document.querySelectorAll('[data-canon-mode]').forEach(r=>r.onclick=()=>{r.checked=true;window.__canonMode=r.dataset.canonMode;refreshCanon('refresh',{mode:r.dataset.canonMode});});window.addEventListener('ba-canon-opened',()=>{canonPane.hidden=false;refreshCanon('status');});refreshCanon('status');document.getElementById('ba-canon-expand-all').onclick=()=>document.querySelectorAll('#ba-canon-chat .rag-fold').forEach(d=>{(window.__canonGroupChoices??=new Map()).set(d.dataset.group,true);d.open=true;});document.getElementById('ba-canon-collapse-all').onclick=()=>document.querySelectorAll('#ba-canon-chat .rag-fold').forEach(d=>{(window.__canonGroupChoices??=new Map()).set(d.dataset.group,false);d.open=false;});document.getElementById('ba-canon-auto-shrink').onchange=()=>{window.__canonGroupChoices?.clear();refreshCanon('status');};document.getElementById('ba-canon-composer').onsubmit=e=>{e.preventDefault();refreshCanon('refresh');};
  document.getElementById('ba-canon-save-key').onclick=async()=>{const input=document.getElementById('ba-canon-api-key');await refreshCanon('save_key',{api_key:input.value});input.value='';};
  document.getElementById('ba-canon-clear-key').onclick=()=>refreshCanon('clear_key');setInterval(()=>{if(!canonPane.hidden&&!document.getElementById('ba-canon-page')?.hidden)refreshCanon('status');},2000);
  function primaryArea(area){const isMonitor=area==='monitor',isBastion=area==='bastion',isCanon=area==='canon';root.hidden=area!=='agent';monitorPane.hidden=!isMonitor;bastionPane.hidden=!isBastion;canonPane.hidden=!isCanon;if(!isMonitor)for(const id of ['ba-monitor-reporter','ba-monitor-wallets','ba-monitor-transactions'])document.getElementById(id).replaceChildren();agentNav.setAttribute('aria-pressed',String(area==='agent'));monitorNav.setAttribute('aria-pressed',String(isMonitor));bastionNav.setAttribute('aria-pressed',String(isBastion));canonNav.setAttribute('aria-pressed',String(isCanon));refreshMonitor();refreshBastion();if(isCanon)refreshCanon('refresh');}
  agentNav.onclick=()=>primaryArea('agent');monitorNav.onclick=()=>primaryArea('monitor');bastionNav.onclick=()=>primaryArea('bastion');canonNav.onclick=()=>primaryArea('canon');
  const bastionPoll=setInterval(refreshBastion,750);window.__baApp.onDispose(()=>clearInterval(bastionPoll));
  document.getElementById('ba-monitor-apply').onclick=()=>refreshMonitor('configure',Number(monitorInput.value));
  document.getElementById('ba-monitor-pause').onclick=()=>refreshMonitor('pause');
  document.getElementById('ba-monitor-resume').onclick=()=>refreshMonitor('resume');
  if(__RING0_AVAILABLE__){monitorPoll=setInterval(()=>refreshMonitor(),750);refreshMonitor();}
  window.__baApp.onDispose(()=>clearInterval(monitorPoll));
  refreshSetup();refreshCheckpointSetup();report('Ready · Checkpoint-first interactive review.');return true;
}catch(e){status.textContent='MCEL mount refused: '+e.message;throw e;}})();
</script></body></html>'''
    rag_js=(ROOT/'tools/stable_hub_lab/rag_observer_ui.js').read_text(encoding='utf-8')
    page=page.replace('</body></html>','<script>\n'+rag_js+'\n</script></body></html>')
    return page.replace('__RING0_AVAILABLE__','true' if ring0_available else 'false').replace('__RING0_PRICE__',safe(ring0_price)).encode('utf-8'),result.report

class Host:
    def __init__(self,root=exp.REPORT_ROOT,ring0_verifier=None,monitor_verifiers=(),bastion=None,*,default_rag=False,default_scheduler=False, schedule=None, canon_live_ai=True):
        self.root=Path(root);self.token=secrets.token_urlsafe(32);self.lock=threading.Lock();self.manager=live.Campaigns(self.root,ring0_verifier,bastion=bastion)
        self.html,self.compile_report=generate(self.token,ring0_verifier is not None,getattr(ring0_verifier,'price',None),bastion is not None,default_rag=default_rag,default_scheduler=default_scheduler);outer=self
        self.monitor=Monitor(self.manager,monitor_verifiers);self.canon_live_ai=bool(canon_live_ai);self.canon_ring0_available=ring0_verifier is not None;self.canon_ring0_price=getattr(ring0_verifier,'price',None);self.canon_lock=threading.Lock();self.canon_mode_file=ROOT/'.main_computer'/'canon_mode';self.canon_mode=(self.canon_mode_file.read_text().strip() if self.canon_mode_file.is_file() else 'api-key') if self.canon_live_ai else 'deterministic';self.canon_mode=self.canon_mode if self.canon_mode in {'deterministic','api-key','ollama'} else 'api-key';self.canon_state=dict(status='not-run',mode=self.canon_mode,live_ai=self.canon_live_ai,source='rag',canon=False,tasks=[],chat=[])
        from tools.stable_hub_lab.rag_observer import RagSimulation
        self.rag_simulation=RagSimulation(self.root/'rag-live',schedule=schedule)
        from tools.stable_hub_lab.agent_live import AgentLive
        self.agent_live=AgentLive(self.root/'agent-live',ROOT)
        from tools.ring0_agent_live import Ring0HubSession
        self.ring0=Ring0HubSession(ROOT)
        self.canon_agent=AgentLive(self.root/'canon-rag',ROOT);self.canon_state=canon_seat_state(live_ai=self.canon_live_ai,mode=self.canon_mode,ring0_available=self.canon_ring0_available,monitor_workers=len(monitor_verifiers),ring0_price=self.canon_ring0_price,agent_live=self.canon_agent)
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args): pass
            def send(self,status,value,kind='application/json'):
                body=value if isinstance(value,bytes) else exp.encode(value).encode('utf-8')
                self.send_response(status);self.send_header('Content-Type',kind);self.send_header('Content-Length',str(len(body)));self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.end_headers();self.wfile.write(body)
            def local(self):return self.headers.get('Host')==f'127.0.0.1:{self.server.server_port}'
            def do_GET(self):
                if self.local() and self.path=='/scheduler-app':
                    from main_computer.mcel_semantic_other_apps_host import render_semantic_page
                    return self.send(200,render_semantic_page('byzantine-scheduler').encode('utf-8'),'text/html; charset=utf-8')
                if self.local() and self.path=='/':return self.send(200,outer.html,'text/html; charset=utf-8')
                self.send(404,{'error':'unknown route'})
            def do_POST(self):
                if self.path=='/api/applications/byzantine-scheduler/ledger':
                    if not self.local() or self.headers.get('Origin')!=f'http://127.0.0.1:{self.server.server_port}':return self.send(403,{'error':'invalid local session authority'})
                    try:
                        length=int(self.headers.get('Content-Length','0'))
                        if not 0<length<=32768 or self.headers.get('Content-Type')!='application/json':raise ValueError('invalid request body')
                        data=json.loads(self.rfile.read(length))
                        if not isinstance(data,dict) or not isinstance(data.get('intent'),str):raise ValueError('Invalid Scheduler ledger request')
                        from tools.byzantine_scheduler_smoke import scheduler_ledger
                        return self.send(200,scheduler_ledger(data['intent'],data.get('arguments') or {}))
                    except (ValueError,TypeError,KeyError,OSError) as e:self.send(400,{'error':str(e)})
                    return
                if not self.local() or self.headers.get('Origin')!=f'http://127.0.0.1:{self.server.server_port}' or self.headers.get('X-BA-Token')!=outer.token:return self.send(403,{'error':'invalid local session authority'})
                if self.path not in ('/api/experiment','/api/lab-evaluator','/api/monitor','/api/canon','/api/bastion','/api/rag-simulation','/api/agent-live','/api/stateful-chat','/api/scheduler','/api/ring0'):return self.send(404,{'error':'unknown route'})
                try:
                    length=int(self.headers.get('Content-Length','0'))
                    if not 0<length<=32768 or self.headers.get('Content-Type')!='application/json':raise ValueError('invalid request body')
                    data=json.loads(self.rfile.read(length))
                    if self.path=='/api/scheduler':
                        if not isinstance(data,dict) or data.get('action') not in ('status','mark','validate','consent','regenerate','replay','add-natural-chat','add-fault-chat','add-pristine-chat','add-isolated-fault-chat','add-live-natural-chat','add-live-fault-chat','add-live-pristine-chat','add-live-isolated-fault-chat','set-default','blackball','reset-run'):raise ValueError('Invalid Scheduler request')
                        from tools.byzantine_scheduler_smoke import scheduler_chat
                        return self.send(200,scheduler_chat(data['action'],data.get('prompt'),data))
                    if self.path=='/api/ring0':
                        if data=={'action':'status'}:return self.send(200,outer.ring0.snapshot())
                        if isinstance(data,dict) and set(data)=={'action','question'} and data['action']=='ask' and isinstance(data['question'],str) and 0<len(data['question'])<=1000:
                            return self.send(200,outer.ring0.ask(data['question']))
                        raise ValueError('Invalid Ring0 request')
                    if self.path=='/api/stateful-chat':
                        if data != {'action':'qualify','stage':'A'}:raise ValueError('Only HCE stage A offline qualification is available')
                        from tools.stable_hub_lab.stateful_chat import qualify
                        return self.send(200,qualify('A'))
                    if self.path=='/api/agent-live':
                        if data in ({'action':'status'},{'action':'cancel'}):return self.send(200,outer.agent_live.control(data['action']))
                        if isinstance(data,dict) and set(data)=={'action','prompt'} and data['action']=='start':return self.send(200,outer.agent_live.control('start',data['prompt']))
                        raise ValueError('Invalid Agent Live operation')
                    if self.path=='/api/rag-simulation':
                        if not isinstance(data,dict) or not isinstance(data.get('action'),str):raise ValueError('Invalid recovery simulation request')
                        if data['action'] in ('mission','ring0_mission') and set(data)=={'action','prompt'}:
                            return self.send(200,outer.rag_simulation.control(data['action'],data['prompt']))
                        if set(data)!={'action'}:raise ValueError('Invalid recovery simulation request')
                        return self.send(200,outer.rag_simulation.control(data['action']))
                    if self.path=='/api/bastion':
                        if data!={'action':'status'}:raise ValueError('Invalid Bastion request')
                        return self.send(200,outer.manager.bastion_status())
                    if self.path=='/api/canon':
                        valid=isinstance(data,dict) and data.get('action') in {'status','refresh','clear_key','save_key'} and set(data)<={'action','api_key','mode'} and data.get('mode','api-key') in {'deterministic','api-key','ollama'} and (data['action']!='save_key' or isinstance(data.get('api_key'),str))
                        if not valid:raise ValueError('Invalid Canon request')
                        if data.get('mode'):
                            outer.canon_mode=data['mode'];outer.canon_mode_file.parent.mkdir(parents=True,exist_ok=True);outer.canon_mode_file.write_text(outer.canon_mode+'\n')
                        if not outer.canon_lock.acquire(timeout=5):return self.send(409,{'error':'canon refresh already in progress'})
                        try:
                            if isinstance(data,dict) and data.get('action') in ('save_key','clear_key'):
                                from main_computer.providers.muse_canon import save_api_key,clear_saved_api_key
                                (save_api_key(data['api_key']) if data['action']=='save_key' else clear_saved_api_key())
                            cached=outer.canon_state
                            if data.get('action')=='status' and cached.get('mode')==outer.canon_mode and cached.get('status') not in ('not-run','running'):
                                pass  # polling must not erase a completed run
                            else:
                                outer.canon_state=canon_seat_state(live_ai=outer.canon_live_ai,ring0_available=outer.canon_ring0_available,monitor_workers=len(outer.monitor.verifiers),ring0_price=outer.canon_ring0_price,refresh=data.get('action')=='refresh',mode=outer.canon_mode,agent_live=outer.canon_agent)
                        finally:outer.canon_lock.release()
                        return self.send(200,outer.canon_state)
                    if self.path=='/api/monitor':
                        if not isinstance(data,dict):raise ValueError('Invalid Monitor request')
                        if data=={'action':'status'}:return self.send(200,outer.monitor.status())
                        if data=={'action':'intelligence'}:return self.send(200,outer.monitor.intelligence())
                        action=data.get('action')
                        if (action in ('pause','resume') and set(data)=={'action'}) or (action=='configure' and set(data)=={'action','concurrency'}):
                            return self.send(200,outer.monitor.control(action,data.get('concurrency')))
                        raise ValueError('Invalid Monitor operation')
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
        try:
            self.agent_live.close();self.canon_agent.close();self.ring0.close()
            self.rag_simulation.close()
            self.monitor.close()
            self.manager.close()
        finally:
            self.server.shutdown();self.server.server_close();self.thread.join()

def build_parser():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--run',action='store_true',help='host canonical MCEL head');p.add_argument('--open',action='store_true');p.add_argument('--live-ai',action='store_true',help='legacy explicit live flag; canon seat now uses Main Computer RAG by default when opened/refreshed');p.add_argument('--assumed-canon',action='store_true',help='deterministic assumed canon seat instead of RAG production');p.add_argument('--config',type=Path,help='run or preview an explicit JSON configuration');p.add_argument('--defaults',action='store_true',help='print editable default configuration');p.add_argument('--ring0-worker',action='store_true',help='start a disposable real Hub/FDB cluster with one enrolled verifier');p.add_argument('--ring0-price',help='Override the disposable Hub Ring 0 price in credits (requires --ring0-worker)');p.add_argument('--monitor-workers',type=int,default=None,help='Number of separate Ring 0 monitoring Workers (default 1; 0 disables; maximum 8)');p.add_argument('--bastion',action=argparse.BooleanOptionalAction,default=None,help='Native Docker/Btrfs workspace (default enabled with --ring0-worker)')
    p.add_argument('--scheduler',action='store_true',help='load into Byzantine Scheduler / Monitor pane');p.add_argument('--verify-rag-workspace', action='store_true', help='Run BA06D3 monitored deterministic RAG workspace qualification headlessly');p.add_argument('--verify-live-rag-workspace',action='store_true',help='Run BA06D4 with disposable real Hubs, Ring 0 Monitor and Docker/Btrfs');p.add_argument('--verify-qemu-rag-workspace',action='store_true',help='Run BA06D7B command recovery in one QEMU guest with live disposable Hubs');p.add_argument('--bz','-bz',help='Disposable guide experiment fault schedule (default 2:4; use 2:NA, 2,3:4, none or quoted 2:4;7:10)');return p

def main(argv=None):
    p=build_parser();a=p.parse_args(argv)
    if (a.live_ai or a.assumed_canon) and not a.run:p.error('--live-ai/--assumed-canon require --run')
    if a.bz is not None and not a.run:p.error('--bz requires --run')
    schedule=None
    if a.run:
        from tools.stable_hub_lab.bastion_rag import parse_bz
        try:schedule=parse_bz(a.bz if a.bz is not None else '2:4')
        except ValueError as exc:p.error(str(exc))
    if a.verify_qemu_rag_workspace:
        defaults=vars(p.parse_args([]))
        if any(v!=defaults[k] for k,v in vars(a).items() if k!='verify_qemu_rag_workspace'):p.error('--verify-qemu-rag-workspace is a standalone qualification')
        from tools.stable_hub_lab.rag_live import qualify
        result=qualify(observe=lambda event, **kwargs: None);print(json.dumps(result,indent=2));return 0 if result['ok'] else 1
    if a.verify_live_rag_workspace:
        defaults=vars(p.parse_args([]))
        if any(v!=defaults[k] for k,v in vars(a).items() if k!='verify_live_rag_workspace'):p.error('--verify-live-rag-workspace is a standalone qualification')
        from tools.stable_hub_lab.rag_live import qualify
        result=qualify();print(json.dumps(result,indent=2));return 0 if result['ok'] else 1
    if a.verify_rag_workspace:
        defaults=vars(p.parse_args([]))
        if any(v!=defaults[k] for k,v in vars(a).items() if k!='verify_rag_workspace'):p.error('--verify-rag-workspace is a standalone qualification')
        from tools.stable_hub_lab.bastion_rag import qualify
        result=qualify();print(json.dumps(result,indent=2));return 0 if result['ok'] else 1
    if a.monitor_workers is not None and (not a.ring0_worker or not a.run or a.config or a.defaults or not 0<=a.monitor_workers<=MAX_MONITOR_WORKERS):p.error('--monitor-workers requires --run --ring0-worker and a count from 0 to 8')
    if a.ring0_price is not None:
        from main_computer.stable_hub_ring0 import parse_ring0_price_wei
        if not a.ring0_worker or not a.run or a.config or a.defaults:p.error('--ring0-price requires --run --ring0-worker')
        try:parse_ring0_price_wei(a.ring0_price)
        except ValueError as e:p.error(str(e))
    if a.defaults:print(json.dumps(exp.DEFAULTS,indent=2));return 0
    if a.config:
        config=json.loads(a.config.read_text(encoding='utf-8'))
        try:result=dispatch('configure',config)
        except ValueError as e:print(str(e));return 1
        print(json.dumps(result,indent=2));return 0
    if not a.run:p.error('choose --run, --config or --defaults')
    if a.ring0_worker:
        from tools import stable_hub_ring0_smoke as ring0_smoke
        from tools.stable_hub_lab.ring0_verifier import Ring0Verifier
        def interactive(path,directory,timeout,progress):
            from contextlib import ExitStack
            verifier=Ring0Verifier(path,directory,timeout=timeout,price=a.ring0_price)
            with ExitStack() as cleanup:
                cleanup.callback(verifier.close)
                verifier.start();progress('ring0_worker_enrolled_and_connected',True)
                print('RING0_SMOKE configured Ring 0 price:',verifier.price,'credits',flush=True)
                # A real completed work request is required before advertising availability.
                proof=verifier.verify({'operation':'add','operands':[1,11]})
                progress('ring0_worker_arithmetic_roundtrip',proof['expected']=='12')
                progress('ring0_worker_configured_price_charged',proof['charged_credits']==verifier.price)
                if proof['expected']!='12':raise ValueError('Ring 0 Worker startup check failed')
                monitors=[]
                count=DEFAULT_MONITOR_WORKERS if a.monitor_workers is None else a.monitor_workers
                for i in range(count):
                    monitor=Ring0Verifier(path,Path(directory)/f'monitor-worker-{i+1}',timeout=timeout,monitor=True,
                                           requester_key=monitors[0].requester_key if monitors else None)
                    cleanup.callback(monitor.close);monitor.start()
                    check=monitor.verify({'operation':'add','operands':[1,11]})
                    if check['expected']!='12':raise ValueError('Monitor Worker startup check failed')
                    monitors.append(monitor);progress(f'monitor_worker_{i+1}_roundtrip',True)
                print(f'RING0_SMOKE Monitoring bank: {len(monitors)} · on-demand bank: 1',flush=True)
                if a.bastion is not False:
                    from tools.stable_hub_lab.agent_workspace import DockerBastion
                    bastion=DockerBastion();cleanup.callback(bastion.close);bastion.start()
                    _serve(a.open,verifier,monitors,bastion=bastion,schedule=schedule,canon_live_ai=not a.assumed_canon,scheduler=a.scheduler)
                else:_serve(a.open,verifier,monitors,schedule=schedule,canon_live_ai=not a.assumed_canon,scheduler=a.scheduler)
            return {'ok':True}
        return 0 if ring0_smoke.run(interactive_session=interactive)['ok'] else 1
    if a.bastion:
        from tools.stable_hub_lab.agent_workspace import DockerBastion
        bastion=DockerBastion()
        try:bastion.start();return _serve(a.open,bastion=bastion,schedule=schedule,canon_live_ai=not a.assumed_canon,scheduler=a.scheduler)
        finally:bastion.close()
    return _serve(a.open,schedule=schedule,canon_live_ai=not a.assumed_canon,scheduler=a.scheduler)


def _serve(open_browser,ring0_verifier=None,monitor_verifiers=(),bastion=None,*,schedule=None,canon_live_ai=True,scheduler=False):
    h=Host(ring0_verifier=ring0_verifier,monitor_verifiers=monitor_verifiers,bastion=bastion,default_rag=not scheduler,default_scheduler=scheduler,schedule=schedule,canon_live_ai=canon_live_ai)
    try:
        print('BYZANTINE AGENT MCEL',h.url,flush=True);print('REPORTS',exp.REPORT_ROOT,flush=True)
        print('Press Ctrl+C to stop the laboratory (active campaigns are paused).',flush=True)
        if open_browser:webbrowser.open(h.url)
        # An indefinite threading.Event.wait() can block delivery of SIGINT
        # on Windows. Keep the main thread in a short, interruptible sleep.
        while True:time.sleep(0.2)
    except KeyboardInterrupt:
        print('Stopping laboratory; preserving committed observations...',flush=True)
    finally:h.close()
    print('Laboratory stopped.',flush=True)
    return 0

if __name__=='__main__':raise SystemExit(main())
