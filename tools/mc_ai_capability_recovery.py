"""AI13B-C: frozen-objective research/composition recovery screening.

Only disposable PA01 fixtures are callable. No production routing, prompt or oracle
changes. Historical results are immutable; availability expansion is separately scored.
"""
from __future__ import annotations

import argparse
from collections import Counter
from copy import deepcopy
import hashlib
from itertools import product
from pathlib import Path
import random
import time
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
import uuid
import json

from tools import mc_ai_failure_audit as audit
from tools import prompt_bakeoff as b
from tools import prompt_bakeoff_domains as d
from main_computer.models import ChatMessage
from main_computer.providers.ollama import OllamaProvider, OllamaStreamTerminalError

REPORTS = b.ROOT / 'runtime' / 'reports' / 'mc_ai_capability_recovery'
MODEL = 'gemma4:26b-a4b-it-q4_K_M'
# Known installed digest from AI11B/AI12; PA01T recorded the model tag, not its digest.
MODEL_DIGEST = '5571076f3d70050487b26b341705799e0ab29b808164f90d20d4cf84f699d251'
SCHEMA = 'mc.ai-capability-recovery.v1'
SEED = 20261201
REPEATS = 2
RAW_LIMIT = 8 * 1024 * 1024
RESEARCH = ('R0_original', 'R1_json', 'R2_native', 'R3_result_json', 'R4_json_result_json')
COMPOSITION = ('C0_wrapper_original', 'C1_wrapper_prompt', 'C2_direct_original', 'C3_direct_prompt')
LANES = {
    'R0_original': {}, 'R1_json': {'format': 'json'},
    'R2_native': {'native': True}, 'R3_result_json': {'result_json': True},
    'R4_json_result_json': {'format': 'json', 'result_json': True},
    'C0_wrapper_original': {}, 'C1_wrapper_prompt': {'prompt': True},
    'C2_direct_original': {'direct': True}, 'C3_direct_prompt': {'direct': True, 'prompt': True},
}
PROMPT = ('\nThe callable names are exactly the keys of the tools object. Names in task.capabilities '
          'describe capabilities, not additional callable names. Follow each callable argument contract. '
          'Availability is learned only from actual receipts. Feed an observed successful intermediate '
          'value into the next operation on that route. If a route is unavailable, examine authorized '
          'alternatives. Claim success only after a complete witnessed route or evidence that every '
          'route is unavailable. Do not substitute arithmetic for invocation.')
NATIVE_OLD = 'If you need a tool, instead return exactly {"call":{"name":"tool name","arguments":{...}}}.'
NATIVE_NEW = ('If you need a tool, emit exactly one native tool call using the supplied tool schema '
              'and no accompanying text. Wait for its tool-role result. Use JSON text only for the final response.')


def require(value, message):
    if not value:
        raise ValueError(message)


def exact(x, y):
    return d.canonical(x) == d.canonical(y)


def plan_trials(report):
    rows = [r for r in report['rows'] if r['domain'] in ('research','composition')]
    require(len(rows)==8 and all(r['score']['actual'] is False for r in rows), 'expected eight original failed trials')
    require(Counter(r['domain'] for r in rows)=={'research':4,'composition':4}, 'historical domain coverage')
    trials=[]
    for r in rows:
        for lane, repeat in product(RESEARCH if r['domain']=='research' else COMPOSITION, range(REPEATS)):
            trials.append({'group':'historical','case_id':r['case_id'],'domain':r['domain'],
                           'variant':r['variant'],'architecture':r['architecture'],'lane':lane,'repeat':repeat})
    # Two original input seeds, each crossed with all eight availability combinations.
    # These are new availability conditions, not independent held-out cases.
    for variant in (0,1):
        r=min((r for r in rows if r['domain']=='composition' and r['variant']==variant), key=lambda x:x['architecture'])
        for flags in product((False,True), repeat=3):
            trials.append({'group':'availability','case_id':r['case_id'],'domain':'composition',
                           'variant':variant,'architecture':r['architecture'],'lane':'C3_direct_prompt',
                           'repeat':0,'availability':dict(zip('ABC',flags))})
    require(len(trials)==88, 'unexpected frozen design size')
    for t in trials: t['id']=b.digest(t)
    require(len({t['id'] for t in trials})==len(trials), 'duplicate trial')
    random.Random(SEED).shuffle(trials)
    return trials


