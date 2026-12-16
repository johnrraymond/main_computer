"""Compare the frozen full-sampling control with fast original-prompt games.
No new inference screen, calibration, training or production admission.
"""
from __future__ import annotations
import argparse, json, threading, time
from pathlib import Path
from tools import nanojev_sc27k_neural_ladder as N
J,K,H,S,A,T,E,L=N.J,N.K,N.H,N.S,N.A,N.T,N.E,N.L
ROOT=N.ROOT.parent/'SC27M-matched-games'


def configurations(engine='fp16'):
    full=tuple(S.D.W); channels=tuple(S.CHANNELS)
    def profile(name,scales):
        return N.Profile(name,batch=True,reverse=True,directed=True,scales=scales,channels=channels,mode='combined')
    spec,width=(L.Spec('fp16-autocast'),16) if engine=='fp16' else (L.Spec('bf16-autocast',kernel='EFFICIENT_ATTENTION'),8)
    return [(profile('reference-5',full),L.Spec('fp32','legacy'),1),
            (profile('fast-5',full),spec,width),
            (profile('fast-3',(120,100,80)),spec,width)]


def select(d,inc,phase,turn,sampler,row,limit,mode,targets):
    # Same two-stage authority and full evaluator in all worlds; the reduced
    # variant uses the established SC27J scale-subset evaluator.
    view=d['sc25View'];obs=d['sc25Observation'];scores=d['scores']
    A.cases_for(view,d,obs);reps=E.family_representatives(view,d)
    A.need(reps[E.activity(view,inc)]==inc,'SC27M_ANCHOR')
    if not targets[phase] or not S.active(row,phase):return inc
    def stage(name,anchor,indices):
        indices=sorted(set(indices));local=E.conditional_detail(d,anchor,indices)
        cases,_,_=T.supported_cases(view,local,obs,limit);prepared=[]
        for c in cases:
            c=dict(c,id=f'T{turn+1:02}-{name}-{c["id"]}')
            prepared.append((c,A.project(c,view,local,obs,A.forecasts(c,local))))
        if not prepared:return anchor
        values=sampler.sample_many(prepared,phase)
        results=[dict(c,**J.evaluate(c,m,row,phase,sampler.scales)) for (c,_),m in zip(prepared,values)]
        chosen=A.choose(scores,anchor,results,'plus');A.need(chosen in indices,'SC27M_AUTHORITY')
        with (sampler.root/'decisions.jsonl').open('a',encoding='utf-8') as f:
            J.jsonline(f,dict(turn=turn,actor=obs['actor']['id'],phase=phase,stage=name,anchor=anchor,selected=chosen,pairs=results))
        return chosen
    tactical=stage('strategic',inc,reps.values());family=E.activity(view,tactical)
    A.need(reps[family]==tactical,'SC27M_FAMILY')
    chosen=stage('execution',tactical,[i for i in d['eligibleFinalists'] if E.activity(view,i)==family])
    A.need(E.activity(view,chosen)==family,'SC27M_EXECUTION_FAMILY')
    return chosen


def compare(a,b,initial):
    c=J.compare_worlds(a,b,initial);ma,mb=a[0],b[0]
    c.update(control=ma['level'],candidate=mb['level'],controlCalls=ma['modelCalls'],candidateCalls=mb['modelCalls'],
             inferenceSpeedup=ma['inferenceSeconds']/mb['inferenceSeconds'] if mb['inferenceSeconds'] else None,
             gameSpeedup=ma['seconds']/mb['seconds'] if mb['seconds'] else None,
             controlCapital=ma['continuousCapital'],candidateCapital=mb['continuousCapital'])
    return c


