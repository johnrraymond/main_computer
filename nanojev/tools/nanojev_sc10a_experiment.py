"""SC10A common experimental entry point; historical SC08 authorities remain frozen."""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np
from tools import nanojev_sc08b_omission_trial as O

C, R, T, S, RP, RUN = O.C, O.R, O.T, O.S, O.RP, O.RUN
SCHEMA = 'sc10a.space-captain.experiment.v1'
COMPOSITIONS = ('v3', '75-25')
SCREENINGS = ('v3', 'uncovered-runway')
HERE = Path(__file__).resolve().parent


def source_hashes():
    # Bind both historical planner implementations and the frozen neural entry points.
    return O.source_hashes() | {n: S.sha(HERE / n) for n in (
        'nanojev_sc10a_experiment.py', 'nanojev_sc08b_gs04b4.py',
        'nanojev_sc08b_gs04.py', 'nanojev_sc08b_gs04b3d1.py',
        'nanojev_sc08b_gs04a.py', 'nanojev_sc08b_gs04a2.py',
        'nanojev_sc08b_gs04b3d2.py')}


def validate_spec(spec):
    S.require(spec['variant'] in ('current', 'restructured') and
              spec['mode'] in ('sim', 'player') and
              spec['composition'] in COMPOSITIONS and spec['screeningMethod'] in SCREENINGS and
              spec['compositionControl'] == (spec['composition'] == 'v3') and
              spec['neuralInfluence'] in R.INFLUENCES and
              spec['mathOnly'] == (spec['neuralInfluence'] == 0) and
              1 <= spec['turns'] <= 30 and 1 <= spec['width'] <= 12 and
              -(2**31) <= spec['seed'] < 2**31, 'SC10A_INVALID_SPEC')


def plan_for(variant, seed, turns, mode, base, composition, screening, influence, width=4):
    # Original player plans were math-only. For hybrid delegation bind the same
    # frozen parent sources as autonomous neural runs, then declare player control.
    p = R.plan_for(variant, seed, turns, 'sim' if influence else mode,
                   base, influence == 0, width, influence)
    p.update(schema=SCHEMA, runner=S.sha(__file__), runtimeSources=source_hashes(),
             screeningBridge=S.sha(O.N.BRIDGE))
    label = f'{composition}/{screening}/wide-{influence:g}'
    p['spec'].update(mode=mode, composition=composition, compositionControl=composition == 'v3',
                     screeningMethod=screening, plannerRevision='SC10A',
                     policies={str(i): label for i in range(2)})
    validate_spec(p['spec'])
    return p


def neural_receipt(d, caps, model, influence):
    """V3's existing Wide prompt, discrimination gate and bounded rank increment.

    The historical V3 source is hash-bound by existing recordings. This forward
    adapter preserves its neural arithmetic verbatim rather than editing that file.
    Apply to the nominated frontier once, independent of the mathematical blend.
    """
    raw = d['deepMathScores']; finalists = d['finalists']; idx = [c['index'] for c in finalists]
    adjusted = raw[:]; calls = 0; neural = {'status': 'MATH_ONLY'}; applied = 'trajectory-math'
    S.require((model is None) == (influence == 0), 'SC10A_MODEL_MODE_MISMATCH')
    if model is not None:
        _, _, B4, cap = model
        x = np.asarray([[B4.D.faculties(h, caps) for h in c['paths']] for c in finalists])
        S.require(x.shape == (len(idx), 2, 4, 7) and np.isfinite(x).all(), 'Invalid trajectory faculties')
        geo = B4.S.panels(x)['geometric'].mean((1, 2)); gate = B4.E.discrimination(geo, idx.index(0))
        neural = {'status': 'NONDISCRIMINATING', 'gate': gate}; applied = 'trajectory-math-nondiscriminating'
        if gate['pass'] and len(d['eligibleFinalists']) > 1:
            rows = B4.wide_rows([d['legalKeys'][i] for i in idx], x)
            for _, _, prompt in rows:
                cap.N.native_ids(cap.h.tok, prompt, [], 0, special=True, max_length=cap.context)
            start = cap.calls
            _, detail, _, hashes = cap.score({'candidates': [{'key': d['legalKeys'][i]} for i in idx]}, 'A', rows, None)
            wide = B4.W.finite(detail['wide'], len(idx)); ranks = B4.S.ranks(wide)
            adjusted = [float(a + .025 * (influence / 10) * (r - .5)) for a, r in zip(raw, ranks)]
            calls = cap.calls - start; applied = 'trajectory-Wide-bounded'
            neural = {'status': 'APPLIED', 'gate': gate, 'wide': wide.tolist(), 'ranks': ranks.tolist(),
                      'prompts': rows, 'tokenHashes': hashes, 'faculties': x.tolist()}
    return dict(deepAdjustedScores=adjusted, modelCalls=calls, appliedPolicy=applied,
                neuralStatus=neural['status'], neural=neural)