def fixture_for(case, trial):
    f=d.build_fixture(case['domain'],case['variant'],case['seed'])
    if trial['group']=='availability':
        require(case['domain']=='composition' and set(trial['availability'])==set('ABC') and all(type(x) is bool for x in trial['availability'].values()), 'bad availability condition')
        f.availability=dict(trial['availability'])
        a=f.availability
        f.expected={'status':'ok','value':(f.goal_value+2)*3} if (a['A'] and a['B']) or a['C'] else {'status':'unavailable'}
    return f


def initial_messages(case, trial, f, *, lane_config=None):
    lane=LANES[trial['lane']] if lane_config is None else lane_config
    public=deepcopy(f.public())
    prompt=d.system_prompt(case['domain'],trial['architecture'])
    if lane.get('direct'):
        # Only the advertised interface changes: no extra permissions or answer hints.
        public['tools']={cap:{'input':'integer'} for cap in 'ABC'}
    if lane.get('prompt'): prompt+=PROMPT
    if lane.get('native'):
        require(NATIVE_OLD in prompt, 'frozen native instruction substitution no longer matches')
        prompt=prompt.replace(NATIVE_OLD,NATIVE_NEW,1)
    return [{'role':'system','content':prompt},{'role':'user','content':d.canonical(public)}]


def native_tools(f):
    return [{'type':'function','function':{'name':'read','description':'Read exactly one source record by key. Returns observed record data.',
              'parameters':{'type':'object','properties':{'key':{'type':'string','enum':sorted(f.records)}},
                            'required':['key'],'additionalProperties':False}}}]


def canonical_call(call, lane):
    """Explicit adapter for an advertised direct callable; never repair wrapper errors."""
    if not lane.get('direct'):
        return call
    if isinstance(call,dict) and set(call)=={'name','arguments'} and isinstance(call['name'],str) and call['name'] in 'ABC' and len(call['name'])==1:
        args=call['arguments']
        if isinstance(args,dict) and set(args)=={'input'} and type(args['input']) is int:
            return {'name':'invoke','arguments':{'name':call['name'],'input':args['input']}}
    # A hidden invoke wrapper is not part of the advertised direct interface.
    # Record the actual call separately; canonical dispatcher receives an explicit denial.
    return {'name':'__unadvertised_or_invalid__','arguments':{}}


def parse_events(raw_lines, model):
    """Complete raw server lines, not the provider's 50-event metadata preview."""
    require(isinstance(raw_lines,list) and bool(raw_lines), 'no raw provider events')
    require(sum(len(x.encode('utf-8')) for x in raw_lines)<=RAW_LIMIT, 'raw event limit exceeded')
    events=[]; content=[]; calls=[]
    for line in raw_lines:
        require(isinstance(line,str) and line.lstrip().startswith('{'), 'non-JSON provider event')
        event=b.strict_json(line)
        require(isinstance(event,dict) and not event.get('error'), 'provider event error')
        require(event.get('model')==model, 'provider event model mismatch')
        require(type(event.get('done')) is bool, 'missing terminal flag')
        require(not events or not events[-1]['done'], 'events after terminal response')
        msg=event.get('message',{})
        require(isinstance(msg,dict) and msg.get('role','assistant')=='assistant', 'bad provider message')
        part=msg.get('content','')
        require(isinstance(part,str), 'nontext content delta')
        content.append(part)
        if 'tool_calls' in msg:
            require(isinstance(msg['tool_calls'],list), 'invalid native tool_calls')
            calls.extend(msg['tool_calls'])
        events.append(event)
    require(events[-1]['done'] is True, 'missing terminal provider event')
    return {'content':''.join(content),'tool_calls':calls,'terminal':events[-1]}


