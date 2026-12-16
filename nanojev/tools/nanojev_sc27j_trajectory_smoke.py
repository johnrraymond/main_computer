"""SC27J: paired native worlds, speed-first reasoning ladder; no training or admission."""
from __future__ import annotations
import argparse, contextlib, json, math, statistics, threading, time, subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tools import nanojev_sc27h_inference_bakeoff as K
from tools import nanojev_sc26a_execution_smoke as E

B,H,S,A,T=K.B,K.H,K.S,K.A,K.T
G,X=E.G,E.X
ROOT=K.ROOT.parent/'SC27J-trajectory'
# Stage pairs differ in exactly one named dimension after the scripted control.
LEVELS={
    'script': (None, None, ()),
    'math': (None, None, ()),
    'tf32-strategic-3': ('tf32','strategic',(120,100,80)),
    'tf32-combined-3': ('tf32','combined',(120,100,80)),
    'tf32-combined-5': ('tf32','combined',(120,110,100,90,80)),
    'fp32-combined-5': ('fp32','combined',(120,110,100,90,80)),
}
STAGES=(('script','script'),('script','math'),('math','tf32-strategic-3'),('tf32-strategic-3','tf32-combined-3'),('tf32-combined-3','tf32-combined-5'),('tf32-combined-5','fp32-combined-5'))
MISSING=object()


def leaves(a,b):
    """Native structural addresses, not language-based semantic judgments."""
    if isinstance(a,dict) and isinstance(b,dict):
        for k in sorted(a.keys()|b.keys()):
            yield from leaves(a.get(k,MISSING),b.get(k,MISSING))
    elif isinstance(a,list) and isinstance(b,list):
        for i in range(max(len(a),len(b))):
            yield from leaves(a[i] if i<len(a) else MISSING,b[i] if i<len(b) else MISSING)
    elif a is MISSING or b is MISSING:
        # Expand missing containers so additions/deletions are measured by leaf.
        other=b if a is MISSING else a
        if isinstance(other,dict) and other:
            for v in other.values():yield from leaves(MISSING,v)
        elif isinstance(other,list) and other:
            for v in other:yield from leaves(MISSING,v)
        else:yield 1.,1
    elif type(a) in (int,float) and type(b) in (int,float):
        yield abs(a-b)/max(1.,abs(a)+abs(b)),int(a!=b)
    else:
        d=int(type(a)!=type(b) or a!=b);yield float(d),d


def state_distance(a,b):
    groups={}
    for k in sorted(a.keys()|b.keys()):
        vals=list(leaves(a.get(k,MISSING),b.get(k,MISSING)))
        groups[k]=dict(distance=statistics.mean(v for v,_ in vals) if vals else 0.,changed=sum(n for _,n in vals),leaves=len(vals))
    # Keep history, schema and bookkeeping separate from the core world distance.
    # Equal field-group weighting is a descriptive choice, not strategic utility.
    core=('systems','links','actors','polities','pacts','offers','tradeOffers','orders','routes','reports','transportUsed')
    selected=[v['distance'] for k,v in groups.items() if k in core]
    d=statistics.mean(selected) if selected else statistics.mean(v['distance'] for v in groups.values()) if groups else 0.
    return dict(distance=d,groups=groups,identical=a==b)


@contextlib.contextmanager
def precision(reader,name):
    torch=reader.torch;old=torch.get_float32_matmul_precision();flag=torch.backends.cuda.matmul.allow_tf32
    try:
        A.need(name in ('fp32','tf32') and (name!='tf32' or str(reader.device).startswith('cuda')),'SC27J_PRECISION_UNAVAILABLE')
        torch.set_float32_matmul_precision('high' if name=='tf32' else 'highest')
        torch.backends.cuda.matmul.allow_tf32=name=='tf32'
        yield
    finally:
        torch.set_float32_matmul_precision(old);torch.backends.cuda.matmul.allow_tf32=flag


