"""SC29J: archived decision audit and paired native conditional trajectories.
No changes to the game or its decision authority. No intelligence admission.
"""
from __future__ import annotations
import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[3]
WAIT = 'wait:-1:-1::'
NAMES = ('report', 'initial', 'final', 'journal', 'captain-decisions', 'institution-decisions')
HORIZONS = (4, 8, 16, 32)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def save(path, value):
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(value, indent=2, allow_nan=False), encoding='utf-8')
    tmp.replace(path)


def load(source):
    if source.is_dir():
        if (source / 'native').is_dir():
            source = source / 'native'
        return {n: json.loads((source / (n + '.json')).read_text(encoding='utf-8-sig')) for n in NAMES}
    with zipfile.ZipFile(source) as z:
        names = {}
        for name in z.namelist():
            leaf = name.replace('\\', '/').rsplit('/', 1)[-1]
            if leaf in {n + '.json' for n in NAMES}:
                if leaf in names:
                    raise ValueError('Ambiguous archive member: ' + leaf)
                names[leaf] = name
        return {n: json.loads(z.read(names[n + '.json'])) for n in NAMES}


def require(test, message):
    if not test:
        raise ValueError(message)


def align(data):
    r, j = data['report'], data['journal']
    require(r['schema'] == 'sc29i.native-intelligence.v1', 'SC29I archive required')
    require(digest(data['initial']) == r['initialDigest'], 'Initial digest mismatch')
    require(digest(data['final']) == r['finalDigest'], 'Final digest mismatch')
    require(len(j) == r['transitions'] == r['replayVerified'], 'Incomplete source journal')
    require(all(x['receipt']['after'] == y['receipt']['before'] for x, y in zip(j, j[1:])), 'Broken receipt chain')
    require(data['initial']['seed'] == data['final']['seed'] == r['seed'], 'Seed mismatch')
    captains = data['captain-decisions']
    institutions = data['institution-decisions']
    require(len(captains) == 3*r['clock'], 'Incomplete captain decision ledger')
    require(len({(d['clock'], d['polity']) for d in captains}) == len(captains), 'Duplicate captain decision')
    ci = iter(d for d in captains if d.get('selected'))
    ii = iter(institutions)
    aligned = []
    clock = 0
    for index, row in enumerate(j):
        op, a, rec = row['op'], row['args'], row['receipt']
        require(op == rec['op'], 'Receipt operation mismatch')
        if op == 'captain-command':
            d = next(ci)
            require(d['clock'] == clock and d['polity'] == a['polity'] == rec['polity'] and d['selected'] == a['action'] == rec['action'], f'Captain mismatch at {index}')
        elif op == 'apply':
            d = next(ii)
            require(d['clock'] == clock and d['actor'] == a['actor'] == rec['actor'] and d['selected'] == a['key'] == rec['key'], f'Institution mismatch at {index}')
        else:
            require(op in ('origins-clock','tick'), 'Unknown native operation')
            if op == 'origins-clock':
                clock += 1
            continue
        aligned.append(dict(index=index, op=op, decision=d, before=rec['before'], nativeArgs=a))
    require(next(ci, None) is None and next(ii, None) is None and clock == r['clock'], 'Unmatched decision or clock')
    return aligned


