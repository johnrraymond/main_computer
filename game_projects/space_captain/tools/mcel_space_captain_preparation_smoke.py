"""Headless generation and counterfactual checks for every legal opening flight."""
from argparse import ArgumentParser
from collections import Counter, deque
from copy import deepcopy
from datetime import datetime, timezone
from time import perf_counter
import json

from game_projects.space_captain.mcel_space_captain_preparation import generate, grade
from game_projects.space_captain.mcel_space_captain_play import Native, atomic_json
from game_projects.space_captain.tools.mcel_space_captain_origins_smoke import ROOT


def check(value, reason):
    if not value:
        raise AssertionError(reason)


def examples(plan, s):
    paths = {}
    seen = set()
    pending = deque([(0, [])])
    while pending:
        i, path = pending.popleft()
        if i in seen:
            continue
        seen.add(i)
        n = s['nodes'][i]
        if 'end' in n:
            if n['end'] not in paths:
                r = grade(plan,s['id'],path)
                check(r['result']==n['end'],'Receipt divergence')
                paths[n['end']] = path
        else:
            check(n['choices'],'Nonterminal dead end')
            pending.extend((a['next'],path+[j]) for j,a in enumerate(n['choices']))
    check(len(seen)==len(s['nodes']),'Unreachable scenario state')
    check(set(paths)=={'complete','failed'},'Exercise lacks distinct outcomes')
    return paths


def sweep(native, folder, seed, seeds, polity=0):
    counts = Counter()
    rows = []
    started = perf_counter()
    generation = 0
    for number in range(seed, seed+seeds):
        state = native.call('start',seed=number,scenario='origins',originsVersion=2)
        options = native.call('captain-legal',state=state,polity=polity)
        for move in options['orders']:
            if move['kind']!='travel':
                continue
            flight = native.call('captain-command',state=state,stateHash=options['stateHash'],
                                 polity=polity,action=move)['state']
            view = native.call('captain-view',state=flight,polity=polity)
            t = perf_counter()
            plan = generate(view)
            generation += perf_counter()-t
            twin = deepcopy(flight)
            foreign = next(n for n in twin['systems'] if n['owner']==(polity+1)%3)
            foreign['name'] += ' unseen'
            other = native.call('captain-view',state=twin,polity=polity)
            check(view==other and generate(other)==plan,'Hidden facts changed preparation')
            check(plan['directFuel']==move['fuel'],'Return minimum differs from opening leg')
            counts['flights']+=1
            arms = {}
            for s in plan['queue']:
                paths = examples(plan,s)
                counts['exercises']+=1
                counts[s['mode']]+=1
                counts['states']+=len(s['nodes'])
                arms[s['kind']]={k:v for k,v in s.items() if k not in ('nodes','assumption','title')}
                arms[s['kind']]['paths']=paths
            check(len(arms)==3,'Missing hypothesis')
            row=dict(seed=number,**plan['facts'],priority=plan['queue'][0]['kind'],arms=arms)
            rows.append(row)
            if number==seed:
                atomic_json(folder/f"system-{move['target']}.json",plan)
        print('Seed',number,dict(counts),flush=True)
    check(counts['flights']>0,'No routes tested')
    report=dict(status='PASS',seed=seed,seeds=seeds,polity=polity,**counts,
                generationMs=round(1000*generation,3),wallSeconds=round(perf_counter()-started,3),
                neuralCalls=0,preparationBenefitMeasured=False)
    atomic_json(folder/'comparisons.json',rows)
    atomic_json(folder/'report.json',report)
    return report


def main():
    p=ArgumentParser(description=__doc__)
    p.add_argument('--seed',type=int,default=62028417)
    p.add_argument('--seeds',type=int,default=10)
    p.add_argument('--polity',type=int,choices=range(3),default=0)
    args=p.parse_args()
    if args.seeds<1:p.error('Positive seed count required')
    folder=ROOT/'runtime/reports/space-captain/preparation'/datetime.now(timezone.utc).strftime('run-%Y%m%dT%H%M%S-%fZ')
    folder.mkdir(parents=True)
    print('Preparation report',folder/'report.json',flush=True)
    native=Native()
    try:
        print(json.dumps(sweep(native,folder,args.seed,args.seeds,args.polity),indent=2))
    except Exception as exc:
        atomic_json(folder/'report.json',dict(status='FAILED',error=str(exc)))
        raise
    finally:
        native.close()


if __name__=='__main__':
    main()
