"""SC08B05: durable matched multi-start morphing over the B03/B04 authority.
Sequential frozen-head campaigns only. No linguistic parsing or fitness selection.
"""
from __future__ import annotations
import argparse, collections, math, os, random, statistics, subprocess, threading, time, traceback
from pathlib import Path
from types import SimpleNamespace
from tools import nanojev_sc08b_competitive as B
from tools import nanojev_sc08_set1_honest_smoke as H
from tools import nanojev_sc08_set1_affix_smoke as R
from tools import sc08b_runtime as U

DEFAULT=B.DEFAULT/'research-v1'

def emit(*args):print('SC08B05',*args,flush=True)

def record(words,d):
    bits=R.decode(words,d)
    return {'words':list(words),'seedHex':bits.hex() if bits is not None else None}

def plan(d,c):
    """Independent random starts; randomized balanced incoming words and positions.
    Predetermine every transition before scoring. No greedy selection.
    Independent adversary draws per transition, paired within transition.
    """
    rng=random.Random(c['seed']);starts=c['starts'];steps=c['steps'];total=starts*steps
    def deck(values,n):
        result=[]
        while len(result)<n:
            block=list(values);rng.shuffle(block);result.extend(block)
        return result[:n]
    words=deck(d,total);positions=deck(range(88),total);tasks=[];coverage=collections.Counter()
    # Interleave trajectories to distribute coverage across starts.
    current=[record([rng.choice(d) for _ in range(88)],d) for _ in range(starts)]
    initial=current.copy();generation=[rng.randrange(1,2**31) for _ in range(starts)]
    for step in range(steps):
        for t in range(starts):
            j=len(tasks);base=current[t];p=positions[j];w=words[j]
            # Maintain target-word coverage even when target already occupies scheduled slot.
            if base['words'][p]==w:
                valid=[q for q,v in enumerate(base['words']) if v!=w]
                if valid:p=min(valid,key=lambda q:(coverage[q],(q-positions[j])%88))
                else:w=rng.choice([v for v in d if v!=w])
            mutated=base['words'].copy();old=mutated[p];mutated[p]=w;child=record(mutated,d);current[t]=child;coverage[p]+=1
            design=B.make_design(d,rng.getrandbits(63),c['opponents'],True,c['replicates'])
            # Enemy generation must exclude both actual subjects, not the discarded pilot pair.
            seen={tuple(base['words']),tuple(child['words'])};enemies=[]
            for e in design['enemies']:
                while tuple(e['words']) in seen:e=record([rng.choice(d) for _ in range(88)],d)
                enemies.append(e);seen.add(tuple(e['words']))
            design.update(base=base,mutant=child,mutation={'position':p+1,'old':old,'new':w},enemies=enemies,generationSeed=generation[t])
            tasks.append({'id':f't{t:04d}-s{step:05d}','trajectory':t,'step':step,'design':design})
    return {'schema':'sc08b.research.plan.v1','config':c,'dictionary':list(d),'initial':initial,'tasks':tasks}

def sources():
    s=B.source_check();s.update({n:B.sha(Path(__file__).with_name(n+'.py')) for n in ('nanojev_sc08b_research','sc08b_runtime','nanojev_ai15_native','nanojev_qwen_c0_compressive_train','nanojev_sc08_set1_affix_smoke')});return s

def modes_for(c):return ['raw','completion'] if c['mode']=='both' else [c['mode']]

