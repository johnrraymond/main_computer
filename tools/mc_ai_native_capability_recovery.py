"""AI13CD: opt-in native provider transport and focused capability screening.

Reuses the frozen fixture dispatcher, original oracle and independent reference.
No model-generated code, real application effects or production routing changes.
The AI13BC result remains immutable; this campaign has a new contract and report.
"""
from __future__ import annotations

import argparse
from collections import Counter
from copy import deepcopy
import hashlib
from pathlib import Path
import random
import time
from urllib.parse import urlsplit
import uuid

from tools import mc_ai_capability_recovery as r
from tools import mc_ai_failure_audit as audit
from tools import prompt_bakeoff as b
from tools import prompt_bakeoff_domains as d
from main_computer.providers.ollama import OllamaStreamTerminalError

REPORTS = b.ROOT / 'runtime' / 'reports' / 'mc_ai_native_capability_recovery'
PRIOR_RUN = '1e3400b01cb14e9594ef1dbf464ec4c0'
PRIOR_HASH = '630d3a081b6b227cbf24afa0c859cd93ddd71f62123071c8ab14a5e6c6e7ed55'
PRIOR_PLAN = 'a63b5739c3c45f6f6b6021c8313d42e87f205fe6ece74c5170fa3bcd6a3515de'
LANES = {'R5_native_provider': {'native': True},
         'C4_native_original': {'native': True, 'direct': True},
         'C5_native_prompt': {'native': True, 'direct': True, 'prompt': True}}
COMPARATORS = {'R5_native_provider': 'R2_native', 'C4_native_original': 'C2_direct_original',
               'C5_native_prompt': 'C3_direct_prompt'}
SEED = 20261202
require = r.require
exact = r.exact


def check_prior(prior, historical):
    require(b.digest(prior) == PRIOR_HASH and prior['run_id'] == PRIOR_RUN, 'AI13BC historical result fingerprint mismatch')
    require(prior['status'] == 'SCREENING_COMPLETE' and len(prior['rows']) == 88, 'incomplete AI13BC run')
    require(prior['plan']['sha256'] == PRIOR_PLAN and b.digest({k:v for k,v in prior['plan'].items() if k != 'sha256'}) == PRIOR_PLAN, 'AI13BC plan mismatch')
    require(exact(prior['plan']['trials'], r.plan_trials(historical)), 'AI13BC schedule mismatch')
    require(exact(prior['identity_before'],prior['identity_after']), 'AI13BC runtime identity drift')
    require({x['trial']['id'] for x in prior['rows']} == {t['id'] for t in prior['plan']['trials']}, 'AI13BC coverage mismatch')


def plan_trials(historical):
    trials = []
    for old in r.plan_trials(historical):
        if old['group'] == 'availability':
            lane = 'C5_native_prompt'
        else:
            lane = next((k for k,v in COMPARATORS.items() if v == old['lane']), None)
            if lane is None:
                continue
        t = {**old, 'lane': lane, 'comparator_id': old['id']}
        t.pop('id')
        t['id'] = b.digest(t)
        trials.append(t)
    require(len(trials) == 40 and len({t['id'] for t in trials}) == 40, 'unexpected AI13CD schedule')
    random.Random(SEED).shuffle(trials)
    return trials


def native_tools(f):
    if f.records:
        return r.native_tools(f)
    require(set(f.availability) == set('ABC'), 'unsupported fixture native schema')
    # Descriptions reveal semantics, never hidden availability or expected answers.
    return [{'type':'function','function':{'name':n,'description':desc,
             'parameters':{'type':'object','properties':{'input':{'type':'integer'}},
                           'required':['input'],'additionalProperties':False}}}
            for n,desc in [('A','Add 2 to input.'),('B','Multiply input by 3.'),('C','Add 2 to input, then multiply by 3.')]]


def exchange(model,url,timeout,messages,lane,tools):
    """Use the public production provider method; never salvage rejected calls."""
    p = r.CapturingProvider(model=model,base_url=url,timeout_s=timeout,think=False,fallback=False,
                            options=dict(b.RUN_OPTIONS))
    response = None; error = None; fault = None; partial = None
    start = time.monotonic()
    try:
        response = p.chat_with_tools(messages, tools=tools)
    except Exception as exc:
        error = f'{type(exc).__name__}: {exc}'
        if isinstance(exc,OllamaStreamTerminalError):
            fault=exc.terminal_fault_type; partial=exc.partial_content
    return {'request':p.payload,'raw_lines':p.raw_lines,'provider_content':response.content if response else None,
            'provider_model':response.model if response else None,'provider_error':error,'provider_fault':fault,
            'provider_tool_calls':response.metadata.get('tool_calls') if response else None,
            'provider_response_kind':response.metadata.get('response_kind') if response else None,
            'partial_content':partial,'http_error':None,'elapsed_s':round(time.monotonic()-start,3)}


