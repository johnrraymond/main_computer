"""SC11B forward common runner: optional wait-relative Wide scoring; SC10A frozen."""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np
from tools import nanojev_sc10a_experiment as A
from tools import nanojev_sc08b_omission_trial as O

C, R, T, S, RP, RUN = O.C, O.R, O.T, O.S, O.RP, O.RUN
SCHEMA = 'sc11b.space-captain.experiment.v1'
NEURAL_SCORINGS = ('rank', 'wait-relative')
WAIT_SCALE = 0.0008605439246575641
COMPOSITIONS = ('v3', '75-25')
SCREENINGS = ('v3', 'uncovered-runway')
HERE = Path(__file__).resolve().parent


def source_hashes():
    return A.source_hashes() | {Path(__file__).name: S.sha(__file__)}


def validate_spec(spec):
    A.validate_spec(spec)
    S.require(spec['neuralScoring'] in NEURAL_SCORINGS and
              spec['neuralScale'] == (WAIT_SCALE if spec['neuralScoring'] == 'wait-relative' else None),
              'SC11B_INVALID_NEURAL_SCORING')


def plan_for(variant, seed, turns, mode, base, composition, screening, influence, width=4, neural_scoring='rank'):
    p = A.plan_for(variant, seed, turns, mode, base, composition, screening, influence, width)
    p.update(schema=SCHEMA, runner=S.sha(__file__), runtimeSources=source_hashes())
    label = f'{composition}/{screening}/wide-{influence:g}/{neural_scoring}'
    p['spec'].update(plannerRevision='SC11B', neuralScoring=neural_scoring,
                     neuralScale=WAIT_SCALE if neural_scoring == 'wait-relative' else None,
                     policies={str(i): label for i in range(2)})
    validate_spec(p['spec'])
    return p


def wait_adjustments(wide, idx, influence):
    """Fixed scale, fixed wait reference; no dependence on other readouts."""
    v = np.asarray(wide, dtype=float)
    S.require(v.shape == (len(idx),) and np.isfinite(v).all() and
              len(idx) == len(set(idx)) and 0 in idx and influence in R.INFLUENCES,
              'SC11B_INVALID_WIDE_REFERENCE')
    return .0125 * (influence / 10) * np.tanh((v - v[idx.index(0)]) / WAIT_SCALE)


def scoring_receipt(raw, wide, idx, influence):
    offsets = wait_adjustments(wide, idx, influence)
    return {'method': 'wait-relative', 'scale': WAIT_SCALE, 'referenceIndex': 0,
            'referenceWide': float(wide[idx.index(0)]), 'offsets': offsets.tolist()}, [float(a+b) for a,b in zip(raw, offsets)]


def neural_receipt(d, caps, model, influence, neural_scoring='rank'):
    S.require(neural_scoring in NEURAL_SCORINGS, 'SC11B_UNKNOWN_NEURAL_SCORING')
    # Reuse the exact frozen gate, prompt, model and rank receipt. Ranks remain
    # observational evidence in wait-relative mode; they do not affect scores.
    r = A.neural_receipt(d, caps, model, influence)
    if neural_scoring == 'wait-relative' and r['neuralStatus'] == 'APPLIED':
        idx = [c['index'] for c in d['finalists']]
        evidence, adjusted = scoring_receipt(d['deepMathScores'], r['neural']['wide'], idx, influence)
        r['neural']['scoring'] = evidence
        r['deepAdjustedScores'] = adjusted
    return r


final_scores = A.final_scores


