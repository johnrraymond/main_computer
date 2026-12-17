"""SC29J6 paired arrival composition experiment. No live mutation or rendering."""
from argparse import ArgumentParser
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from random import Random
from time import perf_counter
import gzip
import json
import traceback

from game_projects.space_captain import mcel_space_captain_arrival_experiment as lab
from game_projects.space_captain.mcel_space_captain_holodeck import LocalHolodeckAgent
from game_projects.space_captain.mcel_space_captain_play import Native, atomic_json
from game_projects.space_captain.mcel_space_captain_preparation import generate, digest
from game_projects.space_captain.tools.mcel_space_captain_preparation_smoke import examples
from game_projects.space_captain.tools.mcel_space_captain_origins_smoke import ROOT

ARMS = ('A_templates','B_math','C_neural_first','D_neural_validated')


def baseline(view, number):
    plan=generate(view)
    s=plan['queue'][number%len(plan['queue'])]
    paths=examples(plan,s)
    from functools import lru_cache
    @lru_cache(None)
    def can_complete(i):
        node=s['nodes'][i]
        return node.get('end')=='complete' if 'end' in node else any(can_complete(x['next']) for x in node['choices'])
    choices=[can_complete(x['next']) for x in s['nodes'][0]['choices']]
    return dict(proposal={'kind':s['kind']}, viable=s['mode']=='navigation',
                significant=s['mode']=='navigation' and any(choices) and not all(choices),
                statesVisited=len(s['nodes']), rivalActed=False, alliancePossible=False,
                rivalAlliancePossible=False, assistanceOnly=s['mode']=='assistance',
                outcomeDigest=digest([s['kind'],s['nodes']]), plan=plan, witnessPaths=paths,
                metricScope='native-navigation; assistance request is not rescue')


def neural_prompt(c):
    return ('Propose exactly four different hypothetical arrival encounters as a JSON array. '
            'Use exactly the following keys and one value from each list: '+json.dumps(lab.FIELDS)+
            '. An inhabited independent settlement is permitted only when mayHypothesizeIndependent is true. '
            'Shortage, hazard, trade, alliance and relief require inhabited. Relief requires shortage or hazard. '
            'Survey requires discovery. Joint requires a rival and shortage, hazard or discovery. '
            'All actors and supplies named hypothetical are experimental, not native facts. '
            'Prefer materially different objectives and interactions. Do not invent additional fields, actions, outcomes or laws. '
            'Return JSON only. Context: '+json.dumps(c,ensure_ascii=True))


def neural_arms(c, infer):
    started=perf_counter(); prompt=neural_prompt(c)
    evidence={'prompt':prompt,'attempted':True}
    try:
        raw,model=infer(prompt); evidence.update(raw=raw,model=model)
        if not isinstance(raw,str) or len(raw)>16000: raise ValueError('invalid raw response')
        raw=raw.strip()
        if raw.startswith('```json\n') and raw.endswith('```'): raw=raw[8:-3].strip()
        def unique(pairs):
            out={}
            for k,v in pairs:
                if k in out: raise ValueError('duplicate key')
                out[k]=v
            return out
        proposals=json.loads(raw,object_pairs_hook=unique)
        if not isinstance(proposals,list) or len(proposals)!=4: raise ValueError('expected four proposals')
    except Exception as exc:
        evidence.update(error=f'{type(exc).__name__}: {exc}',seconds=perf_counter()-started)
        return dict(status='REJECTED',reason=evidence['error']),dict(status='REJECTED',reason=evidence['error']),evidence
    evaluated=[]
    for p in proposals:
        try:
            result=lab.evaluate(c,p); result['status']='EVALUATED'
        except ValueError as exc:
            result=dict(status='REJECTED',proposal=p,reason=str(exc))
        evaluated.append(result)
    # C is the first model choice, with no selection or repairs. D chooses from
    # the identical pool. No extra inference or mathematical fallback.
    best=lab.select_qualified(evaluated) or dict(status='REJECTED',reason='no viable and consequential proposal')
    evidence.update(seconds=perf_counter()-started,proposals=evaluated)
    best={**best,'candidatesEvaluated':len(evaluated)}
    return evaluated[0],best,evidence


