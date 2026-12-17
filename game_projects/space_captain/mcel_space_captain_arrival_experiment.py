"""SC29J6: isolated, finite encounter laboratory, not native game mechanics.

Only the observation and travel costs are native. Local actors, cargo, law and
payoffs are explicitly experimental hypotheses. No live commands are executed.
"""
from dataclasses import dataclass, asdict, replace
from itertools import product
from random import Random
import json

from game_projects.space_captain.mcel_space_captain_preparation import digest, distances

FIELDS = {'inhabited': (False, True), 'rival': ('none', 'cooperative', 'competitive'),
          'shortage': (False, True), 'hazard': (False, True), 'discovery': (False, True),
          'objective': ('trade', 'alliance', 'relief', 'survey', 'joint')}
HORIZON = 3


def context(view, seed):
    c = view['captain']; flight = c['activity']; target = flight['to']
    known = next((x for x in view['systems'] if x['id'] == target), {})
    graph = {}
    for e in view['navigation']:
        graph.setdefault(e['a'], []).append((e['b'], e['fuel']))
        graph.setdefault(e['b'], []).append((e['a'], e['fuel']))
    bases = [x['id'] for x in view['systems'] if x.get('owner') == c['polity'] and x.get('stock', {}).get('energy', 0)>0]
    reserve = distances(graph, bases).get(target)
    # Existing surveyed ownership is never replaced with a fictional civilization.
    can_inhabit = known.get('level') != 'surveyed'
    key = digest(view)
    rng = Random(int(digest([seed, key])[:16], 16))
    return dict(id=key, seed=seed, target=target, polity=c['polity'], arrival=flight['endsAt'],
                fuel=c['fuel'], returnFuel=reserve, observedDestination=known,
                mayHypothesizeIndependent=can_inhabit, hypotheticalCargo=rng.randint(2, 5),
                hypotheticalLocalFuel=rng.randint(2, 5), hypotheticalPopulation=rng.randint(3, 6),
                hypotheticalRivalCargo=rng.randint(1, 4), hypotheticalLocalFood=rng.randint(2, 5),
                hypotheticalAlignmentThreshold=rng.randint(2, 4))


def validate(ctx, p):
    if not isinstance(p, dict) or set(p) != set(FIELDS):
        raise ValueError('proposal must contain exactly the six composition fields')
    for k, vals in FIELDS.items():
        if not any(type(p[k]) is type(v) and p[k] == v for v in vals):
            raise ValueError('unsupported value: '+k)
    i, r, sh, h, d, o = (p[k] for k in FIELDS)
    if i and not ctx['mayHypothesizeIndependent']:
        raise ValueError('independent settlement conflicts with surveyed facts')
    if (sh or h or o in ('trade', 'alliance', 'relief')) and not i:
        raise ValueError('local crisis or diplomacy requires settlement')
    if o == 'relief' and not (sh or h): raise ValueError('relief requires a need')
    if o == 'survey' and not d: raise ValueError('survey requires discovery')
    if o == 'joint' and (r == 'none' or not (d or h or sh)):
        raise ValueError('joint activity requires counterpart and shared task')
    return dict(p)


@dataclass(frozen=True)
class State:
    tick: int; fuel: int; cargo: int; stock: int; food: int; population: int
    hazard: int; trust: int; rival_trust: int; rival_cargo: int
    access: str = 'none'; discovered: bool = False; joint: bool = False
    left: bool = False; player_aid: int = 0; rival_aid: int = 0
    consumed_food: int = 0; repairs: int = 0; rival_repairs: int = 0
    spent_supplies: int = 0; rival_discovered: bool = False


def initial(c, p):
    return State(0, c['fuel'], c['hypotheticalCargo'], c['hypotheticalLocalFuel'] if p['inhabited'] else 0,
                 (1 if p['shortage'] else c['hypotheticalLocalFood'] + HORIZON) if p['inhabited'] else 0,
                 c['hypotheticalPopulation'] if p['inhabited'] else 0, int(p['hazard'])*2,
                 0, 0, c['hypotheticalRivalCargo'] if p['rival'] != 'none' else 0)