def findings(aligned):
    """Describe recorded forecast tradeoffs; never infer hidden intent or causation."""
    rows = []
    for a in aligned:
        d = a['decision']; flags = []; alternatives = []
        if a['op'] == 'captain-command':
            if d.get('returnFuelReserved') is False:
                flags.append('EMERGENCY_WITHOUT_RETURN_RESERVE')
        else:
            rank = d['ranking']; outcomes = d['conditionalOutcomes']; selected = d['selected']
            feasible = [r for r in rank['rows'] if r['feasible']]
            baseline = outcomes[WAIT]; result = outcomes.get(selected)
            if rank['selected'] != selected:
                flags.append('SELECTION_DIFFERS_FROM_RANKING')
            if not any(r['id'] != WAIT for r in feasible):
                flags.append('NO_RANKED_FEASIBLE_NONWAIT')
            if not any(r['id'] == selected for r in rank['rows']):
                flags.append('SELECTED_OUTSIDE_RANKING')
            if result is None:
                flags.append('SELECTED_FORECAST_ABSENT')
                rows.append(dict(index=a['index'], clock=d['clock'], polity=d['polity'], role=d['role'], flags=flags, alternatives=[], decision=d, nativeArgs=a['nativeArgs']))
                continue
            for k in ('energy','food'):
                if baseline[k] > 0 and result[k] == 0:
                    flags.append('SELECTED_EXHAUSTS_' + k.upper())
            if result['fleet'] < baseline['fleet']:
                flags.append('SELECTED_REDUCES_FLEET')
            for r in feasible:
                key = r['id']; o = outcomes.get(key)
                if key == selected or not o:
                    continue
                improves = [k for k in ('survival','food','energy','fleet') if o[k] > result[k]]
                if improves:
                    alternatives.append(dict(key=key, score=r['score'], improves=improves, forecast=o))
            if selected == WAIT and any('survival' in r['improves'] and 'food' in r['improves'] for r in alternatives):
                flags.append('WAIT_REJECTS_SURVIVAL_AND_FOOD_GAIN')
        rows.append(dict(index=a['index'], clock=d['clock'], polity=d['polity'], role=d.get('role','captain'), flags=flags, alternatives=alternatives, decision=d, nativeArgs=a['nativeArgs']))
    return rows


def choose_cases(rows, limit):
    """Deterministic diagnostic sample: earliest instance per priority flag/polity.
    Not a random sample, not an estimate of campaign improvement.
    """
    chosen = []; seen = set()
    for flag in ('SELECTED_EXHAUSTS_ENERGY','WAIT_REJECTS_SURVIVAL_AND_FOOD_GAIN', 'EMERGENCY_WITHOUT_RETURN_RESERVE', 'SELECTED_EXHAUSTS_FOOD','SELECTED_REDUCES_FLEET','SELECTION_DIFFERS_FROM_RANKING'):
        for p in range(3):
            a = next((r for r in rows if r['polity']==p and flag in r['flags']), None)
            if a and a['index'] not in seen:
                chosen.append(a); seen.add(a['index'])
                if len(chosen) >= limit:
                    return chosen
    return chosen


def source_identity(report):
    result = {}
    for name, expected in report['sources'].items():
        path = ROOT / name
        require(path.resolve().is_relative_to(ROOT), 'Invalid source path')
        actual = hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None
        result[name] = dict(expected=expected, actual=actual, match=actual==expected)
    return result


def replay(native, data, wanted):
    state = data['initial']
    h = native.call('captain-legal', state=state, polity=0)['stateHash']; saved = {}
    for idx, row in enumerate(data['journal']):
        require(h == row['receipt']['before'], f'Native before mismatch at {idx}')
        if idx in wanted:
            saved[idx] = (state, h)
        r = native.call(row['op'], state=state, stateHash=h, **row['args'])
        require(r['receipt'] == row['receipt'] and r['stateHash']==row['receipt']['after'], f'Native receipt mismatch at {idx}')
        state, h = r['state'], r['stateHash']
    require(state == data['final'], 'Native final state mismatch')
    return saved


def metrics(state, polity):
    systems = [s for s in state['systems'] if s['owner']==polity]
    home = next(s for s in systems if s['kind']=='capital')
    colonies = [s for s in systems if s['id'] != home['id'] and s['population']>0]
    captain = state['origins']['captains'][polity]
    expedition = captain.get('expedition') or {}
    return dict(clock=state['origins']['clock'], home=dict(id=home['id'], population=home['population'], **{k:home['stock'][k] for k in ('food','energy')}),
                ownedPopulation=sum(s['population'] for s in systems)+expedition.get('population',0),
                fleet=sum(s['fleet'] for s in systems), capacity=sum(s['capacity'] for s in systems),
                colonies=[dict(id=s['id'], population=s['population'], food=s['stock']['food'],energy=s['stock']['energy']) for s in colonies],
                populatedFoodEmpty=sum(s['population']>0 and s['stock']['food']==0 for s in systems),
                populatedEnergyEmpty=sum(s['population']>0 and s['stock']['energy']==0 for s in systems),
                captainFuel=captain['fuel'], captainSystem=captain['systemId'], captainActivity=captain['activity'], expedition=bool(expedition),
                ownedEnergy=sum(s['stock']['energy'] for s in systems), ownedFood=sum(s['stock']['food'] for s in systems))


