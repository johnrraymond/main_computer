"""SC29J7D5: compose existing D4 mechanics into shared-state encounters.

Experimental only: two independently defined components, shared time and service
supplies, optional semantic cross-dependencies, exhaustive bounded state graph.
No scripted winning path and no changes to authoritative campaign state.
"""
from functools import lru_cache
from itertools import combinations
from random import Random

from game_projects.space_captain.mcel_space_captain_diversity import FAMILIES
from game_projects.space_captain.mcel_space_captain_preparation import digest

# Reusable affordances rather than pair-specific scenario scripts. A station
# blackout removes power from equipment in the other component. A coolant leak
# blocks close-contact work until the source is sealed. All pairs also compete
# for the same service supplies and elapsed decision ticks.
POWERED = {'scientific-survey': ('calibrate',), 'medical-quarantine': ('test',),
           'missing-expedition': ('beacon',), 'environmental-containment': ('flush',),
           'derelict-salvage': ('recorder',)}
CLOSE_CONTACT = {'medical-quarantine': ('treat',), 'derelict-salvage': ('cargo',),
                 'commercial-exchange': ('exchange',), 'diplomatic-mediation': ('ratify',)}


def generate_compound(view, generation):
    if type(generation) is not int or generation < 1:
        raise ValueError('Invalid generation')
    observation = digest(view)
    pairs = list(combinations(sorted(FAMILIES), 2))
    Random(observation).shuffle(pairs)
    # One deterministic, non-repeating cycle for a fixed observation. No family
    # selector is supplied by the caller. Failed candidates are NOT hidden.
    pair = pairs[(generation - 1) % len(pairs)]
    return compile_pair(view, generation, pair)