def infer(w, model):
    spec = w.spec
    S.require((model is None) == spec['mathOnly'], 'SC11B_MODEL_MODE_MISMATCH')
    if spec['screeningMethod'] == 'v3':
        view, d = C.infer(w, None)
    else:
        view, d = O.infer(w, None)
    if len(view['keys']) == 1:
        return view, d
    caps = w.initial_capitals[w.actor // 6]
    trial = d['trialComposition']
    if trial['control'] != spec['compositionControl']:
        trial = C.compose(d, caps, spec['compositionControl'])
    d['trialComposition'] = trial
    d.update(neural_receipt(d, caps, model, spec['neuralInfluence'], spec['neuralScoring']))
    d['scores'] = final_scores(d, trial, spec)
    winner = max(range(len(view['keys'])), key=d['scores'].__getitem__)
    S.require(winner in trial['eligible'], 'SC11B_NONELIGIBLE_SELECTION')
    chosen = next(x for x in d['finalists'] if x['index'] == winner)
    d['selectedPlan'] = [{'hypothesis': k, 'responseHypothesis': h['responseHypothesis'],
                          'conditionalOrders': h['orders'], 'potential': h['values']}
                         for k, h in enumerate(chosen['paths'])]
    d['goal'] = f"{spec['composition']} / {spec['screeningMethod']} / Wide {spec['neuralInfluence']:g} / {spec['neuralScoring']}"
    return view, d


class Store(R.Store):
    def __init__(self, root, lab=RP.LAB, mode='replay'):
        self.root, self.lab, self.mode = Path(root).resolve(), Path(lab).resolve(), mode
        e = RP.envelope(self.root / 'plan.json'); self.plan = e['payload']
        S.require(self.plan['schema'] == SCHEMA and e['binding'] == RP.digest(self.plan), 'SC11B_PLAN_DRIFT')
        S.require(self.plan['law'] == S.law_hashes(self.lab) and
                  self.plan['runtimeSources'] == source_hashes() and
                  self.plan['runner'] == S.sha(__file__) and
                  self.plan['bridge'] == S.sha(R.BRIDGE) and
                  self.plan['screeningBridge'] == S.sha(O.N.BRIDGE), 'SC11B_SOURCE_DRIFT')
        validate_spec(self.plan['spec'])
        initial = RP.envelope(self.root / 'worlds' / RUN / 'initial.json')['payload']['state']
        self.caps = {p: [n['id'] for n in initial['systems'] if n['owner'] == p and n['kind'] == 'capital'] for p in range(2)}

    def verify_action(self, item, state, spec, t, actor, i):
        d = item['decision']
        # Reuse historical receipt validation. Player delegation uses exactly the
        # same decision authority as sim, with the actual source retained in storage.
        if spec['mode'] == 'player' and d['source'] == 'delegated':
            checked = dict(item, decision=dict(d, source='forced' if len(d['legalKeys']) == 1 else 'inferred'))
            super().verify_action(checked, state, dict(spec, mode='sim'), t, actor, i)
        else:
            super().verify_action(item, state, spec, t, actor, i)
        if d['source'] == 'player':
            S.require(d['appliedPolicy'] == 'player' and d['modelCalls'] == 0, 'SC11B_PLAYER_RECEIPT_DRIFT')
            return
        keys = d['legalKeys']
        if len(keys) == 1:
            S.require(d['modelCalls'] == 0, 'SC11B_FORCED_CALLS')
            return
        trial = C.compose(d, self.caps[actor // 6], spec['compositionControl'])
        S.require(RP.digest(trial) == RP.digest(d['trialComposition']), 'SC11B_COMPOSITION_DRIFT')
        n = d['nomination']; idx = [x['index'] for x in d['finalists']]
        if spec['screeningMethod'] != 'v3':
            f = {k: np.asarray(v) for k, v in n['components'].items()}
            ids = O.O.nominate(keys, n['baseline'], d['rootLocalRunway'], f, spec['screeningMethod'])
            S.require(n['method'] == spec['screeningMethod'] and n['indices'] == ids == idx, 'SC11B_SCREEN_DRIFT')
        else:
            S.require(n['indices'] == idx, 'SC11B_SCREEN_DRIFT')
        raw, adjusted, neural = d['deepMathScores'], d['deepAdjustedScores'], d['neural']
        S.require(raw == [c['score'] for c in d['finalists']] and d['modelCalls'] <= len(idx), 'SC11B_FINALIST_RECEIPT_DRIFT')
        status = neural['status']
        S.require(d['neuralStatus'] == status and status in ('MATH_ONLY','NONDISCRIMINATING','APPLIED') and
                  (status == 'MATH_ONLY') == spec['mathOnly'], 'SC11B_NEURAL_STATUS_DRIFT')
        policy = {'MATH_ONLY':'trajectory-math', 'NONDISCRIMINATING':'trajectory-math-nondiscriminating', 'APPLIED':'trajectory-Wide-bounded'}[status]
        S.require(d['appliedPolicy'] == policy, 'SC11B_NEURAL_POLICY_DRIFT')
        if not spec['mathOnly']:
            from tools import nanojev_sc08b_gs04b4 as B4
            x = np.asarray([[B4.D.faculties(h, self.caps[actor // 6]) for h in c['paths']] for c in d['finalists']])
            gate = B4.E.discrimination(B4.S.panels(x)['geometric'].mean((1,2)), idx.index(0))
            S.require(gate == neural['gate'] and (status == 'APPLIED') == (gate['pass'] and len(trial['eligible']) > 1), 'SC11B_GATE_DRIFT')
            if status == 'APPLIED':
                ranks = B4.S.ranks(B4.W.finite(neural['wide'], len(idx)))
                expected = [float(a + .025 * spec['neuralInfluence'] / 10 * (r - .5)) for a, r in zip(raw, ranks)]
                if spec['neuralScoring'] == 'wait-relative':
                    receipt, expected = scoring_receipt(raw, neural['wide'], idx, spec['neuralInfluence'])
                    recorded = neural.get('scoring', {})
                    S.require(set(recorded) == set(receipt) and
                              all(recorded[k] == receipt[k] for k in receipt if k != 'offsets') and
                              len(recorded['offsets']) == len(idx) and
                              np.allclose(recorded['offsets'], receipt['offsets'], rtol=0, atol=1e-12),
                              'SC11B_SCORING_RECEIPT_DRIFT')
                else:
                    S.require('scoring' not in neural, 'SC11B_UNEXPECTED_SCORING_RECEIPT')
                S.require(np.allclose(ranks, neural['ranks'], rtol=0, atol=1e-12) and
                          np.allclose(adjusted, expected, rtol=0, atol=1e-12) and
                          neural['faculties'] == x.tolist() and
                          neural['prompts'] == B4.wide_rows([keys[j] for j in idx], x) and
                          len(neural['tokenHashes']) == len(idx), 'SC11B_WIDE_RECEIPT_DRIFT')
        if status != 'APPLIED':
            S.require('scoring' not in neural and raw == adjusted and d['modelCalls'] == 0, 'SC11B_INACTIVE_NEURAL_DRIFT')
        S.require(np.allclose(final_scores(d, trial, spec), d['scores'], rtol=0, atol=1e-10), 'SC11B_SCORE_DRIFT')


class World(A.World):
    def __init__(self, root, plan):
        self.root, self.plan, self.spec = Path(root).resolve(), plan, plan['spec']
        self.variant = self.spec['variant']; self.folder = self.root / 'worlds' / RUN / 'checkpoints'
        S.sealed(self.root / 'plan.json', RP.digest(plan), plan)
        self.folder.mkdir(parents=True, exist_ok=True)
        initial = T.game(self.variant, 'start', seed=self.spec['seed'])
        self.binding = RP.digest({'plan': RP.digest(plan), 'spec': self.spec, 'initial': RP.digest(initial)})
        S.sealed(self.folder.parent / 'initial.json', self.binding, initial)
        data = Store(root).load(RUN)
        self.step, self.state = data['verifiedSteps'], data['frames'][-1]['state']
        self.initial_capitals = {p: [n['id'] for n in initial['state']['systems'] if n['owner'] == p and n['kind'] == 'capital'] for p in range(2)}
        self.calls = sum(f.get('decision', {}).get('modelCalls', 0) for f in data['frames'])
        self.delegate_model = None

    def manual(self, key=None):
        if key is not None:
            return T.World.manual(self, key)
        S.require(self.actor is not None and self.spec['mode'] == 'player', 'Not player turn')
        started = time.monotonic(); view, d = infer(self, self.delegate_model)
        self.action(view, d, 'delegated', started)
        if self.actor is None and not self.complete:
            self.tick()


compare_baseline = A.compare_baseline


def open_store(root, mode='replay'):
    schema = RP.envelope(Path(root) / 'plan.json')['payload']['schema']
    stores = {SCHEMA: Store, A.SCHEMA: A.Store, R.SCHEMA: R.Store, C.SCHEMA: C.Store, O.SCHEMA: O.Store}
    S.require(schema in stores, 'SC11B_UNSUPPORTED_RECORDING_SCHEMA')
    return stores[schema](root, mode=mode)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--version', choices=('current','restructured'), default='current')
    p.add_argument('--composition', choices=COMPOSITIONS, default='75-25')
    p.add_argument('--screening', choices=SCREENINGS, default='v3')
    p.add_argument('--neural-influence', type=float, choices=R.INFLUENCES, default=0.)
    p.add_argument('--neural-scoring', choices=NEURAL_SCORINGS, default='rank')
    modes = p.add_mutually_exclusive_group()
    modes.add_argument('--player', action='store_true'); modes.add_argument('--replay', action='store_true'); modes.add_argument('--verify', action='store_true')
    p.add_argument('--headless', action='store_true'); p.add_argument('--root', type=Path, required=True)
    p.add_argument('--base', type=Path, default=S.BASE); p.add_argument('--seed', type=int, default=62027015)
    p.add_argument('--turns', type=int, default=6); p.add_argument('--width', type=int, default=4)
    p.add_argument('--port', type=int, default=0); p.add_argument('--no-browser', action='store_true')
    p.add_argument('--compare-baseline', type=Path, help='Verify identical selected actions and states against an existing recording')
    a = p.parse_args(argv); root = a.root.resolve(); base = a.base.resolve()
    if a.headless and (a.player or a.replay or a.verify): p.error('--headless is autonomous execution only')
    if a.compare_baseline and not a.verify: p.error('--compare-baseline requires --verify')
    if a.replay: return S.serve(open_store(root), None, a.port, a.no_browser)
    if a.verify:
        data = open_store(root).load(RUN)
        S.require(data['complete'], 'SC11B_INCOMPLETE_RECORDING')
        decisions = [f['decision'] for f in data['frames'] if f['kind'] == 'action']
        result = {'root': str(root), 'verifiedSteps': data['verifiedSteps'], 'status': 'COMPLETE',
                  'modelCalls': sum(d['modelCalls'] for d in decisions),
                  'neuralAppliedDecisions': sum(d.get('planEvents', {}).get('neuralStatus') == 'APPLIED' for d in decisions)}
        if a.compare_baseline: result['baselineIdenticalSteps'] = compare_baseline(data, open_store(a.compare_baseline))
        print(json.dumps(result), flush=True); return 0
    for name in S.SOURCE_NAMES:
        src = (base / name).resolve()
        S.require(root != src and root not in src.parents and src not in root.parents, 'Output overlaps historical source')
    mode = 'player' if a.player else 'sim'
    plan = plan_for(a.version, a.seed, a.turns, mode, base, a.composition, a.screening, a.neural_influence, a.width, a.neural_scoring)
    from tools.nanojev_sc08_set1_honest_smoke import lock
    with lock(root):
        w = World(root, plan); factory = T.no_model if plan['spec']['mathOnly'] else S.frozen_model
        if a.player:
            with factory(base) as model:
                w.delegate_model = model
                return S.serve(Store(root, mode=mode), S.Session(w, mode, base, model_factory=factory, scorer=infer), a.port, a.no_browser)
        session = S.Session(w, mode, base, model_factory=factory, scorer=infer)
        if not a.headless:
            return S.serve(Store(root, mode=mode), session, a.port, a.no_browser)
        session.worker(); S.require(w.complete and not session.error, session.error or 'SC11B_INCOMPLETE')
        data = Store(root).load(RUN)
        print(json.dumps({'root': str(root), 'verifiedSteps': data['verifiedSteps'], 'turns': w.state['t'],
                          'metrics': w.state['metrics'], 'population': sum(n['population'] for n in w.state['systems']),
                          'modelCalls': w.calls}), flush=True)
    return 0


if __name__ == '__main__': raise SystemExit(main())
