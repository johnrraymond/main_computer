"""SC29J7D4: bounded compositional encounter laboratory, not live events.

Each scenario has different goals and causal rules. One shared finite-state
compiler enumerates legal decisions, with resource costs, ongoing conditions,
prerequisites and deadline. Layout is merely a presentation of those decisions.
"""
from functools import lru_cache
from random import Random
from game_projects.space_captain.mcel_space_captain_preparation import digest


def task(label, station, *, need=(), min_resource=(), effects=(), cost=0):
    return dict(label=label, station=station, need=need, min_resource=min_resource,
                effects=effects, cost=cost)


# Effects add integer quantities. A task can be used once; dependencies are
# state predicates, not a prescribed sequence. The initial local facts are
# explicit hypotheses, never facts obtained from an unseen native location.
FAMILIES = {
    'scientific-survey': dict(title='Unstable scientific anomaly', objective='Return with a usable sample and calibrated observations.',
        initial=dict(signal=0, sample=0, calibration=0, stability=7), decay=('stability',), goal=dict(signal=1,sample=1,calibration=1),
        tasks=dict(scan=task('Survey the anomaly','Sensor console',effects=(('signal',1),)),
                   calibrate=task('Calibrate instruments','Instrument rack',effects=(('calibration',1),)),
                   sample=task('Collect a shielded sample','Sample chamber',need=('scan','calibrate'),effects=(('sample',1),),cost=1),
                   stabilize=task('Stabilize containment field','Field controls',effects=(('stability',3),),cost=1))),
    'commercial-exchange': dict(title='Independent merchant exchange', objective='Acquire two units of fuel while retaining at least one supply unit.',
        initial=dict(fuel=0, supplies=3, manifest=0, quote=0), decay=(), goal=dict(fuel=2,supplies=1),
        tasks=dict(inspect=task('Verify merchant manifest','Customs desk',effects=(('manifest',1),)),
                   quote=task('Negotiate a fair price','Merchant',need=('inspect',),effects=(('quote',1),)),
                   exchange=task('Exchange two supply units for two fuel','Cargo depot',min_resource=(('supplies',2),),need=('quote',),effects=(('supplies',-2),('fuel',2))),
                   rush=task('Accept emergency price: three supplies','Fuel dispenser',min_resource=(('supplies',3),),effects=(('supplies',-3),('fuel',2))))),
    'derelict-salvage': dict(title='Unstable derelict salvage', objective='Recover the flight recorder and recoverable cargo before structural failure.',
        initial=dict(recorder=0,cargo=0,integrity=7,secure=0), decay=('integrity',), goal=dict(recorder=1,cargo=1),
        tasks=dict(anchor=task('Anchor the damaged hull','Docking controls',effects=(('secure',1),('integrity',2)),cost=1),
                   recorder=task('Recover flight recorder','Data vault',effects=(('recorder',1),)),
                   cargo=task('Extract the cargo','Salvage bay',need=('anchor',),effects=(('cargo',1),)),
                   brace=task('Install structural brace','Engineering rack',effects=(('integrity',3),),cost=1))),
    'missing-expedition': dict(title='Missing surface expedition', objective='Locate the missing survey team and establish a safe extraction route.',
        initial=dict(location=0,route=0,team=0,weather=7), decay=('weather',), goal=dict(team=1,route=1),
        tasks=dict(beacon=task('Triangulate emergency beacon','Receiver',effects=(('location',1),)),
                   tracks=task('Inspect survey team records','Survey desk',effects=(('location',1),)),
                   route=task('Survey safe landing route','Navigation station',min_resource=(('location',1),),effects=(('route',1),)),
                   extract=task('Dispatch extraction shuttle','Shuttle control',need=('route',),effects=(('team',1),),cost=1))),
    'medical-quarantine': dict(title='Unknown illness at a station', objective='Identify the illness, isolate the outbreak and treat the patients.',
        initial=dict(diagnosis=0,isolated=0,treated=0,health=6), decay=('health',), goal=dict(diagnosis=1,isolated=1,treated=1),
        tasks=dict(test=task('Analyze clinical samples','Medical laboratory',effects=(('diagnosis',1),)),
                   isolate=task('Establish quarantine','Medical ward',effects=(('isolated',1),),cost=1),
                   treat=task('Administer targeted treatment','Patient',need=('test','isolate'),effects=(('treated',1),('health',2)),cost=1),
                   support=task('Provide supportive care','Treatment station',effects=(('health',3),),cost=1))),
    'station-power': dict(title='Station infrastructure blackout', objective='Restore communications and habitat power with finite repair supplies.',
        initial=dict(bus=0,habitat=0,communications=0,heat=6), decay=('heat',), goal=dict(habitat=1,communications=1),
        tasks=dict(repair=task('Repair distribution bus','Distribution panel',effects=(('bus',1),),cost=2),
                   bypass=task('Reroute auxiliary power','Auxiliary switchboard',effects=(('bus',1),),cost=1),
                   habitat=task('Reconnect habitat power','Habitat controller',min_resource=(('bus',1),),effects=(('habitat',1),('heat',2))),
                   comms=task('Reconnect communications','Communications relay',min_resource=(('bus',1),),effects=(('communications',1),)))),
    'environmental-containment': dict(title='Industrial coolant contamination', objective='Stop the leak and remove contaminants from the occupied area.',
        initial=dict(leak=1,contaminant=3,exposure=7,identified=0), decay=('exposure',), goal=dict(identified=1), maximum=dict(leak=0,contaminant=0),
        tasks=dict(trace=task('Trace the contamination source','Sensor bank',effects=(('identified',1),)),
                   seal=task('Seal the damaged coolant line','Isolation valve',need=('trace',),effects=(('leak',-1),),cost=1),
                   flush=task('Flush contaminated compartment','Filtration unit',need=('seal',),effects=(('contaminant',-3),),cost=1),
                   shield=task('Deploy temporary protective barrier','Safety locker',effects=(('exposure',3),),cost=1))),
    'diplomatic-mediation': dict(title='Dispute between independent factions', objective='Obtain consent from both factions and ratify a mutual agreement.',
        initial=dict(a=0,b=0,agreement=0,tension_margin=6), decay=('tension_margin',), goal=dict(a=1,b=1,agreement=1),
        tasks=dict(a=task('Hear the first faction’s terms','First representative',effects=(('a',1),)),
                   b=task('Hear the second faction’s terms','Second representative',effects=(('b',1),)),
                   ratify=task('Ratify joint agreement','Neutral mediator',need=('a','b'),effects=(('agreement',1),)),
                   relief=task('Provide shared relief to de-escalate','Relief depot',effects=(('tension_margin',3),),cost=1))),
}
SAMPLE = ('rescue', *FAMILIES, 'alliance')


