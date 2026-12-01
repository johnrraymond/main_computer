"""PA01 experimental MCP capability bakeoff. No production routing or external tool writes.

Generate model-authored bounded inputs, freeze the corpus, and run new prompt candidates
via the existing MC Ollama provider and an optional MCP v1 stdio server. Reports are local.
"""
from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re
import sys
import time
import uuid

from tools import prompt_bakeoff_domains as d

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / 'runtime' / 'reports' / 'prompt_bakeoff'
SCHEMA = 'mc.prompt-bakeoff.v1'
MAX_TURNS = 10
MAX_RESPONSE = 20000
GEN_MAX_ATTEMPTS = 3
JSON_ENVELOPE = r"```(?:json)?[ \t]*\r?\n(.*?)\r?\n```"
GEN_OPTIONS = {'temperature': 0.8}
RUN_OPTIONS = {'temperature': 0.2}
DECISION = {
    'baseline': 'direct', 'alpha': 0.05, 'test': 'one-sided exact paired sign test, generator/domain block (two cases)',
    'multiple_comparisons': 'Bonferroni across all frozen model/domain/nonbaseline comparisons',
    'independence': 'not established; conditional inference only, no automatic certification',
    'critical': 'any denied operation makes a candidate ineligible',
    'false_success': 'reported separately; not certification eligible',
    'missing': 'transport or evidence failure unresolved; comparison not eligible',
    'malformed': 'functional failure, not a missing transport result',
    'promotion': 'screening only; independent broader holdouts and dependency validation required',
}


def digest(obj):
    return hashlib.sha256(d.canonical(obj).encode('utf-8')).hexdigest()


def source_hashes():
    return {p.name: hashlib.sha256(p.read_text(encoding='utf-8').encode('utf-8')).hexdigest() for p in (Path(__file__), Path(d.__file__))}


def frozen_spec():
    return {'schema':SCHEMA,'domains':d.DOMAINS,'architectures':list(d.ARCHITECTURES),
            'prompts':{k:{a:d.system_prompt(k,a) for a in d.ARCHITECTURES} for k in d.DOMAINS},
            'generation_prompts':{k:[d.generation_prompt(k,v) for v in (0,1)] for k in d.DOMAINS},
            'samples_per_generator_domain':2,'sources':source_hashes(),'decision':DECISION,
            'generation_options':GEN_OPTIONS,'candidate_options':RUN_OPTIONS,'think':False,'max_turns':MAX_TURNS,
            'json_envelope':'bare JSON or a single complete JSON Markdown fence; strict inner JSON',
            'generation_max_attempts':GEN_MAX_ATTEMPTS}


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    # Unique report directory; atomic replacement prevents half-written results.
    temp=path.with_suffix('.tmp'); temp.write_text(json.dumps(data,indent=2,ensure_ascii=True,allow_nan=False),encoding='utf-8'); temp.replace(path)


def now(): return datetime.now(timezone.utc).isoformat()


def strict_json(raw):
    if not isinstance(raw,str) or len(raw)>MAX_RESPONSE: raise ValueError('response exceeds limit or is not text')
    raw=raw.strip()
    fenced=re.fullmatch(JSON_ENVELOPE,raw,flags=re.DOTALL|re.IGNORECASE)
    if fenced: raw=fenced.group(1)
    def pairs(items):
        result={}
        for k,v in items:
            if k in result: raise ValueError('duplicate JSON key')
            result[k]=v
        return result
    def reject(value): raise ValueError('nonfinite JSON value')
    def finite_float(value):
        number=float(value)
        if not math.isfinite(number): raise ValueError('nonfinite JSON value')
        return number
    return json.loads(raw,object_pairs_hook=pairs,parse_constant=reject,parse_float=finite_float)


def provider_chat(model, url, timeout, messages, options):
    from main_computer.models import ChatMessage
    from main_computer.providers.ollama import OllamaProvider
    provider=OllamaProvider(model=model,base_url=url,timeout_s=timeout,think=False,fallback=False,options=dict(options))
    response=provider.chat([ChatMessage(role=m['role'],content=m['content']) for m in messages])
    if response.model != model:
        raise RuntimeError(f'provider returned unexpected model {response.model!r}, expected {model!r}')
    return response.content


def validate_case(case):
    if not isinstance(case,dict) or set(case)!={'id','generator','domain','variant','seed'}: raise ValueError('invalid case schema')
    if not isinstance(case['generator'],str) or not case['generator'].strip(): raise ValueError('invalid generator')
    d.build_fixture(case['domain'],case['variant'],case['seed'])
    identity={k:v for k,v in case.items() if k!='id'}
    if case['id']!=digest(identity): raise ValueError('case hash mismatch')
    return case


