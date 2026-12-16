"""Observation-only arrival planning. Origins navigation uses one fuel per tick."""
from functools import lru_cache
from hashlib import sha256
from heapq import heappop, heappush
import json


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


def generate(view):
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
    candidates = [(price + costs[j],j) for j,price in graph[start] if j not in bases and j in costs]
    via = min(candidates)[1] if candidates else min(j for j in graph if j!=start)
    facts = dict(captain=c['id'], origin=flight['from'], target=start, departure=flight['startedAt'],
                 arrival=flight['endsAt'], fuel=c['fuel'], supply=bases, navigation=digest(view['navigation']))
    identity = digest(facts)
    queue = [construct(k,graph,start,c['fuel'],bases,via,identity) for k in ('damage','rescue','combined')]
    queue.sort(key=lambda s:(s['margin'] is not None,s['margin'] or 0,s['viableFirstMoves'],s['kind']))
    return dict(schema='sc.preparation.v1',id=identity, facts=facts, clock=view['clock'],
                eta=flight['endsAt']-view['clock'], observation=digest(view),
                directFuel=costs.get(start), queue=queue, priority='Least fuel margin first')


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
