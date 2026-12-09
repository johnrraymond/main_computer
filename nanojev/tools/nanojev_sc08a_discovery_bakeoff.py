"""SC08A: live dictionary-seeded executable invention and solution-discovery bakeoff."""
from __future__ import annotations
import argparse, hashlib, json, os, random, re, subprocess, sys, time, traceback
from pathlib import Path
from urllib.request import Request, urlopen
from tools.sc08.experiment import Component, trial, canonical, digest
from tools.sc08.vm import Program
from tools.sc08 import fixture

ROOT=Path(__file__).resolve().parents[2]
LAB=ROOT/'game_projects/webgl-demo/tools/gameplay-prototype/campaign/galaxy/laboratory'
DATA=Path(__file__).parent/'sc08'
LAB_SHA='8394a8db1bc76c2fac4a9b2bbdc0fd140f96d1cbe0b391a012545ee52881c741'
METHODS=['random','beam','beam_wide','beam_expanded','best_first','synth','repair','transfer','code_only']
LANG='''Bounded Python subset, not CPython: top-level plain def functions only; int (signed 63-bit), bool, None, strings, lists, dicts with string keys. Positional calls; assignment (including list/dict indexing), if/elif/else, for, while, break, continue, return, arithmetic + - * // %, bitwise & | ^ << >>, comparisons, boolean expressions, indexing/slicing. No import, attributes, methods, exceptions, comprehensions, floats, recursion beyond 16, lambda, globals or external IO. Use list concatenation instead of append, range, len, sum, min, max, abs, sorted, reversed, enumerate, zip, all, any, int, bool, list, str, divmod. Assignment copies values; don't rely on aliasing or mutating caller args. Explicitly return new state. Max list 2048, max actions 64, max source 24000 chars. All states must be JSON serializable. Model output is JSON only, code in one string with escaped newlines.'''
INVENT='''Invent ONE unfamiliar executable alien industrial/strategic technology for a space strategy game from the random concept bucket. The words are inspiration, not required labels. Invent a coherent causal system whose behavior is useful to a civilization if mastered. Open architecture: do not select from a fixed mechanic library. Prefer a scalable problem for which understanding an invariant, relationship, composition or abstraction can reduce work, but do not deliberately hide useful feedback, obfuscate, use passwords, force arbitrary actions, plant a secret answer or artificially disable search. A player/search sees the complete state, legal actions, transition, score and goal. Size n controls complexity (6 through 24; support n=4..32). A solvable instance must fit <= min(64,2*n+8) sequential actions. initial(seed,n) deterministic seeded integer state; actions(s) returns unique legal JSON values (<=64), step(s,a) returns next state, goal(s) returns bool, score(s) integer meaningful progress estimate (higher is better). No solver, no reference answers, no privileged oracle. Return JSON with name, specification (including exact causal laws, success condition and scaling), strategicValue (why mastering it matters), source (all five functions).'''
REVIEW='''You are an independent examiner, not the inventor or competitor. Review the provided source/spec for consistency, actual strategic relevance, a meaningful score, nontrivial goal and plausible solvability across sizes. Do not generate or disclose solutions. Write an independent verify(start,end) -> bool in the bounded subset, deriving success from the stated mechanics, not calling goal or trusting success flags, and checking relevant static properties against start. Return JSON with accept (boolean), reason (specific), verifier (code). Reject artificial search handicaps, unsound goal, missing causal law or unscalable mechanics. This review is fallible and will be tested by actual execution.'''
SOLVE='''Discover a general algorithm for the provided novel component. Do not return a plan for a single seed. Produce executable solve(s,limit) -> list of legal actions starting from the provided initial state. It may reason directly from the causal structure or use metered legal(s), transition(s,a), value(s), won(s); no other external functions. The same transition budget and wall limit apply. Avoid special casing sample seeds, labels or outcomes. The supplied sample is discovery only; unseen seeds and sizes will be tested. Never access examiner code, hidden answers, other solvers or host state. Return JSON with source (solve and any helpers), abstraction (general reusable principle, no sample answer).'''

