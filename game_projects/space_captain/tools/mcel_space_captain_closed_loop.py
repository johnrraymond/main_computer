"""SC30D: matched native decision forks with adaptive SC29I continuations."""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from time import monotonic

from game_projects.space_captain.tools import mcel_space_captain_action_audit as audit
from game_projects.space_captain.tools.mcel_space_captain_origins_intelligence import (
    HORIZON, captain_decision, institution_decision,
)

ROOT = audit.ROOT
WAIT = audit.WAIT
POLICY = 'SC29I-math-deterministic'
DELTA_FIELDS = ('ownedPopulation', 'fleet', 'capacity', 'captainFuel',
                'populatedFoodEmpty', 'populatedEnergyEmpty', 'ownedEnergy',
                'ownedFood', 'territory', 'routes', 'surveyedSystems', 'colonyCount')


def measure(state):
    """Observer-only outcomes; never passed to a decision policy."""
    result = {}
    for p in range(len(state['origins']['captains'])):
        row = audit.metrics(state, p)
        owned = {n['id'] for n in state['systems'] if n['owner'] == p}
        row.update(territory=len(owned), colonyCount=len(row['colonies']),
                   routes=sum(r['i'] in owned and r['j'] in owned and state['actors'][r['actor']]['p'] == p for r in state['routes']),
                   surveyedSystems=sum(n['level'] == 'surveyed' for n in
                                       state['origins']['knowledge'][p]['systems'].values()))
        result[str(p)] = row
    return result


def options(native, state, case, all_captain_actions=False):
    if case['role'] != 'captain':
        return audit.alternatives(case)
    p = case['polity']
    legal = native.call('captain-legal', state=state, polity=p)['orders']
    original = case['decision']['selected']
    audit.require(original in legal, 'Historical captain order not legal')
    result = [original, None]
    if all_captain_actions:
        result.extend(a for a in legal if a != original)
    else:
        # Only use a documented alternative in the historical observed ranking.
        rows = case['decision'].get('ranking', {}).get('rows', [])
        ranked = sorted((r for r in rows if r.get('feasible') and r.get('score') is not None),
                        key=lambda r: (-r['score'], r['id']))
        for r in ranked:
            candidate = next((a for a in legal if a['kind'] == 'travel' and
                              str(a['target']) == r['id'] and a != original), None)
            if candidate is not None:
                result.append(candidate)
                break
    return result