def compile_pair(view, generation, pair):
    captain = view['captain']; flight = captain.get('activity') or {}
    traveling = flight.get('kind') == 'travel'
    origin = flight['from'] if traveling else captain['systemId']
    target = flight['to'] if traveling else origin
    arrival = flight['endsAt'] if traveling else view['clock']
    family = '+'.join(pair)
    facts = dict(captain=captain['id'], origin=origin, target=target, arrival=arrival,
                 fuel=captain['fuel'], supply=[], generation=generation,
                 context='committed-arrival' if traveling else 'local-emergency',
                 sourceObservation=digest(view), family=family)
    identity = digest(facts); rng = Random(identity)
    initial = {}; goal = {}; maximum = {}; decay = []; tasks = {}; links = []
    def key(i, name): return f'{i+1}-{name}'
    for i, name in enumerate(pair):
        spec = FAMILIES[name]
        initial.update({key(i,k):v for k,v in spec['initial'].items()})
        goal.update({key(i,k):v for k,v in spec['goal'].items()})
        maximum.update({key(i,k):v for k,v in spec.get('maximum',{}).items()})
        for k in spec['decay']:
            decay.append(key(i,k)); initial[key(i,k)] += 3 + rng.randrange(2)
        for name,t in spec['tasks'].items():
            tasks[key(i,name)] = dict(label=t['label'], station=t['station'],
                need=tuple(key(i,k) for k in t['need']),
                min_resource=tuple((key(i,k),v) for k,v in t['min_resource']),
                effects=tuple((key(i,k),v) for k,v in t['effects']), cost=t['cost'])
    for i, name in enumerate(pair):
        j=1-i; other=pair[j]
        if name=='station-power':
            for action in POWERED.get(other,()):
                t=tasks[key(j,action)]; t['min_resource'] += ((key(i,'bus'),1),)
                links.append(dict(action=key(j,action),requires=key(i,'bus'),reason='Shared electrical supply'))
        if name=='environmental-containment':
            for action in CLOSE_CONTACT.get(other,()):
                t=tasks[key(j,action)];t['need'] += (key(i,'seal'),)
                links.append(dict(action=key(j,action),requires=key(i,'seal'),reason='Safe access after leak isolation'))
    # Bounded, randomized conditions. Three mandatory actions per component
    # plus departure; optional interventions compete for the limited budget.
    budget = 4 + rng.randrange(2); deadline = 9 + rng.randrange(2)
    keys=tuple(sorted(initial)); names=tuple(tasks)
    positions=[(-4.5,2),(4.5,2),(-4.5,-1),(4.5,-1),(-4.5,-4),(4.5,-4),(-1.5,-4),(1.5,-4),(0,-1)]
    rng.shuffle(positions)
    layout={f'compose-{k}':dict(x=x,z=z,name=tasks[k]['station']) for k,(x,z) in zip(names,positions)}
    x,z=positions[len(names)];layout['compose-wait']=dict(x=x,z=z,name='Observation console')
    layout['compose-depart']=dict(x=0,z=5.5,name='Shuttle airlock')
    objectives=[FAMILIES[n]['objective'] for n in pair]
    objective=' '.join(objectives)
    nodes=[]
    def achieved(state):
        return all(state[k]>=v for k,v in goal.items()) and all(state[k]<=v for k,v in maximum.items())
    @lru_cache(None)
    def visit(ticks, values, left, done, outcome=''):
        state=dict(zip(keys,values)); idx=len(nodes)
        fuel=captain['fuel']+sum(state.get(key(i,'fuel'),0) for i in range(2))
        row=dict(system=target,fuel=fuel,ticks=ticks,choices=[],message=objective,
                 encounter=dict(**state,serviceSupplies=left,completed=list(done)))
        nodes.append(row)
        if outcome or ticks<=0 or any(state[k]<=0 for k in decay):
            row.update(end=outcome or 'failed',message='Both objectives secured.' if outcome=='complete' else 'Withdrawn or critical condition exhausted.')
            return idx
        def move(action,label,updates=(),cost=0,done_next=done,depart=False):
            new=dict(state)
            for k,v in updates:new[k]+=v
            for k in decay:new[k]=max(0,new[k]-1)
            end=('complete' if achieved(new) and all(new[k]>0 for k in decay) else 'failed') if depart else ''
            row['choices'].append(dict(action=action,label=label,next=visit(ticks-1,tuple(new[k] for k in keys),left-cost,done_next,end)))
        for name,t in tasks.items():
            if name in done or t['cost']>left or not set(t['need'])<=set(done):continue
            if not all(state[k]>=v for k,v in t['min_resource']):continue
            if any(state[k]+v<0 for k,v in t['effects']):continue
            move('compose-'+name,t['label'],t['effects'],t['cost'],tuple(sorted((*done,name))))
        move('compose-wait','Wait and observe')
        move('compose-depart','Depart with both objectives secured' if achieved(state) else 'Withdraw before completing both objectives',depart=True)
        return idx
    visit(deadline,tuple(initial[k] for k in keys),budget,())
    @lru_cache(None)
    def counts(i):
        n=nodes[i]
        if 'end' in n:return (int(n['end']=='complete'),int(n['end']=='failed'))
        sub=[counts(c['next']) for c in n['choices']]
        return tuple(sum(x[j] for x in sub) for j in range(2))
    wins,losses=counts(0)
    if not wins or not losses:raise ValueError('Compound candidate lacks a success or failure trajectory: '+family)
    first=[counts(c['next'])[0] for c in nodes[0]['choices']]
    scenario=dict(id=digest([identity,nodes,layout])[:24],kind='spatial-composed',family=family,
        components=list(pair), title=' + '.join(FAMILIES[n]['title'] for n in pair),
        assumption='Hypothetical co-located conditions. Shared service supplies and decision clock. '+objective,
        objective=objective,goal=goal,maximum=maximum,layout=layout,nodes=nodes,deadline=deadline,
        minimumFuel=None,margin=None,viableFirstMoves=sum(v>0 for v in first),firstMoves=len(first),mode='spatial-composed',
        composition=dict(components=list(pair),sharedBudget=budget,deadline=deadline,decay=decay,crossDependencies=links,
                         decisionStates=len(nodes),successfulPaths=wins,failedPaths=losses,
                         viableFirstActions=[c['action'] for c,v in zip(nodes[0]['choices'],first) if v]))
    return dict(schema='sc.preparation.v1',id=identity,facts=facts,clock=view['clock'],eta=arrival-view['clock'],observation=digest(view),directFuel=None,queue=[scenario],selected=scenario['id'],priority='Compound encounter experiment')