def total_actions(p):
    c=p['config'];return len(p['tasks'])*(c['opponents']//5)*c['replicates']*len(modes_for(c))*2*c['turns']*36

def progress(root,p):
    c=p['config'];total=total_actions(p);steps=0;finished=0
    for task in p['tasks']:
        folder=root/'transitions'/task['id'];finished+=int((folder/'complete.json').is_file())
        for camp in (folder/'campaigns').glob('*'):
            if not camp.is_dir():continue
            count=len(list(camp.glob('step-*.json')));steps+=count-count//37
    return {'transitionsComplete':finished,'transitionsTotal':len(p['tasks']),'actionsCommitted':steps,'actionsTotal':total,'percent':100*steps/total if total else 0}

def progress_line(root,p,initial=None,started=None):
    r=progress(root,p);rate=None;eta=None
    if initial is not None:
        n=r['actionsCommitted']-initial;elapsed=time.monotonic()-started
        if n>0 and elapsed>0:rate=n/elapsed;eta=max(0,(r['actionsTotal']-r['actionsCommitted'])/rate)
    emit('PROGRESS',f"{r['percent']:.2f}%",f"actions={r['actionsCommitted']}/{r['actionsTotal']}",f"transitions={r['transitionsComplete']}/{r['transitionsTotal']}",f"actionsPerMinute={rate*60:.2f}" if rate else 'actionsPerMinute=unavailable',f"remainingMinutes~{eta/60:.1f}" if eta is not None else 'remainingMinutes=unavailable')
    return r

def receipt(root,task,p,identity=None,plan_hash=None):
    f=root/'transitions'/task['id']/'complete.json'
    if not f.exists():return None
    x=B.read(f);payload=x['payload']
    if x['hash']!=H.digest(payload) or payload['taskHash']!=H.digest(task) or payload['planHash']!=(plan_hash or H.digest(p)) or (identity is not None and payload['headIdentity']!=identity):raise H.Blocked('RESEARCH_RECEIPT_DRIFT '+str(f))
    return payload

def aggregate(p,rows):
    """Each pair contributes one transition estimate: average across matched blocks.
    Keep block values; cluster summaries by trajectory, not actors or world rounds.
    Incoming/outgoing are contrasts, not isolated causal main effects of a word.
    """
    groups=collections.defaultdict(list);coverage=collections.Counter();observed=[]
    for task,r in rows:
        m=task['design']['mutation'];coverage[m['new']]+=1
        values={}
        for mode,z in r['fitness'].items():
            values[mode]={'territorialScore':z['territorialScore']['values'],**{scope+'.'+k:v['values'] for scope,metrics in z['metrics'].items() for k,v in metrics.items()}}
        if set(values)=={'raw','completion'}:
            values['completion-minus-raw']={k:[b-a for a,b in zip(v,values['completion'][k])] for k,v in values['raw'].items()}
        observed.append({'id':task['id'],'trajectory':task['trajectory'],'mutation':m,'blocks':values})
        for mode,metrics in values.items():
            for metric,v in metrics.items():
                for kind,key,sign in [('incoming',m['new'],1),('outgoing-removal',m['old'],1),('position',str(m['position']),1),('directed',m['old']+' -> '+m['new'],1)]:
                    groups[(kind,key,mode,metric)].append((task['trajectory'],sign*statistics.mean(v)))
    result=[]
    for (kind,key,mode,metric),items in sorted(groups.items()):
        clusters=collections.defaultdict(list)
        for t,v in items:clusters[t].append(v)
        cm=[statistics.mean(v) for v in clusters.values()];vs=[v for _,v in items]
        result.append({'kind':kind,'key':key,'mode':mode,'metric':metric,'transitions':len(vs),'transitionMean':statistics.mean(vs),'transitionMedian':statistics.median(vs),'transitionSD':statistics.stdev(vs) if len(vs)>1 else None,'trajectoryCount':len(cm),'trajectoryMean':statistics.mean(cm),'trajectorySD':statistics.stdev(cm) if len(cm)>1 else None,'min':min(vs),'max':max(vs)})
    return {'schema':'sc08b.dictionary.observational.v1','completedTransitions':len(rows),'plannedTransitions':len(p['tasks']),'incomingCoverage':{w:coverage[w] for w in p['dictionary']},'distinctIncoming':len(coverage),'groups':result,'observations':observed,'qualification':'DESCRIPTIVE_CONDITIONAL_CONTRASTS_NOT_WORD_MAIN_EFFECTS_OR_PREDICTIVE_CERTIFICATION'}

def update_aggregate(root,p,identity=None):
    ph=H.digest(p)
    rows=[(t,r) for t in p['tasks'] if (r:=receipt(root,t,p,identity,ph)) is not None]
    H.write(root/'dictionary-statistics.json',aggregate(p,rows));return rows

def execute(root,p,limit=None):
    c=p['config'];args=SimpleNamespace(mode=c['mode'],device=c['device'],threads=c['threads'],ai16_plan=Path(c['ai16Plan']),fresh_completions=False)
    os.environ['HF_HUB_OFFLINE']='1';os.environ['TRANSFORMERS_OFFLINE']='1'
    identity_file=root/'head-identity.json';identity=B.read(identity_file) if identity_file.exists() else None
    # Verify all prior receipts before any new execution.
    if identity is None and any((root/'transitions'/t['id']/'complete.json').exists() for t in p['tasks']):raise H.Blocked('MISSING_RESEARCH_HEAD_IDENTITY')
    rows=update_aggregate(root,p,identity);plan_hash=H.digest(p);H.write(root/'status.json',{'status':'RUNNING',**progress(root,p)});done={t['id'] for t,_ in rows};initial=progress(root,p)['actionsCommitted'];started=time.monotonic();stop=threading.Event()
    def reporter():
        while not stop.wait(15):progress_line(root,p,initial,started)
    watcher=threading.Thread(target=reporter,daemon=True);watcher.start();completed=0
    try:
        for task in p['tasks']:
            if task['id'] in done:continue
            if limit is not None and completed>=limit:break
            out=root/'transitions'/task['id'];out.mkdir(parents=True,exist_ok=True);design=task['design'];emit('TRANSITION',task['id'],design['mutation'])
            with H.lock(out):
                ctx,ref=B.native_head(args)
                def admit(head):
                    nonlocal identity
                    strip=lambda x:{k:v for k,v in x.items() if k not in ('device','torch')}
                    if strip(head.identity)!=strip(ref):raise H.Blocked('WIDE_LINEAGE_MISMATCH')
                    if identity is not None and identity!=head.identity:raise H.Blocked('RESEARCH_HEAD_DRIFT')
                    identity=head.identity;H.write(identity_file,identity);return U.configure(head,c['context'],1)
                if c['mode']!='raw':
                    with ctx as head:admit(head)
                    del head
                    modes=B.conditionings(args,design,out);ctx,_=B.native_head(args)
                else:modes=B.conditionings(args,design,out)
                report={'schema':'sc08b.research.transition.v1','fixture':c['fixture'],'gates':{},'design':design}
                with ctx as head:
                    report['execution']=admit(head);report['headIdentity']=identity;H.write(out/'research-report.json',report)
                    B.campaign(head,design,modes,out,report,c['turns'])
                del head
                # Commit only completed, matched campaign evidence. B.campaign verifies its receipts.
                payload={'taskHash':H.digest(task),'planHash':plan_hash,'headIdentity':identity,'execution':report['execution'],'fitness':report['fitness'],'gamesHash':H.digest(report['games']),'conditioningHash':H.digest(modes)}
                H.write(out/'research-report.json',report)
                H.write(out/'complete.json',{'payload':payload,'hash':H.digest(payload)})
            completed+=1;rows.append((task,payload));H.write(root/'dictionary-statistics.json',aggregate(p,rows));progress_line(root,p,initial,started)
        status='COMPLETE' if len(rows)==len(p['tasks']) else 'PAUSED';H.write(root/'status.json',{'status':status,**progress(root,p)});emit(status,root);return 0
    finally:stop.set();watcher.join()

def combine(root,studies):
    """Pool completed transitions across compatible sealed studies, without double counting.
    Keep distinct study/trajectory identifiers and full paired blocks.
    """
    paths=sorted({Path(x).resolve() for x in studies});seen=set();identity=None;configuration=None;dictionary=None;source=None;tasks=[];rows=[];origins=[]
    for i,path in enumerate(paths):
        if path==root:raise H.Blocked('COMBINE_OUTPUT_IS_INPUT')
        p=B.read(path/'plan.json');m=B.read(path/'manifest.json');ph=H.digest(p)
        if m['planHash']!=ph:raise H.Blocked('COMBINE_PLAN_DRIFT '+str(path))
        c=p['config'];seed=c['seed'];compatible={k:v for k,v in c.items() if k not in ('seed','starts','steps')}
        if seed in seen:raise H.Blocked('COMBINE_DUPLICATE_STUDY_SEED '+str(seed))
        seen.add(seed);h=B.read(path/'head-identity.json')
        if identity is None:identity=h;configuration=compatible;dictionary=p['dictionary'];source=m['sources']
        if h!=identity or compatible!=configuration or p['dictionary']!=dictionary or m['sources']!=source:raise H.Blocked('COMBINE_INCOMPATIBLE_STUDY '+str(path))
        origins.append({'study':str(path),'planHash':ph,'seed':seed})
        for task in p['tasks']:
            r=receipt(path,task,p,h,ph);t={**task,'id':f'study{i:04d}/'+task['id'],'trajectory':f'study{i:04d}/'+str(task['trajectory'])};tasks.append(t)
            if r is not None:rows.append((t,r))
    combined=aggregate({'dictionary':dictionary,'tasks':tasks},rows);combined['studies']=origins;combined['headIdentity']=identity;combined['configuration']=configuration;combined['sources']=source
    H.write(root/'combined-dictionary-statistics.json',combined);emit('COMBINED',len(rows),'transitions',len(paths),'studies',root/'combined-dictionary-statistics.json')
    return combined

def smoke(root,fixture):
    # A model-free mechanical round, all 36 actors, same authority; not live intelligence.
    js="""const B=require(process.argv[1]);const f=JSON.parse(process.argv[2]);let r=B.dispatch({op:'start',seed:77,fixture:f}),s=r.state;const before=r.summary;for(let i=0;i<s.actors.length;i++){let v=B.inspect(s,i),keys=v.candidates.map(c=>c.key),scores=keys.map((k,j)=>j);s=B.apply(s,i,keys.at(-1),scores,v.stateHash,keys).state;}r=B.dispatch({op:'tick',state:s});if(r.state.t!==1||!r.summary.invariants)throw Error('ROUND_FAILED');console.log(JSON.stringify({before,after:r.summary,actors:s.actors.length}));"""
    root.mkdir(parents=True,exist_ok=True);p=subprocess.run(['node','-e',js,str(B.BRIDGE),__import__('json').dumps(fixture)],capture_output=True,text=True,timeout=120)
    if p.returncode:raise RuntimeError(p.stderr)
    r=__import__('json').loads(p.stdout);r['fitnessVector']=U.metric_vector(r['after'],0);r['qualification']='INJECTED_NUMERIC_VECTORS_NOT_LIVE_INTELLIGENCE';H.write(root/'smoke.json',r);emit('SMOKE_PASS',root/'smoke.json')

def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__);sub=parser.add_subparsers(dest='command',required=True)
    q=sub.add_parser('plan');q.add_argument('--root',type=Path,required=True);q.add_argument('--seed',type=int,default=77);q.add_argument('--starts',type=int,default=2);q.add_argument('--steps',type=int,default=2);q.add_argument('--opponents',type=int,default=10);q.add_argument('--replicates',type=int,default=1);q.add_argument('--turns',type=int,default=1);q.add_argument('--mode',choices=['raw','completion','both'],default='both');q.add_argument('--fixture',type=Path);q.add_argument('--context',type=int,default=2048);q.add_argument('--device',choices=['cpu','cuda'],default='cuda');q.add_argument('--threads',type=int,default=2);q.add_argument('--ai16-plan',type=Path,default=B.PLAN)
    for name in ('run','status','smoke','combine'):
        q=sub.add_parser(name);q.add_argument('--root',type=Path,required=True)
        if name=='run':q.add_argument('--max-transitions',type=int)
        if name=='smoke':q.add_argument('--fixture',type=Path)
        if name=='combine':q.add_argument('--study',type=Path,action='append',required=True)
    a=parser.parse_args(argv);root=a.root.resolve()
    if a.command=='status':
        p=B.read(root/'plan.json');progress_line(root,p);return 0
    acquired=False
    try:
        with H.lock(root):
            acquired=True
            if a.command=='combine':combine(root,a.study);return 0
            if a.command=='smoke':B.source_check();smoke(root,B.read(a.fixture) if a.fixture else {});return 0
            if a.command=='plan':
                if (root/'plan.json').exists():raise H.Blocked('PLAN_ALREADY_EXISTS; use run or a new root')
                if min(a.starts,a.steps,a.replicates,a.turns,a.threads,a.context)<1 or not 10<=a.opponents<=100 or a.opponents%5:parser.error('positive counts; opponents 10–100 in multiples of five')
                c={k:v for k,v in vars(a).items() if k not in ('command','root','fixture','ai16_plan')};c['fixture']=B.read(a.fixture) if a.fixture else {};c['ai16Plan']=str(a.ai16_plan.resolve());d,_,_=H.read_fixture();p=plan(d,c)
                # Validate fixture through real authority before sealing the plan.
                B.game({'op':'start','seed':p['tasks'][0]['design']['gameSeeds'][0],'fixture':c['fixture']},root)
                H.write(root/'manifest.json',{'planHash':H.digest(p),'sources':sources()});H.write(root/'plan.json',p);update_aggregate(root,p);progress_line(root,p);emit('PLAN_READY',root);return 0
            p=B.read(root/'plan.json');m=B.read(root/'manifest.json');d,_,_=H.read_fixture()
            if m!={'planHash':H.digest(p),'sources':sources()} or p['dictionary']!=d:raise H.Blocked('RESEARCH_PLAN_OR_SOURCE_DRIFT')
            if a.max_transitions is not None and a.max_transitions<1:parser.error('max-transitions must be positive')
            return execute(root,p,a.max_transitions)
    except KeyboardInterrupt:
        if acquired:H.write(root/'status.json',{'status':'CANCELLED'})
        emit('CANCELLED',root);return 130
    except Exception as e:
        if acquired:H.write(root/'status.json',{'status':'BLOCKED' if isinstance(e,H.Blocked) else 'FAILED','error':str(e),'traceback':traceback.format_exc()})
        emit('FAILED',e,root);return 2 if isinstance(e,H.Blocked) else 1

if __name__=='__main__':raise SystemExit(main())