class Sampler:
    def __init__(self,reader,root,name,scales,lock):
        self.reader=reader;self.root=root;self.name=name;self.scales=scales;self.lock=lock;self.pairs=0;self.seconds=0.;self.encodingSeconds=0.;self.calls=0
        (root/'contexts').mkdir(parents=True)

    def sample(self,case,ctx,phase):
        reader=self.reader;start=time.perf_counter();prompts=S.prompts(case,ctx,phase);items=[];encoded={};channels={};rows=[]
        for ch in S.CHANNELS:
            channels[ch]={}
            for w in self.scales:
                channels[ch][w]={arm:[] for arm in S.ARMS}
                for rev in (False,True):
                    q=prompts[ch][w,rev];v=H.encode_choice(reader.tok,q)
                    for arm,level in S.D.ARMS.items():
                        i=len(items);encoded[i]=v;items.append(dict(index=i,request=(q,level),expected=dict(id=case['id'],channel=ch,W=w,arm=arm,reverse=rev)))
        self.encodingSeconds+=time.perf_counter()-start
        with self.lock, precision(reader,self.name):
            before=reader.calls
            for group in K.make_groups(items,encoded,'branch',3):
                start=time.perf_counter();values,_,_=K.branch(reader,group,encoded);self.seconds+=time.perf_counter()-start
                for item,v in zip(group,values):
                    e=item['expected'];ids,labels=encoded[item['index']];a,b=v['logits']
                    A.need(v['inputSHA256']==H.digest(ids) and v['labelTokenIDs']==labels and all(math.isfinite(x) for x in (a,b,v['choiceProbabilityMass'])) and 0<=v['choiceProbabilityMass']<=1,'SC27J_INVALID_READOUT')
                    m=b-a if e['reverse'] else a-b;channels[e['channel']][e['W']][e['arm']].append(m)
                    rows.append(dict(e,**v,marginX=m,promptSHA256=H.digest(item['request'][0])))
            A.need(len(rows)==reader.calls-before==18*len(self.scales),'SC27J_CALL_ACCOUNTING')
        self.calls+=len(rows);self.pairs+=1
        reduced={ch:{w:{a:statistics.mean(m) for a,m in aa.items()} for w,aa in ws.items()} for ch,ws in channels.items()}
        with (self.root/'predictions.jsonl').open('a',encoding='utf-8') as f:
            f.writelines(json.dumps(r,allow_nan=False,separators=(',',':'))+'\n' for r in rows)
        H.save(self.root/'contexts'/f'{case["id"]}.json',dict(case=case,context=ctx,phase=phase,channels=reduced,prompts={ch:[dict(W=w,forward=ps[w,False],reverse=ps[w,True]) for w in self.scales] for ch,ps in prompts.items()}))
        return reduced


class Resident(G.Game):
    def __init__(self):
        self.p=subprocess.Popen(['node',str(Path(__file__).with_name('sc27j_resident_game.js'))],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,encoding='utf-8',bufsize=1)
    def close(self):
        self.p.stdin.close()
        self.p.wait()
        self.p.stdout.close()


def plan(g,state,actor,caps,spec,view):
    # Same SC20 relative composition, same width and security authority.
    keys=view['keys']
    if len(keys)==1:return dict(scores=[0.],eligibleFinalists=[0],securityEligible=None)
    p=g.call('forecast',state=state,actor=actor,capitalIDs=caps,width=spec['width'])
    A.need(p['keys']==keys and p['stateHash']==view['stateHash'],'SC27J_PLAN_ROOT_DRIFT')
    j=g.call('synthesis',state=state,actor=actor) if state['actors'][actor]['role']=='military' and p['security'] is not None else None
    return X.ablate(p,j,keys,caps,spec,'relative')