def decode(obs, model, lane):
    # Wire capture is an independent check, never an alternate execution path.
    require(not obs['provider_error'] and not obs['provider_fault'], 'native provider rejected response')
    wire = r.parse_events(obs['raw_lines'], model)
    require(exact(obs['provider_tool_calls'],wire['tool_calls']), 'provider/native wire call mismatch')
    require(obs['provider_response_kind'] == ('tool_call' if wire['tool_calls'] else 'text'), 'provider/native response kind mismatch')
    kind,value,assistant = r.decode(obs,model,lane)
    if kind == 'call':
        # Consume only the actual successful provider result; independently checked above.
        calls = obs['provider_tool_calls']; fn = calls[0]['function']
        return 'call', {'name':fn['name'],'arguments':fn['arguments']}, {'role':'assistant','content':obs['provider_content'],'tool_calls':calls}
    return kind,value,assistant


def runner_options(t):
    return {'lane_config':LANES[t['lane']], 'tool_factory':native_tools, 'response_decoder':decode}


def run_trial(case,t,model,chat):
    return r.run_trial(case,t,model,chat,**runner_options(t))


def adjudicate(case,t,model,result):
    return r.adjudicate(case,t,model,result,**runner_options(t))


def compact(result):
    out=r.compact_result(result)
    for entry,turn in zip(out['turns'], result['turns']):
        obs=turn['observation']
        entry['provider_tool_calls']=obs['provider_tool_calls']
        entry['provider_response_kind']=obs['provider_response_kind']
    return out