class Store:
    def __init__(self,path):self.path=path;path.mkdir(parents=True,exist_ok=True)
    def write(self,name,v):
        p=self.path/name;p.parent.mkdir(parents=True,exist_ok=True);tmp=p.with_suffix(p.suffix+'.tmp');tmp.write_text(json.dumps(v,indent=2,ensure_ascii=False),encoding='utf-8');tmp.replace(p)
    def read(self,name):return json.loads((self.path/name).read_text(encoding='utf-8'))
    def exists(self,name):return (self.path/name).exists()
    def cached(self,name,fn):
        if self.exists(name):return self.read(name)
        result=fn();self.write(name,result);return result

class Model:
    def __init__(self,url,model,store,timeout):self.url=url.rstrip('/');self.model=model;self.store=store;self.timeout=timeout
    def tags(self):
        with urlopen(self.url+'/api/tags',timeout=15) as r:return json.load(r)['models']
    def pin(self):
        for m in self.tags():
            if self.model in (m.get('name'),m.get('model')) and m.get('digest'):return m['digest']
        raise RuntimeError(f'MODEL_NOT_FOUND {self.model}; endpoint={self.url}')
    def generate(self,key,system,payload):
        # Store prompts and responses; no chat history across roles or components.
        def call():
            body={'model':self.model,'stream':False,'format':'json','messages':[{'role':'system','content':LANG+'\n'+system},{'role':'user','content':json.dumps(payload,ensure_ascii=False)}],'options':{'temperature':0.65 if key.endswith('invent') else 0.2,'seed':int(digest(key)[:7],16),'num_ctx':16384,'num_predict':5000}}
            self.store.write(key+'.request.json',body)
            started=time.monotonic();err=None
            for attempt in range(2):
                try:
                    with urlopen(Request(self.url+'/api/chat',data=json.dumps(body).encode(),headers={'Content-Type':'application/json'}),timeout=self.timeout) as response:raw=json.load(response)
                    self.store.write(key+f'.raw-{attempt}.json',raw)
                    content=raw['message']['content'];value=json.loads(content)
                    if type(value)!=dict:raise ValueError('expected JSON object')
                    return {'status':'OK','value':value,'seconds':time.monotonic()-started,'evalCount':raw.get('eval_count'),'promptEvalCount':raw.get('prompt_eval_count')}
                except Exception as e:
                    err=f'{type(e).__name__}: {e}';print('SC08A MODEL_ATTEMPT_FAIL',key,attempt,err,flush=True)
            return {'status':'ERROR','error':err,'seconds':time.monotonic()-started}
        return self.store.cached(key+'.response.json',call)

def checked(r,fields):
    if r['status']!='OK':raise ValueError('model failure: '+r.get('error','unknown'))
    v=r['value']
    for k,t in fields.items():
        if type(v.get(k))!=t or t is str and not v[k].strip():raise ValueError('missing/invalid model field '+k)
    return v

def host_check(seed):
    p=subprocess.run(['node',str(LAB/'foundry/host_bridge.js')],input=json.dumps({'seeds':[seed]}),capture_output=True,text=True,encoding='utf-8',timeout=30)
    if p.returncode:raise RuntimeError(f'HOST_BRIDGE expected exit=0 observed={p.returncode}\nstdout={p.stdout}\nstderr={p.stderr}')
    return json.loads(p.stdout)[0]