def evaluate(case,channels,row,phase,scales):
    # The full path uses the existing evaluator unmodified. For reduced sampling,
    # average actual sampled signals; never invent unmeasured scales.
    if tuple(scales)==tuple(S.D.W):return S.evaluate(case,channels,row,phase)
    p=case['mathProbabilityX'];enabled=S.active(row,phase);weights={c:float(row[phase if c=='phase' else c]) for c in enabled};samples=[]
    gain=row.get('phaseGains',{}).get(phase,row['gain'])
    for w in scales:
        base=channels['phase'][w]['neutral']; raw={'neutral':base}; amplified={'neutral':base}
        for arm in ('plus','minus'):
            raw[arm]=base+(statistics.mean(weights[c]*(channels[c][w][arm]-channels[c][w]['neutral']) for c in enabled) if enabled else 0.)
            if row.get('channelGains'):
                amplified[arm]=base+(statistics.mean(weights[c]*row['channelGains'].get(phase if c=='phase' else c,gain)*(channels[c][w][arm]-channels[c][w]['neutral']) for c in enabled) if enabled else 0.)
        v=S.D.readout(p,amplified,1) if row.get('channelGains') else S.D.readout(p,raw,gain)
        samples.append(dict(W=w,amplified=v,**S.D.contrast(v)))
    arms={a:S.D.bounded_signal(p,statistics.mean(s['amplified'][a]['signal'] for s in samples)) for a in S.ARMS}
    return dict(samples=samples,sampledScales=list(scales),aggregate=dict(arms=arms,**S.D.contrast(arms)),winner=case['yIndex'] if arms['plus']['probabilityY']>.5 else case['xIndex'])


def select(d,inc,phase,turn,sampler,row,limit,mode,targets):
    # Same authority and stage structure as E.select. Reduced sampling uses
    # its own explicit composition rather than changing module-global W.
    if tuple(sampler.scales)==tuple(S.D.W):
        return E.select(d,inc,phase,turn,sampler,row,limit,mode=mode,settings={r:('plus','plus') for r in E.ROLES},targets=targets)[0]
    view=d['sc25View'];obs=d['sc25Observation'];scores=d['scores'];A.cases_for(view,d,obs)
    reps=E.family_representatives(view,d);A.need(reps[E.activity(view,inc)]==inc,'SC27J_ANCHOR')
    def stage(name,anchor,indices,enabled):
        if not enabled or not targets[phase] or not S.active(row,phase):return anchor
        local=E.conditional_detail(d,anchor,indices);cases,_,_=T.supported_cases(view,local,obs,limit);results=[]
        for c in cases:
            c=dict(c,id=f'T{turn+1:02}-{name}-{c["id"]}')
            ctx=A.project(c,view,local,obs,A.forecasts(c,local));channels=sampler.sample(c,ctx,phase)
            results.append(dict(c,**evaluate(c,channels,row,phase,sampler.scales)))
        chosen=A.choose(scores,anchor,results,'plus');A.need(chosen in indices,'SC27J_STAGE_AUTHORITY');return chosen
    tactical=stage('strategic',inc,sorted(reps.values()),True)
    family=E.activity(view,tactical);A.need(reps[family]==tactical,'SC27J_FAMILY_ANCHOR')
    conditional=[i for i in d['eligibleFinalists'] if E.activity(view,i)==family]
    return stage('execution',tactical,conditional,mode=='combined')


def jsonline(f,x):f.write(json.dumps(x,separators=(',',':'),allow_nan=False)+'\n')