def final_scores(d, trial, spec):
    # Preserve the exact SC09 math score vector. Original neural V3 retains its
    # original nonfinalist floor. Hybrid blends receive the same absolute rank
    # increment AFTER math composition (not a second application or a 75% scaling).
    if spec['mathOnly']:
        return C.selection(d, trial)
    idx = [x['index'] for x in d['finalists']]
    if spec['composition'] == 'v3':
        adjusted = d['deepAdjustedScores']; floor = min(adjusted) - 2
        scores = [floor + float(x) for x in d['shortScores']]
        for i in trial['eligible']:
            scores[i] = adjusted[idx.index(i)]
        return scores
    values = [v + (d['deepAdjustedScores'][idx.index(i)] - d['deepMathScores'][idx.index(i)])
              for i, v in zip(trial['eligible'], trial['values'])]
    return C.selection(d, dict(trial, values=values))


def infer(w, model):
    spec = w.spec
    S.require((model is None) == spec['mathOnly'], 'SC10A_MODEL_MODE_MISMATCH')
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
    d.update(neural_receipt(d, caps, model, spec['neuralInfluence']))
    d['scores'] = final_scores(d, trial, spec)
    winner = max(range(len(view['keys'])), key=d['scores'].__getitem__)
    S.require(winner in trial['eligible'], 'SC10A_NONELIGIBLE_SELECTION')
    chosen = next(x for x in d['finalists'] if x['index'] == winner)
    d['selectedPlan'] = [{'hypothesis': k, 'responseHypothesis': h['responseHypothesis'],
                          'conditionalOrders': h['orders'], 'potential': h['values']}
                         for k, h in enumerate(chosen['paths'])]
    d['goal'] = f"{spec['composition']} / {spec['screeningMethod']} / Wide {spec['neuralInfluence']:g}"
    return view, d