def aggregate(rows):
    out={}
    for r in rows:
        g=out.setdefault(r['method'],{'trials':0,'successes':0,'oracleCalls':0,'vmInstructions':0,'oracleVmInstructions':0,'seconds':0,'replaySeconds':0,'missingPrograms':0,'bySize':{}});g['trials']+=1;g['successes']+=int(r['success']);g['oracleCalls']+=r['oracleCalls'];g['vmInstructions']+=r['vmInstructions'];g['oracleVmInstructions']+=r.get('oracleVmInstructions',0);g['seconds']+=r['seconds'];g['replaySeconds']+=r.get('replaySeconds',0);g['missingPrograms']+=int(r.get('missingProgram',False));z=g['bySize'].setdefault(str(r['size']),{'trials':0,'successes':0});z['trials']+=1;z['successes']+=int(r['success'])
    for g in out.values():g['successRate']=g['successes']/g['trials']
    return out

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--model',default=os.environ.get('SC08_MODEL','gemma4:26b-a4b-it-q4_K_M'));p.add_argument('--examiner-model',default=None);p.add_argument('--ollama',default=os.environ.get('OLLAMA_HOST','http://127.0.0.1:11434'));p.add_argument('--dictionary',type=Path,default=DATA/'dictionary.txt');p.add_argument('--seed',type=int,default=8052026);p.add_argument('--full',action='store_true');p.add_argument('--fixture-only',action='store_true');p.add_argument('--resume',type=Path);p.add_argument('--budget',type=int,default=768);p.add_argument('--seconds',type=int,default=15);p.add_argument('--model-timeout',type=int,default=600);p.add_argument('--buckets',type=int);p.add_argument('--inventions',type=int);a=p.parse_args()
    if not a.ollama.startswith(('http://','https://')):a.ollama='http://'+a.ollama
    if not 100<=a.budget<=100000 or not 1<=a.seconds<=120:p.error('invalid solver budget or seconds')
    if a.resume and not a.resume.is_dir():p.error('resume directory missing')
    path=a.resume.resolve() if a.resume else ROOT/'runtime/reports/space-captain-sc08a'/f'{time.strftime("%Y%m%dT%H%M%SZ",time.gmtime())}-{os.getpid()}'
    store=Store(path);print('SC08A REPORT',path/'report.json',flush=True)
    report={'schema':'sc08a.discovery.v1','status':'RUNNING','qualification':'FIXTURE_ONLY' if a.fixture_only else 'LIVE_GENERATED_COMPONENT_PILOT','components':[]};admitted=not bool(a.resume)
    if admitted:store.write('report.json',report)
    try:
        if hashlib.sha256((LAB/'lab.js').read_bytes()).hexdigest()!=LAB_SHA:raise RuntimeError('SC07AB LAB SOURCE DRIFT; expected '+LAB_SHA)
        smoke=subprocess.run(['node',str(LAB/'smoke.js')],capture_output=True,text=True,encoding='utf-8',timeout=90);(path/'retained-smoke.log').write_text(smoke.stdout+'\n'+smoke.stderr,encoding='utf-8');print(smoke.stdout,flush=True)
        if smoke.returncode:raise RuntimeError(f'SC07AB smoke exit={smoke.returncode}\n{smoke.stdout}\n{smoke.stderr}')
        words=sorted(set(w.strip().lower() for w in a.dictionary.read_text(encoding='utf-8').splitlines() if re.fullmatch('[a-zA-Z]{3,24}',w.strip())))
        if len(words)<24:raise ValueError('dictionary must have >=24 unique alphabetic words')
        bucket_count=a.buckets if a.buckets is not None else (1 if a.fixture_only else 32 if a.full else 4)
        inventions=a.inventions if a.inventions is not None else (3 if a.full else 1)
        if not 1<=bucket_count<=64 or not 1<=inventions<=4:p.error('bucket/invention count out of bounds')
        model=Model(a.ollama,a.model,store,a.model_timeout);examiner=Model(a.ollama,a.examiner_model or a.model,store,a.model_timeout)
        pins={} if a.fixture_only else {'inventor_solver':model.pin(),'examiner':examiner.pin()}
        rng=random.Random(a.seed);buckets=[rng.sample(words,[3,6,12,24][i%4]) for i in range(bucket_count)]
        # Independent seed domains. Neither holdout seeds nor solutions are sent to models.
        discovery=[(rng.randrange(1000,999999),6),(rng.randrange(1000,999999),8)]
        holdout=[(rng.randrange(1000000,2000000000),n) for n in ([6,12,18,24] if a.full else [8,16,24]) for _ in range(4 if a.full else 2)]
        sources={str(f.relative_to(ROOT)):hashlib.sha256(f.read_bytes()).hexdigest() for f in [Path(__file__),DATA/'experiment.py',DATA/'vm.py',DATA/'fixture.py',LAB/'foundry/host_bridge.js']}
        config={'seed':a.seed,'dictionaryHash':digest(words),'dictionaryCount':len(words),'buckets':buckets,'inventions':inventions,'discovery':discovery,'holdout':holdout,'budget':a.budget,'seconds':a.seconds,'fixture':a.fixture_only,'full':a.full,'model':a.model,'examiner':a.examiner_model or a.model,'modelPins':pins,'sources':sources,'labSha':LAB_SHA,'methods':METHODS}
        sig=digest(config)
        if store.exists('config.json'):
            if store.read('config.json')['signature']!=sig:raise RuntimeError('RESUME_CONFIG_OR_SOURCE_DRIFT')
        else:store.write('config.json',{'signature':sig,'config':config})
        admitted=True;report.update({'config':config,'signature':sig});archive=[]
        def run_trial(c,cid,phase,mode,seed,n,source=None):
            name=f'{cid}/{phase}-{mode}-{seed}-{n}.json';budget=a.budget*(4 if mode=='beam_expanded' else 1);horizon=min(64,2*n+8)
            def execute():
                if mode in METHODS[5:] and source is None:
                    row={'method':mode,'seed':seed,'size':n,'budget':budget,'success':False,'reason':'no accepted solver program','replay':'not executed','error':'SOLVER_PROGRAM_UNAVAILABLE','oracleCalls':0,'oracleBreakdown':{},'vmInstructions':0,'oracleVmInstructions':0,'replaySeconds':0,'seconds':0,'plan':[],'finalHash':None,'missingProgram':True}
                    print('SC08A TRIAL',cid,phase,mode,'seed',seed,'n',n,'SOLVER_PROGRAM_UNAVAILABLE',flush=True);return row
                row=trial(c,mode,seed,n,budget,horizon,source,a.seconds*(2 if mode=='beam_expanded' else 1));print('SC08A TRIAL',cid,phase,mode,'seed',seed,'n',n,'success',row['success'],'calls',row['oracleCalls'],'seconds',row['seconds'],'detail',row['error'] or row['reason']+'; '+row['replay'],flush=True);return row
            return store.cached(name,execute)
        for bi,bucket in enumerate(buckets):
            for ii in range(inventions):
                cid=f'component-{bi:03d}-{ii:02d}';entry={'id':cid,'bucket':bucket,'status':'PENDING','discovery':[],'holdout':[],'modelErrors':[]};report['components'].append(entry)
                print('SC08A COMPONENT',cid,bucket,flush=True)
                try:
                    if a.fixture_only:
                        invention={'name':'Fixture triangular parity controller','specification':'Calibrated binary linear equations; assign bits to satisfy all equations.','strategicValue':'Fixture authorization to expand industry','source':fixture.COMPONENT};review={'accept':True,'reason':'Hand-authored independent fixture verifier','verifier':fixture.VERIFIER}
                    else:
                        invention=checked(model.generate(cid+'/invent',INVENT,{'bucket':bucket,'inventionIndex':ii}),{'name':str,'specification':str,'strategicValue':str,'source':str})
                        Program(invention['source'],{'initial':2,'actions':1,'step':2,'goal':1,'score':1})
                        review=checked(examiner.generate(cid+'/review',REVIEW,invention),{'accept':bool,'reason':str})
                        if review['accept'] and (type(review.get('verifier'))!=str or not review['verifier'].strip()):raise ValueError('accepted review missing verifier')
                    entry.update({'name':invention['name'],'specification':invention['specification'],'strategicValue':invention['strategicValue'],'sourceHash':digest(invention['source']),'review':review['reason']});store.write(cid+'/component.json',invention);store.write(cid+'/examiner.json',review)
                    if not review['accept']:entry['status']='REVIEW_REJECTED';continue
                    c=Component(invention['source'],review['verifier']);entry['audit']=store.cached(cid+'/audit.json',lambda:c.audit([s for s,_ in discovery],[6,12,24]));print('SC08A AUDIT',cid,entry['audit'],flush=True)
                    source_by={};abstractions={};model_costs={};sample=c.initial(*discovery[0]);payload={'component':invention,'bucket':bucket,'sampleInitial':sample,'oracleBudget':a.budget}
                    def synth(mode,extra,base):
                        try:
                            if a.fixture_only:v={'source':fixture.SOLVER,'abstraction':'Fixture: back-substitution on an upper triangular binary system.'}
                            else:
                                response=model.generate(cid+'/'+mode,SOLVE,{**base,**extra});model_costs[mode]={k:response.get(k) for k in ('seconds','evalCount','promptEvalCount','status')};v=checked(response,{'source':str,'abstraction':str})
                            Program(v['source'],{'solve':2});source_by[mode]=v['source'];abstractions[mode]=v['abstraction'];store.write(cid+'/'+mode+'.program.json',v)
                        except Exception as e:entry['modelErrors'].append({'method':mode,'error':str(e)});print('SC08A SOLVER_REJECTED',cid,mode,str(e),flush=True)
                    synth('synth',{},payload)
                    for seed,n in discovery:
                        for mode in ['random','beam','beam_wide','beam_expanded','best_first','broad_small','synth']:
                            entry['discovery'].append(run_trial(c,cid,'discovery',mode,seed,n,source_by.get(mode)))
                    feedback=[{k:r[k] for k in ('seed','size','success','replay','error','reason','oracleCalls')} for r in entry['discovery'] if r['method']=='synth']
                    synth('repair',{'previousSource':source_by.get('synth',''),'discoveryFeedback':feedback},payload)
                    synth('transfer',{'priorAbstractions':archive[-12:]},payload)
                    synth('code_only',{}, {'source':invention['source'],'sampleInitial':sample,'oracleBudget':a.budget})
                    entry['transferPriorCount']=len(archive[-12:]);entry['modelSynthesisCost']=model_costs;entry['solverHashes']={k:digest(v) for k,v in source_by.items()}
                    for seed,n in discovery:
                        for mode in ('repair','transfer','code_only'):
                            entry['discovery'].append(run_trial(c,cid,'discovery',mode,seed,n,source_by.get(mode)))
                    # Transfer from discovery only; never use holdout success or failure to select abstractions.
                    for mode in ('synth','repair','transfer','code_only'):
                        if mode in abstractions and any(r['method']==mode and r['success'] for r in entry['discovery']):archive.append({'component':cid,'abstraction':abstractions[mode]})
                    # Freeze all generated programs BEFORE any holdout evaluation.
                    store.write(cid+'/frozen.json',{'sourceHash':entry['sourceHash'],'solverHashes':entry['solverHashes']})
                    for seed,n in holdout:
                        for mode in METHODS:
                            entry['holdout'].append(run_trial(c,cid,'holdout',mode,seed,n,source_by.get(mode)))
                    entry['discoverySummary']=aggregate(entry['discovery']);entry['holdoutSummary']=aggregate(entry['holdout'])
                    rows=entry['discovery']+entry['holdout'];disagreements=[r for r in rows if r['error'] and 'VERIFIER_DISAGREEMENT' in r['error']]
                    if disagreements:entry['status']='VERIFIER_DISAGREEMENT';entry['disagreementExamples']=disagreements[:3];continue
                    verified=[r for r in entry['holdout'] if r['success']];entry['status']='VIABLE_HOLDOUT' if verified else 'UNRESOLVED_NO_HOLDOUT_SOLUTION'
                    if verified:
                        entry['gameConsequence']=store.cached(cid+'/host.json',lambda:host_check(verified[0]['seed']))
                    largest=max(n for _,n in holdout);paired=[]
                    for seed,n in holdout:
                        if n!=largest:continue
                        rs={r['method']:r for r in entry['holdout'] if r['seed']==seed and r['size']==n};controls=[rs.get(k) for k in METHODS[:5]];competitors=[rs[k] for k in METHODS[5:] if k in rs and rs[k]['success']]
                        if all(r is not None and not r['success'] and not r['error'] for r in controls) and competitors:paired.append({'seed':seed,'size':n,'successfulMethods':[r['method'] for r in competitors]})
                    entry['searchGapPairs']=paired;entry['consistentGapMethods']=sorted(set.intersection(*(set(x['successfulMethods']) for x in paired))) if paired and len(paired)==sum(n==largest for _,n in holdout) else [];entry['candidateSearchGap']=bool(entry['consistentGapMethods'])
                    print('SC08A RESULT',cid,entry['status'],'holdout',json.dumps(entry['holdoutSummary'],separators=(',',':')),'gapPairs',paired,flush=True)
                except Exception as e:
                    entry['status']='REJECTED_OR_ERROR';entry['error']=f'{type(e).__name__}: {e}';entry['traceback']=traceback.format_exc();print('SC08A COMPONENT_FAIL',cid,entry['error'],entry['traceback'],flush=True)
                finally:store.write('report.json',report)
        if not a.fixture_only and pins!={'inventor_solver':model.pin(),'examiner':examiner.pin()}:raise RuntimeError('MODEL_DIGEST_CHANGED_DURING_RUN')
        report['summary']={'candidateAttempts':len(report['components']),'generated':sum('sourceHash' in c for c in report['components']),'statuses':{},'verifiedHoldoutComponents':sum(c['status']=='VIABLE_HOLDOUT' for c in report['components']),'candidateSearchGaps':sum(c.get('candidateSearchGap',False) for c in report['components']),'allHoldout':aggregate([r for c in report['components'] for r in c['holdout']]),'modelErrors':sum(len(c['modelErrors']) for c in report['components'])}
        for c in report['components']:s=c['status'];report['summary']['statuses'][s]=report['summary']['statuses'].get(s,0)+1
        report['summary']['researchOutcome']='CANDIDATE_GAP_FOUND' if report['summary']['candidateSearchGaps'] else 'VIABLE_WITHOUT_CONFIRMED_GAP' if report['summary']['verifiedHoldoutComponents'] else 'NO_VIABLE_COMPONENT_DISCOVERED';report['status']='COMPLETE';store.write('report.json',report);print('SC08A COMPLETE',json.dumps(report['summary'],separators=(',',':')),'REPORT',path/'report.json',flush=True);return 0
    except Exception:
        report['status']='FAIL';report['traceback']=traceback.format_exc();failure_name='report.json' if admitted else 'resume-failure.json';store.write(failure_name,report);print(report['traceback'],file=sys.stderr,flush=True);print('SC08A FAIL REPORT',path/failure_name,flush=True);return 1
if __name__=='__main__':
    # Default entrypoint is intentionally resource-light. The former live
    # generative batch is retained only behind an explicit opt-in.
    if '--legacy-live' in sys.argv[1:]:
        sys.argv.remove('--legacy-live');raise SystemExit(main())
    if '--fixture-only' in sys.argv[1:]:raise SystemExit(main())
    from tools.nanojev_sc08a_curated_smoke import main as curated_main
    raise SystemExit(curated_main())