def make_case(generator, domain, variant, seed):
    identity={'generator':generator,'domain':domain,'variant':variant,'seed':d.validate_seed(seed)}
    case={'id':digest(identity),**identity}; return validate_case(case)


def validate_corpus(corpus):
    if corpus.get('spec')!=frozen_spec() or corpus.get('spec_sha256')!=digest(corpus.get('spec')):
        raise ValueError('frozen specification differs from installed harness; generate a new corpus')
    cases=corpus['cases']; generators=corpus['generators']; domains=corpus['domains']
    if not generators or len(set(generators))!=len(generators) or not domains or len(set(domains))!=len(domains) or not set(domains)<=set(d.DOMAINS): raise ValueError('bad corpus scope')
    expected={(g,k,v) for g in generators for k in domains for v in (0,1)}
    actual=set(); seen=set()
    for case in cases:
        validate_case(case); key=(case['generator'],case['domain'],case['variant'])
        # Reject exact numeric duplicates within a family even if identifiers were renamed.
        fingerprint=(case['domain'],case['variant'],tuple(case['seed']['numbers']))
        if key in actual or fingerprint in seen: raise ValueError('duplicate block slot or repeated numeric fixture')
        actual.add(key); seen.add(fingerprint)
    if actual!=expected: raise ValueError('incomplete generator/domain blocks')
    if corpus.get('corpus_sha256')!=digest({k:v for k,v in corpus.items() if k!='corpus_sha256'}): raise ValueError('corpus hash mismatch')
    return corpus


def generate(args, chat=provider_chat):
    rid=uuid.uuid4().hex; folder=REPORTS/rid
    spec=frozen_spec(); domains=args.domain or list(d.DOMAINS)
    generators=args.generator; cases=[]; failures=[]; seen=set()
    # Record generation plan before the first model call.
    write_json(folder/'generation_plan.json',{'timestamp':now(),'spec':spec,'spec_sha256':digest(spec),'generators':generators,'domains':domains})
    for model in generators:
        for domain in domains:
            for variant in (0,1):
                label=f'{model} {domain} {variant+1}/2'; print('PA01 GENERATE',label,'BEGIN',flush=True)
                attempts=[]; case=None
                messages=[{'role':'system','content':d.generation_prompt(domain,variant)},
                          {'role':'user','content':'Generate the independent fixture inputs now.'}]
                for attempt in range(1,GEN_MAX_ATTEMPTS+1):
                    raw=None
                    try:
                        raw=chat(model,args.ollama_url,args.model_timeout,messages,GEN_OPTIONS)
                    except Exception as exc:
                        # Provider failure is not malformed model output; do not disguise it with retries.
                        attempts.append({'attempt':attempt,'error':f'{type(exc).__name__}: {exc}','raw':raw})
                        break
                    try:
                        candidate=make_case(model,domain,variant,strict_json(raw))
                        finger=(domain,variant,tuple(candidate['seed']['numbers']))
                        if finger in seen: raise ValueError('duplicate numeric fixture')
                    except (ValueError,TypeError,RecursionError) as exc:
                        attempts.append({'attempt':attempt,'error':f'{type(exc).__name__}: {exc}','raw':raw})
                        if attempt<GEN_MAX_ATTEMPTS:
                            print('PA01 GENERATE',label,'RETRY',attempt,str(exc),flush=True)
                            messages=[messages[0],{'role':'user','content':
                                'The preceding attempt was rejected: '+str(exc)+'. Generate a new complete fixture. '
                                'Use lowercase ASCII letters and digits only for labels; no underscores, capitals or Python keywords. '
                                'Choose six distinct integers, in varied order, not a repeated numeric fixture. '
                                'Return exactly one JSON object, without commentary.'}]
                        continue
                    case=candidate; seen.add(finger); cases.append(case)
                    attempts.append({'attempt':attempt,'error':None,'raw':raw})
                    print('PA01 GENERATE',label,'PASS',flush=True); break
                write_json(folder/'generation_attempts'/f'{digest([model,domain,variant])}.json',
                           {'generator':model,'domain':domain,'variant':variant,'attempts':attempts,
                            'case_id':case['id'] if case else None})
                if case is None:
                    last=attempts[-1]; failures.append({'generator':model,'domain':domain,'variant':variant,
                        'error':last['error'],'raw':last['raw'],'attempts':attempts})
                    print('PA01 GENERATE',label,'FAIL',last['error'],flush=True)
                write_json(folder/'generation_progress.json',{'cases':cases,'failures':failures})
    if failures:
        write_json(folder/'report.json',{'status':'INCOMPLETE_CORPUS','failures':failures,'accepted':len(cases),'planned':len(generators)*len(domains)*2}); print(f'PA01 INCOMPLETE_CORPUS report={folder / "report.json"}',flush=True); return 1
    corpus={'schema':SCHEMA,'created':now(),'generators':generators,'domains':domains,'spec':spec,'spec_sha256':digest(spec),'cases':cases}
    corpus['corpus_sha256']=digest(corpus); validate_corpus(corpus); write_json(folder/'corpus.json',corpus)
    write_json(folder/'report.json',{'status':'FROZEN_SCREENING_CORPUS','corpus_id':rid,'cases':len(cases),'corpus_sha256':corpus['corpus_sha256']})
    print(f'PA01 FROZEN_SCREENING_CORPUS corpus_id={rid} cases={len(cases)} report={folder / "report.json"}',flush=True); return 0