def branch(native, state, h, case, alternative, horizons):
    """Native paired no-new-order continuation; in-flight orders still resolve.
    This is not the SC29I own-economy forecast implementation or closed-loop AI.
    """
    d=case['decision']; p=d['polity']; start=state['origins']['clock']; receipts=[]
    def commit(op, **kw):
        nonlocal state,h
        r=native.call(op, state=state, stateHash=h, **kw)
        require(r['receipt']['before']==h and r['receipt']['after']==r['stateHash'], 'Fork receipt discontinuity')
        state,h=r['state'],r['stateHash']; receipts.append(dict(op=op,args=kw,receipt=r['receipt']))
    pre=metrics(state,p)
    if case['role']=='captain':
        if alternative is not None:
            commit('captain-command',polity=p,action=alternative)
    else:
        actor=d['actor']; legal=native.call('legal',state=state,actor=actor)['keys']
        original_keys=case['nativeArgs']['keys']
        require(set(original_keys).issubset(legal), 'Recorded keys not native legal')
        require(alternative in original_keys, 'Fork action not in recorded native keys')
        commit('apply',actor=actor,key=alternative,keys=original_keys)
    def finish_institutions():
        if state['origins']['phase'] != 'institutions':
            return
        for _ in range(len(state['actors'])-len(state['acted'])):
            actor=(state['t']+len(state['acted']))%len(state['actors'])
            keys=native.call('legal',state=state,actor=actor)['keys']
            require(WAIT in keys,'Native wait unavailable')
            commit('apply',actor=actor,key=WAIT,keys=keys)
        commit('tick')
    path=[metrics(state,p)]; finish_institutions()
    path.append(metrics(state,p))
    for _ in range(max(horizons)):
        commit('origins-clock'); finish_institutions(); path.append(metrics(state,p))
    require(state['origins']['clock']==start+max(horizons),'Fork clock drift')
    return dict(alternative=alternative, initialClock=start, preMetrics=pre, endpoints={str(x):next(m for m in reversed(path) if m['clock']==start+x) for x in horizons}, trajectory=path, journal=receipts, finalHash=h)