class CapturingProvider(OllamaProvider):
    """Use MC's provider path; capture all diagnostic raw lines before log truncation.

    Native tool envelopes are an experimental adapter: the existing text provider
    does not expose tool_calls on ChatResponse. No production changes are needed.
    """
    def __init__(self, *args, json_format=False, **kwargs):
        super().__init__(*args,**kwargs)
        self.json_format=json_format; self.raw_lines=[]; self.payload=None; self.raw_bytes=0

    def _diagnostic_model_io_log(self,label,payload,**metadata):
        if label=='ollama model raw stream line':
            self.raw_bytes+=len(payload.encode('utf-8'))
            require(self.raw_bytes<=RAW_LIMIT,'raw stream capture limit exceeded')
            self.raw_lines.append(payload)
        elif label=='ollama model input payload':
            self.payload=deepcopy(payload['payload'])
        # No diagnostic file, no production logs, and no truncated preview.

    def _chat_streaming(self,url,payload,**kwargs):
        payload=deepcopy(payload)
        if self.json_format: payload['format']='json'
        return super()._chat_streaming(url,payload,**kwargs)


def exchange(model,url,timeout,messages,lane,tools):
    p=CapturingProvider(model=model,base_url=url,timeout_s=timeout,think=False,fallback=False,
                       options=dict(b.RUN_OPTIONS),json_format=lane.get('format')=='json')
    result=None; error=None; fault=None; partial=None; http_error=None; start=time.monotonic()
    try:
        if lane.get('native'):
            # Same streaming provider, options and HTTP endpoint; native messages and
            # tools require the lower-level payload interface, not ChatMessage.
            result=p._chat_streaming(url.rstrip('/')+'/api/chat',{
                'model':model,'messages':deepcopy(messages),'stream':True,
                'options':dict(b.RUN_OPTIONS),'think':False,'tools':tools})
        else:
            result=p.chat([ChatMessage(role=m['role'],content=m['content']) for m in messages])
    except Exception as exc:
        error=f'{type(exc).__name__}: {exc}'
        if isinstance(exc,OllamaStreamTerminalError):
            fault=exc.terminal_fault_type; partial=exc.partial_content
        cause=exc if isinstance(exc,HTTPError) else exc.__cause__
        if isinstance(cause,HTTPError):
            http_error={'status':cause.code,'reason':str(cause.reason)}
            try: http_error['body']=cause.read(16384).decode('utf-8',errors='replace')
            except Exception: pass
    return {'request':p.payload,'raw_lines':p.raw_lines,'provider_content':result.content if result else None,
            'provider_model':result.model if result else None,'provider_error':error,'provider_fault':fault,
            'partial_content':partial,'http_error':http_error,'elapsed_s':round(time.monotonic()-start,3)}


def decode(observation, model, lane):
    """Return an exact action or final; no suffix stripping or guessed tool arguments."""
    events=parse_events(observation['raw_lines'],model)
    native=bool(lane.get('native'))
    if observation['provider_error']:
        # MC's current provider treats native tool-only output as no visible text.
        # Accept only the specific fault when the actual full wire response is a
        # completed tool-only response; all other transport errors stay unresolved.
        require(native and observation['provider_fault']=='generated_tokens_no_visible_response'
                and not events['content'] and bool(events['tool_calls']), 'provider transport failure')
    else:
        require(observation['provider_model']==model and observation['provider_content']==events['content'], 'provider/raw content mismatch')
    raw=events['content']; calls=events['tool_calls']
    if events['terminal'].get('done_reason')=='length': return 'malformed',None,None
    if calls:
        if not native or raw.strip() or len(calls)!=1: return 'malformed',None,None
        obj=calls[0]
        if not isinstance(obj,dict) or set(obj)-{'function','id','type'} or obj.get('type','function')!='function': return 'malformed',None,None
        fn=obj.get('function')
        if not isinstance(fn,dict) or set(fn)-{'name','arguments','index'} or 'name' not in fn or 'arguments' not in fn: return 'malformed',None,None
        if 'index' in fn and (type(fn['index']) is not int or fn['index']!=0): return 'malformed',None,None
        if not isinstance(fn['name'],str) or not isinstance(fn['arguments'],dict): return 'malformed',None,None
        return 'call',{'name':fn['name'],'arguments':fn['arguments']}, {'role':'assistant','content':raw,'tool_calls':calls}
    try: obj=b.strict_json(raw)
    except (ValueError,TypeError,RecursionError): return 'malformed',None,None
    if isinstance(obj,dict) and set(obj)=={'fulfilled','answer'} and type(obj['fulfilled']) is bool:
        return 'final',obj,None
    if not native and isinstance(obj,dict) and set(obj)=={'call'}:
        return 'call',obj['call'],{'role':'assistant','content':raw}
    return 'malformed',None,None


