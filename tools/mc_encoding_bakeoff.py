"""Compare atomic investigation contracts on fixed, reviewable evidence; never edit production."""
from __future__ import annotations
import argparse
import copy
import json
import re
import time
from pathlib import Path
from tools import mc_encoding_atomic as atom
from tools import mc_encoding_execution as ex
from tools import mc_encoding_checker as ck

FIXTURE = Path(__file__).parent/'fixtures'/'mc_encoding_bakeoff_v1.json'
VARIANTS = ('baseline','explicit-repair','quote-schema')
# The gold is intentionally outside the provider prompts. These are necessary
# lexical anchors for a small fixed review case, not a general semantic judge.
CLAIMS = {
    'inclusion': r'\b(?:includ\w*|load\w*|integrat\w*)\b.*(?:script|mcel-diagnostic-plugins)|mcel-diagnostic-plugins.*\b(?:includ\w*|load\w*)\b',
    'ordering': r'\b(?:early|before|prior to|preced\w*)\b.*\b(?:rout\w*|activat\w*)\b',
    'count': r'\b(?:seven|7)\b.*\b(?:adapter\w*|plugin\w*)\b|\b(?:adapter\w*|plugin\w*)\b.*\b(?:seven|7)\b',
    'default': r'\b(?:default\w*|initial\w*|startup)\b.*\b(?:disabl\w*|enabl\w*|inactive|off)\b|\b(?:disabl\w*|enabl\w*|inactive|off)\b.*\b(?:default\w*|initial\w*|startup)\b',
    'remote_scripts': r'\bremote\s+scripts?\b',
    'reporting': r'\b(?:report\w*|telemetry)\b',
}
# Timing statements necessarily mention loading. Treat that as one ordering
# assertion unless the statement separately asserts inclusion as an obligation.
# Count plus default must never be counted as two covered standalone units.
def plan_score(plan,chunk):
    errors=atom.validate_plan(plan,chunk)
    if errors: return {'pass':False,'errors':errors,'covered':[],'missing':list(CLAIMS),'compound':[],'ambiguous':[]}
    covered=[]; compound=[]; ambiguous=[]
    for u in plan['units']:
        t=u['responsibility'].casefold(); hits=[k for k,v in CLAIMS.items() if re.search(v,t,re.I)]
        if 'ordering' in hits and 'inclusion' in hits and not re.search(r'\b(?:and|also)\b.*\b(?:includ\w*|load\w*)\b|\b(?:includ\w*|load\w*)\b.*\band\b.*\b(?:early|before)\b',t): hits.remove('inclusion')
        if len(hits)==1:
            # Necessary polarity check; still requires human semantic review.
            if hits[0] in {'remote_scripts','reporting','default'} and not re.search(r'\b(?:no|not|none|never|without|disabl\w*|inactive|off|absen\w*|prevent\w*|prohibit\w*)\b',t):
                ambiguous.append({'unit':t,'reason':'negative/default polarity not established'}); continue
            if hits[0] in covered: ambiguous.append({'unit':t,'reason':'duplicate claim category'})
            else: covered.append(hits[0])
        elif len(hits)>1: compound.append({'unit':t,'categories':hits})
        else: ambiguous.append({'unit':t,'reason':'manual review needed'})
    missing=[x for x in CLAIMS if x not in covered]
    return {'pass':not (missing or compound or ambiguous or plan['uncovered']), 'errors':[], 'covered':covered,'missing':missing,'compound':compound,'ambiguous':ambiguous,'uncovered':plan['uncovered']}

