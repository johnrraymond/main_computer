"""Observation-only arrival planning. Origins navigation uses one fuel per tick."""
from functools import lru_cache
from hashlib import sha256
from heapq import heappop, heappush
import json
from copy import deepcopy


def digest(obj):
    return sha256(json.dumps(obj, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def distances(graph, goals):
    costs = {}
    heap = []
    for goal in goals:
        heappush(heap, (0, goal))
    while heap:
        cost, here = heappop(heap)
        if here in costs:
            continue
        costs[here] = cost
        for there, price in graph.get(here, ()):
            if there not in costs:
                heappush(heap, (cost + price, there))
    return costs


def construct(kind, graph, start, fuel, bases, via, identity):
    rescue = kind in ('rescue','combined')
    cap = 2 if kind != 'rescue' else None
    edges = {i: sorted((j, c) for j,c in row if cap is None or c <= cap)
             for i,row in graph.items()}
    home = distances(edges, bases)
    pickup = distances(edges, [via]) if rescue else {}

    def need(i, aboard):
        if aboard:
            return home.get(i)
        if via in home and i in pickup:
            return pickup[i] + home[via]
        return None

    minimum = need(start, not rescue)
    reserve = None if minimum is None else fuel - minimum
    # One spare movement tick. Rescue additionally requires one extraction tick.
    deadline = (minimum if minimum is not None else 0) + 1 + int(rescue)
    title = 'Rescue diversion' if rescue else 'Damaged return'
    premise = (f'A distress beacon appears at System {via}. Pick up survivors there, then reach supply.'
               if rescue else 'After boarding damage, only legs of two ticks or less are possible. Reach supply.')
    if kind == 'combined':
        title = 'Rescue with damaged drives'
        premise += ' No leg may exceed two ticks.'
    nodes = []

    @lru_cache(None)
    def visit(i, left, ticks, aboard):
        idx = len(nodes)
        row = dict(system=i, fuel=left, ticks=ticks, aboard=aboard if rescue else None, choices=[])
        nodes.append(row)
        required = need(i, aboard)
        if idx == 0 and aboard and i in bases:
            row['message'] = 'Supply is already here. Choose whether to dock before the deadline.'
            for label, end in [('Dock for supply','complete'),('Remain outside until expiry','failed')]:
                row['choices'].append(dict(label=label,next=len(nodes)))
                nodes.append(dict(system=i,fuel=left,ticks=ticks if end=='complete' else 0,
                                  choices=[],end=end,message='Docked.' if end=='complete' else 'Deadline missed.'))
        elif aboard and i in bases:
            row.update(end='complete', message=f'Supply reached with {left} fuel remaining.')
        elif required is None or required > left or required + int(not aboard) > ticks:
            reason = ('No connected route.' if required is None else
                      f'Short by {required-left} fuel.' if required > left else 'Deadline missed.')
            if idx == 0:
                row['message'] = reason + ' Choose a contingency.'
                for label, end, message in [('Request assistance','complete','Assistance requested. No rescue is guaranteed.'),
                                            ('Continue unaided','failed',reason)]:
                    row['choices'].append(dict(label=label, next=len(nodes)))
                    nodes.append(dict(system=i, fuel=left, ticks=ticks, choices=[], end=end, message=message))
            else:
                row.update(end='failed', message=reason)
        else:
            if not aboard and i == via:
                row['choices'].append(dict(label='Recover survivors · 1 tick', next=visit(i,left,ticks-1,True)))
            options = sorted((cost + (need(j, aboard) if need(j, aboard) is not None else 10000),j,cost)
                             for j,cost in edges[i] if cost <= min(left,ticks))
            # Keep two best continuations and a contrasting detour.
            for total,j,cost in sorted(options[:2] + options[-1:] if len(options)>2 else options,
                                       key=lambda x:x[1]):
                row['choices'].append(dict(label=f'System {j} · {cost} fuel · {cost} ticks',
                                           next=visit(j,left-cost,ticks-cost,aboard)))
            row['choices'].append(dict(label='Hold position · 1 tick', next=visit(i,left,ticks-1,aboard)))
        return idx

    visit(start, fuel, deadline, not rescue)

    @lru_cache(None)
    def best(index):
        row = nodes[index]
        if 'end' in row:
            return row['fuel'] if row['end']=='complete' else -1
        return max(best(choice['next']) for choice in row['choices'])

    viable = sum(best(choice['next']) >= 0 for choice in nodes[0]['choices'])
    if reserve is not None and reserve >= 0 and best(0) != reserve:
        raise AssertionError('Compiled choices disagree with minimum fuel route')
    return dict(id=digest([identity,kind,nodes])[:24], kind=kind, title=title, assumption=premise,
                maxLeg=cap, waypoint=via if rescue else None, minimumFuel=minimum,
                margin=reserve, deadline=deadline, nodes=nodes,
                viableFirstMoves=viable, firstMoves=len(nodes[0]['choices']),
                mode='assistance' if reserve is None or reserve<0 else 'navigation')


def generate(view, *, generation=None, context=None, source_observation=None):
    c = view['captain']
    flight = c.get('activity') or {}
    if flight.get('kind') != 'travel' or not view.get('navigation'):
        return None
    start = flight['to']
    bases = sorted(n['id'] for n in view['systems'] if n.get('owner') == c['polity']
                   and n.get('stock',{}).get('energy',0)>0)
    graph = {}
    for leg in view['navigation']:
        a,b,cost = leg['a'],leg['b'],leg['fuel']
        if cost != leg['ticks'] or cost < 1:
            raise ValueError('Navigation cost model changed')
        graph.setdefault(a,[]).append((b,cost))
        graph.setdefault(b,[]).append((a,cost))
    costs = distances(graph,bases)
    if start not in graph:
        return None
    candidates = [(price + costs[j],j) for j,price in graph[start] if j not in bases and j in costs]
    via = min(candidates)[1] if candidates else min((j for j in graph if j!=start), default=start)
    facts = dict(captain=c['id'], origin=flight['from'], target=start, departure=flight['startedAt'],
                 arrival=flight['endsAt'], fuel=c['fuel'], supply=bases, navigation=digest(view['navigation']))
    if generation is not None:
        facts.update(generation=generation, context=context, sourceObservation=source_observation)
    identity = digest(facts)
    queue = [construct(k,graph,start,c['fuel'],bases,via,identity) for k in ('damage','rescue','combined')]
    queue.sort(key=lambda s:(s['margin'] is not None,s['margin'] or 0,s['viableFirstMoves'],s['kind']))
    return dict(schema='sc.preparation.v1',id=identity, facts=facts, clock=view['clock'],
                eta=flight['endsAt']-view['clock'], observation=digest(view),
                directFuel=costs.get(start), queue=queue, priority='Least fuel margin first')


def generate_holodeck(view, generation):
    """Generate an isolated prospective exercise on demand, not a campaign order.

    While traveling, use the real committed flight. Otherwise project one native
    legal travel alternative using the already observed cost; if none is legal,
    rehearse an emergency at the captain's current position. No hidden state.
    """
    projected = deepcopy(view)
    c = projected['captain']
    source = digest(view)
    activity = c.get('activity') or {}
    if activity.get('kind') == 'travel':
        context = 'committed-arrival'
    else:
        start = c.get('systemId')
        if start is None or not projected.get('navigation'):
            return None
        routes = sorted((a for a in view.get('legal', []) if a.get('kind') == 'travel'
                         and type(a.get('fuel')) is int and type(a.get('ticks')) is int
                         and 0 < a['fuel'] <= c['fuel'] and a['ticks'] > 0),
                        key=lambda a: (a['fuel'], a['target']))
        if routes:
            move = routes[(generation-1) % len(routes)]
            c['fuel'] -= move['fuel']
            target, ticks = move['target'], move['ticks']
            context = 'hypothetical-departure'
        else:
            target, ticks = start, 0
            context = 'local-emergency'
        c['activity'] = dict(kind='travel', **{'from':start}, to=target,
                             startedAt=view['clock'], endsAt=view['clock']+ticks)
    plan = generate(projected, generation=generation, context=context, source_observation=source)
    if plan:
        plan['selected'] = plan['queue'][(generation-1) % len(plan['queue'])]['id']
    return plan


def grade(plan, scenario_id, actions):
    exercise = next(s for s in plan['queue'] if s['id']==scenario_id)
    node = exercise['nodes'][0]
    for index in actions:
        if type(index) is not int or not 0<=index<len(node['choices']):
            raise ValueError('Invalid exercise step')
        node = exercise['nodes'][node['choices'][index]['next']]
    if 'end' not in node:
        raise ValueError('Unfinished rehearsal')
    return dict(plan=plan['id'], scenario=scenario_id, actions=actions, result=node['end'],
                fuel=node['fuel'], ticksRemaining=node['ticks'], clock=plan['clock'])


def generate_spatial_rescue(view, generation):
    """Observation-bound hypothetical distress encounter, not a live event.

    The local craft, crew and failure are generated hypotheses. Every physical
    interaction advances one simulated tick; walking is not charged separately.
    The legacy navigation generator remains available to the preparation lab.
    """
    c = view['captain']
    clock = view['clock']
    flight = c.get('activity') or {}
    fuel = c['fuel']
    if flight.get('kind') == 'travel':
        origin, target, arrival = flight['from'], flight['to'], flight['endsAt']
        context = 'committed-arrival'
    else:
        origin = c.get('systemId')
        if origin is None:
            return None
        routes = sorted((a for a in view.get('legal', []) if a.get('kind') == 'travel'
                         and type(a.get('fuel')) is int and type(a.get('ticks')) is int
                         and 0 < a['fuel'] <= fuel and a['ticks'] > 0),
                        key=lambda a: (a['fuel'], a['target']))
        if routes and view.get('navigation'):
            route = routes[(generation-1) % len(routes)]
            target, arrival, fuel = route['target'], clock + route['ticks'], fuel - route['fuel']
            context = 'hypothetical-departure'
        else:
            target, arrival, context = origin, clock, 'local-emergency'
    if target is None:
        return None
    facts = dict(captain=c['id'], origin=origin, target=target, arrival=arrival,
                 fuel=fuel, supply=sorted(n['id'] for n in view.get('systems', [])
                 if n.get('owner') == c['polity'] and n.get('stock', {}).get('energy', 0)>0),
                 generation=generation, context=context, sourceObservation=digest(view))
    identity = digest(facts)
    # Bounded generated compartment topology and interacting equipment/medical faults.
    mirror = -1 if generation % 2 else 1
    air_start = 5 + int(identity[:2], 16) % 2
    injury_start = 7 + int(identity[2:4], 16) % 2
    fault = ('relay', 'coolant')[int(identity[4:6], 16) % 2]
    door_z = -2.5 - .5 * (int(identity[6:8], 16) % 2)
    horizon = 11
    layout = {
        'rescue-power': dict(x=-4*mirror,z=2,name='Main life support controls'),
        'rescue-bypass': dict(x=-4*mirror,z=-.5,name='Emergency battery'),
        'rescue-scan': dict(x=0,z=.5,name='Fault diagnostic console'),
        'rescue-isolate': dict(x=0,z=.5,name='Fault diagnostic console'),
        'rescue-bulkhead': dict(x=0,z=door_z+.5,name='Bulkhead release'),
        'rescue-person-1': dict(x=-4*mirror,z=-4.5,name='Injured crew member'),
        'rescue-stabilize': dict(x=-4*mirror,z=-4.5,name='Injured crew member'),
        'rescue-person-2': dict(x=4*mirror,z=door_z-2,name='Trapped crew member'),
        'rescue-evacuate': dict(x=0,z=5.5,name='Shuttle airlock'),
        'rescue-abort': dict(x=0,z=5.5,name='Shuttle airlock'),
        'rescue-wait': dict(x=4*mirror,z=2,name='Observation console'),
    }
    compartment = dict(side=mirror, doorZ=door_z)
    nodes = []

    @lru_cache(None)
    def walk(ticks, air, mode, opened, mask, diagnosed, isolated, stable, health,
             outcome='', message=''):
        i = len(nodes)
        powered = mode != 'offline'
        row = dict(system=target, fuel=fuel, ticks=ticks, choices=[], message=message or
                   'Boarded the distress craft. Diagnose the fault and assess the injured crew.',
                   rescue=dict(air=air, powered=powered, powerMode=mode, bulkheadOpen=opened,
                               recovered=[j for j in (1,2) if mask & (1 << (j-1))],
                               fault=fault if diagnosed else None, isolated=isolated,
                               stabilized=stable, health=health,
                               spareParts=int(mode != 'main'), battery=int(mode != 'bypass')))
        nodes.append(row)
        if outcome:
            row['end'] = outcome
            return i
        if ticks <= 0 or (air <= 0 and mask != 3) or (health <= 0 and not mask & 1):
            reason = ('Evacuation window expired.' if ticks <= 0 else
                      'Unrecovered crew lost life support.' if air <= 0 and mask != 3 else
                      'Injured crew member deteriorated beyond recovery.')
            row.update(end='failed', message=reason)
            return i
        def option(action, label, msg, *, m=mode, o=opened, recovered=mask,
                   d=diagnosed, iso=isolated, st=stable, end=''):
            next_air = air if m != 'offline' else max(0, air-1)
            next_health = health if st or recovered & 1 else max(0,health-1)
            row['choices'].append(dict(action=action,label=label,next=walk(
                ticks-1,next_air,m,o,recovered,d,iso,st,next_health,end,msg)))
        if not diagnosed:
            option('rescue-scan','Identify life support failure',f'Diagnostic: damaged {fault}. Main repair or battery bypass possible.',d=True)
        if diagnosed and not powered:
            if not isolated:
                option('rescue-isolate',f'Isolate damaged {fault}','Fault isolated; main repair now safe.',iso=True)
            else:
                option('rescue-power','Repair main life support','Main power restored; one spare part consumed.',m='main')
            option('rescue-bypass','Connect emergency battery','Emergency oxygen restored; battery consumed.',m='bypass')
        if powered and not opened:
            option('rescue-bulkhead','Release jammed bulkhead' if mode=='main' else 'Manually release jammed bulkhead','Trapped compartment unlocked.',o=True)
        if not stable and not mask & 1:
            option('rescue-stabilize','Stabilize injured crew member','Injury stabilized; deterioration halted.',st=True)
        if stable and not mask & 1:
            option('rescue-person-1','Recover injured crew member','Injured crew member escorted to shuttle.',recovered=mask|1)
        if opened and not mask & 2:
            option('rescue-person-2','Recover trapped crew member','Trapped crew member escorted to shuttle.',recovered=mask|2)
        if mask == 3:
            option('rescue-evacuate','Launch shuttle with both survivors','Both crew members evacuated safely.',end='complete')
        else:
            option('rescue-abort','Depart without all survivors','Rescue incomplete.',end='failed')
        option('rescue-wait','Wait and observe','One tick elapsed.')
        return i

    walk(horizon,air_start,'offline',False,0,False,False,False,injury_start)
    @lru_cache(None)
    def viable(i):
        node = nodes[i]
        return node['end']=='complete' if 'end' in node else any(viable(a['next']) for a in node['choices'])
    count = sum(viable(a['next']) for a in nodes[0]['choices'])
    if not count:
        raise AssertionError('Generated rescue has no successful trajectory')
    scenario = dict(id=digest([identity,layout,compartment,nodes])[:24],kind='spatial-rescue',
                    title=f'Distress craft · System {target}',
                    assumption='Hypothetical distress signal on arrival. Diagnose the fault, choose main repair or battery bypass, stabilize the injured survivor, and evacuate both crew. Oxygen and injury deteriorate until addressed. Each interaction advances one tick.',
                    layout=layout,compartment=compartment,nodes=nodes,deadline=horizon,minimumFuel=None,margin=None,
                    viableFirstMoves=count,firstMoves=len(nodes[0]['choices']),mode='spatial-rescue')
    return dict(schema='sc.preparation.v1',id=identity,facts=facts,clock=clock,eta=arrival-clock,
                observation=digest(view),directFuel=None,queue=[scenario],selected=scenario['id'],
                priority='Playable local rescue')