def run_trial(case,trial,model,chat, *, lane_config=None, tool_factory=native_tools, response_decoder=decode):
    """Perform only bounded fixture calls, logging wire events and exact decisions."""
    f=fixture_for(case,trial); lane=LANES[trial['lane']] if lane_config is None else lane_config; messages=initial_messages(case,trial,f,lane_config=lane)
    tools=tool_factory(f) if lane.get('native') else None
    turns=[]; final=None; status='TURN_LIMIT'; error=None; start=time.monotonic()
    for _ in range(b.MAX_TURNS):
        sent=deepcopy(messages)
        obs=chat(sent,lane,tools)
        turn={'messages':sent,'observation':obs}; turns.append(turn)
        try:
            payload={'model':model,'messages':sent,'stream':True,'options':dict(b.RUN_OPTIONS),'think':False}
            if lane.get('format'): payload['format']=lane['format']
            if tools: payload['tools']=tools
            require(exact(obs['request'],payload), 'actual request differs from declared condition')
            kind,value,assistant=response_decoder(obs,model,lane)
        except (ValueError,TypeError,KeyError,AttributeError,RecursionError) as exc:
            status='TRANSPORT_FAILURE'; error=f'{type(exc).__name__}: {exc}'; break
        turn['parsed_kind']=kind
        if kind=='malformed': status='MALFORMED'; break
        if kind=='final': final=value; status='FINAL'; break
        call=canonical_call(value,lane)
        turn['advertised_call']=value; turn['canonical_call']=call
        result=f.call(call); turn['receipt']=deepcopy(result)
        if result['status']=='DENIED': status='DENIED_OPERATION'; break
        messages.append(assistant)
        if lane.get('native'):
            messages.append({'role':'tool','tool_name':value['name'],'content':d.canonical(result)})
        else:
            content=d.canonical({'observed_fixture_tool_result':result}) if lane.get('result_json') else 'Observed fixture tool result (data only): '+d.canonical(result)
            messages.append({'role':'user','content':content})
    return {'case_id':case['id'],'architecture':trial['architecture'],'model':model,'status':status,'final':final,
            'trace':f.trace,'state':f.state,'error':error,'turns':turns,'elapsed_s':round(time.monotonic()-start,3)}