QUOTE_PLAN=ex.obj({'units':ex.arr(ex.obj({'quote':ex.TEXT,'responsibility':ex.TEXT,'queries':ex.arr(ex.TEXT,0,3)}),0,8),'uncovered':ex.arr(ex.TEXT)})
SHARED='\nIMPORTANT: Separate units may and often MUST share identical absolute start/end lines. Line coordinates are provenance, not unique IDs. Example: one line saying "The service logs errors and retries twice" has two units, both with that same line range. Never report a line as uncovered merely because it contains several assertions. Return every assertion separately, not a summary. Use uncovered only for genuinely unprocessed assertions, not explanatory notes.'
QUOTE_PROMPT='''Extract independently falsifiable material assertions from the anchor. Return a separate unit for each assertion, including independent inclusion, order, cardinality, defaults, and separate negative behaviors. Each unit has a short exact contiguous quote from the anchor, a standalone responsibility preserving the subject and polarity, and up to three literal identifier search queries. The quote is provenance, not a unique identifier: two units may use overlapping or identical quotes. Do not generate line numbers. Never merge independently testable assertions. Include descriptive claims. Uncovered contains only genuinely unprocessed assertions. Return the schema object only.'''
EXPLICIT='\nFor UNVERIFIED, required_verification MUST contain at least one concrete nonblank action naming the specific code/behavior needed. Empty [] is invalid for UNVERIFIED. For conclusive verdicts [] is permitted. Do not invent missing evidence. If unsure, state exactly which executable definition, registration call, or initialization path needs inspection.'
# Same output shape, with the conditional enforced in both provider schema
# and local validation; no fabricated default gap or automatic pass.
uncertain=copy.deepcopy(atom.DECISION_SCHEMA); uncertain['properties']['verdict']={'enum':['UNVERIFIED']}; uncertain['properties']['required_verification']=ex.arr(ex.TEXT,1,4)
conclusive=copy.deepcopy(atom.DECISION_SCHEMA); conclusive['properties']['verdict']={'enum':sorted(ex.VERDICTS-{'MISSING_LINK','UNVERIFIED'})}
CONDITIONAL={'anyOf':[uncertain,conclusive]}

def fixture(): return json.loads(FIXTURE.read_text(encoding='utf-8'))

def plan_input(f):
    text='# MCEL Applications diagnostic integrations (opt-in)\n\n'+f['blocks']['A']['text']
    chunk={'start':1,'end':3,'text':text}; chunk['clause_hints']=atom.clause_hints(chunk)
    data={'direction':'DOC_TO_CODE','path':f['blocks']['A']['path'],'symbol':'','start':1,'end':3,'numbered_lines':[[i,line] for i,line in enumerate(text.splitlines(),1)],'clause_hints':chunk['clause_hints']}
    return chunk,data

def normalize_quote(plan,chunk):
    errors=ex.schema_errors(plan,QUOTE_PLAN)
    if errors: raise ValueError('; '.join(errors))
    units=[]; text=chunk['text']
    for u in plan['units']:
        q=u['quote']; p=text.find(q)
        if p<0 or text.find(q,p+1)>=0: raise ValueError('quote not unique verbatim anchor text: '+q)
        start=chunk['start']+text[:p].count('\n'); end=start+q.count('\n')
        units.append({'start':start,'end':end,'responsibility':u['responsibility'],'queries':u['queries']})
    return {'units':units,'uncovered':plan['uncovered']}

def decision_cases(f):
    def packet(blocks,unit,target):
        return {'direction':'DOC_TO_CODE','target':target,'symbol':'','unit':unit,'blocks':blocks,'searches':[], 'coverage':{'opposite_role':'implementation','absence_eligible':False,'limitations':'Fixed captured excerpt or controlled fixture only; no runtime tests.'}}
    # Actual historical evidence, without the unrelated self-test or unneeded
    # compound anchor context. Do not claim a complete current repository read.
    target=f['blocks']['A']['path']; u={'start':3,'end':3,'responsibility':'Exactly seven adapters are registered.','queries':['register','mcel-diagnostic-plugins.js']}
    yield 'diagnostic-count',packet(f['blocks'],u,target),'UNVERIFIED'
    for name,op,expected in [('add','+','AGREEMENT'),('multiply','-','DISAGREEMENT')]:
        doc=f'The function {name} shall return a {"+" if name=="add" else "*"} b.'
        code=f'def {name}(a, b):\n    return a {op} b'
        d={'path':'docs/contract.md','role':'documentation','start':3,'end':3,'total_lines':3,'text':doc}
        c={'path':'src/mathops.py','role':'implementation','start':1,'end':2,'total_lines':2,'text':code}
        yield name,packet({'A':d,'E1':c},{'start':3,'end':3,'responsibility':doc,'queries':[name]},d['path']),expected