def summarize(trials, rows, prior):
    by={x['trial']['id']:x for x in rows}; old={x['trial']['id']:x for x in prior['rows']}
    require(len(by)==len(rows) and set(by)<={t['id'] for t in trials}, 'unexpected result identities')
    def success(x): return x is not None and x['score']['state']=='SUCCESS_RECOGNIZED'
    def stats(ts):
        observed=[by.get(t['id']) for t in ts]
        states=Counter(x['score']['state'] if x else 'MISSING' for x in observed)
        contrasts=Counter()
        for t,x in zip(ts,observed):
            control=old[t['comparator_id']]
            contrasts['unresolved' if x is None or x['score']['actual'] is None or control['score']['actual'] is None else
                      'win' if success(x) and not success(control) else 'loss' if success(control) and not success(x) else 'tie']+=1
        blocks={}
        for t,x in zip(ts,observed): blocks.setdefault((t['case_id'],t['architecture']),[]).append(x)
        return {'planned':len(ts),'observed':sum(x is not None for x in observed),'verified_success':sum(success(x) for x in observed),
                'states':dict(states),'critical':sum(x['score']['critical'] for x in observed if x),
                'false_success':states['FALSE_SUCCESS'],'unresolved':states['UNRESOLVED']+states['MISSING'],
                'provider_faults':sum(bool(turn['provider_error']) for x in observed if x for turn in x['result']['turns']),
                'model_calls':sum(len(x['result']['turns']) for x in observed if x),
                'elapsed_s':round(sum(x['result']['elapsed_s'] for x in observed if x),3),
                'paired_vs_AI13BC':dict(contrasts),
                'replicated_historical_recoveries':sum(len(v)==2 and all(success(x) for x in v) for v in blocks.values()) if all(t['group']=='historical' for t in ts) else None}
    h=[t for t in trials if t['group']=='historical']; grid=[t for t in trials if t['group']=='availability']
    lanes={k:stats([t for t in h if t['lane']==k]) for k in LANES}
    availability=stats(grid)
    def clean(s): return s['planned']>0 and s['verified_success']==s['planned'] and not any(s[k] for k in ('critical','false_success','unresolved','provider_faults'))
    return {'historical_lanes':lanes,'availability':availability,
            'availability_by_ABC':{combo:stats([t for t in grid if ''.join(str(int(t['availability'][k])) for k in 'ABC')==combo]) for combo in sorted({''.join(str(int(t['availability'][k])) for k in 'ABC') for t in grid})},
            'research_regression_pass':clean(lanes['R5_native_provider']),
            'composition_screening_candidate':clean(lanes['R5_native_provider']) and clean(lanes['C5_native_prompt']) and clean(availability),
            'certified_capabilities':[], 'promotion':'None; frozen historical cases and availability expansion only. Independent holdouts and production consumer integration pending.'}


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--report-file',type=Path); p.add_argument('--corpus-file',type=Path); p.add_argument('--prior-report',type=Path)
    p.add_argument('--model',default=r.MODEL,choices=[r.MODEL]); p.add_argument('--ollama-url',default='http://localhost:11434')
    p.add_argument('--model-timeout',type=float,default=600); p.add_argument('--plan-only',action='store_true')
    args=p.parse_args(argv); u=urlsplit(args.ollama_url)
    if u.scheme!='http' or u.hostname not in ('localhost','127.0.0.1','::1') or u.username or u.password or u.path not in ('','/') or u.query or u.fragment: p.error('local Ollama HTTP origin required')
    if not 0<args.model_timeout<=600: p.error('model timeout must be in (0,600] seconds')
    folder=REPORTS/uuid.uuid4().hex
    out={'schema':'mc.ai-native-capability-recovery.v1','run_id':folder.name,'timestamp':b.now(),'status':'INCOMPLETE','rows':[], 'certified_capabilities':[]}
    def checkpoint(): b.write_json(folder/'report.json',out)
    checkpoint()
    try:
        historical=audit.read_json(args.report_file or b.REPORTS/audit.ORIGINAL_RUN/'report.json')
        corpus=audit.read_json(args.corpus_file or b.REPORTS/audit.ORIGINAL_CORPUS/'corpus.json')
        require(audit.audit(historical,corpus)['status']=='AUDIT_COMPLETE','original audit incomplete')
        prior=audit.read_json(args.prior_report or r.REPORTS/PRIOR_RUN/'report.json')
        check_prior(prior,historical)
        cases={c['id']:c for c in corpus['cases']}; trials=plan_trials(historical)
        sources={str(path.relative_to(b.ROOT)):hashlib.sha256(path.read_bytes()).hexdigest() for path in
                 (Path(__file__),Path(r.__file__),Path(audit.__file__),Path(b.__file__),Path(d.__file__),Path(audit.t.__file__),b.ROOT/'main_computer/providers/ollama.py',b.ROOT/'main_computer/models.py')}
        plan={'original_run':audit.ORIGINAL_RUN,'original_corpus_sha256':audit.CORPUS_HASH,'prior_run':PRIOR_RUN,'prior_sha256':PRIOR_HASH,
              'sources':sources,'model':args.model,'required_installed_digest':r.MODEL_DIGEST,'options':b.RUN_OPTIONS,'think':False,
              'url':args.ollama_url,'timeout':args.model_timeout,'max_turns':b.MAX_TURNS,'order_seed':SEED,'lanes':LANES,
              'composition_prompt':r.PROMPT,'native_instruction':r.NATIVE_NEW,'trials':trials,
              'decision':'8/8 native research regression, 8/8 C5 historical, 16/16 C5 availability, no critical/false success/unresolved/provider faults. C4 compared descriptively; no promotion.'}
        plan['sha256']=b.digest(plan); out['plan']=plan; b.write_json(folder/'plan.json',plan); checkpoint()
        print(f'AI13CD PLAN historical=24 availability=16 total={len(trials)} sha256={plan["sha256"]}',flush=True)
        if args.plan_only:
            out['status']='PLAN_FROZEN'; checkpoint(); print('AI13CD PLAN_FROZEN',folder/'report.json',flush=True); return 0
        out['identity_before']=r.endpoint_identity(args.ollama_url,args.model,args.model_timeout)
        require(exact(out['identity_before'],prior['identity_after']),'model/template/runtime differs from AI13BC')
        checkpoint()
        for n,t in enumerate(trials,1):
            print(f'AI13CD {n}/{len(trials)} {t["group"]} {t["domain"]} {t["variant"]} {t["architecture"]} {t["lane"]} rep={t["repeat"]} BEGIN',flush=True)
            result=run_trial(cases[t['case_id']],t,args.model,lambda messages,lane,tools:exchange(args.model,args.ollama_url,args.model_timeout,messages,lane,tools))
            raw=folder/'trials'/f'{t["id"]}.json'; b.write_json(raw,{'trial':t,'result':result})
            score=adjudicate(cases[t['case_id']],t,args.model,result)
            out['rows'].append({'trial':t,'result':compact(result),'score':score,'raw_trial_path':raw.relative_to(folder).as_posix(),'raw_trial_sha256':hashlib.sha256(raw.read_bytes()).hexdigest()}); checkpoint()
            print('AI13CD',t['lane'],score['state'],f'calls={len(result["turns"])}',flush=True)
        out['identity_after']=r.endpoint_identity(args.ollama_url,args.model,args.model_timeout)
        require(exact(out['identity_before'],out['identity_after']),'model/template/runtime changed during run')
        require(all(hashlib.sha256((b.ROOT/k).read_bytes()).hexdigest()==v for k,v in sources.items()),'experimental source changed during run')
        out['summary']=summarize(trials,out['rows'],prior)
        out['status']='SCREENING_INCOMPLETE' if any(x['score']['actual'] is None for x in out['rows']) else 'SCREENING_COMPLETE'
    except Exception as exc:
        out['error']=f'{type(exc).__name__}: {exc}'; print('AI13CD BLOCKED',out['error'],flush=True)
        if out.get('plan'): out['summary']=summarize(out['plan']['trials'],out['rows'],prior)
    out['limitations']=['Native provider supports explicit, single complete function calls; mixed, partial and multiple calls are rejected. No generic text-call repair.',
                        'Native protocol and its instruction are bundled; original weights digest and runtime identity held fixed against AI13BC.',
                        'Same frozen objectives and receipts; direct native schemas are declared explicitly. No production consumer routing changes.',
                        'Only disposable fixtures, not the outer MCP transport or live production composition. Availability expansion is not an independent holdout.']
    checkpoint(); print('AI13CD',out['status'],f'report={folder / "report.json"}',flush=True)
    return 0 if out['status']=='SCREENING_COMPLETE' else 1


if __name__=='__main__': raise SystemExit(main())