def alternatives(case):
    d=case['decision']
    if case['role']=='captain':
        return [d['selected'],None] # no command control; cannot value future surveys from this fork
    selected=d['selected']; options=[selected,WAIT]
    ranked = d['ranking']['selected']
    if ranked is not None and any(r['id']==ranked and r['feasible'] for r in d['ranking']['rows']):
        options.append(ranked)
    for metric in ('survival','food','energy','fleet'):
        candidates=[r for r in case['alternatives'] if metric in r['improves']]
        if candidates:
            best=max(candidates,key=lambda r:(r['forecast'][metric],r['score'] if r['score'] is not None else float('-inf'),r['key']))
            options.append(best['key'])
    return [k for k in dict.fromkeys(options) if k in case['nativeArgs']['keys']]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',required=True,type=Path,help='SC29I native directory, run directory or audit ZIP')
    parser.add_argument('--audit-only',action='store_true')
    parser.add_argument('--cases',type=int,default=8)
    parser.add_argument('--case-index',type=int,nargs='+',help='Explicit committed journal indices instead of diagnostic sample')
    parser.add_argument('--horizons',type=int,nargs='+',default=list(HORIZONS))
    args=parser.parse_args()
    if args.cases<1 or not args.horizons or min(args.horizons)<1 or max(args.horizons)>64:
        parser.error('positive cases and horizons 1..64 required')
    folder=ROOT/'runtime/reports/space-captain/SC29J-action-utility'/datetime.now(timezone.utc).strftime('run-%Y%m%dT%H%M%S-%fZ')
    folder.mkdir(parents=True,exist_ok=False)
    report=dict(schema='sc29j.action-utility.v1',status='FAILED',productionAdmitted=False,earlyIntelligenceQualified=False,fullL27Admitted=False,neuralCalls=0)
    native=None
    try:
        data=load(args.source); aligned=align(data); rows=findings(aligned); cases=choose_cases(rows,args.cases)
        if args.case_index is not None:
            by_index={r['index']:r for r in rows}
            require(all(i in by_index for i in args.case_index),'Case index must identify a committed decision')
            cases=[by_index[i] for i in dict.fromkeys(args.case_index)]
        counts=Counter(flag for row in rows for flag in row['flags'])
        report['roles']={role:dict(decisions=sum(r['role']==role for r in rows), flags=dict(Counter(f for r in rows if r['role']==role for f in r['flags']))) for role in sorted({r['role'] for r in rows})}
        report.update(seed=data['report']['seed'],sourceDigest=digest(data['report']),sourceFiles={n:digest(v) for n,v in data.items()},sourceTransitions=len(data['journal']),captainDecisions=len(data['captain-decisions']),institutionDecisions=len(data['institution-decisions']),counts=dict(counts),captainReasons=dict(Counter(d['reason'] for d in data['captain-decisions'])),nativeReplayVerified=0,casesPlanned=len(cases),casesCompleted=0,horizons=sorted(set(args.horizons)),scope='paired native no-new-order continuations; not closed-loop policy comparison')
        save(folder/'decision-audit.json',rows); save(folder/'captain-decisions.json',data['captain-decisions']); save(folder/'case-plan.json',cases)
        print('SC29J AUDIT',json.dumps(report['counts']),flush=True)
        if args.audit_only:
            report['status']='ARCHIVE_AUDIT_COMPLETE'; return
        identity=source_identity(data['report']); report['sourceIdentity']=identity
        if not all(r['match'] for r in identity.values()):
            report['status']='BLOCKED_SOURCE_IDENTITY'; raise RuntimeError('Installed source differs from SC29I report; no counterfactual run')
        from game_projects.space_captain.mcel_space_captain_play import Native
        native=Native(); states=replay(native,data,{c['index'] for c in cases}); report['nativeReplayVerified']=len(data['journal'])
        for case in cases:
            state,h=states[case['index']]; arms=[]
            for option in alternatives(case):
                arms.append(branch(native,state,h,case,option,report['horizons']))
            require(len(arms)>0 and arms[0]['alternative']==case['decision']['selected'], 'Selected arm missing')
            selected=arms[0]; comparisons=[]
            for arm in arms[1:]:
                delta={}
                for horizon, a in arm['endpoints'].items():
                    b=selected['endpoints'][horizon]
                    delta[horizon]={k:a[k]-b[k] for k in ('ownedPopulation','fleet','capacity','captainFuel','populatedFoodEmpty','populatedEnergyEmpty','ownedEnergy','ownedFood')}
                    delta[horizon].update({'homeFood':a['home']['food']-b['home']['food'],'homeEnergy':a['home']['energy']-b['home']['energy']})
                comparisons.append(dict(alternative=arm['alternative'],deltaVsSelected=delta))
            save(folder/f"case-{case['index']:04d}.json",dict(case=case,preStateHash=h,preMetrics=metrics(state,case['polity']),arms=arms,comparisons=comparisons))
            report['casesCompleted']+=1; save(folder/'report.json',report)
            print('SC29J CASE',case['index'],case['clock'],case['polity'],case['flags'],len(arms),'arms',flush=True)
        report['status']='CONDITIONAL_FORKS_COMPLETE'
    except Exception as e:
        report['error']=f'{type(e).__name__}: {e}'; raise
    finally:
        if native is not None:
            native.close()
        save(folder/'report.json',report)
        print('SC29J REPORT',folder/'report.json',report['status'],flush=True)

if __name__=='__main__':
    main()