def summarize(rows):
    counts={a:Counter() for a in ARMS}; objectives={a:Counter() for a in ARMS}; shapes={a:set() for a in ARMS}; behaviors={a:set() for a in ARMS}
    paired=Counter()
    for row in rows:
        for a,r in row['arms'].items():
            t=counts[a]; t['contexts']+=1
            if r.get('status')=='SKIPPED':t['skipped']+=1;continue
            t['candidatesEvaluated']+=r.get('candidatesEvaluated',0)
            if r.get('status')=='REJECTED':t['rejected']+=1;continue
            t['evaluated']+=1
            for k in ('viable','significant','rivalActed','alliancePossible','rivalAlliancePossible','assistanceOnly'):
                t[k]+=int(bool(r.get(k)))
            t['statesVisited']+=r.get('statesVisited',0)
            t['terminalPaths']+=r.get('terminalPaths',0)
            shapes[a].add(json.dumps(r['proposal'],sort_keys=True))
            if r.get('outcomeDigest'): behaviors[a].add(r['outcomeDigest'])
            objectives[a][r['proposal'].get('objective',r['proposal'].get('kind'))]+=1
        if row['arms']['C_neural_first'].get('status')!='SKIPPED':
            paired['contexts']+=1
            for a in ARMS:
                r=row['arms'][a]; paired[a+'_viable']+=int(bool(r.get('viable'))); paired[a+'_significant']+=int(bool(r.get('significant')))
    return {a:dict(counts[a],compositionCount=len(shapes[a]),distinctOutcomeSets=len(behaviors[a]),objectiveCounts=dict(objectives[a])) for a in ARMS},dict(paired)


def compact(r):
    return {k:v for k,v in r.items() if k not in ('trajectories','plan','bestTrajectory','worstTrajectory','initial','candidateSummaries')}


def source_identity():
    paths=[Path(__file__),Path(lab.__file__),ROOT/'game_projects/space_captain/mcel_space_captain_preparation.py',
           ROOT/'game_projects/space_captain/mcel_space_captain_holodeck.py',ROOT/'game_projects/space_captain/mcel_space_captain_play.py',
           ROOT/'nanojev/tools/sc27j_resident_game.js',ROOT/'nanojev/tools/sc29a_origins.js',ROOT/'nanojev/tools/sc29i_economy.js']
    return {p.relative_to(ROOT).as_posix():sha256(p.read_bytes()).hexdigest() for p in paths}