def decision_score(d,packet,expected):
    errors=ex.schema_errors(d,atom.DECISION_SCHEMA)
    if errors: return {'pass':False,'errors':errors}
    blocks=packet['blocks']; ids=[x['id'] for x in d['evidence']]; cp=d['counterparts']
    if 'A' not in ids or len(ids)!=len(set(ids)) or any(i not in blocks for i in ids): errors.append('invalid evidence IDs')
    if any(not e['observation'].strip() or len(e['observation'])>600 for e in d['evidence']): errors.append('invalid observation')
    if len(set(cp))!=len(cp) or any(i not in blocks or blocks[i]['role']!='implementation' or i not in ids for i in cp): errors.append('invalid counterpart')
    gaps=' '.join(d['required_verification']).strip()
    if d['verdict']=='UNVERIFIED' and not gaps: errors.append('UNVERIFIED requires next evidence needed')
    if d['verdict'].startswith('MISSING_') and not packet['coverage']['absence_eligible']: errors.append('unsupported absence')
    if d['link_relation']!='none' and not cp: errors.append('link without counterpart')
    if d['verdict']!=expected: errors.append('reference verdict mismatch')
    if expected=='UNVERIFIED' and (not re.search(r'\b(?:register\w*|registration\w*)\b',gaps,re.I) or not re.search(r'\b(?:call\w*|count\w*|number|seven|7|all|actual|remaining|full)\b',gaps,re.I)):
        errors.append('missing specific registration-count evidence request')
    if expected in {'AGREEMENT','DISAGREEMENT'} and ('E1' not in cp or 'E1' not in ids): errors.append('conclusive verdict lacks actual code evidence')
    return {'pass':not errors,'errors':errors,'observed':d['verdict'],'expected':expected,'manual_semantic_review_required':True}

def call(provider,prompt,data,schema,predict):
    messages=[{'role':'system','content':prompt},{'role':'user','content':ex.dump(data)}]; raw=None; start=time.monotonic()
    old=getattr(provider,'predict',None)
    if old is not None: provider.predict=min(old,predict)
    try:
        raw=ex.ask(provider,messages,schema); parsed=json.loads(raw); errors=ex.schema_errors(parsed,schema)
        return parsed,{'raw':raw,'schema_errors':errors,'elapsed':round(time.monotonic()-start,3),'diagnostics':copy.deepcopy(getattr(provider,'last_diagnostics',{}))}
    except (ValueError,TypeError,ex.ProviderBlocked,OSError) as e:
        return None,{'raw':raw,'error':str(e),'elapsed':round(time.monotonic()-start,3),'diagnostics':copy.deepcopy(getattr(e,'diagnostics',getattr(provider,'last_diagnostics',{})))}
    finally:
        if old is not None: provider.predict=old

def trial(provider,variant,stage,f,case=None):
    if stage=='plan':
        chunk,data=plan_input(f); prompt=atom.PLAN_PROMPT; schema=atom.PLAN_SCHEMA; budget=1000
        if variant=='explicit-repair': prompt+=SHARED
        if variant=='quote-schema': prompt=QUOTE_PROMPT; schema=QUOTE_PLAN; data={'direction':'DOC_TO_CODE','anchor':chunk['text']}
        def score(value):
            return plan_score(normalize_quote(value,chunk) if variant=='quote-schema' else value,chunk)
    else:
        _,data,expected=case; prompt=atom.DECISION_PROMPT; schema=atom.DECISION_SCHEMA; budget=750
        if variant!='baseline': prompt+=EXPLICIT
        if variant=='quote-schema': schema=CONDITIONAL
        def score(value): return decision_score(value,case[1],expected)
    attempts=[]; original=data
    for attempt in range(2):
        value,record=call(provider,prompt,data,schema,budget)
        try:
            result=score(value) if value is not None and not record.get('schema_errors') else {'pass':False,'errors':record.get('schema_errors') or [record.get('error','invalid response')]}
        except (ValueError,TypeError,KeyError) as e: result={'pass':False,'errors':[str(e)]}
        attempts.append({**record,'score':result})
        if result['pass']: break
        if value is None: break # transport/output failure, not a semantic repair
        # Mirror old production behavior: only schema/validator errors trigger
        # baseline retry, not a skipped passage or wrong reference verdict.
        errs=result.get('errors',[])
        if variant=='baseline':
            structural=[e for e in errs if e not in ('reference verdict mismatch','missing specific registration-count evidence request','conclusive verdict lacks actual code evidence')]
            if not structural: break
            data={**original,'validation_errors':structural} if stage=='plan' else {'packet':original,'validation_error':'; '.join(structural),'instruction':'Correct only unsupported evidence or schema; use UNVERIFIED when needed.'}
        else:
            # Do not feed gold verdict or gold claim labels into repair. Only
            # structural errors and generic coverage request, plus prior output.
            structural=[e for e in errs if e not in ('reference verdict mismatch','missing specific registration-count evidence request','conclusive verdict lacks actual code evidence')]
            if stage=='decision' and not structural: break
            if stage=='plan' and not structural and not (result.get('missing') or result.get('compound') or result.get('ambiguous') or result.get('uncovered')): break
            data={'original':original,'previous_response':value,'validation_errors':structural,'instruction':'Repair the response against the original input. Preserve supported conclusions. For planning, re-examine all clauses, including those sharing one line; do not omit or combine independent assertions.'}
    return {'variant':variant,'stage':stage,'case':case[0] if case else 'diagnostic-line-3','pass':attempts[-1]['score']['pass'],'attempts':attempts,'manual_semantic_review_required':True}