def generate_composed(view, generation, family):
    spec = FAMILIES[family]
    captain = view['captain']; flight = captain.get('activity') or {}
    traveling = flight.get('kind') == 'travel'
    origin = flight['from'] if traveling else captain['systemId']
    target = flight['to'] if traveling else origin
    arrival = flight['endsAt'] if traveling else view['clock']
    facts = dict(captain=captain['id'], origin=origin, target=target, arrival=arrival,
                 fuel=captain['fuel'], supply=[], generation=generation,
                 context='committed-arrival' if traveling else 'local-emergency', sourceObservation=digest(view), family=family)
    identity = digest(facts); rng = Random(identity)
    initial = dict(spec['initial']); keys = sorted(initial)
    # Generated margin and service supplies vary with the observed context,
    # but not so far that a known feasible composition is made impossible.
    for key in spec['decay']: initial[key] += rng.randrange(2)
    budget = 3 + rng.randrange(2); deadline = 7 + rng.randrange(2)
    tasks = spec['tasks']; names = tuple(tasks); positions = [(-4,2),(4,2),(-4,-3),(4,-3),(0,-3)]
    rng.shuffle(positions)
    layout = {f'compose-{k}':dict(x=x,z=z,name=tasks[k]['station']) for k,(x,z) in zip(names,positions)}
    layout['compose-wait']=dict(x=positions[len(names)][0],z=positions[len(names)][1],name='Observation console')
    layout['compose-depart']=dict(x=0,z=5.5,name='Shuttle airlock')
    nodes=[]
    def achieved(state):
        return all(state[k]>=v for k,v in spec['goal'].items()) and all(state[k]<=v for k,v in spec.get('maximum',{}).items())
    @lru_cache(None)
    def visit(ticks, values, left, done, outcome='', message=''):
        state=dict(zip(keys,values)); idx=len(nodes)
        row=dict(system=target,fuel=captain['fuel']+state.get('fuel',0),ticks=ticks,choices=[],message=message or spec['objective'],
                 encounter=dict(**state, serviceSupplies=left, completed=list(done)))
        nodes.append(row)
        if outcome or ticks<=0 or any(state[k]<=0 for k in spec['decay']):
            row.update(end=outcome or 'failed',message=message if outcome else 'Encounter window expired or critical condition exhausted.')
            return idx
        def move(action,label,updates=(),cost=0,done_next=done,end=''):
            new=dict(state)
            for k,v in updates:new[k]+=v
            for k in spec['decay']:new[k]=max(0,new[k]-1)
            # A completed objective can be secured by departing before expiry.
            row['choices'].append(dict(action=action,label=label,next=visit(ticks-1,tuple(new[k] for k in keys),left-cost,done_next,end,label)))
        for name,t in tasks.items():
            if name in done or t['cost']>left or not set(t['need'])<=set(done):continue
            if not all(state[k]>=v for k,v in t['min_resource']):continue
            if any(state[k]+v<0 for k,v in t['effects']):continue
            move('compose-'+name,t['label'],t['effects'],t['cost'],tuple(sorted((*done,name))))
        move('compose-wait','Wait and observe')
        move('compose-depart','Depart with objective secured' if achieved(state) else 'Withdraw before completing objective',end='complete' if achieved(state) else 'failed')
        return idx
    visit(deadline,tuple(initial[k] for k in keys),budget,())
    @lru_cache(None)
    def viable(i):
        n=nodes[i];return n['end']=='complete' if 'end' in n else any(viable(c['next']) for c in n['choices'])
    if not viable(0):raise ValueError('No viable trajectory for '+family)
    scenario=dict(id=digest([identity,nodes,layout])[:24],kind='spatial-composed',family=family,title=spec['title'],
        assumption='Hypothetical local encounter. '+spec['objective']+' Each interaction advances one tick.',objective=spec['objective'],
        goal=spec['goal'],maximum=spec.get('maximum',{}),layout=layout,nodes=nodes,deadline=deadline,minimumFuel=None,margin=None,
        viableFirstMoves=sum(viable(c['next']) for c in nodes[0]['choices']),firstMoves=len(nodes[0]['choices']),mode='spatial-composed')
    return dict(schema='sc.preparation.v1',id=identity,facts=facts,clock=view['clock'],eta=arrival-view['clock'],observation=digest(view),directFuel=None,queue=[scenario],selected=scenario['id'],priority='Composed encounter sample')