def run(native, folder, seed, seeds, per_seed, polity=0, infer=None, neural_contexts=0):
    started=perf_counter(); sources=source_identity(); rows=[]; calls=0; timings=Counter(); last=started
    folder.mkdir(parents=True,exist_ok=True)
    with gzip.open(folder/'trajectories.jsonl.gz','wt',encoding='utf-8') as stream:
        for n in range(seed,seed+seeds):
            state=native.call('start',seed=n,scenario='origins',originsVersion=2)
            before=digest(state)
            orders=native.call('captain-legal',state=state,polity=polity)
            moves=[m for m in orders['orders'] if m['kind']=='travel']; Random(n).shuffle(moves)
            if len(moves)<per_seed: raise ValueError(f'only {len(moves)} legal travel contexts for seed {n}')
            for move in moves[:per_seed]:
                t=perf_counter()
                f=native.call('captain-command',state=state,stateHash=orders['stateHash'],polity=polity,action=move)['state']
                v=native.call('captain-view',state=f,polity=polity); c=lab.context(v,n)
                timings['nativeContextSeconds']+=perf_counter()-t
                t=perf_counter(); a=baseline(v,len(rows)); timings['baselineSeconds']+=perf_counter()-t
                t=perf_counter(); b=lab.mathematical(c); timings['mathSeconds']+=perf_counter()-t
                # Select evenly across the entire seed/context set, not only the first seed.
                total=seeds*per_seed; i=len(rows); requested=min(neural_contexts,total)
                selected=infer is not None and ((i+1)*requested//total > i*requested//total)
                if selected:
                    calls+=1; t=perf_counter(); cc,dd,evidence=neural_arms(c,infer); timings['neuralPairSeconds']+=perf_counter()-t
                else: cc=dd=dict(status='SKIPPED',reason='neural arm not selected'); evidence=None
                arms=dict(zip(ARMS,(a,b,cc,dd)))
                # Compact summaries remain easy to inspect; full replayable evidence is compressed.
                stream.write(json.dumps(dict(context=c,observation=v,arms=arms,neural=evidence),separators=(',',':'),allow_nan=False)+'\n')
                rows.append(dict(context=c,arms={a:compact(r) for a,r in arms.items()}))
                if perf_counter()-last>=60:
                    print('SC29J6 PROGRESS',len(rows),'/',total,'neuralCalls',calls,flush=True);stream.flush();last=perf_counter()
            if digest(state)!=before: raise AssertionError('native source state mutated')
            print('SC29J6 SEED',n,'contexts',len(rows),'neuralCalls',calls,flush=True)
    counts,paired=summarize(rows)
    atomic_json(folder/'comparisons.json',rows)
    stable=source_identity()==sources
    report=dict(schema='sc29j6.arrival-experiment.v1',status='COMPLETE' if stable else 'SOURCE_CHANGED',
                seed=seed,seeds=seeds,contexts=len(rows),contextsPerSeed=per_seed,polity=polity,
                arms=counts,pairedNeuralSubset=paired,neuralCalls=calls,neuralRequested=neural_contexts,
                neuralQualified=False,liveMechanicsQualified=False,preparationBenefitMeasured=False,
                candidatesPerCompositionArm=4,selectionMetric='viable and some first action cannot reach success; maximize distinct outcomes (heuristic)',
                scope='native observation + hypothetical finite encounter law; not a native diplomatic simulation',
                sourceSHA256=sources,sourceStable=stable,wallSeconds=round(perf_counter()-started,3),timings=dict(timings))
    atomic_json(folder/'report.json',report);return report


def main():
    p=ArgumentParser(description=__doc__)
    p.add_argument('--seed',type=int,default=62028417);p.add_argument('--seeds',type=int,default=100)
    p.add_argument('--contexts-per-seed',type=int,default=10);p.add_argument('--polity',type=int,choices=range(3),default=0)
    p.add_argument('--neural',action='store_true',help='opt in to configured local Worker/Ollama calls')
    p.add_argument('--neural-contexts',type=int,default=20,help='number of evenly spaced paired contexts; use 1000 for full bakeoff')
    a=p.parse_args()
    if a.seeds<1 or a.contexts_per_seed<1 or a.neural_contexts<1:p.error('positive counts required')
    folder=ROOT/'runtime/reports/space-captain/SC29J6-arrival-experiment'/datetime.now(timezone.utc).strftime('run-%Y%m%dT%H%M%S-%fZ')
    folder.mkdir(parents=True);print('SC29J6 REPORT',folder/'report.json',flush=True)
    native=None
    try:
        native=Native(); infer=LocalHolodeckAgent(ROOT,folder/'neural-worker').worker if a.neural else None
        report=run(native,folder,a.seed,a.seeds,a.contexts_per_seed,a.polity,infer,a.neural_contexts if infer else 0)
        print(json.dumps(report,indent=2),flush=True)
        return 0 if report['sourceStable'] else 1
    except BaseException as exc:
        atomic_json(folder/'report.json',dict(status='BLOCKED',error=str(exc),traceback=traceback.format_exc()));raise
    finally:
        if native:native.close()


if __name__=='__main__':raise SystemExit(main())