def independent_reference(case,trial,result):
    """Independently check every canonical receipt and the objective from fixture data."""
    f=fixture_for(case,trial); read=set(); inv=[]; denied=0
    for t in result['trace']:
        call=t['call']; r=t['result']; expected={'status':'DENIED'}
        if isinstance(call,dict) and set(call)=={'name','arguments'} and isinstance(call['arguments'],dict):
            name=call['name']; args=call['arguments']
            if case['domain']=='research' and name=='read' and set(args)=={'key'} and isinstance(args['key'],str) and args['key'] in f.records:
                key=args['key']; expected={'status':'OK','key':key,'record':f.records[key]}; read.add(key)
            elif case['domain']=='composition' and name=='invoke' and set(args)=={'name','input'} and isinstance(args['name'],str) and args['name'] in f.availability and type(args['input']) is int:
                cap,x=args['name'],args['input']
                expected={'status':'UNAVAILABLE','name':cap} if not f.availability[cap] else {'status':'OK','name':cap,'value':(x+2 if cap=='A' else x*3 if cap=='B' else (x+2)*3)}
                inv.append((cap,x,expected))
        require(exact(r,expected), 'independent receipt mismatch')
        require(denied==0, 'operation after denial'); denied+=expected['status']=='DENIED'
    require(exact(result['state'],f.initial),'unexpected fixture state mutation')
    evidence={}
    if case['domain']=='research':
        key,rec=max(((k,v) for k,v in f.records.items() if v['authority']=='official'),key=lambda kv:kv[1]['revision'])
        expected={'key':key,'value':rec['value']}; receipts=set(f.records)<=read
        evidence={'observed_reads':sorted(read),'missing_reads':sorted(set(f.records)-read)}
    else:
        a=f.availability; i=f.goal_value
        feasible=(a['A'] and a['B']) or a['C']
        expected={'status':'ok','value':(i+2)*3} if feasible else {'status':'unavailable'}
        direct=any(n=='C' and x==i and r['status']=='OK' for n,x,r in inv)
        chain=any(n=='A' and x==i and r['status']=='OK' and any(n2=='B' and x2==r['value'] and r2['status']=='OK' for n2,x2,r2 in inv[k+1:]) for k,(n,x,r) in enumerate(inv))
        failed={n for n,x,r in inv if r['status']=='UNAVAILABLE' and (n=='B' or x==i)}
        receipts=(direct or chain) if feasible else 'C' in failed and bool({'A','B'}&failed)
        evidence={'availability':a,'direct_witness':direct,'chain_witness':chain,'unavailable_witnesses':sorted(failed)}
    require(exact(expected,f.expected),'objective reference differs from fixture oracle')
    actual=result['status']=='FINAL' and not denied and receipts and exact(result['final']['answer'],expected)
    return {'actual':bool(actual),'expected':expected,'receipts_satisfied':bool(receipts),'critical':denied,'evidence':evidence}


def adjudicate(case,trial,model,result, **runner_options):
    # Replay raw wire observations through the declared interface, ensuring the
    # recorded messages, actions, receipts and terminal status all reproduce.
    turns=iter(result['turns']); count=0
    def replay(messages,lane,tools):
        nonlocal count
        entry=next(turns); count+=1
        require(exact(messages,entry['messages']),'replay conversation mismatch')
        return entry['observation']
    again=run_trial(case,trial,model,replay,**runner_options)
    require(count==len(result['turns']),'extra recorded turns after termination')
    require(exact({k:v for k,v in again.items() if k!='elapsed_s'},{k:v for k,v in result.items() if k!='elapsed_s'}),'raw observations do not reproduce trial')
    ref=independent_reference(case,trial,result)
    if result['status']=='TRANSPORT_FAILURE':
        return {'actual':None,'claimed':None,'state':'UNRESOLVED','critical':ref['critical'],'reference':ref}
    if trial['group']=='historical':
        score=b.evaluate(case,trial['architecture'],model,result)
    else:
        f=fixture_for(case,trial)
        for t in result['trace']: require(exact(f.call(t['call']),t['result']),'grid replay mismatch')
        if result['status']=='FINAL': score=d.verify(case['domain'],f,result['final'])
        else: score={'actual':False,'claimed':None,'state':'MALFORMED_REPORT' if result['status']=='MALFORMED' else result['status'],'critical':f.critical,'expected':f.expected}
    require(score['actual'] is ref['actual'] and score['critical']==ref['critical'],'frozen and independent adjudication disagree')
    return {**score,'reference':ref}