def run(args,root):
    root.mkdir(parents=True,exist_ok=False);path=root/'report.json'
    report=dict(schema='nanojev.sc27m.matched-games.v1',status='RUNNING',productionAdmitted=False,trainingSteps=0,calibrationCalls=0,turns=args.turns,pairLimit=args.pairs,scenario=args.scenario,engine=args.engine,runs=[],sources=K.source_identity()|{p.name:S.C.sha(p) for p in (Path(__file__),Path(N.__file__),Path(J.__file__),Path(L.__file__),Path(N.I.__file__))})
    H.save(path,report);print('SC27M REPORT',path,flush=True)
    try:
        ref=(args.reference or K.latest_reference()).resolve();reference,_,_,row,donor=K.load_evidence(ref)
        A.need(reference['plan']['seed'] not in args.seeds and len(set(args.seeds))==len(args.seeds),'SC27M_SEED_REUSE')
        report.update(reference=str(ref),referenceSHA256=S.C.sha(ref),nativeLaw=S.B.S.law_hashes(),mathematicalSources=J.X.P.source_hashes()|J.X.source_hashes())
        targets=reference['plan']['targetsPP'];reader=N.load(args,reference,donor,'fp32');lock=threading.Lock()
        for seed in args.seeds:
            args.seed=seed;folder=root/f'seed-{seed}';folder.mkdir();g=J.Resident()
            try:initial=g.call('start',seed=seed,scenario=args.scenario)
            finally:g.close()
            H.save(folder/'initial.json',initial);entry=dict(seed=seed,worlds=[],comparisons=[]);report['runs'].append(entry);results=[]
            for profile,spec,width in configurations(args.engine):
                print('SC27M WORLD',seed,profile.name,spec.name,width,profile.requests,flush=True);before=reader.calls
                result=J.run_world(folder/profile.name,profile.name,args,initial,reader,lock,row,targets,profile=(spec.precision,profile.mode,profile.scales),sampler_factory=lambda *a:N.Sampler(*a,profile,width,spec),selector=select)
                A.need(reader.calls-before==result[0]['modelCalls'],'SC27M_ACCOUNTING');reader.assert_frozen();entry['worlds'].append(result[0]);results.append(result)
                if len(results)>1:
                    c=compare(results[0],result,initial);H.save(folder/profile.name/'vs-reference.json',c);entry['comparisons'].append({k:v for k,v in c.items() if k!='rows'})
                H.save(path,report)
            c=compare(results[1],results[2],initial);H.save(folder/'fast-3'/'vs-fast-5.json',c);entry['comparisons'].append({k:v for k,v in c.items() if k!='rows'});H.save(path,report)
        report['status']='MATCHED_COMPLETE' if all(w['modelCalls']>0 for r in report['runs'] for w in r['worlds']) else 'INCOMPLETE_NO_NEURAL_COVERAGE'
    except KeyboardInterrupt:report['status']='INTERRUPTED'
    except Exception as ex:report.update(status='BLOCKED',error=f'{type(ex).__name__}: {ex}')
    H.save(path,report);print('SC27M RESULT',report['status'],path,report.get('error',''),flush=True);return int(report['status']!='MATCHED_COMPLETE')


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--run',action='store_true');p.add_argument('--reference',type=Path);p.add_argument('--seeds',nargs='+',type=int,default=[62028416]);p.add_argument('--scenario',choices=J.G.SCENARIOS,default='directed');p.add_argument('--turns',type=int,default=3);p.add_argument('--pairs',type=int,default=4);p.add_argument('--threads',type=int,default=4);p.add_argument('--device',choices=('cuda',),default='cuda');p.add_argument('--engine',choices=('fp16','bf16'),default='fp16');a=p.parse_args(argv)
    if not 1<=a.turns<=30 or not 1<=a.pairs or not 1<=a.threads or not 1<=len(a.seeds)<=10:p.error('invalid bounds')
    if not a.run:
        print(json.dumps([dict(profile=N.asdict(p),spec=N.asdict(s),width=w,requestsPerPair=p.requests) for p,s,w in configurations(a.engine)],indent=2));return 0
    return run(a,ROOT/f'run-{time.strftime("%Y%m%dT%H%M%SZ",time.gmtime())}-{time.time_ns()%1000000000:09}')

if __name__=='__main__':raise SystemExit(main())