def legal(c, p, s):
    if s.tick >= HORIZON: return []
    if s.left: return ['absent']
    a = ['wait']
    if c['returnFuel'] is not None and s.fuel >= c['returnFuel']: a += ['withdraw']
    if s.population and p['inhabited']:
        if s.cargo and s.stock and s.access != 'rival': a += ['trade']
        if s.cargo and p['shortage']: a += ['aid']
        if s.cargo and s.hazard: a += ['repair']
        if s.cargo and s.access == 'none': a += ['offer']
        if s.cargo >= 2 and s.access == 'none': a += ['generous_offer']
        if s.access == 'player' and s.stock: a += ['resupply']
    if p['discovery'] and not s.discovered and not (p['rival']=='competitive' and s.rival_discovered): a += ['survey']
    if p['rival'] == 'cooperative' and not s.joint and s.rival_cargo and s.cargo and (s.hazard or p['discovery'] or p['shortage']): a += ['joint']
    return a


def step(c, p, s, a):
    if a not in legal(c, p, s): raise ValueError('illegal action')
    t = s; events = []
    if a == 'withdraw':
        t = replace(t, fuel=t.fuel-c['returnFuel'], left=True)
    elif a == 'trade': t = replace(t, cargo=t.cargo-1, stock=t.stock-1, fuel=t.fuel+1, food=t.food+1, trust=t.trust+1)
    elif a == 'aid': t = replace(t, cargo=t.cargo-1, food=t.food+1, trust=t.trust+2, player_aid=t.player_aid+1)
    elif a == 'repair': t = replace(t, cargo=t.cargo-1, hazard=t.hazard-1, trust=t.trust+2, repairs=t.repairs+1, spent_supplies=t.spent_supplies+1)
    elif a in ('offer','generous_offer'):
        cost, benefit = (1,1) if a=='offer' else (2,3)
        if t.trust+benefit >= c['hypotheticalAlignmentThreshold'] and t.trust+benefit > t.rival_trust:
            t = replace(t, cargo=t.cargo-cost, food=t.food+cost, access='player', trust=t.trust+benefit)
            events.append('local-authority-accepts-player')
        else: events.append('local-authority-declines-player')
    elif a == 'resupply': t = replace(t, stock=t.stock-1, fuel=t.fuel+1)
    elif a == 'survey': t = replace(t, discovered=True)
    elif a == 'joint':
        # Two supply units go to a single task, never simultaneously to food and repairs.
        fixed=min(2,t.hazard); fed=2 if not fixed and p['shortage'] else 0
        t = replace(t, cargo=t.cargo-1, rival_cargo=t.rival_cargo-1, joint=True,
                    food=t.food+fed, hazard=t.hazard-fixed,
                    discovered=t.discovered or (not fixed and not fed and p['discovery']), trust=t.trust+1,
                    repairs=t.repairs+fixed, spent_supplies=t.spent_supplies+2-fed)
    # Independent counterpart acts even if the focal captain waits or departs.
    # This is a transparent experimental response policy, not trained intelligence.
    rival = 'wait'
    if p['rival'] != 'none' and t.rival_cargo and t.population:
        if t.hazard:
            rival = 'repair'; t = replace(t, rival_cargo=t.rival_cargo-1, hazard=t.hazard-1,
                                         rival_trust=t.rival_trust+2, rival_repairs=t.rival_repairs+1, spent_supplies=t.spent_supplies+1)
        elif p['rival']=='competitive' and t.access=='none' and t.rival_trust+1 >= c['hypotheticalAlignmentThreshold'] and t.rival_trust+1>t.trust:
            rival = 'offer'; t = replace(t, rival_cargo=t.rival_cargo-1, food=t.food+1,
                                        rival_trust=t.rival_trust+1, access='rival')
        elif t.food <= 1 or (p['rival']=='competitive' and t.access=='none'):
            rival = 'aid'; t = replace(t, rival_cargo=t.rival_cargo-1, food=t.food+1,
                                       rival_trust=t.rival_trust+2, rival_aid=t.rival_aid+1)
    if rival=='wait' and p['rival']!='none' and p['discovery'] and not t.rival_discovered and not (p['rival']=='competitive' and t.discovered):
        rival='survey'; t=replace(t,rival_discovered=True)
    if p['inhabited'] and t.population:
        eat = min(1,t.food)
        t = replace(t, food=t.food-eat, consumed_food=t.consumed_food+eat,
                    population=max(0,t.population-int(not eat)-int(t.hazard>0)))
        if not t.population: t = replace(t, access='none')
    t = replace(t, tick=t.tick+1)
    if min(t.fuel,t.cargo,t.stock,t.food,t.population,t.hazard,t.rival_cargo)<0:
        raise AssertionError('negative resource')
    assert t.fuel+t.stock+(c['returnFuel'] if t.left else 0)==s.fuel+s.stock+(c['returnFuel'] if s.left else 0), 'fuel conservation'
    def supplies(x): return x.cargo+x.rival_cargo+x.food+x.consumed_food+x.spent_supplies
    assert supplies(t)==supplies(s), 'supply conservation'
    return t, dict(player=a,rival=rival,events=events,state=asdict(t))


