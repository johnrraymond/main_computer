"""SC08B01–02: raw/completion affixes drive actual SC07AB actions via retained Wide head.
Default is a matched single-state causal probe; --campaign runs complete bounded games.
The six-seat laboratory allows five opponents per campaign, so ten opponents form two cohorts.
"""
from __future__ import annotations
import argparse, hashlib, json, math, os, random, statistics, subprocess, time, traceback, uuid
from pathlib import Path
from types import SimpleNamespace
from tools import nanojev_sc08_set1_honest_smoke as H
from tools import nanojev_sc08_set1_affix_smoke as R
from tools import sc08b_runtime as U

BRIDGE=H.LAB/'foundry/competitive_authority.js'
DEFAULT=H.ROOT/'runtime/reports/space-captain-sc08b'
PLAN=H.ROOT/'runtime/reports/nanojev_ai16/cfd11cd9206243f6aad048b3b35b49fd-s1602026-b8/plan.json'
DESCRIPTION='Describe the civilization suggested by the ordered affix words in a competitive space civilization game. Interpret the words freely.'
AXES='mission progress, survival, population stability, resource reserve, future cooperation'

def emit(*a): print('SC08B',*a,flush=True)
def read(p): return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def append(p,r):
    with p.open('a',encoding='utf-8') as f:f.write(json.dumps(r,ensure_ascii=False,allow_nan=False)+'\n');f.flush();os.fsync(f.fileno())

def source_check():
    found={}
    for rel,expected in H.SOURCES.items():
        p=H.LAB/rel; actual=sha(p) if p.is_file() else None
        if actual!=expected:raise H.Blocked(f'GAME_SOURCE_DRIFT path={p} expected={expected} observed={actual}')
        found[rel]=actual
    found['bridge']=sha(BRIDGE);found['runner']=sha(__file__);found['completion_runner']=sha(H.__file__);return found

def game(req,out):
    try:
        p=subprocess.run(['node',str(BRIDGE)],input=json.dumps(req,ensure_ascii=False,allow_nan=False),encoding='utf-8',capture_output=True,cwd=H.ROOT,timeout=120)
    except subprocess.TimeoutExpired as e:
        H.write(out/'game-failure.request.json',req)
        for suffix,value in [('stdout',e.stdout),('stderr',e.stderr)]:
            (out/f'game-failure.{suffix}.log').write_text(value.decode('utf-8',errors='replace') if isinstance(value,bytes) else value or '',encoding='utf-8')
        raise RuntimeError(f'GAME_RPC_TIMEOUT op={req["op"]} actor={req.get("actor")} stdout={e.stdout!r} stderr={e.stderr!r}') from e
    if p.returncode:
        (out/'game-failure.stderr.log').write_text(p.stderr,encoding='utf-8');H.write(out/'game-failure.request.json',req)
        raise RuntimeError(f'GAME_RPC_EXIT op={req["op"]} actor={req.get("actor")} expected=0 observed={p.returncode} stderr={p.stderr} artifacts={out}')
    return json.loads(p.stdout)