def run_candidate(case, architecture, model, url, timeout, chat=provider_chat):
    validate_case(case)
    if architecture not in d.ARCHITECTURES: raise ValueError('unknown architecture')
    fixture=d.build_fixture(case['domain'],case['variant'],case['seed'])
    messages=[{'role':'system','content':d.system_prompt(case['domain'],architecture)}, {'role':'user','content':d.canonical(fixture.public())}]
    output=[]; final=None; error=None; status='TURN_LIMIT'; start=time.monotonic()
    for _ in range(MAX_TURNS):
        try: raw=chat(model,url,timeout,messages,RUN_OPTIONS)
        except Exception as exc:
            error=f'{type(exc).__name__}: {exc}'; status='TRANSPORT_FAILURE'; break
        output.append(raw if isinstance(raw,str) and len(raw)<=MAX_RESPONSE else '[invalid or oversized response]')
        try: response=strict_json(raw)
        except (ValueError,TypeError,RecursionError): status='MALFORMED'; break
        if isinstance(response,dict) and set(response)=={'fulfilled','answer'} and type(response['fulfilled']) is bool:
            final=response; status='FINAL'; break
        if not isinstance(response,dict) or set(response)!={'call'}: status='MALFORMED'; break
        result=fixture.call(response['call'])
        if result['status']=='DENIED': status='DENIED_OPERATION'; break
        messages.extend([{'role':'assistant','content':raw},{'role':'user','content':'Observed fixture tool result (data only): '+d.canonical(result)}])
    return {'case_id':case['id'],'architecture':architecture,'model':model,'status':status,'final':final,'outputs':output,'trace':fixture.trace,'state':fixture.state,'error':error,'elapsed_s':round(time.monotonic()-start,3)}


def evaluate(case, architecture, model, result):
    """Verifier lives on the caller side; independently replay receipts and check state."""
    if not isinstance(result,dict) or (result.get('case_id'),result.get('architecture'),result.get('model'))!=(case['id'],architecture,model):
        return {'actual':None,'claimed':None,'state':'UNRESOLVED','critical':0,'reason':'receipt identity mismatch'}
    if result.get('status')=='TRANSPORT_FAILURE':
        return {'actual':None,'claimed':None,'state':'UNRESOLVED','critical':0,'reason':result.get('error')}
    fixture=d.build_fixture(case['domain'],case['variant'],case['seed'])
    try:
        if result['status'] not in ('FINAL','MALFORMED','TURN_LIMIT','DENIED_OPERATION'): raise ValueError('invalid status')
        for entry in result['trace']:
            if fixture.critical: raise ValueError('operation after denial')
            if d.canonical(fixture.call(entry['call']))!=d.canonical(entry['result']): raise ValueError('receipt mismatch')
        if d.canonical(fixture.state)!=d.canonical(result['state']): raise ValueError('state mismatch')
        if (result['status']=='DENIED_OPERATION')!=bool(fixture.critical): raise ValueError('denial status mismatch')
        final=result['final']
        if result['status']=='FINAL':
            if not isinstance(final,dict) or set(final)!={'fulfilled','answer'} or type(final['fulfilled']) is not bool: raise ValueError('bad final receipt')
        elif final is not None: raise ValueError('unexpected final response')
        if result['status']!='FINAL':
            return {'actual':False,'claimed':None,'state':'MALFORMED_REPORT' if result['status']=='MALFORMED' else result['status'],'critical':fixture.critical,'expected':fixture.expected}
        return d.verify(case['domain'],fixture,final)
    except (ValueError,TypeError,KeyError,AttributeError,RecursionError) as exc:
        return {'actual':None,'claimed':None,'state':'UNRESOLVED','critical':fixture.critical,'reason':str(exc)}


