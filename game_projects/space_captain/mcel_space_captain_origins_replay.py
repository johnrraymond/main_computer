"""Read-only SC29A/B journal projection for the existing MCEL application.
Every displayed state is independently replayed by the resident native authority.
"""
from __future__ import annotations
import json
from pathlib import Path
from game_projects.space_captain.mcel_space_captain_play import Native, load_surface, key
from game_projects.space_captain.tools.mcel_space_captain_origins_smoke import digest

SCHEMAS = {'sc29a.origins.smoke.v1': {'MECHANICS_PASS', 'PLAY_REPLAY_VERIFIED'},
           'sc29b.native-pilot.v1': {'PARTIAL_NATIVE_MODEL_REPLAY_PASS'},
           'sc29i.native-intelligence.v1': {'MATHEMATICAL_CAMPAIGN_REPLAY_PASS'}}


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_origins_replay(report_path):
    report_path = Path(report_path).resolve()
    folder = report_path.parent
    report = read_json(report_path)
    schema = report.get('schema')
    require(report.get('status') in SCHEMAS.get(schema, set()), 'Requires a completed origins native campaign report')
    initial, final, records = (read_json(folder / f) for f in ('initial.json', 'final.json', 'journal.json'))
    require(digest(initial) == report['initialDigest'] and digest(final) == report['finalDigest'], 'Origins state digest mismatch')
    require(len(records) == report['transitions'] == report['replayVerified'], 'Origins receipt count mismatch')
    surface = load_surface()
    world_map = surface.project(initial)
    frames = []
    native = Native()
    try:
        state = native.call('start', seed=report['seed'], scenario='origins', originsVersion=1 if initial['origins']['schema']=='sc29a.origins.v1' else 2)
        require(state == initial, 'Origins seed/initial state mismatch')
        h = native.call('captain-legal', state=state, polity=0)['stateHash']

        def append(kind, event, previous=None):
            views = [native.call('captain-view', state=state, polity=p) for p in range(3)]
            knowledge = [{'polity': p, 'systems': v['systems'], 'lanes': v['lanes'], 'contacts': v['contacts'], **({'astronomy':v['astronomy']} if 'astronomy' in v else {})} for p, v in enumerate(views)]
            discoveries = []
            completed = []
            if frames:
                for old, new in zip(frames[-1]['knowledge'], knowledge):
                    old_levels = {n['id']: n['level'] for n in old['systems']}
                    for n in new['systems']:
                        if old_levels.get(n['id']) != n['level']:
                            discoveries.append(dict(polity=new['polity'], systemId=n['id'], level=n['level'], previous=old_levels.get(n['id'])))
                    prior_contacts = {n['id'] for n in old['contacts']}
                    for n in new['contacts']:
                        if n['id'] not in prior_contacts:
                            discoveries.append(dict(polity=new['polity'], contact=n['id'], level='contact'))
                for old, new in zip(frames[-1]['captains'], [v['captain'] for v in views]):
                    if old['activity'] and not new['activity']:
                        completed.append(dict(polity=new['polity'], kind=old['activity']['kind'], systemId=new['systemId']))
            frames.append(dict(step=len(frames), kind=kind, event=event, state=state, captains=[v['captain'] for v in views], knowledge=knowledge,
                               discoveries=discoveries, completedActivities=completed, changes=surface.changed(previous, state) if previous is not None else [], captainEvents=[]))

        append('initial', {})
        for rec in records:
            op, args, receipt = rec['op'], rec['args'], rec['receipt']
            require(op in ('captain-command', 'origins-clock', 'apply', 'tick'), 'Unexpected origins operation')
            require(receipt['before'] == h, 'Origins receipt chain mismatch')
            event = dict(receipt=receipt)
            if op == 'apply':
                view = native.call('legal', state=state, actor=args['actor'])
                require(view['keys'] == args['keys'] and args['key'] in view['keys'], 'Origins legal order drift')
                order = view['orders'][view['keys'].index(args['key'])]
                require(key(order) == args['key'], 'Origins order identity drift')
                event.update(actor=args['actor'], polity=state['actors'][args['actor']]['p'], order=order, key=args['key'])
            elif op == 'captain-command':
                event.update(polity=receipt['polity'], action=receipt['action'], fromSystem=state['origins']['captains'][receipt['polity']]['systemId'])
            previous = state
            result = native.call(op, state=state, stateHash=h, **args)
            require(result['receipt'] == receipt and result['stateHash'] == receipt['after'], 'Origins native receipt mismatch')
            state, h = result['state'], result['stateHash']
            append({'apply':'action', 'tick':'tick', 'captain-command':'captain-command', 'origins-clock':'origins-clock'}[op], event, previous)
        require(state == final, 'Origins final state mismatch')
        require(state['origins']['clock'] == report['clock'] and state['t'] == report['round'], 'Origins clock/round mismatch')
    finally:
        native.close()
    return dict(schema='space-captain.observation.v1', origins=True, map=world_map, worlds={'origins':frames}, status=report['status'],
                sourceSchema=schema, originsVersion=1 if initial['origins']['schema']=='sc29a.origins.v1' else 2, settlementPolicy=report.get('settlementPolicy','disabled'), sourceMode='mathematical exploration + native economic forecasts' if schema=='sc29i.native-intelligence.v1' else ('mathematical exploration + settlement mechanics fixture' if report.get('settlementPolicy')=='mechanics-fixture' else 'mathematical exploration pilot') if schema == 'sc29b.native-pilot.v1' else report.get('mode','mechanics fixture'),
                activeTechniques=report.get('activeTechniques',[]), replayVerified=len(records), earlyIntelligenceQualified=False)