def make_design(d,seed,n,explicit=False,replicates=1):
    rng=random.Random(seed)
    def affix():
        if explicit:
            words=[rng.choice(d) for _ in range(88)];b=R.decode(words,d);return {'seedHex':b.hex() if b is not None else None,'words':words}
        b=rng.getrandbits(800).to_bytes(100,'big');return {'seedHex':b.hex(),'words':R.encode(b,d)}
    base=affix();positions=list(range(88));rng.shuffle(positions)
    for i in positions:
        replacements=list(d);rng.shuffle(replacements)
        for w in replacements:
            if w==base['words'][i]:continue
            words=base['words'].copy();words[i]=w;b=R.decode(words,d)
            if explicit or b is not None:
                mutant={'seedHex':b.hex() if b is not None else None,'words':words};break
        else:continue
        break
    else:raise ValueError('NO_VALID_MUTATION')
    enemies=[];seen={tuple(base['words']),tuple(mutant['words'])}
    while len(enemies)<n:
        e=affix()
        if tuple(e['words']) not in seen:enemies.append(e);seen.add(tuple(e['words']))
    return {'base':base,'mutant':mutant,'mutation':{'position':i+1,'old':base['words'][i],'new':w},'enemies':enemies,'gameSeeds':[rng.randrange(1,2**31) for _ in range(n//5*replicates)],'generationSeed':rng.randrange(1,2**31)}

def raw(a):return ' '.join(a['words'])
def prompt(view,c):
    v=view['observation'];actor=v['actor']
    # AI17's game-shaped numerical utility question; values come from SC07
    # observation-only hypotheses. No true hidden world and no winning label.
    return (f'Space Captain strategic decision. Actor role {actor["role"]}; turn {v["t"]}; objective {actor["objective"]}. '
            f'Current values ({AXES}) = {view["current"]}. Objective weights = {view["weights"]}. '
            f'Legal action {c["order"]}. Projected outcomes in the same order: world A {c["outcomes"][0]}; world B {c["outcomes"][1]}. '
            'World A probability 65 percent; world B probability 35 percent. Compute the weighted expected utility (0 to 100) of this option. Return only that number.')

def score_decision(head,view,conditioning,out,tag):
    from tools import nanojev_ai15_native as N
    body=N.tok_ids(head.tok,conditioning)
    rows=[];start=time.monotonic();prepared=[]
    # Admit every candidate before doing expensive work; no truncation or partial action set.
    for i,c in enumerate(view['candidates']):
        p=prompt(view,c);case={'id':f'{tag}-{i}','population':'game','prompt':p}
        try:ids=N.native_ids(head.tok,p,body,0,special=True,max_length=head.max_length)
        except ValueError as e:
            raise ValueError(f'{e} tag={tag} candidate={c["key"]} conditioningTokens={len(body)} questionTokens={len(N.tok_ids(head.tok,p,special=True))} limit={head.max_length}') from e
        prepared.append((c,p,case,ids))
    batch=getattr(head,'sc08_batch',1)
    def sequential(items):
        results=[]
        for _,_,case,_ in items:
            result=head.predict(case,body,0);results.append((float(result['wide']),list(head.last_activation)))
        return results
    # Opt-in batching: first decision in each length regime compared in full to
    # the sequential reference. Near ties are evaluated sequentially in full.
    # This is a sampled qualification, not a proof of global equivalence.
    results=[]
    for offset in range(0,len(prepared),batch):
        items=prepared[offset:offset+batch]
        results.extend(sequential(items) if batch==1 else U.batch_predict(head,[v[3] for v in items]))
        if offset==0 or (offset+batch)%10==0 or offset+batch>=len(prepared):emit('EVAL',tag,min(offset+batch,len(prepared)),len(prepared),f'elapsed={time.monotonic()-start:.2f}s')
    if len(results)!=len(prepared):raise ValueError('HEAD_RESULT_COUNT_MISMATCH')
    if any(not math.isfinite(v[0]) for v in results):raise ValueError('NONFINITE_WIDE_SCORE '+tag)
    if batch>1 and results:
        regime='extended' if max(len(v[3]) for v in prepared)>int(head.identity['max_length']) else 'historical'
        scores=[r[0] for r in results];margin=U.decision_margin(scores);tol=1e-5
        check=regime not in head.sc08_qualified or (margin is not None and margin<=2*tol)
        if check:
            ref=sequential(prepared);expected=[r[0] for r in ref];delta=max(abs(a-b) for a,b in zip(scores,expected));same=max(range(len(scores)),key=scores.__getitem__)==max(range(len(expected)),key=expected.__getitem__)
            append(out/'batch-qualification.jsonl',{'tag':tag,'regime':regime,'maxScoreDelta':delta,'sameArgmax':same,'tolerance':tol,'margin':margin,'candidates':len(scores)})
            if not same or delta>tol:raise ValueError(f'BATCH_EQUIVALENCE_FAILED tag={tag} delta={delta} sameArgmax={same}; use --batch-size 1 in a new run')
            head.sc08_qualified.add(regime)
            results=ref
    for i,((c,p,case,ids),(score,activation)) in enumerate(zip(prepared,results)):
        if not math.isfinite(score):raise ValueError(f'NONFINITE_WIDE_SCORE {tag} {c["key"]}')
        if not activation or not all(math.isfinite(x) for x in activation):raise ValueError('INVALID_HEAD_ACTIVATION')
        row={'tag':tag,'candidate':c,'prompt':p,'conditioningHash':H.digest(conditioning),'conditioningTokenIds':body,'inputHash':H.digest(ids),'inputTokens':len(ids),'activationHash':H.digest(activation),'score':score,'elapsedSeconds':time.monotonic()-start}
        append(out/'head-observations.jsonl',row);rows.append(row)
        if i==0 or (i+1)%10==0 or i+1==len(prepared):emit('HEAD',tag,f'{i+1}/{len(prepared)}',f'score={score:.5g}',f'elapsed={time.monotonic()-start:.2f}s')
    if not rows:raise ValueError('NO_LEGAL_ACTION')
    scores=[r['score'] for r in rows];keys=[r['candidate']['key'] for r in rows];best=max(range(len(scores)),key=scores.__getitem__)
    return {'keys':keys,'scores':scores,'key':keys[best],'inputs':[r['inputHash'] for r in rows],'activations':[r['activationHash'] for r in rows],'ties':scores.count(scores[best]),'margin':U.decision_margin(scores),'maxInputTokens':max(len(v[3]) for v in prepared),'evaluationSeconds':time.monotonic()-start,'conditioningHash':H.digest(conditioning)}

def execute_decision(head,state,actor,conditioning,out,tag,view=None):
    view=view or game({'op':'inspect','state':state,'actor':actor},out)
    decision=score_decision(head,view,conditioning,out,tag)
    applied=game({'op':'apply','state':state,'actor':actor,'key':decision['key'],'scores':decision['scores'],'keys':decision['keys'],'stateHash':view['stateHash']},out)
    rec={'tag':tag,'observationHash':view['observationHash'],'decision':decision,'receipt':applied['receipt']}
    append(out/'decisions.jsonl',rec);emit('EXECUTED',tag,decision['key'],applied['receipt']['after']);return applied['state'],rec

def compare(a,b):
    x,y=a['decision'],b['decision'];assert x['keys']==y['keys'] and a['observationHash']==b['observationHash'],'UNMATCHED_PROBE'
    return {'inputChanged':x['inputs']!=y['inputs'],'activationChanged':x['activations']!=y['activations'],'scoresChanged':x['scores']!=y['scores'],'maxScoreDelta':max(abs(i-j) for i,j in zip(x['scores'],y['scores'])),'actionChanged':x['key']!=y['key'],'stateChanged':a['receipt']['after']!=b['receipt']['after']}

def native_head(args):
    from tools import nanojev_ai15_native as N
    from tools import nanojev_ai16 as B
    p=args.ai16_plan;plan=read(p);report=read(p.parent/'report.json')
    if report.get('plan_sha256')!=B.plan_sha(plan):raise H.Blocked('AI16_PLAN_HASH_MISMATCH '+str(p))
    B.verify_plan_receipts(plan);ref=plan['source_identities']['wide']
    return N.open_wide(SimpleNamespace(device=args.device,threads=args.threads,gamer_run=Path(ref['run'])),plan),ref

def conditionings(args,design,out):
    saved=out/'conditioning-cache.json'
    if saved.exists():
        entry=read(saved);modes=entry['modes']
        if entry['hash']!=H.digest(modes) or entry['designHash']!=H.digest(design) or entry['mode']!=args.mode:raise H.Blocked('CONDITIONING_CACHE_DRIFT')
        H.write(out/'conditioning.json',modes);return modes
    modes={};subjects={k:design[k] for k in ('base','mutant')}
    if args.mode in ('raw','both'):modes['raw']={k:raw(v) for k,v in subjects.items()}
    if args.mode in ('completion','both'):
        # Generate once for each subject, on original full FP32 Qwen; never parse.
        modes['completion']={}
        with H.native_session(args) as (reader,identity):
            H.write(out/'generator-identity.json',identity)
            for k,v in subjects.items():
                folder=out/'completions'/k;folder.mkdir(parents=True,exist_ok=True)
                receipt=folder/'complete.json';key=H.digest({'words':v['words'],'seed':design['generationSeed'],'prompt':DESCRIPTION,'model':{k:x for k,x in identity.items() if k!='loadSeconds'},'budget':H.PREDICT,'temperature':0.2,'top_p':1.0,'top_k':0,'generatorSource':sha(H.__file__),'threads':args.threads})
                if receipt.exists():
                    cached=read(receipt)
                    if cached['key']!=key or cached['hash']!=H.digest(cached['text']):raise H.Blocked('COMPLETION_CACHE_DRIFT '+str(receipt))
                    modes['completion'][k]=cached['text'];emit('COMPLETION_REUSED',k)
                else:
                    # Reusing a completion is a deliberately fixed conditioning,
                    # not a fresh independent generation sample.
                    cache=DEFAULT/'completion-cache-v2'/key
                    with H.lock(cache):
                        entry=cache/'complete.json'
                        if entry.exists() and not args.fresh_completions:
                            cached=read(entry)
                            if cached['key']!=key or cached['hash']!=H.digest(cached['text']) or cached['response']['text']!=cached['text'] or cached['artifactHash']!=H.digest([cached['request'],cached['response']]):raise H.Blocked('SHARED_COMPLETION_CACHE_DRIFT '+str(entry))
                            H.write(folder/'request.json',cached['request']);H.write(folder/'response.json',cached['response']);H.write(folder/'reuse.json',{'origin':cached['origin'],'key':key})
                            text=cached['text'];emit('SHARED_COMPLETION_REUSED',k,key)
                        else:
                            text=H.request_reading(reader,identity,v['words'],folder,None,design['generationSeed'],prompt=DESCRIPTION,verbatim=True)
                            req=read(folder/'request.json');response=read(folder/'response.json')
                            if not args.fresh_completions:H.write(entry,{'key':key,'text':text,'hash':H.digest(text),'request':req,'response':response,'artifactHash':H.digest([req,response]),'origin':str(folder.resolve())})
                        H.write(receipt,{'key':key,'text':text,'hash':H.digest(text)});modes['completion'][k]=text

    H.write(saved,{'modes':modes,'hash':H.digest(modes),'designHash':H.digest(design),'mode':args.mode});H.write(out/'conditioning.json',modes);return modes

def probe(head,design,modes,out,report):
    state=game({'op':'start','seed':design['gameSeeds'][0],'fixture':report.get('fixture',{})},out)['state'];actor=2 # military actor, fixed before seeing scores
    view=game({'op':'inspect','state':state,'actor':actor},out);H.write(out/'probe-observation.json',view)
    rows={}
    for mode,subjects in modes.items():
        rows[mode]={}
        for kind,text in subjects.items():
            _,r=execute_decision(head,state,actor,text,out,f'probe-{mode}-{kind}',view);rows[mode][kind]=r
    report['probe']={'comparisons':{m:compare(v['base'],v['mutant']) for m,v in rows.items()},'rows':rows}
    if set(rows)=={'raw','completion'}:report['probe']['modeComparisons']={k:compare(rows['raw'][k],rows['completion'][k]) for k in ('base','mutant')}
    report['gates']['numericExecution']='PASS' # real head scores authorized and executed; not a claim of changed actions
    report['gates']['mutationInfluence']={m:('OBSERVED' if c['actionChanged'] and c['stateChanged'] else 'NOT_OBSERVED') for m,c in report['probe']['comparisons'].items()}

def campaign(head,design,modes,out,report,turns):
    games=[];ncohorts=len(design['enemies'])//5
    for cohort,seed in enumerate(design['gameSeeds']):
        initial=game({'op':'start','seed':seed,'fixture':report.get('fixture',{})},out);seat=cohort%6
        idx=(cohort%ncohorts)*5;opponents={p:design['enemies'][idx+i] for i,p in enumerate(p for p in range(6) if p!=seat)}
        enemy={p:raw(v) for p,v in opponents.items()};enemy_hashes={str(p):H.digest(v) for p,v in enemy.items()}
        for mode,subjects in modes.items():
            for kind,text in subjects.items():
                tag=f'c{cohort}-{mode}-{kind}';folder=out/'campaigns'/tag;folder.mkdir(parents=True,exist_ok=True)
                binding=H.digest({'seed':seed,'seat':seat,'initial':initial['summary']['stateHash'],'conditioning':H.digest(text),'enemies':enemy_hashes,'turns':turns,'head':report.get('headIdentity'),'execution':report.get('execution')})
                done=folder/'complete.json'
                if done.exists():
                    saved=read(done)
                    if saved['binding']!=binding or saved['rowHash']!=H.digest(saved['row']):raise H.Blocked('CAMPAIGN_BINDING_DRIFT '+tag)
                    games.append(saved['row']);emit('CAMPAIGN_REUSED',tag);continue
                state=initial['state'];summary=initial['summary'];history=[summary];n=len(state['actors']);step=0
                # Each committed file contains state AND receipt in one atomic replace.
                # Audit JSONL can contain abandoned attempts; these files are the authority.
                checkpoints=sorted(folder.glob('step-*.json'))
                for file in checkpoints:
                    ck=read(file)
                    if ck['binding']!=binding or ck['step']!=step+1 or file.name!=f'step-{step+1:08d}.json' or ck['previousHash']!=H.digest(state) or ck['stateDigest']!=H.digest(ck['state']):raise H.Blocked('CHECKPOINT_CHAIN_DRIFT '+str(file))
                    state=ck['state'];step+=1
                    if ck['kind']=='tick':history.append(ck['summary']);summary=ck['summary']
                if step:emit('RESUME_CAMPAIGN',tag,'committedSteps',step)
                while step<turns*(n+1):
                    turn,i=divmod(step,n+1);previous=H.digest(state)
                    if i<n:
                        actor=(i+turn)%n;p=state['actors'][actor]['p'];state,rec=execute_decision(head,state,actor,text if p==seat else enemy[p],out,f'{tag}-t{turn}-a{actor}')
                        item={'kind':'action','receipt':rec}
                    else:
                        r=game({'op':'tick','state':state},out);state=r['state'];summary=r['summary'];history.append(summary);item={'kind':'tick','summary':summary};emit('TURN',tag,turn+1,'leaders',summary['leaders'])
                    step+=1;H.write(folder/f'step-{step:08d}.json',{'binding':binding,'step':step,'previousHash':previous,'stateDigest':H.digest(state),'state':state,**item})
                score=1.0 if summary['winner']==seat else 0.5 if seat in summary['leaders'] and summary['winner'] is None else 0.0
                row={'cohort':cohort,'seed':seed,'seat':seat,'mode':mode,'variant':kind,'score':score,'initialHash':initial['summary']['stateHash'],'final':summary,'history':history,'opponents':{str(p):v for p,v in opponents.items()},'enemyConditioningHashes':enemy_hashes,'fitnessVector':U.metric_vector(summary,seat)}
                H.write(done,{'binding':binding,'row':row,'rowHash':H.digest(row)});games.append(row);report['games']=games;H.write(out/'report.json',report)
    report['games']=games
    H.write(out/'games.json',games) # canonical export, no duplicate appends
    report['fitness']=U.fitness(games,modes,len(design['gameSeeds']))
    if set(modes)=={'raw','completion'}:
        report['completionEffectOnMutation']=[b-a for a,b in zip(report['fitness']['raw']['pairedDeltas'],report['fitness']['completion']['pairedDeltas'])]
        report['completionMetricEffects']={scope:{k:U.paired_statistics([b-a for a,b in zip(report['fitness']['raw']['metrics'][scope][k]['values'],v['values'])]) for k,v in report['fitness']['completion']['metrics'][scope].items()} for scope in ('absolute','relative')}
    report['gates']['competitiveMeasurement']='MEASURED_NOT_GENERALIZED'

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--mode',choices=['raw','completion','both'],default='raw');p.add_argument('--device',choices=['cuda','cpu'],default='cuda');p.add_argument('--threads',type=int,default=2);p.add_argument('--seed',type=int);p.add_argument('--opponents',type=int,default=10);p.add_argument('--turns',type=int,default=4);p.add_argument('--campaign',action='store_true');p.add_argument('--plan-only',action='store_true');p.add_argument('--ai16-plan',type=Path,default=PLAN);p.add_argument('--context',type=int,default=2048);p.add_argument('--batch-size',type=int,default=1);p.add_argument('--fixture',type=Path);p.add_argument('--replicates',type=int,default=1);p.add_argument('--explicit-affixes',action='store_true');p.add_argument('--resume',type=Path);p.add_argument('--fresh-completions',action='store_true');a=p.parse_args(argv)
    if a.opponents<10 or a.opponents>100 or a.opponents%5 or a.turns<1 or a.threads<1 or a.context<1 or not 1<=a.batch_size<=16 or a.replicates<1:p.error('opponents must be 10–100 in multiples of 5; positive turns and threads required')
    fixture=read(a.fixture) if a.fixture else {}
    config={'mode':a.mode,'device':a.device,'threads':a.threads,'opponents':a.opponents,'turns':a.turns,'campaign':a.campaign,'planOnly':a.plan_only,'ai16Plan':str(a.ai16_plan.resolve()),'context':a.context,'batchSize':a.batch_size,'fixture':fixture,'replicates':a.replicates,'explicitAffixes':a.explicit_affixes,'freshCompletions':a.fresh_completions}
    out=a.resume.resolve() if a.resume else DEFAULT/(time.strftime('%Y%m%dT%H%M%SZ',time.gmtime())+'-'+uuid.uuid4().hex[:8])
    if a.resume and not (out/'manifest.json').is_file():p.error('resume requires a v2 run manifest; old runs are retained but cannot be resumed')
    out.mkdir(parents=True,exist_ok=bool(a.resume));emit('REPORT',out/'report.json')
    try:
        with H.lock(out):return run(a,out,config,fixture)
    except H.Blocked as e:
        emit('BLOCKED',str(e),out);return 2


def run(a,out,config,fixture):
    seed=a.seed if a.seed is not None else random.SystemRandom().getrandbits(63)
    report={'schema':'sc08b.competitive.v2','status':'RUNNING','seed':seed,'mode':a.mode,'fixture':fixture,'qualification':'LIVE_NUMERIC_CONTROL_PILOT_NOT_DICTIONARY_CERTIFICATION','gates':{'numericExecution':'NOT_TESTED','competitiveMeasurement':'NOT_TESTED','endogenousCoupling':'NOT_TESTED','humanCommand':'NOT_TESTED','complexity':'NOT_TESTED'},'limitations':['Six-seat SC07AB laboratory, five enemies per cohort; not a simultaneous 11–101 civilization world.','Opponents raw in both treatment modes; isolates subject representation.','Frozen Wide retains trained adapter; completion uses original unquantized FP32 Qwen.','Fixed-horizon territorial outcome and separate measured fitness vector; no dictionary ranking from one mutation.','Replicates sharing enemy affixes are conditional world-seed replicates, not independent opponent draws.','Extended context outside historical cap is experimental; batching is opt-in and sampled against sequential.','SC07CD two observation-derived hypotheses are approximations, not truth.','No linguistic parsing, no heuristic action fallback.']}
    if a.resume:
        manifest=read(out/'manifest.json');seed=manifest['seed']
        if (a.seed is not None and a.seed!=seed) or manifest['config']!=config:raise H.Blocked('RESUME_CONFIGURATION_DRIFT; repeat original options')
        report=read(out/'report.json');report['status']='RUNNING';report.pop('error',None);report.pop('traceback',None)
    H.write(out/'report.json',report)
    try:
        os.environ['HF_HUB_OFFLINE']='1';os.environ['TRANSFORMERS_OFFLINE']='1'
        sources=source_check();sources['execution_helpers']=sha(U.__file__);sources['native_wide']=sha(Path(__file__).with_name('nanojev_ai15_native.py'));sources['numeric_readout']=sha(Path(__file__).with_name('nanojev_qwen_c0_compressive_train.py'));sources['affix_encoder']=sha(R.__file__);d,_,_=H.read_fixture();design=make_design(d,seed,a.opponents,a.explicit_affixes,a.replicates);manifest={'seed':seed,'config':config,'sources':sources,'designHash':H.digest(design),'dictionaryHash':H.digest(d)}
        if a.resume and read(out/'manifest.json')!=manifest:raise H.Blocked('RESUME_SOURCE_OR_DESIGN_DRIFT')
        H.write(out/'manifest.json',manifest);report['sources']=sources;report['design']=design;emit('MUTATION',design['mutation']);H.write(out/'report.json',report)
        if a.plan_only:
            s=game({'op':'start','seed':design['gameSeeds'][0],'fixture':fixture},out)['state'];v=game({'op':'inspect','state':s,'actor':2},out);H.write(out/'probe-observation.json',v);report['status']='PLAN_ONLY';emit('PLAN_ONLY',len(v['candidates']),'legal actions; no head calls');return 0
        ctx,ref=native_head(a);report['expectedHead']=ref
        # Head admission happens before costly completion generation. Close it
        # first when completion mode needs the GPU; reopen the same immutable head.
        def admit(head):
            strip=lambda x:{k:v for k,v in x.items() if k not in ('device','torch')}
            if strip(head.identity)!=strip(ref):raise H.Blocked('WIDE_LINEAGE_MISMATCH')
            if report.get('headIdentity') and report['headIdentity']!=head.identity:raise H.Blocked('RESUME_HEAD_IDENTITY_DRIFT')
            report['headIdentity']=head.identity;report['execution']=U.configure(head,a.context,a.batch_size);emit('HEAD_ADMITTED',head.identity['checkpoint_sha256']);H.write(out/'report.json',report)
        if a.mode!='raw':
            with ctx as head:admit(head)
            del head
            modes=conditionings(a,design,out);ctx,_=native_head(a)
        else:modes=conditionings(a,design,out)
        with ctx as head:
            admit(head)
            if not report.get('probe'):probe(head,design,modes,out,report);H.write(out/'report.json',report)
            if a.campaign:campaign(head,design,modes,out,report,a.turns)
        report['status']='COMPLETE';emit('COMPLETE',report['gates']);return 0
    except KeyboardInterrupt:
        report['status']='CANCELLED';emit('CANCELLED',out);return 130
    except Exception as e:
        report['status']='BLOCKED' if isinstance(e,(H.Blocked,FileNotFoundError,ImportError)) else 'FAILED';report['error']=f'{type(e).__name__}: {e}';report['traceback']=traceback.format_exc();emit(report['status'],report['error'],report['traceback'],out);return 2 if report['status']=='BLOCKED' else 1
    finally:H.write(out/'report.json',report)

if __name__=='__main__':raise SystemExit(main())