class Store(R.Store):
    def __init__(self, root, lab=RP.LAB, mode='replay'):
        self.root, self.lab, self.mode = Path(root).resolve(), Path(lab).resolve(), mode
        e = RP.envelope(self.root / 'plan.json'); self.plan = e['payload']
        S.require(self.plan['schema'] == SCHEMA and e['binding'] == RP.digest(self.plan), 'SC10A_PLAN_DRIFT')
        S.require(self.plan['law'] == S.law_hashes(self.lab) and
                  self.plan['runtimeSources'] == source_hashes() and
                  self.plan['runner'] == S.sha(__file__) and
                  self.plan['bridge'] == S.sha(R.BRIDGE) and
                  self.plan['screeningBridge'] == S.sha(O.N.BRIDGE), 'SC10A_SOURCE_DRIFT')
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
            S.require(d['appliedPolicy'] == 'player' and d['modelCalls'] == 0, 'SC10A_PLAYER_RECEIPT_DRIFT')
            return
        keys = d['legalKeys']
        if len(keys) == 1:
            S.require(d['modelCalls'] == 0, 'SC10A_FORCED_CALLS')
            return
        trial = C.compose(d, self.caps[actor // 6], spec['compositionControl'])
        S.require(RP.digest(trial) == RP.digest(d['trialComposition']), 'SC10A_COMPOSITION_DRIFT')
        n = d['nomination']; idx = [x['index'] for x in d['finalists']]
        if spec['screeningMethod'] != 'v3':
            f = {k: np.asarray(v) for k, v in n['components'].items()}
            ids = O.O.nominate(keys, n['baseline'], d['rootLocalRunway'], f, spec['screeningMethod'])
            S.require(n['method'] == spec['screeningMethod'] and n['indices'] == ids == idx, 'SC10A_SCREEN_DRIFT')
        else:
            S.require(n['indices'] == idx, 'SC10A_SCREEN_DRIFT')
        raw, adjusted, neural = d['deepMathScores'], d['deepAdjustedScores'], d['neural']
        S.require(raw == [c['score'] for c in d['finalists']] and d['modelCalls'] <= len(idx), 'SC10A_FINALIST_RECEIPT_DRIFT')
        status = neural['status']
        S.require(d['neuralStatus'] == status and status in ('MATH_ONLY','NONDISCRIMINATING','APPLIED') and
                  (status == 'MATH_ONLY') == spec['mathOnly'], 'SC10A_NEURAL_STATUS_DRIFT')
        policy = {'MATH_ONLY':'trajectory-math', 'NONDISCRIMINATING':'trajectory-math-nondiscriminating', 'APPLIED':'trajectory-Wide-bounded'}[status]
        S.require(d['appliedPolicy'] == policy, 'SC10A_NEURAL_POLICY_DRIFT')
        if not spec['mathOnly']:
            from tools import nanojev_sc08b_gs04b4 as B4
            x = np.asarray([[B4.D.faculties(h, self.caps[actor // 6]) for h in c['paths']] for c in d['finalists']])
            gate = B4.E.discrimination(B4.S.panels(x)['geometric'].mean((1,2)), idx.index(0))
            S.require(gate == neural['gate'] and (status == 'APPLIED') == (gate['pass'] and len(trial['eligible']) > 1), 'SC10A_GATE_DRIFT')
            if status == 'APPLIED':
                ranks = B4.S.ranks(B4.W.finite(neural['wide'], len(idx)))
                expected = [float(a + .025 * spec['neuralInfluence'] / 10 * (r - .5)) for a, r in zip(raw, ranks)]
                S.require(np.allclose(ranks, neural['ranks'], rtol=0, atol=1e-12) and
                          np.allclose(adjusted, expected, rtol=0, atol=1e-12) and
                          neural['faculties'] == x.tolist() and
                          neural['prompts'] == B4.wide_rows([keys[j] for j in idx], x) and
                          len(neural['tokenHashes']) == len(idx), 'SC10A_WIDE_RECEIPT_DRIFT')
        if status != 'APPLIED':
            S.require(raw == adjusted and d['modelCalls'] == 0, 'SC10A_INACTIVE_NEURAL_DRIFT')
        S.require(np.allclose(final_scores(d, trial, spec), d['scores'], rtol=0, atol=1e-10), 'SC10A_SCORE_DRIFT')


class World(R.World):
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

    def tick(self):
        super().tick()
        if self.delegate_model is not None:
            self.delegate_model[-1].cache.clear()


def compare_baseline(data, baseline):
    old = baseline.load(RUN)
    S.require(data['complete'] and old['complete'] and len(data['frames']) == len(old['frames']), 'SC10A_INCOMPLETE_COMPARISON')
    for a, b in zip(data['frames'], old['frames']):
        S.require(RP.digest(a['state']) == RP.digest(b['state']) and
                  a.get('decision', {}).get('selected') == b.get('decision', {}).get('selected'),
                  f"SC10A_BASELINE_DIVERGENCE step={a['step']}")
    return data['verifiedSteps']


def open_store(root, mode='replay'):
    schema = RP.envelope(Path(root) / 'plan.json')['payload']['schema']
    stores = {SCHEMA: Store, R.SCHEMA: R.Store, C.SCHEMA: C.Store, O.SCHEMA: O.Store}
    S.require(schema in stores, 'SC10A_UNSUPPORTED_RECORDING_SCHEMA')
    return stores[schema](root, mode=mode)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--version', choices=('current','restructured'), default='current')
    p.add_argument('--composition', choices=COMPOSITIONS, default='75-25')
    p.add_argument('--screening', choices=SCREENINGS, default='v3')
    p.add_argument('--neural-influence', type=float, choices=R.INFLUENCES, default=0.)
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
        S.require(data['complete'], 'SC10A_INCOMPLETE_RECORDING')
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
    plan = plan_for(a.version, a.seed, a.turns, mode, base, a.composition, a.screening, a.neural_influence, a.width)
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
        session.worker(); S.require(w.complete and not session.error, session.error or 'SC10A_INCOMPLETE')
        data = Store(root).load(RUN)
        print(json.dumps({'root': str(root), 'verifiedSteps': data['verifiedSteps'], 'turns': w.state['t'],
                          'metrics': w.state['metrics'], 'population': sum(n['population'] for n in w.state['systems']),
                          'modelCalls': w.calls}), flush=True)
    return 0


if __name__ == '__main__': raise SystemExit(main())
