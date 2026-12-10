"""SC15D objective/realization separation. Static energy-path bound only.
Uses SC14B's pinned nominal per-route limit and fee, not a new tick law.
"""
from dataclasses import dataclass, asdict
import math

@dataclass(frozen=True)
class SupplyObjective:
    polity: int
    target: int
    good: str = 'energy'
    minimum_coverage: float = 1.0


def progress(objective, flow):
    row=next((r for r in flow['network']['rows'] if r['id']==objective.target and r['g']==objective.good),None)
    if row is None or row['d']<=0: return {'status':'UNKNOWN','coverage':None,'unmet':None}
    available=max(0,row['q']+row['incoming']-row['outgoing']-row['fees'])
    return {'status':'NOMINAL_ONLY','coverage':min(1,available/row['d']),'unmet':max(0,objective.minimum_coverage*row['d']-available),'demand':row['d']}


def path_bound(objective, state, flow, path):
    """Optimistic single-path upper bound under fixed production/demand,
    no alternative incoming routes or new actions. Unknown is never rejected.
    Ignores competing outgoing flows/lane use; cannot prove feasibility.
    """
    path=tuple(path);result={'objective':asdict(objective),'path':list(path),'scope':'fixed nominal SC14B energy path; no other new actions; not physical tick proof'}
    def unknown(reason): return result|{'status':'UNKNOWN','reason':reason}
    if objective.good!='energy' or not 0<objective.minimum_coverage<=1 or len(path)<2 or len(set(path))!=len(path) or path[-1]!=objective.target:return unknown('unsupported objective/path')
    rows={r['id']:r for r in flow['network']['rows'] if r['g']=='energy'};nodes={n['id']:n for n in state['systems']}
    if not all(i in rows and i in nodes and nodes[i]['owner']==objective.polity for i in path):return unknown('ownership or flow evidence')
    if any(nodes[i]['blockadedUntil']>state['t'] for i in path):return unknown('blockade may change')
    lanes={frozenset((l['a'],l['b'])):l['capacity'] for l in state['links']};edges=list(zip(path,path[1:]));
    if not all(frozenset(e) in lanes for e in edges):return unknown('missing lane')
    if any(r['g']=='energy' and r['j'] in path and (r['i'],r['j']) not in edges for r in state['routes']):return unknown('additional incoming route: single-path bound not applicable')
    target=rows[path[-1]];d=target['d'];
    if d<=0:return unknown('no positive target demand')
    incoming=0;hops=[]
    for i,j in edges:
        r=rows[i];out=max(0,min(4,lanes[frozenset((i,j))],incoming+r['q']-r['d']-1));hops.append({'source':i,'target':j,'maximum':out});incoming=out
    maximum=target['q']+incoming;coverage=min(1,maximum/d);required=objective.minimum_coverage*d
    return result|{'status':'PATH_INADEQUATE' if maximum+1e-12<required else 'NOT_RULED_OUT','maximumAvailable':maximum,'required':required,'maximumCoverage':coverage,'hops':hops,'reason':'upper bound below target' if maximum<required else 'upper bound is not feasibility proof'}


def compact_transient(rows,t):
    """Experimental numeric context, same suffix/question, no invented costs."""
    def num(x):
        if x is None:return '?'
        if not isinstance(x,(float,int)) or not math.isfinite(x):raise ValueError('invalid transient number')
        return f'{x:.6g}'
    p=t['objectiveProgress'];cost=t.get('remainingCost') or {};o=t['objective']
    prefix=(f"Intention {t['status']} {o['good']} to system {o['target']}; coverage {num(p['coverage'])}/{num(t['minimumCoverage'])}; "
            f"unmet {num(p['unmet'])}; stages {t['completedStages']}/{t['totalStages']}; "
            f"continue-stop utility {num(t.get('continuationValue'))}; delay utility {num(t.get('delayCost'))}; "
            f"stop utility {num(t.get('abandonmentValue'))}; install credits {num(cost.get('immediateCommerceCreditDelta'))}; reversal cost {num(t.get('reversalCost'))}. ")
    return [[i,k,prefix+s] for i,k,s in rows]