def closed_branch(native, initial, initial_hash, case, alternative, horizons,
                  *, on_progress=None):
    """Fork one decision, then regenerate every later slot from its own observations.

    Resume exactly after the historical actor/captain, not at the start of its
    clock. Endpoints are after any institutional round at the target clock,
    before the next captain slot. A captain pass has no native receipt but
    consumes its one decision opportunity.
    """
    horizons = sorted(set(horizons))
    audit.require(bool(horizons) and 1 <= horizons[0] <= horizons[-1] <= 64,
                  'Horizons must be 1..64')
    state, h = initial, initial_hash
    start = initial['origins']['clock']
    journal, decisions = [], []
    p = case['polity']
    n_captains = len(initial['origins']['captains'])
    audit.require(0 <= p < n_captains and case['clock'] == start, 'Fork clock/polity mismatch')
    before = measure(initial)

    def commit(op, **args):
        nonlocal state, h
        r = native.call(op, state=state, stateHash=h, **args)
        audit.require(r['receipt']['before'] == h and r['receipt']['after'] == r['stateHash'],
                      'Fork receipt discontinuity')
        journal.append(dict(op=op, args=args, receipt=r['receipt']))
        state, h = r['state'], r['stateHash']

    def record(polity, role, actor, action, legal, evidence, forced=False):
        decisions.append(dict(clock=state['origins']['clock'], polity=polity, role=role,
                              actor=actor, action=action, legal=legal, evidence=evidence,
                              authority='intervention' if forced else POLICY, stateHash=h))
        if on_progress:
            on_progress(state['origins']['clock'], len(decisions), len(journal))

    def captain(polity, forced=False):
        view = native.call('captain-view', state=state, polity=polity)
        audit.require(view['clock'] == state['origins']['clock'], 'Captain clock drift')
        legal = view['legal']
        if forced:
            action, evidence = alternative, {'reason': 'fork-intervention'}
        else:
            economy = native.call('origins-economy', state=state, polity=polity)
            action, evidence = captain_decision(view, economy)
        audit.require(action is None or action in legal, 'Unoffered captain order')
        record(polity, 'captain', None, action, legal, evidence, forced)
        if action is not None:
            commit('captain-command', polity=polity, action=action)

    def institution(actor, forced=False):
        a = state['actors'][actor]
        legal = native.call('legal', state=state, actor=actor)
        audit.require(legal['stateHash'] == h and WAIT in legal['keys'], 'Legal snapshot drift')
        if forced:
            audit.require(legal['keys'] == case['nativeArgs']['keys'], 'Historical legal keys drift')
            key, evidence = alternative, {'reason': 'fork-intervention'}
        else:
            forecast = native.call('origins-forecast', state=state, actor=actor, horizon=HORIZON)
            audit.require(forecast['stateHash'] == h, 'Forecast snapshot drift')
            key, evidence = institution_decision(legal, forecast)
        audit.require(key in legal['keys'], 'Unoffered institutional order')
        record(a['p'], a['role'], actor, key, legal['keys'], evidence, forced)
        commit('apply', actor=actor, key=key, keys=legal['keys'])

    def current_actor():
        return (state['t'] + len(state['acted'])) % len(state['actors'])

    def finish_institutions():
        if state['origins']['phase'] == 'institutions':
            while len(state['acted']) < len(state['actors']):
                institution(current_actor())
            commit('tick')

    if case['role'] == 'captain':
        audit.require(state['origins']['phase'] == 'captains', 'Wrong captain phase')
        captain(p, forced=True)
        for q in range(p + 1, n_captains):
            captain(q)
        commit('origins-clock')
        finish_institutions()
    else:
        actor = case['decision']['actor']
        audit.require(state['origins']['phase'] == 'institutions' and current_actor() == actor,
                      'Wrong institutional cursor')
        audit.require(state['actors'][actor]['p'] == p, 'Wrong institutional polity')
        institution(actor, forced=True)
        finish_institutions()

    trajectory = [{'clock': state['origins']['clock'], 'polities': measure(state)}]
    while state['origins']['clock'] < start + horizons[-1]:
        audit.require(state['origins']['phase'] == 'captains', 'Unexpected phase')
        for q in range(n_captains):
            captain(q)
        commit('origins-clock')
        finish_institutions()
        trajectory.append({'clock': state['origins']['clock'], 'polities': measure(state)})
    endpoints = {str(n): next(r['polities'] for r in trajectory if r['clock'] == start + n)
                 for n in horizons}
    audit.require(state['origins']['clock'] == start + horizons[-1], 'Fork clock drift')
    # Independent native replay verifies every receipt and the entire final state.
    s, rh = initial, initial_hash
    for row in journal:
        r = native.call(row['op'], state=s, stateHash=rh, **row['args'])
        audit.require(r['receipt'] == row['receipt'] and r['stateHash'] == row['receipt']['after'],
                      'Branch replay mismatch')
        s, rh = r['state'], r['stateHash']
    audit.require(s == state and rh == h, 'Branch final replay mismatch')
    return dict(alternative=alternative, initialClock=start, preMetrics=before,
                endpoints=endpoints, trajectory=trajectory, journal=journal, decisions=decisions,
                replayVerified=len(journal), finalHash=h,
                decisionCounts=dict(Counter(d['authority'] for d in decisions)))


def historical_control(data, case, arm, horizon):
    """The selected-order arm must reproduce the archived continuation exactly
    up to the common endpoint (including the institutional tick at that clock).
    """
    target = min(case['clock'] + horizon, data['report']['clock'])
    clock = case['clock']
    expected = []
    for row in data['journal'][case['index']:]:
        if clock == target and (clock % 4 != 0 or (expected and expected[-1]['op'] == 'tick')):
            break
        expected.append(row)
        if row['op'] == 'origins-clock':
            clock += 1
    audit.require(clock == target, 'Historical control endpoint missing')
    audit.require(arm['journal'][:len(expected)] == expected, 'Historical control diverges from archived policy')
    if target == case['clock'] + horizon:
        audit.require(len(arm['journal']) == len(expected), 'Historical control transition count drift')
    else:
        audit.require(len(arm['journal']) >= len(expected), 'Historical control overlap missing')
    return dict(verifiedTransitions=len(expected), throughClock=target,
                fullHorizon=target == case['clock'] + horizon)