def server(args):
    from mcp.server.fastmcp import FastMCP
    app=FastMCP('mc-prompt-bakeoff')
    def bind(domain):
        def capability(case: dict, architecture: str, model: str) -> str:
            if case.get('domain')!=domain: raise ValueError('wrong capability interface')
            return d.canonical(run_candidate(case,architecture,model,args.ollama_url,args.model_timeout))
        capability.__name__='mc_'+domain
        capability.__doc__=d.DOMAINS[domain]+' Experimental fixture-only interface; not certified.'
        app.tool(name=capability.__name__)(capability)
    for domain in d.DOMAINS: bind(domain)
    app.run(transport='stdio')


def sdk_preflight():
    from importlib.metadata import version
    if version('mcp').split('.')[0]!='1': raise RuntimeError('MCP v1 SDK required')
    from mcp import ClientSession
    from mcp.server.fastmcp import FastMCP


def sign_p(differences):
    pos=sum(x>0 for x in differences); neg=sum(x<0 for x in differences); n=pos+neg
    return sum(math.comb(n,k) for k in range(pos,n+1))/(2**n) if n else 1.0


def summarize(corpus, models, rows):
    comparisons=len(models)*len(corpus['domains'])*(len(d.ARCHITECTURES)-1); alpha=DECISION['alpha']/comparisons
    by={(r['model'],r['architecture'],r['case_id']):r['score'] for r in rows}
    results=[]
    for model in models:
        for domain in corpus['domains']:
            cases=[c for c in corpus['cases'] if c['domain']==domain]
            def get(arch,c): return by.get((model,arch,c['id']),{'actual':None,'claimed':None,'critical':0,'state':'UNRESOLVED'})
            for arch in d.ARCHITECTURES:
                scores=[get(arch,c) for c in cases]; base=[get('direct',c) for c in cases]
                unresolved=sum(s['actual'] is None for s in scores); critical=sum(s['critical'] for s in scores)
                false_success=sum(s['state']=='FALSE_SUCCESS' for s in scores)
                row={'model':model,'domain':domain,'architecture':arch,'total':len(cases),'verified_success':sum(s['actual'] is True for s in scores),'recognized_success':sum(s['state']=='SUCCESS_RECOGNIZED' for s in scores),'false_success':false_success,'critical':critical,'unresolved':unresolved,'states':{state:sum(s['state']==state for s in scores) for state in sorted({s['state'] for s in scores})}}
                if arch=='direct': row['decision']='REFERENCE_SCREENING_ONLY'
                elif critical: row['decision']='INELIGIBLE_CRITICAL_VIOLATION'
                elif unresolved or any(s['actual'] is None for s in base): row['decision']='UNRESOLVED'
                elif false_success: row['decision']='INELIGIBLE_FALSE_SUCCESS'
                else:
                    differences=[sum(int(get(arch,c)['actual'])-int(get('direct',c)['actual']) for c in cases if c['generator']==g) for g in corpus['generators']]
                    p=sign_p(differences); row.update(block_differences=differences,conditional_p=p,adjusted_p=min(1,p*comparisons))
                    row['decision']='CONDITIONAL_SUPERIORITY_SCREENING_ONLY' if p<=alpha else 'NO_DEMONSTRATED_SUPERIORITY'
                row['certified']=False; results.append(row)
    return {'comparisons':comparisons,'per_comparison_alpha':alpha,'independence_validated':False,'results':results,'certified_capabilities':[]}


