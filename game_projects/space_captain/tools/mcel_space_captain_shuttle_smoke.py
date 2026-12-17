"""Browser pack contract + native campaign. Only the repository fixture is loaded."""
import copy
import hashlib
import json
from contextlib import closing
from game_projects.space_captain.mcel_space_captain_play import Native, atomic_json
from game_projects.space_captain.tools.mcel_space_captain_origins_smoke import ROOT, World

GAME = ROOT / 'game_projects/webgl-demo'
PACK = GAME / 'gameplay_packs/opening_shuttle_elite_boarders/pack.js'
RUNTIME = GAME / 'web/scripts/gameplay-pack-runtime.js'
PACK_ID = 'pack.opening-shuttle.elite-boarders'


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def exercise(view):
    flight = view['captain']['activity']
    require(flight['kind'] == 'travel', 'Training requires a flight')
    return dict(pack=PACK_ID, system=flight['to'], arrival=flight['endsAt'])


def rejected(w, reason, op, **args):
    try:
        w.native.call(op, state=w.state, stateHash=w.hash, **args)
    except RuntimeError as exc:
        if reason in str(exc):
            return
        raise
    raise AssertionError(f'Expected {reason}')


def begin(page, scenario, source):
    require(scenario['pack'] == PACK_ID, 'Unknown pack')
    page.evaluate("""([scenario, source]) => {
        const api = MainComputerGameplayPackRuntime;
        const harness = api.loadGameplayPackCommandHarnessFromSource(source);
        window.sendEvent = event => api.dispatchGameplayPackEncounterEvent(
            harness, 'opening-shuttle-ambush', event);
        window.scenario = scenario;
        window.opening = sendEvent({type:'start'});
    }""", [scenario, source])


def finish(page, success):
    events = ([dict(type='hostiles-defeated', count=2), dict(type='all-hostiles-defeated'),
               dict(type='destination-reached', destinationId='destination.solace-reach.haven-orbit')]
              if success else [dict(type='player-defeated')])
    commands = page.evaluate('events => [...opening, ...events.flatMap(sendEvent)]', events)
    require(all(x['sourcePackId'] == PACK_ID for x in commands), 'Unexpected command source')
    require(commands[0]['payload']['multiplier'] == 3, 'Missing opening modifier')
    last = commands[-1]
    if success:
        require(any(x['type'] == 'spawn-wave' for x in commands)
                and last['type'] == 'complete-encounter'
                and last['payload']['receipt'] == 'receipt.opening-shuttle.elite-boarders-cleared',
                'Missing elite wave or completion')
        outcome = 'cleared'
    else:
        require(last['type'] == 'fail-encounter' and last['payload']['reason'] == 'shuttle-overrun',
                'Missing overrun')
        outcome = 'overrun'
    return dict(outcome=outcome, events=events, commands=commands)


def trial(page, folder, seed, branch, source):
    with closing(World(seed, shuttle_polity=0)) as w:
        route = max((a for a in w.view(0)['legal'] if a['kind']=='travel'), key=lambda a:a['ticks'])
        require(route['ticks'] > 2, 'Need a long return route for damage control')
        w.commit('captain-command', polity=0, action=route)
        view = w.view(0)
        twin = copy.deepcopy(w.state)
        next(n for n in twin['systems'] if n['owner']==1)['name'] += ' hidden'
        other = w.native.call('captain-view', state=twin, polity=0)
        scenario = exercise(view)
        require(other == view and exercise(other) == scenario, 'Hidden information changed training')
        begin(page, scenario, source)
        for _ in range(route['ticks']):
            w.clock()
        captain = w.view(0)['captain']
        pending = captain['ship']['pending']
        require(captain['systemId'] == pending['system'] == scenario['system']
                and pending['arrival'] == scenario['arrival'] and not w.view(0)['legal'],
                'Arrival did not interrupt navigation')
        binding = dict(polity=0, id=pending['id'])
        w.commit('encounter-open', **binding)
        w.clock()  # The opening state hash is now stale. The encounter remains valid.
        if branch == 'timeout':
            while w.state['origins']['clock'] < pending['deadline']:
                w.clock()
            require(w.view(0)['captain']['ship']['hull'] == 0, 'Deadline missed')
            rejected(w, 'CAMPAIGN_LOST', 'origins-clock')
            rejected(w, 'CAMPAIGN_LOST', 'encounter-resolve', **binding, outcome='cleared')
        before = w.hash
        training = finish(page, branch != 'damage')
        require(w.hash == before and w.native.call('captain-legal', state=w.state, polity=0)['stateHash']
                == before, 'Rehearsal changed campaign')
        live = None
        if branch != 'timeout':
            begin(page, pending, source)
            live = finish(page, branch == 'clear')
            require(live == training, 'Pack replay drift')
            rejected(w, 'NO_MATCHING_ENCOUNTER', 'encounter-resolve', polity=0, id='wrong', outcome='cleared')
            rejected(w, 'INVALID_OUTCOME', 'encounter-resolve', **binding, outcome='expired')
            w.commit('encounter-resolve', **binding, outcome=live['outcome'])
            rejected(w, 'NO_MATCHING_ENCOUNTER', 'encounter-resolve', **binding, outcome='cleared')
        checkpoint = folder / f'{branch}.json'
        atomic_json(checkpoint, dict(state=w.state, records=w.records, stateHash=w.hash,
                                     scenario=scenario, training=training, live=live))
        w.native.close()
        w.native = Native()
        saved = json.loads(checkpoint.read_text(encoding='utf-8'))
        w.state, w.records, w.hash = saved['state'], saved['records'], saved['stateHash']
        verified = w.replay()
        resumed = w.view(0)
        ship = resumed['captain']['ship']
        require(ship['pending'] is None and (ship['shield'],ship['hull']) ==
                {'clear':(36,100),'damage':(0,80),'timeout':(0,0)}[branch], 'Ship condition drift')
        return dict(ship=ship, legal=resumed['legal'], replayVerified=verified, id=pending['id'],
                    clock=resumed['clock'], stateHash=w.hash)


def acceptance(browser, folder, seed):
    folder.mkdir(parents=True, exist_ok=True)
    report = dict(status='FAILED', seed=seed, branches={}, renderedFPS=False,
                  clock='scripted native ticks', productionAdmitted=False)
    page = browser.new_page()
    try:
        page.route('**/*', lambda route: route.abort())
        page.add_script_tag(path=str(RUNTIME))
        source = PACK.read_text(encoding='utf-8')
        report['packSHA256'] = hashlib.sha256(PACK.read_bytes()).hexdigest()
        arms = report['branches']
        for branch in ('clear','damage','timeout'):
            arms[branch] = trial(page, folder, seed, branch, source)
        clear, damage, lost = arms.values()
        require(clear['id']==damage['id']==lost['id'] and clear['clock']==damage['clock'],
                'Unpaired comparison')
        require(any(a.get('ticks',0)>2 and a['kind']=='travel' for a in clear['legal'])
                and damage['legal']==[a for a in clear['legal'] if a['kind']!='travel' or a['ticks']<=2]
                and not lost['legal'], 'Damage did not change legal actions as expected')
        report['status'] = 'PASS'
        return report
    except Exception as exc:
        report['error'] = str(exc)
        raise
    finally:
        atomic_json(folder/'report.json', report)
        page.close()