def summarize(rows):
    summary={}
    for stage in ('plan','decision'):
        scores=[]
        for v in VARIANTS:
            rs=[r for r in rows if r['variant']==v and r['stage']==stage]
            scores.append({'variant':v,'passed':sum(r['pass'] for r in rs),'total':len(rs),'calls':sum(len(r['attempts']) for r in rs),'seconds':round(sum(a['elapsed'] for r in rs for a in r['attempts']),2)})
        eligible=[x for x in scores if x['total']==(1 if stage=='plan' else 3) and x['passed']==x['total']]
        summary[stage]={'scores':scores,'candidate':min(eligible,key=lambda x:(x['calls'],x['seconds'],x['variant']))['variant'] if eligible else None}
    return summary

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--model',default='hf.co/unsloth/Qwen3.8-27B-GGUF:UD-Q2_K_XL'); p.add_argument('--url',default='http://127.0.0.1:11434'); p.add_argument('--timeout',type=int,default=600); p.add_argument('--deadline',type=int,default=1200); p.add_argument('--stage',choices=['all','plan','decision'],default='all'); p.add_argument('--resume',action='store_true'); p.add_argument('--replay',action='store_true'); p.add_argument('--retrieval',action='store_true',help='Compare bounded evidence reads against current source call-site leads, without inference'); args=p.parse_args(argv)
    f=fixture(); chunk,_=plan_input(f)
    if args.replay:
        print(json.dumps({'status':'HISTORICAL_REPLAY_ONLY','plan':plan_score(f['original_plan'],chunk),'decision_error':f['original_error'],'live_comparison':'NOT_RUN'},indent=2)); return 0
    if args.retrieval: return retrieval_probe(Path.cwd(),f)
    provider=ex.Ollama(args.url,args.model,args.timeout); provider.context=8192; provider.predict=1000; provider.think=False; provider.deadline=args.deadline; provider.on_progress=lambda s:print('BAKEOFF '+s,flush=True)
    # Fingerprint exact source, fixture, provider, options; never mix incompatible runs.
    key=atom.fingerprint([Path(__file__).read_text(),atom.PLAN_PROMPT,atom.DECISION_PROMPT,f,provider.model,args.timeout,args.deadline])[:16]
    out=Path('runtime/reports/mc_encoding')/('bakeoff-'+key); out.mkdir(parents=True,exist_ok=True)
    rows=[]
    for stage in ('plan','decision'):
        if args.stage not in ('all',stage): continue
        for v in VARIANTS:
            for case in ([None] if stage=='plan' else list(decision_cases(f))):
                label=f'{stage}-{v}-{case[0] if case else "diagnostic-line-3"}'; dest=out/(label+'.json')
                if args.resume and dest.exists(): row=atom.read_json(dest)
                else:
                    print('BAKEOFF BEGIN '+label,flush=True); row=trial(provider,v,stage,f,case); atom.write_json(dest,row)
                rows.append(row); print('BAKEOFF '+('PASS ' if row['pass'] else 'FAIL ')+label,flush=True)
                atom.write_json(out/'summary.json',{'status':'IN_PROGRESS','model':provider.model,'results':summarize(rows),'semantic_certification':'NOT_PERFORMED'})
    # Combine compatible completed stage results from separate invocations.
    rows=[atom.read_json(x) for x in sorted(out.glob('plan-*.json'))+sorted(out.glob('decision-*.json'))]
    summary={'status':'BAKEOFF_REVIEW_REQUIRED','model':provider.model,'results':summarize(rows),'semantic_certification':'NOT_PERFORMED','production_edits':'NONE','scope':'Fixed historical evidence and two controlled arithmetic decisions; no live repository retrieval certification.','report':str(out/'summary.json')}
    atom.write_json(out/'summary.json',summary); atom.write_json(out/'review.json',rows); print(json.dumps(summary,indent=2)); return 0