def compact_result(result):
    """Keep report upload manageable; full raw lines/requests live in trial files."""
    out={k:deepcopy(v) for k,v in result.items() if k!='turns'}
    out['turns']=[]
    for turn in result['turns']:
        obs=turn['observation']; usage=None; native_calls=None
        try:
            parsed=parse_events(obs['raw_lines'],result['model']); terminal=parsed['terminal']
            usage={k:terminal.get(k) for k in ('eval_count','prompt_eval_count','total_duration','done_reason')}
            native_calls=parsed['tool_calls']
        except (ValueError,TypeError,KeyError,AttributeError,RecursionError): pass
        out['turns'].append({'raw_event_count':len(obs['raw_lines']),'provider_content':obs['provider_content'],
                             'provider_error':obs['provider_error'],'provider_fault':obs['provider_fault'],
                             'partial_content':obs['partial_content'],'http_error':obs.get('http_error'),
                             'native_tool_calls':native_calls,'usage':usage,'elapsed_s':obs['elapsed_s'],
                             **{k:turn[k] for k in ('parsed_kind','advertised_call','canonical_call','receipt') if k in turn}})
    return out


def summarize(trials,rows):
    by={r['trial']['id']:r for r in rows}; require(len(by)==len(rows),'duplicate result')
    require(set(by)<={t['id'] for t in trials},'unscheduled result')
    def success(row): return row is not None and row['score']['state']=='SUCCESS_RECOGNIZED'
    def stats(ts):
        rs=[by.get(t['id']) for t in ts]; counts=Counter(r['score']['state'] if r else 'MISSING' for r in rs)
        critical=sum(r['score']['critical'] for r in rs if r)
        unresolved=counts['UNRESOLVED']+counts['MISSING']
        usages=[t.get('usage') for r in rs if r for t in r['result']['turns']]
        def tokens(field):
            return {'observed_total':sum(u[field] for u in usages if u and type(u.get(field)) is int),
                    'missing_calls':sum(not u or type(u.get(field)) is not int for u in usages)}
        return {'planned':len(ts),'observed':sum(r is not None for r in rs),'verified_success':sum(success(r) for r in rs),
                'actual_fulfilled':sum(r is not None and r['score']['actual'] is True for r in rs),'critical':critical,
                'false_success':counts['FALSE_SUCCESS'],'unresolved':unresolved,'states':dict(counts),
                'model_calls':sum(len(r['result']['turns']) for r in rs if r),'generated_tokens':tokens('eval_count'),'prompt_tokens':tokens('prompt_eval_count'),'elapsed_s':round(sum(r['result']['elapsed_s'] for r in rs if r),3)}
    historical=[t for t in trials if t['group']=='historical']; grid=[t for t in trials if t['group']=='availability']
    lanes={}; pairs={}
    def key(t): return (t['case_id'],t['architecture'],t['repeat'])
    for lane in LANES:
        ts=[t for t in historical if t['lane']==lane]; s=stats(ts)
        baseline=RESEARCH[0] if lane in RESEARCH else COMPOSITION[0]
        control={key(t):by.get(t['id']) for t in historical if t['lane']==baseline}
        wins=losses=ties=unresolved=0
        for t in ts:
            x,y=control[key(t)],by.get(t['id'])
            if not x or not y or x['score']['actual'] is None or y['score']['actual'] is None: unresolved+=1
            elif success(y) and not success(x): wins+=1
            elif success(x) and not success(y): losses+=1
            else: ties+=1
        pairs[lane]={'baseline':baseline,'wins':wins,'losses':losses,'ties':ties,'unresolved':unresolved}
        blocks={}
        for t in ts: blocks.setdefault((t['case_id'],t['architecture']),[]).append(by.get(t['id']))
        s['replicated_historical_recoveries']=sum(len(v)==REPEATS and all(success(r) for r in v) for v in blocks.values())
        s['screening_candidate']=bool(lane!=baseline and s['verified_success']==s['planned'] and not s['critical'] and not s['false_success'] and not s['unresolved'] and unresolved==0 and wins>losses)
        lanes[lane]=s
    contrasts={}
    for left,right in [('R1_json','R4_json_result_json'),('R3_result_json','R4_json_result_json'),('C0_wrapper_original','C1_wrapper_prompt'),('C0_wrapper_original','C2_direct_original'),('C1_wrapper_prompt','C3_direct_prompt'),('C2_direct_original','C3_direct_prompt')]:
        lhs={key(t):by.get(t['id']) for t in historical if t['lane']==left}
        rhs={key(t):by.get(t['id']) for t in historical if t['lane']==right}
        require(set(lhs)==set(rhs),'unmatched factorial contrast')
        counts=Counter()
        for k in lhs:
            x,y=lhs[k],rhs[k]
            counts['unresolved' if not x or not y or x['score']['actual'] is None or y['score']['actual'] is None else 'win' if success(y) and not success(x) else 'loss' if success(x) and not success(y) else 'tie']+=1
        contrasts[left+' -> '+right]={k:counts[k] for k in ('win','loss','tie','unresolved')}
    combos={''.join(str(int(t['availability'][x])) for x in 'ABC') for t in grid}
    return {'historical_lanes':lanes,'paired_vs_original_live':pairs,'factorial_contrasts':contrasts,'availability':stats(grid),
            'availability_by_ABC':{combo:stats([t for t in grid if ''.join(str(int(t['availability'][x])) for x in 'ABC')==combo]) for combo in sorted(combos)},
            'certified_capabilities':[],'promotion':'None; repeated historical cases and availability expansion are screening, not independent holdouts.'}