def run_world(folder,level,args,initial,reader,lock,row,targets,*,profile=None,sampler_factory=None,selector=None,surface=None):
    folder.mkdir();precision_name,mode,scales=profile if profile is not None else LEVELS[level];g=Resident();sampler=(sampler_factory or Sampler)(reader,folder,precision_name,scales,lock) if mode else None
    s=initial;caps=[n['id'] for n in s['systems'] if n['owner']==0 and n['kind']=='capital'];records=[];states=[];held=True;loss=0;planning=0.;reasoning=0.;native=0.;overrides=0
    spec=G.spec_for(args.seed,args.turns,4) if level!='script' else None
    start=time.perf_counter()
    try:
        A.need(g.call('start',seed=args.seed,scenario=args.scenario)==initial,'SC27J_INITIAL_DRIFT')
        if surface is not None:surface.start(initial)
        with (folder/'trajectory.jsonl').open('w',encoding='utf-8') as f:
            for t in range(args.turns):
                for actor in [(i+t)%18 for i in range(18)]:
                    st=time.perf_counter();view=g.call('legal',state=s,actor=actor);keys=view['keys'];native+=time.perf_counter()-st
                    allowed=keys
                    if actor<6 and level!='script':
                        st=time.perf_counter();d=plan(g,s,actor,caps,spec,view);planning+=time.perf_counter()-st
                        scores=list(d['scores']);inc=max(range(len(keys)),key=scores.__getitem__);win=inc
                        if sampler is not None and len(keys)>1 and len(d['eligibleFinalists'])>1:
                            st=time.perf_counter();obs=g.call('view',state=s,actor=actor);phase='beginning' if args.turns==1 else S.PHASES[3*t//args.turns]
                            win=(selector or select)(dict(d,sc25View=view,sc25Observation=obs),inc,phase,t,sampler,row,args.pairs,mode,targets);reasoning+=time.perf_counter()-st
                        safe=d.get('securityEligible');A.need(win in d['eligibleFinalists'] and (safe is None or win in safe),'SC27J_SELECTION_AUTHORITY')
                        if win!=inc:scores[win]=max(scores)+1.;overrides+=1
                        key=keys[win]
                        allowed=[keys[i] for i in d['eligibleFinalists'] if safe is None or i in safe]
                    else:
                        st=time.perf_counter()
                        # Scripted subject is explicitly a cheap defensive policy,
                        # NOT a substitute for the qualified mathematical planner.
                        key=G.key(g.call('opponent',state=s,actor=actor,mode='defense',target=None)) if actor<6 else G.opponent(g,s,actor,args.scenario,t,view['orders'])
                        A.need(key in keys,'SC27J_SCRIPT_ILLEGAL');scores=[float(k==key) for k in keys];native+=time.perf_counter()-st
                    proposed=key
                    if surface is not None:
                        key=surface.review(s,actor,view,key,allowed,lambda:g.call('view',state=s,actor=actor))
                        A.need(key in allowed,'SC28A_CAPTAIN_AUTHORITY')
                        if key!=proposed:scores[keys.index(key)]=max(scores)+1.
                    st=time.perf_counter();res=g.call('apply',state=s,actor=actor,key=key,keys=keys,scores=scores,stateHash=view['stateHash']);s=res['state'];G.B.validate_state(s);native+=time.perf_counter()-st
                    record=dict(kind='action',actor=actor,key=key,receipt=res['receipt'],keys=keys,scores=scores)
                    now=all(s['systems'][i]['owner']==0 for i in caps);held&=now;loss+=not now
                    records.append(record);states.append(s);jsonline(f,dict(record,state=s,capitalHeld=now))
                    if surface is not None:surface.committed(record,s,view=view,proposed=proposed)
                st=time.perf_counter();res=g.call('tick',state=s);s=res['state'];G.B.validate_state(s);native+=time.perf_counter()-st
                A.need(res['summary'].get('invariants') is True,'SC27J_TICK_INVARIANTS')
                now=all(s['systems'][i]['owner']==0 for i in caps);held&=now;loss+=not now
                record=dict(kind='tick',summary=res['summary']);records.append(record);states.append(s);jsonline(f,dict(record,state=s,capitalHeld=now));f.flush()
                if surface is not None:surface.committed(record,s)
                print('SC27J ROUND',folder.name,level,t+1,'calls',sampler.calls if sampler else 0,'seconds',round(time.perf_counter()-start,3),flush=True)
        elapsed=time.perf_counter()-start
        # Replay is untimed as gameplay, but explicitly measured; resident native law.
        replay_start=time.perf_counter();replayed=initial
        for r,expected in zip(records,states):
            if r['kind']=='action':
                v=g.call('legal',state=replayed,actor=r['actor']);A.need(v['keys']==r['keys'],'SC27J_REPLAY_KEYS')
                res=g.call('apply',state=replayed,actor=r['actor'],key=r['key'],keys=r['keys'],scores=r['scores'],stateHash=v['stateHash']);A.need(res['receipt']==r['receipt'],'SC27J_REPLAY_RECEIPT')
            else:
                res=g.call('tick',state=replayed);A.need(res['summary']==r['summary'],'SC27J_REPLAY_TICK')
            replayed=res['state'];A.need(replayed==expected,'SC27J_REPLAY_STATE')
        A.need(len(records)==19*args.turns,'SC27J_COVERAGE')
        metrics=dict(level=level,scales=list(scales),mode=mode,precision=precision_name,seconds=elapsed,replaySeconds=time.perf_counter()-replay_start,nativeSeconds=native,planningSeconds=planning,reasoningSeconds=reasoning,modelCalls=sampler.calls if sampler else 0,inferenceSeconds=sampler.seconds if sampler else 0,encodingSeconds=sampler.encodingSeconds if sampler else 0,sampledPairs=sampler.pairs if sampler else 0,overrides=overrides,continuousCapital=held,capitalLossCheckpoints=loss,final=records[-1]['summary']['totals'],replayTransitions=len(records))
        if sampler:
            A.need(sampler.calls==getattr(sampler,'requests_per_pair',18*len(scales))*sampler.pairs,'SC27J_WORLD_ACCOUNTING')
            if hasattr(sampler,'diagnostics'):metrics.update(sampler.diagnostics())
        if surface is not None:metrics['captainSurface']=surface.finish()
        H.save(folder/'report.json',metrics);return metrics,records,states
    finally:g.close()


def compare_worlds(a,b,initial):
    ma,ra,sa=a;mb,rb,sb=b;A.need(len(ra)==len(rb)==len(sa)==len(sb),'SC27J_TRAJECTORY_LENGTH');rows=[];same=True
    for i,(x,y,s,t) in enumerate(zip(ra,rb,sa,sb),1):
        A.need(x['kind']==y['kind'] and x.get('actor')==y.get('actor'),'SC27J_SCHEDULE_DRIFT')
        row=dict(step=i,kind=x['kind'],actor=x.get('actor'),preStateIdentical=same,actionA=x.get('key'),actionB=y.get('key'),actionChanged=x.get('key')!=y.get('key'),**state_distance(s,t));same=row['identical']
        if x['kind']=='tick':row['outcomes']={str(p['id']):{k:q[k]-p[k] for k in S.METRICS} for p,q in zip(x['summary']['totals'],y['summary']['totals'])}
        rows.append(row)
    return dict(initialSHA256=H.digest(initial),firstStateDivergence=next((r['step'] for r in rows if not r['identical']),None),firstSameStateActionDivergence=next((r['step'] for r in rows if r['preStateIdentical'] and r['actionChanged']),None),actionDifferences=sum(r['actionChanged'] for r in rows),meanTrajectoryDistance=statistics.mean(r['distance'] for r in rows),maxTrajectoryDistance=max(r['distance'] for r in rows),finalDistance=rows[-1]['distance'],rows=rows)


def run(args,root):
    root.mkdir(parents=True,exist_ok=False);report=dict(schema='nanojev.sc27j.reasoning-ladder.v1',status='RUNNING',productionAdmitted=False,trainingSteps=0,calibrationCalls=0,seed=args.seed,scenario=args.scenario,turns=args.turns,pairsPerStage=args.pairs,stages=[],sources=K.source_identity()|{p.name:S.C.sha(p) for p in (Path(__file__),Path(__file__).with_name('sc27j_resident_game.js'))});path=root/'report.json';H.save(path,report);print('SC27J REPORT',path,flush=True)
    reader=None;row=targets=None;lock=threading.Lock()
    try:
        g=Resident()
        try:initial=g.call('start',seed=args.seed,scenario=args.scenario)
        finally:g.close()
        report['nativeLaw']=S.B.S.law_hashes();report['mathematicalSources']=X.P.source_hashes()|X.source_hashes();H.save(path,report)
        H.save(root/'initial.json',initial)
        for index in args.stages:
            names=STAGES[index];folder=root/f'{index:02}';folder.mkdir();print('SC27J STAGE',index,*names,flush=True)
            if any(LEVELS[n][1] for n in names) and reader is None:
                ref=(args.reference or K.latest_reference()).resolve();reference,_,_,row,donor=K.load_evidence(ref);A.need(args.seed!=reference['plan']['seed'],'SC27J_CALIBRATION_SEED_REUSE')
                report.update(reference=str(ref),referenceSHA256=S.C.sha(ref));targets=reference['plan']['targetsPP']
                import torch
                torch.set_float32_matmul_precision('highest');torch.backends.cuda.matmul.allow_tf32=False
                reader=A.load_reader(args);A.need(T.PC.runtime_identity(reader,args)==reference['runtimeIdentity'],'SC27J_RUNTIME_DRIFT');reader.delta=torch.tensor(donor['delta'],device=reader.device,dtype=torch.float32);A.need(H.digest(reader.delta.cpu().tolist())==donor['deltaSHA256'],'SC27J_DONOR_DRIFT')
            before=reader.calls if reader else 0;start=time.perf_counter()
            with ThreadPoolExecutor(max_workers=2) as pool:
                fa=pool.submit(run_world,folder/'A',names[0],args,initial,reader,lock,row,targets);fb=pool.submit(run_world,folder/'B',names[1],args,initial,reader,lock,row,targets);a,b=fa.result(),fb.result()
            comparison=compare_worlds(a,b,initial);result=dict(stage=index,arms=[a[0],b[0]],wallSeconds=time.perf_counter()-start,**comparison)
            A.need(not reader or reader.calls-before==a[0]['modelCalls']+b[0]['modelCalls'],'SC27J_STAGE_ACCOUNTING')
            if index==0:A.need(result['firstStateDivergence'] is None and result['maxTrajectoryDistance']==0 and not result['actionDifferences'],'SC27J_SCRIPT_CONTROL_NONDETERMINISTIC')
            H.save(folder/'comparison.json',result);report['stages'].append({k:v for k,v in result.items() if k!='rows'});H.save(path,report);print('SC27J COMPLETE',index,'distance',result['finalDistance'],'wall',round(result['wallSeconds'],3),flush=True)
        if reader:reader.assert_frozen()
        report['status']='SMOKE_COMPLETE'
    except KeyboardInterrupt:report['status']='INTERRUPTED'
    except Exception as e:report.update(status='BLOCKED',error=f'{type(e).__name__}: {e}')
    H.save(path,report);print('SC27J RESULT',report['status'],path,report.get('error',''),flush=True);return int(report['status']!='SMOKE_COMPLETE')


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--run',action='store_true');p.add_argument('--reference',type=Path);p.add_argument('--seed',type=int,default=62028415);p.add_argument('--scenario',choices=G.SCENARIOS,default='directed');p.add_argument('--turns',type=int,default=1);p.add_argument('--pairs',type=int,default=1);p.add_argument('--threads',type=int,default=4);p.add_argument('--device',choices=('cuda',),default='cuda');group=p.add_mutually_exclusive_group();group.add_argument('--stage',type=int,choices=range(len(STAGES)));group.add_argument('--through',type=int,choices=range(len(STAGES)));a=p.parse_args(argv)
    if not 1<=a.turns<=30 or a.pairs<1 or a.threads<1:p.error('Require 1–30 turns and positive pairs/threads')
    a.stages=[a.stage] if a.stage is not None else list(range((a.through if a.through is not None else 1)+1))
    if not a.run:print(json.dumps(dict(stages=[dict(index=i,levels=STAGES[i]) for i in a.stages],turns=a.turns,seed=a.seed,scenario=a.scenario),indent=2));return 0
    root=ROOT/f'run-{time.strftime("%Y%m%dT%H%M%SZ",time.gmtime())}-{time.time_ns()%1000000000:09}'
    return run(a,root)

if __name__=='__main__':raise SystemExit(main())