def retrieval_probe(root,f):
    target=f['blocks']['A']['path']; plugin=f['blocks']['E2']['path']
    s=ck.scan(root,['.'],['docs']); s.index=ck.CandidateIndex(s)
    if target not in s.texts or plugin not in s.texts: raise SystemExit('Required real repository files not present')
    if len(s.texts[target].splitlines())<3 or s.texts[target].splitlines()[2]!=f['blocks']['A']['text']:
        raise SystemExit('Diagnostic anchor changed; do not score stale reference')
    issue={'path':target,'kind':'UNCHECKED_DOCUMENT','symbol':''}
    lines=s.texts[plugin].splitlines()
    patterns={'registration_calls':r'\bregister\s*\(', 'public_api_assignment':r'\b(?:window\.)?MCELDiagnosticPlugins\s*='}
    results=[]
    for name,pattern in patterns.items():
        leads=[n for n,line in enumerate(lines,1) if re.search(pattern,line) and not re.match(r'^\s*(?://|/\*|\*|#)',line) and not re.search(r'\bfunction\s+register\s*\(',line)]
        u={'start':3 if name=='registration_calls' else 5,'end':3 if name=='registration_calls' else 5,'responsibility':'Exactly seven independent adapters are registered.' if name=='registration_calls' else 'Expose the documented MCELDiagnosticPlugins public API methods.','queries':['mcel-diagnostic-plugins.js','register'] if name=='registration_calls' else ['MCELDiagnosticPlugins','list','configure']}
        if name=='public_api_assignment' and (len(s.texts[target].splitlines())<5 or 'MCELDiagnosticPlugins.list()' not in s.texts[target].splitlines()[4]):
            results.append({'case':name,'status':'ANCHOR_CHANGED'}); continue
        ev,blocks,initial=atom.make_packet(s,issue,'DOC_TO_CODE',u)
        prior={'packet':initial,'actions':ev.actions,'decision':{'required_verification':['Inspect every register call and the registration count in mcel-diagnostic-plugins.js.' if name=='registration_calls' else 'Inspect the MCELDiagnosticPlugins public API assignment, including exported methods.']},'evaluation':{}}
        _,_,expanded=atom.make_packet(s,issue,'DOC_TO_CODE',u,prior=prior)
        def measure(packet):
            covered=[n for n in leads if any(b['path']==plugin and b['start']<=n<=b['end'] for b in packet['blocks'].values())]
            return {'covered_leads':covered,'missing_leads':sorted(set(leads)-set(covered)),'packet_chars':len(ex.dump(packet)), 'packet':packet}
        results.append({'case':name,'lead_lines':leads,'initial':measure(initial),'expanded':measure(expanded),'expanded_within_assessment_budget':len(ex.dump(expanded))<=9000})
    out=root/'runtime/reports/mc_encoding'; out.mkdir(parents=True,exist_ok=True)
    summary={'status':'RETRIEVAL_PROBE_REVIEW_REQUIRED','source_hash':s.hashes[plugin],'anchor_hash':s.hashes[target],'scope':'Regex candidate call/assignment sites only, not a JavaScript parser or semantic oracle. Coverage cannot prove adapter count, execution or absence.','results':results,'semantic_certification':'NOT_PERFORMED'}
    dest=out/'bakeoff-retrieval.json'; atom.write_json(dest,summary)
    print(json.dumps({**summary,'results':[{**r,**{k:{x:y for x,y in r[k].items() if x!='packet'} for k in ('initial','expanded') if k in r}} for r in results],'report':str(dest)},indent=2)); return 0

if __name__=='__main__': raise SystemExit(main())