def compare(control, arm):
    return {h: {p: {**{k: m[k] - control['endpoints'][h][p][k] for k in DELTA_FIELDS},
                    **{'home' + k.title(): m['home'][k] - control['endpoints'][h][p]['home'][k]
                       for k in ('food', 'energy', 'population')}}
                for p, m in endpoint.items()} for h, endpoint in arm['endpoints'].items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True, help='SC29I native archive or run folder')
    parser.add_argument('--case-index', type=int, nargs='+', help='Committed journal indices')
    parser.add_argument('--cases', type=int, default=1, help='Automatic diagnostic sample size')
    parser.add_argument('--polity', type=int, choices=range(3), default=0)
    parser.add_argument('--horizons', type=int, nargs='+', default=[8, 16, 32])
    parser.add_argument('--all-captain-actions', action='store_true')
    args = parser.parse_args()
    if args.cases < 1 or min(args.horizons) < 1 or max(args.horizons) > 64:
        parser.error('Positive cases and horizons 1..64 required')
    folder = ROOT / 'runtime/reports/space-captain/SC30D-closed-loop' / datetime.now(timezone.utc).strftime('run-%Y%m%dT%H%M%S-%fZ')
    folder.mkdir(parents=True)
    report = dict(schema='sc30d.closed-loop.v1', status='FAILED', policy=POLICY,
                  scope='Single-decision intervention; all subsequent actors use identical adaptive SC29I policy in all arms',
                  horizons=sorted(set(args.horizons)), neuralCalls=0, productionAdmitted=False,
                  earlyIntelligenceQualified=False, gameDesignQualified=False, casesCompleted=0,
                  nativeReplayVerified=0, branchReplayVerified=0)
    native = None
    print('SC30D REPORT', folder / 'report.json', flush=True)
    try:
        data = audit.load(args.source)
        rows = audit.findings(audit.align(data))
        if args.case_index:
            by_index = {r['index']: r for r in rows}
            audit.require(all(i in by_index for i in args.case_index), 'Case index must identify committed decision')
            cases = [by_index[i] for i in dict.fromkeys(args.case_index)]
        else:
            focal = [r for r in rows if r['polity'] == args.polity and r['clock'] < data['report']['clock']]
            # Favor diagnostically flagged cases; then earliest expedition commitment.
            eligible = [r for r in focal if r['role'] == 'captain' or len(audit.alternatives(r)) > 1]
            cases = audit.choose_cases(eligible, args.cases)
            remaining = sorted(eligible, key=lambda r: (r['role'] != 'captain' or r['decision']['selected'].get('kind') != 'load-expedition', r['index']))
            cases += [r for r in remaining if r not in cases][:max(0, args.cases - len(cases))]
        audit.require(bool(cases), 'No diagnostic cases')
        report.update(seed=data['report']['seed'], sourceDigest=audit.digest(data['report']),
                      sourceFiles={n:audit.digest(v) for n,v in data.items()}, casesPlanned=len(cases))
        audit.save(folder / 'case-plan.json', cases)
        identity = audit.source_identity(data['report'])
        report['sourceIdentity'] = identity
        audit.require(bool(identity), 'Missing source identity')
        if not all(r['match'] for r in identity.values()):
            report['status'] = 'BLOCKED_SOURCE_IDENTITY'
            raise RuntimeError('Installed SC29I sources differ from archive')
        from game_projects.space_captain.mcel_space_captain_play import Native
        native = Native()
        states = audit.replay(native, data, {c['index'] for c in cases})
        report['nativeReplayVerified'] = len(data['journal'])
        for case in cases:
            state, h = states[case['index']]
            arms, control_check = [], None
            alternatives = options(native, state, case, args.all_captain_actions)
            audit.require(len(alternatives) >= 2, 'Case has no distinct counterfactual alternative')
            for i, action in enumerate(alternatives):
                print('SC30D ARM', case['index'], i+1, '/', len(alternatives), action, flush=True)
                last = monotonic()
                def progress(clock, decisions, transitions):
                    nonlocal last
                    if monotonic() - last >= 60:
                        print('SC30D PROGRESS', case['index'], i+1, 'clock', clock,
                              'decisions', decisions, 'transitions', transitions, flush=True)
                        last = monotonic()
                arm = closed_branch(native, state, h, case, action, report['horizons'], on_progress=progress)
                if i == 0:
                    control_check = historical_control(data, case, arm, max(report['horizons']))
                arms.append(arm)
                report['branchReplayVerified'] += arm['replayVerified']
                audit.save(folder / f"case-{case['index']:04d}-arm-{i:02d}.json", arm)
                audit.save(folder / 'report.json', report)
            audit.save(folder / f"case-{case['index']:04d}.json", dict(case=case, preStateHash=h,
                       historicalControl=control_check, arms=[dict(alternative=a['alternative'],
                       endpoints=a['endpoints'], finalHash=a['finalHash'], decisionCounts=a['decisionCounts']) for a in arms],
                       comparisons=[dict(alternative=a['alternative'], deltaVsSelected=compare(arms[0], a)) for a in arms[1:]]))
            report['casesCompleted'] += 1
            audit.save(folder / 'report.json', report)
        report['status'] = 'CLOSED_LOOP_FORKS_COMPLETE'
    except BaseException as exc:
        report['error'] = f'{type(exc).__name__}: {exc}'
        raise
    finally:
        try:
            if native is not None:
                native.close()
        finally:
            audit.save(folder / 'report.json', report)
            print('SC30D REPORT', folder / 'report.json', report['status'], flush=True)


if __name__ == '__main__':
    main()