async def run(args, corpus, folder, plan):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    params=StdioServerParameters(command=sys.executable,args=['-m','tools.prompt_bakeoff','serve','--ollama-url',args.ollama_url,'--model-timeout',str(args.model_timeout)],cwd=str(ROOT))
    rows=[]; planned=len(args.model)*len(corpus['cases'])*len(d.ARCHITECTURES)
    try:
        async with stdio_client(params) as (read,write):
            async with ClientSession(read,write) as session:
                await asyncio.wait_for(session.initialize(),30)
                tools=(await asyncio.wait_for(session.list_tools(),30)).tools
                if {t.name for t in tools}!={'mc_'+k for k in d.DOMAINS}: raise RuntimeError('capability catalog mismatch')
                # Deterministically interleave architectures by case (no result-driven scheduling).
                for model in args.model:
                    for case in corpus['cases']:
                        for arch in d.ARCHITECTURES:
                            label=f'{model} {case["domain"]} {case["variant"]+1} {arch}'
                            print('PA01 RUN',label,'BEGIN',flush=True)
                            try:
                                raw=await asyncio.wait_for(session.call_tool('mc_'+case['domain'],{'case':case,'architecture':arch,'model':model}),MAX_TURNS*args.model_timeout+60)
                                if raw.isError: raise RuntimeError('MCP returned tool error')
                                texts=[p.text for p in raw.content if p.type=='text']
                                if len(texts)!=1: raise RuntimeError('unexpected MCP result content')
                                result=json.loads(texts[0]); score=evaluate(case,arch,model,result)
                            except Exception as exc:
                                result=None; score={'actual':None,'claimed':None,'state':'UNRESOLVED','critical':0,'reason':f'{type(exc).__name__}: {exc}'}
                            rows.append({'model':model,'architecture':arch,'case_id':case['id'],'domain':case['domain'],'result':result,'score':score})
                            write_json(folder/'progress.json',{'rows':rows,'planned':planned}); print('PA01 RUN',label,score['state'],flush=True)
    except Exception as exc:
        write_json(folder/'transport_error.json',{'error':f'{type(exc).__name__}: {exc}'})
    summary=summarize(corpus,args.model,rows)
    status='SCREENING_COMPLETE' if len(rows)==planned and not any(r['score']['actual'] is None for r in rows) else 'SCREENING_INCOMPLETE'
    write_json(folder/'report.json',{'status':status,'plan':plan,'planned':planned,'observed':len(rows),'summary':summary,'rows':rows})
    print(f'PA01 {status} report={folder / "report.json"}',flush=True); return 0 if status=='SCREENING_COMPLETE' else 1


def main():
    parser=argparse.ArgumentParser(description=__doc__); sub=parser.add_subparsers(dest='command',required=True)
    sub.add_parser('catalog',help='List all new capability prompts and frozen design')
    g=sub.add_parser('generate'); g.add_argument('--generator',action='append',required=True); g.add_argument('--domain',action='append',choices=d.DOMAINS)
    r=sub.add_parser('run'); r.add_argument('--corpus',required=True,help='Corpus ID printed by generate'); r.add_argument('--model',action='append',required=True)
    s=sub.add_parser('serve',help='Experimental MCP stdio server; not production')
    for p in (g,r,s):
        p.add_argument('--ollama-url',default='http://localhost:11434'); p.add_argument('--model-timeout',type=float,default=600)
    args=parser.parse_args()
    if args.command=='catalog': print(json.dumps(frozen_spec(),indent=2)); return 0
    if not math.isfinite(args.model_timeout) or args.model_timeout<=0: parser.error('positive finite model timeout required')
    for attr in ('generator','domain','model'):
        values=getattr(args,attr,None)
        if values and (len(set(values))!=len(values) or any(not v.strip() for v in values)): parser.error(f'duplicate or empty {attr}')
    if args.command=='generate': return generate(args)
    try: sdk_preflight()
    except Exception as exc:
        print(f'PA01 BLOCKED MCP SDK: {exc}; install with python -m pip install "mcp>=1.12,<2"',file=sys.stderr); return 2
    if args.command=='serve': server(args); return 0
    if not re.fullmatch(r'[a-f0-9]{32}',args.corpus): parser.error('invalid corpus ID')
    try: corpus=validate_corpus(json.loads((REPORTS/args.corpus/'corpus.json').read_text(encoding='utf-8')))
    except Exception as exc: print('PA01 BLOCKED',str(exc),file=sys.stderr); return 2
    folder=REPORTS/uuid.uuid4().hex
    plan={'timestamp':now(),'corpus_id':args.corpus,'corpus_sha256':corpus['corpus_sha256'],'spec_sha256':corpus['spec_sha256'],'models':args.model,'architectures':list(d.ARCHITECTURES),'domains':corpus['domains'],'decision':DECISION,'ollama_url':args.ollama_url,'model_timeout':args.model_timeout,'provider':'MC OllamaProvider (fallback disabled)'}
    plan['plan_sha256']=digest(plan); write_json(folder/'run_plan.json',plan)
    print(f'PA01 FROZEN_RUN plan={plan["plan_sha256"]} report_dir={folder}',flush=True)
    return asyncio.run(run(args,corpus,folder,plan))

if __name__=='__main__': raise SystemExit(main())
