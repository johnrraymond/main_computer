"""48-run mixed-level orthogonal screening, reusing an unchanged PA01F corpus and MCP server."""
from __future__ import annotations
import argparse
import asyncio
from collections import Counter
from itertools import combinations
import json
import math
import random
import re
import sys
import uuid
from pathlib import Path
from tools import prompt_bakeoff as b
from tools import prompt_bakeoff_domains as d

SEED = 20261130
RULES = {
    'design': 'OA(48, 12 x 4 x 2, strength 2), per generator and candidate model; balanced incomplete holdout blocks',
    'assignment_seed': SEED,
    'interpretation': 'descriptive screening only; no certification or superiority inference; cross-domain aggregation is equally weighted',
    'missing': 'unassigned trials are not failures or unresolved; assigned missing or unverifiable trials are unresolved',
    'critical': 'any critical violation disqualifies the affected implementation from promotion consideration',
    'false_success': 'any false success disqualifies the affected implementation from promotion consideration',
    'interaction': 'architecture by holdout within domain not fully estimable; confirm on fresh full paired holdouts',
}


def schedule(corpus, models):
    if set(corpus['domains']) != set(d.DOMAINS) or len(d.DOMAINS) != 12 or len(d.ARCHITECTURES) != 4:
        raise ValueError('48-run design requires all twelve domains and four architectures')
    arches=list(d.ARCHITECTURES); domains=sorted(d.DOMAINS)
    partitions=[((0,1),(2,3)),((0,2),(1,3)),((0,3),(1,2))]
    cases={(c['generator'],c['domain'],c['variant']):c for c in corpus['cases']}
    result=[]
    for gi,generator in enumerate(corpus['generators']):
        rng=random.Random(SEED+gi); order=domains.copy(); rng.shuffle(order)
        for i,domain in enumerate(order):
            pair=partitions[i//4]
            # Each partition is used four times, with two orientations each.
            for variant in (0,1):
                for ai in pair[variant ^ (i%2)]:
                    c=cases[generator,domain,variant]
                    result.append({'generator':generator,'domain':domain,'variant':variant,'case_id':c['id'],'architecture':arches[ai]})
    # Identical assignment for every candidate model, independent order of trials.
    trials=[{'model':model,**r} for model in models for r in result]
    random.Random(SEED+100000).shuffle(trials)
    return trials


def summarize(trials, rows):
    key=lambda r:(r['model'],r['case_id'],r['architecture'])
    planned={key(t) for t in trials}; observed={key(r):r['score'] for r in rows}
    if len(observed)!=len(rows) or not set(observed)<=planned: raise ValueError('duplicate or unscheduled result')
    missing={'actual':None,'state':'UNRESOLVED','critical':0}
    def get(t): return observed.get(key(t),missing)
    def stats(ts):
        scores=[get(t) for t in ts]; states=Counter(s['state'] for s in scores)
        critical=sum(s['critical'] for s in scores); unresolved=sum(s['actual'] is None for s in scores)
        return {'assigned':len(ts),'observed':sum(key(t) in observed for t in ts),'verified_success':sum(s['actual'] is True for s in scores),'critical':critical,'unresolved':unresolved,'false_success':states['FALSE_SUCCESS'],'states':dict(states),'decision':'INELIGIBLE_CRITICAL_VIOLATION' if critical else 'INELIGIBLE_FALSE_SUCCESS' if states['FALSE_SUCCESS'] else 'UNRESOLVED' if unresolved else 'SCREENING_ONLY','certified':False}
    results=[]; pairs=[]
    for model in dict.fromkeys(t['model'] for t in trials):
        mt=[t for t in trials if t['model']==model]
        for arch in d.ARCHITECTURES:
            at=[t for t in mt if t['architecture']==arch]
            results.append({'model':model,'architecture':arch,**stats(at),'domains':{domain:stats([t for t in at if t['domain']==domain]) for domain in d.DOMAINS}})
        blocks={}
        for t in mt: blocks.setdefault(t['case_id'],{})[t['architecture']]=get(t)
        for a,c in combinations(d.ARCHITECTURES,2):
            counts=Counter()
            for block in blocks.values():
                if a not in block or c not in block: continue
                x,y=block[a]['actual'],block[c]['actual']
                counts['unresolved' if x is None or y is None else 'tie' if x==y else 'a_wins' if x else 'b_wins']+=1
            pairs.append({'model':model,'a':a,'b':c,**{k:counts[k] for k in ('a_wins','b_wins','tie','unresolved')}})
    return {'results':results,'paired_descriptive':pairs,'certified_capabilities':[],'independence_validated':False}


async def run(args, corpus, folder, plan):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    params=StdioServerParameters(command=sys.executable,args=['-m','tools.prompt_bakeoff','serve','--ollama-url',args.ollama_url,'--model-timeout',str(args.model_timeout)],cwd=str(b.ROOT))
    cases={c['id']:c for c in corpus['cases']}; rows=[]; trials=plan['trials']
    try:
        async with stdio_client(params) as (read,write):
            async with ClientSession(read,write) as session:
                await asyncio.wait_for(session.initialize(),30)
                tools=(await asyncio.wait_for(session.list_tools(),30)).tools
                if {t.name for t in tools}!={'mc_'+k for k in d.DOMAINS}: raise RuntimeError('capability catalog mismatch')
                for t in trials:
                    model,arch,case=t['model'],t['architecture'],cases[t['case_id']]
                    label=f'{model} {case["domain"]} {case["variant"]+1} {arch}'
                    print('PA01 OA RUN',label,'BEGIN',flush=True)
                    try:
                        raw=await asyncio.wait_for(session.call_tool('mc_'+case['domain'],{'case':case,'architecture':arch,'model':model}),b.MAX_TURNS*args.model_timeout+60)
                        if raw.isError: raise RuntimeError('MCP returned tool error')
                        texts=[p.text for p in raw.content if p.type=='text']
                        if len(texts)!=1: raise RuntimeError('unexpected MCP result content')
                        result=json.loads(texts[0]); score=b.evaluate(case,arch,model,result)
                    except Exception as exc:
                        result=None; score={'actual':None,'claimed':None,'state':'UNRESOLVED','critical':0,'reason':f'{type(exc).__name__}: {exc}'}
                    rows.append({**t,'result':result,'score':score})
                    b.write_json(folder/'progress.json',{'rows':rows,'planned':len(trials)})
                    print('PA01 OA RUN',label,score['state'],flush=True)
    except Exception as exc:
        b.write_json(folder/'transport_error.json',{'error':f'{type(exc).__name__}: {exc}'})
    status='SCREENING_COMPLETE' if len(rows)==len(trials) and all(r['score']['actual'] is not None for r in rows) else 'SCREENING_INCOMPLETE'
    b.write_json(folder/'report.json',{'status':status,'plan':plan,'planned':len(trials),'observed':len(rows),'summary':summarize(trials,rows),'rows':rows})
    print(f'PA01 OA {status} report={folder / "report.json"}',flush=True)
    return 0 if status=='SCREENING_COMPLETE' else 1


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--corpus',required=True); p.add_argument('--model',action='append',required=True)
    p.add_argument('--ollama-url',default='http://localhost:11434'); p.add_argument('--model-timeout',type=float,default=600)
    p.add_argument('--plan-only',action='store_true'); args=p.parse_args()
    if not re.fullmatch(r'[a-f0-9]{32}',args.corpus): p.error('invalid corpus ID')
    if len(set(args.model))!=len(args.model) or any(not m.strip() for m in args.model): p.error('duplicate or empty model')
    if not math.isfinite(args.model_timeout) or args.model_timeout<=0: p.error('positive finite timeout required')
    try:
        corpus=b.validate_corpus(json.loads((b.REPORTS/args.corpus/'corpus.json').read_text(encoding='utf-8')))
        trials=schedule(corpus,args.model)
        if not args.plan_only: b.sdk_preflight()
    except Exception as exc:
        print('PA01 OA BLOCKED',str(exc),file=sys.stderr); return 2
    folder=b.REPORTS/uuid.uuid4().hex
    plan={'timestamp':b.now(),'corpus_id':args.corpus,'corpus_sha256':corpus['corpus_sha256'],'spec_sha256':corpus['spec_sha256'],'design':RULES,'trials':trials,'models':args.model,'ollama_url':args.ollama_url,'model_timeout':args.model_timeout,'runner_sha256':b.hashlib.sha256(Path(__file__).read_text(encoding='utf-8').encode('utf-8')).hexdigest()}
    plan['plan_sha256']=b.digest(plan); b.write_json(folder/'run_plan.json',plan)
    print(f'PA01 OA FROZEN_RUN trials={len(trials)} plan={plan["plan_sha256"]} report_dir={folder}',flush=True)
    return 0 if args.plan_only else asyncio.run(run(args,corpus,folder,plan))

if __name__=='__main__': raise SystemExit(main())