def outcome(c, p, start, s):
    safe = s.left or (c['returnFuel'] is not None and s.fuel >= c['returnFuel'])
    objective = {'trade': s.fuel+(c['returnFuel'] if s.left else 0)>start.fuel, 'alliance': s.access=='player',
                 'relief': s.population==start.population and (not p['hazard'] or s.hazard==0) and (s.player_aid+s.repairs>0 or s.joint),
                 'survey': s.discovered, 'joint': s.joint}[p['objective']]
    return dict(success=bool(safe and objective), safe=safe, objectiveMet=bool(objective),
                survivors=s.population, fuel=s.fuel, cargo=s.cargo, localFuel=s.stock, localFood=s.food,
                access=s.access, discovery=s.discovered, rivalDiscovery=s.rival_discovered, joint=s.joint, hazard=s.hazard)


def evaluate(c, proposal, retain=True):
    p = validate(c, proposal); start = initial(c,p)
    terminal = []; visits = 0
    def walk(s, path):
        nonlocal visits
        visits += 1
        if s.tick >= HORIZON:
            o = outcome(c,p,start,s); terminal.append((o,path)); return
        for a in legal(c,p,s):
            t, event = step(c,p,s,a); walk(t,path+[event])
    walk(start,[])
    # Signature excludes wording and identity; different outcome sets are substantive.
    signatures = {json.dumps(o,sort_keys=True) for o,_ in terminal}
    successes = [(o,path) for o,path in terminal if o['success']]
    fails = [(o,path) for o,path in terminal if not o['success']]
    def ranking(item):
        o,_=item; return (o['success'],o['safe'],o['survivors'],o['fuel'],o['cargo'])
    best = max(terminal,key=ranking); worst = min(terminal,key=ranking)
    first = {path[0]['player'] for _,path in successes if path}
    other = {path[0]['player'] for _,path in fails if path}
    result = dict(proposal=p, viable=bool(successes), significant=bool(successes and (other-first)),
                  statesVisited=visits, terminalPaths=len(terminal), successPaths=len(successes),
                  distinctOutcomes=len(signatures), outcomeDigest=digest(sorted(signatures)),
                  successfulFirstActions=sorted(first), unsuccessfulFirstActions=sorted(other),
                  rivalActed=any(e['rival']!='wait' for _,path in terminal for e in path),
                  alliancePossible=any(o['access']=='player' for o,_ in terminal),
                  rivalAlliancePossible=any(o['access']=='rival' for o,_ in terminal),
                  best=best[0], worst=worst[0])
    if retain: result.update(initial=asdict(start), bestTrajectory=best[1], worstTrajectory=worst[1],
                             trajectories=[dict(outcome=o,steps=path) for o,path in terminal])
    return result


def select_qualified(results):
    """Shared B/D selector. Outcome count is an uncalibrated diversity heuristic."""
    qualified=[r for r in results if r.get('viable') and r.get('significant')]
    return max(qualified,key=lambda r:(r['distinctOutcomes'],r['alliancePossible'],r['rivalActed'])) if qualified else None


def mathematical(c):
    # Four proposals per context, like the neural pool. Compatibility screening
    # is part of the mathematical composition method, not a hidden oracle.
    rng = Random(int(digest([c['id'],'math'])[:16],16))
    candidates = []
    for values in product(*FIELDS.values()):
        p = dict(zip(FIELDS,values))
        try: validate(c,p)
        except ValueError: continue
        candidates.append(p)
    rng.shuffle(candidates)
    # Distinct objectives first; fill remaining slots with other compositions.
    pool=[]; seen=set()
    for p in candidates:
        if p['objective'] not in seen:
            pool.append(p); seen.add(p['objective'])
        if len(pool)==4: break
    for p in candidates:
        if len(pool)==4: break
        if p not in pool: pool.append(p)
    results=[evaluate(c,p,False) for p in pool]
    chosen=select_qualified(results)
    if chosen is None:
        return dict(status='REJECTED',reason='no viable and consequential proposal',candidatesEvaluated=len(pool),candidateSummaries=results)
    result=evaluate(c,chosen['proposal'])
    result.update(status='EVALUATED',candidatesEvaluated=len(pool),candidateSummaries=results)
    return result
