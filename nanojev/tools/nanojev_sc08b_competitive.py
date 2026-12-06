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

def make_design(d,seed,n):
    rng=random.Random(seed)
    def affix():
        b=rng.getrandbits(800).to_bytes(100,'big');return {'seedHex':b.hex(),'words':R.encode(b,d)}
    base=affix();positions=list(range(88));rng.shuffle(positions)
    for i in positions:
        replacements=list(d);rng.shuffle(replacements)
        for w in replacements:
            if w==base['words'][i]:continue
            words=base['words'].copy();words[i]=w;b=R.decode(words,d)
            if b is not None:
                mutant={'seedHex':b.hex(),'words':words};break
        else:continue
        break
    else:raise ValueError('NO_VALID_MUTATION')
    enemies=[];seen={base['seedHex'],mutant['seedHex']}
    while len(enemies)<n:
        e=affix()
        if e['seedHex'] not in seen:enemies.append(e);seen.add(e['seedHex'])
    return {'base':base,'mutant':mutant,'mutation':{'position':i+1,'old':base['words'][i],'new':w},'enemies':enemies,'gameSeeds':[rng.randrange(1,2**31) for _ in range(n//5)],'generationSeed':rng.randrange(1,2**31)}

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
    rows=[];start=time.monotonic()
    for i,c in enumerate(view['candidates']):
        p=prompt(view,c);case={'id':f'{tag}-{i}','population':'game','prompt':p}
        ids=N.native_ids(head.tok,p,body,0,special=True,max_length=head.max_length)
        t=time.monotonic();result=head.predict(case,body,0);score=float(result['wide'])
        if not math.isfinite(score):raise ValueError(f'NONFINITE_WIDE_SCORE {tag} {c["key"]}')
        activation=head.last_activation
        if not activation or not all(math.isfinite(x) for x in activation):raise ValueError('INVALID_HEAD_ACTIVATION')
        row={'tag':tag,'candidate':c,'prompt':p,'conditioningHash':H.digest(conditioning),'conditioningTokenIds':body,'inputHash':H.digest(ids),'activationHash':H.digest(activation),'score':score,'seconds':time.monotonic()-t}
        append(out/'head-observations.jsonl',row);rows.append(row)
        if i==0 or (i+1)%10==0 or i+1==len(view['candidates']):emit('HEAD',tag,f'{i+1}/{len(view["candidates"])}',f'score={score:.5g}',f'elapsed={time.monotonic()-start:.2f}s')
    if not rows:raise ValueError('NO_LEGAL_ACTION')
    scores=[r['score'] for r in rows];keys=[r['candidate']['key'] for r in rows];best=max(range(len(scores)),key=scores.__getitem__)
    return {'keys':keys,'scores':scores,'key':keys[best],'inputs':[r['inputHash'] for r in rows],'activations':[r['activationHash'] for r in rows],'ties':scores.count(scores[best]),'conditioningHash':H.digest(conditioning)}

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
    modes={};subjects={k:design[k] for k in ('base','mutant')}
    if args.mode in ('raw','both'):modes['raw']={k:raw(v) for k,v in subjects.items()}
    if args.mode in ('completion','both'):
        # Generate once for each subject, on original full FP32 Qwen; never parse.
        modes['completion']={}
        with H.native_session(args) as (reader,identity):
            H.write(out/'generator-identity.json',identity)
            for k,v in subjects.items():
                folder=out/'completions'/k;folder.mkdir(parents=True,exist_ok=True)
                modes['completion'][k]=H.request_reading(reader,identity,v['words'],folder,None,design['generationSeed'],prompt=DESCRIPTION,verbatim=True)
    H.write(out/'conditioning.json',modes);return modes

def probe(head,design,modes,out,report):
    state=game({'op':'start','seed':design['gameSeeds'][0]},out)['state'];actor=2 # military actor, fixed before seeing scores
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
    games=[]
    for cohort,seed in enumerate(design['gameSeeds']):
        initial=game({'op':'start','seed':seed},out);seat=cohort%6
        enemy={p:raw(design['enemies'][cohort*5+i]) for i,p in enumerate(p for p in range(6) if p!=seat)}
        for mode,subjects in modes.items():
            for kind,text in subjects.items():
                state=initial['state'];tag=f'c{cohort}-{mode}-{kind}';summary=initial['summary'];history=[summary]
                for turn in range(turns):
                    for i in range(len(state['actors'])):
                        actor=(i+turn)%len(state['actors']);p=state['actors'][actor]['p']
                        state,_=execute_decision(head,state,actor,text if p==seat else enemy[p],out,f'{tag}-t{turn}-a{actor}')
                    r=game({'op':'tick','state':state},out);state=r['state'];summary=r['summary'];history.append(summary);H.write(out/f'{tag}-state.json',state)
                    emit('TURN',tag,turn+1,'leaders',summary['leaders'])
                score=1.0 if summary['winner']==seat else 0.5 if seat in summary['leaders'] and summary['winner'] is None else 0.0
                row={'cohort':cohort,'seed':seed,'seat':seat,'mode':mode,'variant':kind,'score':score,'initialHash':initial['summary']['stateHash'],'final':summary,'history':history,'opponents':{str(p):design['enemies'][cohort*5+i] for i,p in enumerate(p for p in range(6) if p!=seat)}}
                append(out/'games.jsonl',row);games.append(row);report['games']=games;H.write(out/'report.json',report)
    report['fitness']={}
    for m in modes:
        deltas=[]
        for j in range(len(design['gameSeeds'])):
            z={r['variant']:r for r in games if r['mode']==m and r['cohort']==j};assert z['base']['initialHash']==z['mutant']['initialHash'];deltas.append(z['mutant']['score']-z['base']['score'])
        report['fitness'][m]={'pairedDeltas':deltas,'mean':statistics.mean(deltas),'median':statistics.median(deltas),'independentCohorts':len(deltas)}
    if set(modes)=={'raw','completion'}:report['completionEffectOnMutation']=[b-a for a,b in zip(report['fitness']['raw']['pairedDeltas'],report['fitness']['completion']['pairedDeltas'])]
    report['gates']['competitiveMeasurement']='MEASURED_NOT_GENERALIZED'

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--mode',choices=['raw','completion','both'],default='raw');p.add_argument('--device',choices=['cuda','cpu'],default='cuda');p.add_argument('--threads',type=int,default=2);p.add_argument('--seed',type=int);p.add_argument('--opponents',type=int,default=10);p.add_argument('--turns',type=int,default=4);p.add_argument('--campaign',action='store_true');p.add_argument('--plan-only',action='store_true');p.add_argument('--ai16-plan',type=Path,default=PLAN);a=p.parse_args(argv)
    if a.opponents<10 or a.opponents>100 or a.opponents%5 or a.turns<1 or a.threads<1:p.error('opponents must be 10–100 in multiples of 5; positive turns and threads required')
    seed=a.seed if a.seed is not None else random.SystemRandom().getrandbits(63);out=DEFAULT/(time.strftime('%Y%m%dT%H%M%SZ',time.gmtime())+'-'+uuid.uuid4().hex[:8]);out.mkdir(parents=True);emit('REPORT',out/'report.json')
    report={'schema':'sc08b.competitive.v1','status':'RUNNING','seed':seed,'mode':a.mode,'qualification':'LIVE_NUMERIC_CONTROL_PILOT_NOT_DICTIONARY_CERTIFICATION','gates':{'numericExecution':'NOT_TESTED','competitiveMeasurement':'NOT_TESTED','endogenousCoupling':'NOT_TESTED','humanCommand':'NOT_TESTED','complexity':'NOT_TESTED'},'limitations':['Six-seat SC07AB laboratory, five enemies per cohort, not a single 11–101 civilization world.','Opponents raw in both treatment modes; isolates subject representation.','Frozen Wide uses its retained trained adapter; description uses original unquantized FP32 Qwen.','Fixed-horizon territory: 1 for sole winner, 0.5 for tied leader, 0 otherwise. No dictionary ranking from one mutation.', 'No automatic resume or persistent cross-run statistical estimator in this pilot.','SC07CD two observation-derived hypotheses are approximations, not truth.','Probe executes alternative actions from identical states; campaign is optional. No linguistic parsing, no heuristic action fallback.']}
    H.write(out/'report.json',report)
    try:
        os.environ['HF_HUB_OFFLINE']='1';os.environ['TRANSFORMERS_OFFLINE']='1'
        report['sources']=source_check();d,_,_=H.read_fixture();design=make_design(d,seed,a.opponents);report['design']=design;emit('MUTATION',design['mutation']);H.write(out/'report.json',report)
        if a.plan_only:
            s=game({'op':'start','seed':design['gameSeeds'][0]},out)['state'];v=game({'op':'inspect','state':s,'actor':2},out);H.write(out/'probe-observation.json',v);report['status']='PLAN_ONLY';emit('PLAN_ONLY',len(v['candidates']),'legal actions; no head calls');return 0
        ctx,ref=native_head(a);report['expectedHead']=ref
        # Head admission happens before costly completion generation. Close it
        # first when completion mode needs the GPU; reopen the same immutable head.
        def admit(head):
            strip=lambda x:{k:v for k,v in x.items() if k not in ('device','torch')}
            if strip(head.identity)!=strip(ref):raise H.Blocked('WIDE_LINEAGE_MISMATCH')
            report['headIdentity']=head.identity;emit('HEAD_ADMITTED',head.identity['checkpoint_sha256']);H.write(out/'report.json',report)
        if a.mode!='raw':
            with ctx as head:admit(head)
            del head
            modes=conditionings(a,design,out);ctx,_=native_head(a)
        else:modes=conditionings(a,design,out)
        with ctx as head:
            admit(head);probe(head,design,modes,out,report);H.write(out/'report.json',report)
            if a.campaign:campaign(head,design,modes,out,report,a.turns)
        report['status']='COMPLETE';emit('COMPLETE',report['gates']);return 0
    except KeyboardInterrupt:
        report['status']='CANCELLED';emit('CANCELLED',out);return 130
    except Exception as e:
        report['status']='BLOCKED' if isinstance(e,(H.Blocked,FileNotFoundError,ImportError)) else 'FAILED';report['error']=f'{type(e).__name__}: {e}';report['traceback']=traceback.format_exc();emit(report['status'],report['error'],report['traceback'],out);return 2 if report['status']=='BLOCKED' else 1
    finally:H.write(out/'report.json',report)

if __name__=='__main__':raise SystemExit(main())