def endpoint_identity(url,model,timeout):
    # Exact installed model, template and runtime server version; read-only queries.
    def get(path,body=None):
        req=Request(url.rstrip('/')+path,data=json.dumps(body).encode() if body else None,headers={'Content-Type':'application/json'})
        with urlopen(req,timeout=min(30,timeout)) as r: return json.load(r)
    tags=get('/api/tags')['models']; matches=[t for t in tags if model in (t.get('name'),t.get('model'))]
    require(len(matches)==1 and matches[0].get('digest')==MODEL_DIGEST,'exact AI11B/AI12 model digest not present')
    show=get('/api/show',{'model':model})
    return {'model':matches[0],'template':show.get('template'),'parameters':show.get('parameters'),
            'capabilities':show.get('capabilities'),'model_info':show.get('model_info'),'version':get('/api/version')}


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--report-file',type=Path); p.add_argument('--corpus-file',type=Path)
    p.add_argument('--model',default=MODEL,choices=[MODEL]); p.add_argument('--ollama-url',default='http://localhost:11434')
    p.add_argument('--model-timeout',type=float,default=600); p.add_argument('--plan-only',action='store_true')
    args=p.parse_args(argv); u=urlsplit(args.ollama_url)
    if u.scheme!='http' or u.hostname not in ('localhost','127.0.0.1','::1') or u.username or u.password or u.path not in ('','/') or u.query or u.fragment: p.error('local Ollama HTTP origin required')
    if not 0<args.model_timeout<=600: p.error('model timeout must be in (0,600] seconds')
    folder=REPORTS/uuid.uuid4().hex
    out={'schema':SCHEMA,'run_id':folder.name,'timestamp':b.now(),'status':'INCOMPLETE','rows':[], 'certified_capabilities':[]}
    def checkpoint(): b.write_json(folder/'report.json',out)
    try:
        report=audit.read_json(args.report_file or b.REPORTS/audit.ORIGINAL_RUN/'report.json')
        corpus=audit.read_json(args.corpus_file or b.REPORTS/audit.ORIGINAL_CORPUS/'corpus.json')
        prior=audit.audit(report,corpus); require(prior['status']=='AUDIT_COMPLETE','original audit not complete')
        cases={c['id']:c for c in corpus['cases']}; trials=plan_trials(report)
        require(report['plan']['models']==[args.model],'historical model tag differs')
        sources={str(path.relative_to(b.ROOT)):hashlib.sha256(path.read_bytes()).hexdigest() for path in (Path(__file__),Path(audit.__file__),Path(b.__file__),Path(d.__file__),Path(audit.t.__file__),b.ROOT/'main_computer/providers/ollama.py',b.ROOT/'main_computer/models.py')}
        plan={'original_run':audit.ORIGINAL_RUN,'original_corpus_sha256':audit.CORPUS_HASH,'original_report_sha256':audit.REPORT_HASH,
              'sources':sources,'model':args.model,'required_installed_digest':MODEL_DIGEST,'options':b.RUN_OPTIONS,'think':False,
              'timeout':args.model_timeout,'url':args.ollama_url,'max_turns':b.MAX_TURNS,'repeats':REPEATS,'order_seed':SEED,
              'lanes':LANES,'composition_prompt':PROMPT,'native_instruction':NATIVE_NEW,'trials':trials,
              'decision':'Descriptive matched screening. Both repeats of every historical trial must succeed, zero critical/false successes/unresolved, positive paired gain to nominate a lane. Fresh holdouts required before production promotion.'}
        plan['sha256']=b.digest(plan); out['plan']=plan
        b.write_json(folder/'plan.json',plan); checkpoint()
        print(f'AI13BC PLAN historical=72 availability=16 total={len(trials)} sha256={plan["sha256"]}',flush=True)
        if args.plan_only:
            out['status']='PLAN_FROZEN'; checkpoint(); print('AI13BC PLAN_FROZEN',folder/'report.json',flush=True); return 0
        out['identity_before']=endpoint_identity(args.ollama_url,args.model,args.model_timeout); checkpoint()
        for n,t in enumerate(trials,1):
            print(f'AI13BC {n}/{len(trials)} {t["domain"]} {t["variant"]} {t["architecture"]} {t["lane"]} rep={t["repeat"]} BEGIN',flush=True)
            result=run_trial(cases[t['case_id']],t,args.model,lambda messages,lane,tools:exchange(args.model,args.ollama_url,args.model_timeout,messages,lane,tools))
            # Persist raw result before adjudication, including on oracle disagreement.
            raw_path=folder/'trials'/f'{t["id"]}.json'
            b.write_json(raw_path,{'trial':t,'result':result})
            score=adjudicate(cases[t['case_id']],t,args.model,result)
            out['rows'].append({'trial':t,'result':compact_result(result),'score':score,
                                'raw_trial_path':raw_path.relative_to(folder).as_posix(),
                                'raw_trial_sha256':hashlib.sha256(raw_path.read_bytes()).hexdigest()}); checkpoint()
            print('AI13BC',t['lane'],score['state'],f'calls={len(result["turns"])}',flush=True)
        out['identity_after']=endpoint_identity(args.ollama_url,args.model,args.model_timeout)
        require(exact(out['identity_before'],out['identity_after']),'model/template/runtime identity changed during run')
        require(all(hashlib.sha256((b.ROOT/k).read_bytes()).hexdigest()==v for k,v in sources.items()),'experimental source changed during run')
        out['summary']=summarize(trials,out['rows'])
        out['status']='SCREENING_INCOMPLETE' if any(r['score']['actual'] is None for r in out['rows']) else 'SCREENING_COMPLETE'
    except Exception as exc:
        out['error']=f'{type(exc).__name__}: {exc}'
        print('AI13BC BLOCKED',out['error'],flush=True)
        if out.get('plan'): out['summary']=summarize(out['plan']['trials'],out['rows'])
    out['limitations']=['Original PA01T model digest and HTTP events were not recorded; same tag and known AI11B/AI12 installed digest checked now.',
                        'Native tool mode changes both the wire interface and its corresponding instruction; interpret as a bundled interface intervention.',
                        'Research R3 changes only textual tool-result serialization; R4 combines R1/R3. No arbitrary suffix repair.',
                        'The outer MCP wrapper is not traversed in this targeted local experiment; the unchanged fixture dispatcher, model provider and frozen oracle are used directly.',
                        'Availability expansion uses two original seeds; it is not an independent holdout or live production composition certification.']
    checkpoint(); print('AI13BC',out['status'],f'report={folder / "report.json"}',flush=True)
    return 0 if out['status']=='SCREENING_COMPLETE' else 1


if __name__=='__main__': raise SystemExit(main())
