"""SC19E controlled affix/bias replacement probe, frozen Wide only.
No game-law changes, training, fitted readout, or production score intervention.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import math
import os
import random
from pathlib import Path

from tools import nanojev_sc08_set1_affix_smoke as affix
from tools import strategic_composition as composition

FACULTIES = ('retention', 'population', 'food', 'energy', 'capacity', 'military', 'fleet')
SCHEMA = 'sc19e.affix-bias-smoke.v1'
FIX = Path(__file__).resolve().parents[1] / 'fixtures' / 'sc08_set1'


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def rng_for(seed, domain):
    return random.Random(int(digest([seed, domain]), 16))


def write(path, value):
    temp = path.with_name(path.name + '.tmp')
    temp.write_text(json.dumps(value, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    os.replace(temp, path)


def dictionary():
    raw = (FIX / 'dictionary.json').read_bytes()
    fixture = json.loads((FIX / 'one_affix.json').read_text(encoding='utf-8'))
    words = json.loads(raw)['affixes']
    if (len(words) != 576 or len(set(words)) != 576 or
            hashlib.sha256(raw).hexdigest() != fixture['dictionary_sha256']):
        raise ValueError('AFFIX_DICTIONARY_DRIFT')
    return words


def generated_affix(rng, words):
    seed = rng.getrandbits(800).to_bytes(100, 'big')
    return affix.encode(seed, words)


def make_shard(seed, individual, favored, strength):
    # These are controlled preference parameters, NOT learned model weights.
    weights = {name: 1 for name in FACULTIES}
    weights[favored] += strength
    payload = {'individual': individual, 'favored': favored, 'weights': weights,
               'generationSeed': digest([seed, 'bias', individual])}
    return dict(payload, id=digest(payload))


def generate(seed, words):
    """Generate affix and own bias together; keep the predecessor immutable."""
    base = generated_affix(rng_for(seed, 'affix-original'), words)
    donor = generated_affix(rng_for(seed, 'affix-independent'), words)
    positions = [i for i in range(88) if base[i] != donor[i]]
    rng_for(seed, 'replacement-position').shuffle(positions)
    for i in positions:
        child = base.copy()
        child[i] = donor[i]
        if affix.decode(child, words) is not None:
            break
    else:
        raise ValueError('NO_VALID_AFFIX_REPLACEMENT')
    if len({tuple(base), tuple(child), tuple(donor)}) != 3:
        raise ValueError('AFFIX_IDENTITY_COLLISION')
    names = ('original', 'replacement', 'independent')
    # Opposing biases are a deliberate experimental control; strengths are
    # independently seeded. Neither words nor candidate values select them.
    favored = ('population', 'fleet', rng_for(seed, 'independent-axis').choice(('population', 'fleet')))
    result = []
    for name, seq, axis in zip(names, (base, child, donor), favored):
        shard = make_shard(seed, name, axis, rng_for(seed, 'strength-' + name).randint(2, 5))
        payload = {'individual': name, 'words': seq, 'seedHex': affix.decode(seq, words).hex(),
                   'biasShard': shard, 'parentAffix': None, 'donorAffix': None, 'replacement': None}
        if name == 'replacement':
            payload.update(parentAffix=digest(base), donorAffix=digest(donor),
                           replacement={'position': i + 1, 'old': base[i], 'new': donor[i]})
        result.append(dict(payload, affixId=digest(seq), generationId=digest(payload)))
    return result


def cases(seed):
    """Two fresh conditional projection pairs with exact mathematical ties.

    Each candidate has two hypotheses, four ticks and seven faculties. Swapping
    population and fleet preserves all four anonymous composition reductions.
    Equal external utility is stipulated in these synthetic fixtures.
    """
    import numpy as np
    out = []
    for j in range(2):
        rng = rng_for(seed, 'forecast-' + str(j))
        a, b = [], []
        for h in range(2):
            aa, bb = [], []
            for t in range(4):
                low = rng.randint(300, 600)
                high = low + rng.randint(80, 300)
                x = [rng.randint(400, 900) for _ in FACULTIES]
                x[1], x[6] = (high, low) if j == 0 else (low, high)
                y = x.copy(); y[1], y[6] = y[6], y[1]
                aa.append(x); bb.append(y)
            a.append(aa); b.append(bb)
        x = np.array([a, b], dtype=float) / 1000
        f = composition.features(x, np.full((2, 2), .5))
        if any(not math.isclose(float(v[0]), float(v[1]), abs_tol=1e-12, rel_tol=0) for v in f.values()):
            raise ValueError('MATHEMATICAL_TIE_DRIFT')
        out.append({'id': 'forecast-' + str(j), 'A': a, 'B': b,
                    'mathFeatures': {k: v.tolist() for k, v in f.items()}})
    return out


def expected(case, shard, reverse=False):
    weights = [shard['weights'][name] for name in FACULTIES]
    def value(option):
        return sum(sum(w * v for w, v in zip(weights, row)) for h in option for row in h)
    delta = value(case['A']) - value(case['B'])
    if not delta:
        raise ValueError('UNINFORMATIVE_BIAS_FIXTURE')
    return (1 if delta > 0 else -1) * (-1 if reverse else 1)


def question(case, shard, reverse=False):
    a, b = (case['B'], case['A']) if reverse else (case['A'], case['B'])
    # No case ID, mutation provenance, favored-axis label, or reference answer
    # is passed. Affix words enter through the existing native conditioning path.
    return ('Two conditional hypotheses with four successive ticks each. '
            'All capability scores are integers from 0 to 1000; higher is better. '
            'The alternatives have equal baseline utility and security. '
            'Faculty order: ' + ', '.join(FACULTIES) + '. '
            'Individual bias weights in that order: ' + json.dumps([shard['weights'][k] for k in FACULTIES]) + '. '
            'For this individual, value is the equally weighted mean over the eight ticks '
            'of the sum of capability scores multiplied by the individual bias weights. '
            'Option A: ' + json.dumps(a, separators=(',', ':')) + '. '
            'Option B: ' + json.dumps(b, separators=(',', ':')) + '. '
            'Does option A have greater value for this individual than option B? '
            'YES is +1; NO is -1. Numerical answer:')


def deck(seed, words):
    individuals, forecasts = generate(seed, words), cases(seed)
    probes = []
    for case in forecasts:
        for individual in individuals:
            for owner in individuals:
                for reverse in (False, True):
                    shard = owner['biasShard']
                    probes.append({'case': case['id'], 'individual': individual['individual'],
                                   'affixId': individual['affixId'], 'biasOwner': owner['individual'],
                                   'biasId': shard['id'], 'ownBias': owner is individual,
                                   'reverse': reverse, 'words': individual['words'],
                                   'prompt': question(case, shard, reverse), 'expected': expected(case, shard, reverse)})
    # Fixed random order reduces simple sequential grouping artifacts; no fitting.
    rng_for(seed, 'probe-order').shuffle(probes)
    return individuals, forecasts, probes


def sign(v):
    if not math.isfinite(v):
        raise ValueError('NONFINITE_WIDE_SCORE')
    return (v > 0) - (v < 0)


def evaluate(probes, results):
    if len(results) != len(probes):
        raise ValueError('INCOMPLETE_SMOKE')
    by = {}
    for p, r in zip(probes, results):
        key = (p['case'], p['individual'], p['biasOwner'], p['reverse'])
        if key in by:
            raise ValueError('DUPLICATE_PROBE')
        by[key] = (p['expected'], sign(float(r['wide'])))
    def correct(key):
        y, p = by[key]; return y == p
    groups = [(c, i, b) for c, i, b, rev in by if not rev]
    pairs = sum(correct((c,i,b,False)) and correct((c,i,b,True)) for c,i,b in groups)
    # Same shard, same case, different affix: both sides must be correct.
    invariant = [(c,b,r) for c,i,b,r in by if i == 'original']
    retained = sum(all(correct((c,i,b,r)) for i in ('original','replacement','independent')) for c,b,r in invariant)
    switch = [(c,i,r) for c,i,b,r in by if b == 'original']
    flips = sum(correct((c,i,'original',r)) and correct((c,i,'replacement',r)) and
                by[(c,i,'original',r)][1] == -by[(c,i,'replacement',r)][1] for c,i,r in switch)
    n_correct = sum(y == p for y,p in by.values())
    return {'correct': n_correct, 'total': len(by), 'bothOrdersCorrect': pairs, 'orderPairs': len(groups),
            'fixedBiasAcrossAffixesCorrect': retained, 'fixedBiasGroups': len(invariant),
            'biasExchangeCorrect': flips, 'biasExchangeGroups': len(switch),
            'ownBiasCorrect': sum(correct(k) for k in by if k[1] == k[2]),
            'ownBiasTotal': sum(k[1] == k[2] for k in by),
            'result': 'CONTROLLED_DIRECTION_PASS' if n_correct == len(by) else 'CONTROLLED_DIRECTION_NOT_QUALIFIED'}


def run_probes(head, probes, out):
    from tools import nanojev_ai15_native as native
    # Preflight exact native token construction for every row, with no truncation.
    prepared = []
    for p in probes:
        body = native.tok_ids(head.tok, ' '.join(p['words']))
        ids = native.native_ids(head.tok, p['prompt'], body, 0, special=True, max_length=head.max_length)
        prepared.append((p, body, ids))
    results = []
    with (out / 'observations.jsonl').open('x', encoding='utf-8') as f:
        for i, (p, body, ids) in enumerate(prepared):
            value = float(head.predict({'id': f'bias-{i}', 'population': 'game', 'prompt': p['prompt']}, body, 0)['wide'])
            activation = [float(v) for v in head.last_activation]
            if not activation or not all(math.isfinite(v) for v in activation):
                raise ValueError('INVALID_ACTIVATION')
            row = dict(p, wide=value, observed=sign(value), inputHash=digest(ids), tokenCount=len(ids),
                       activation=activation, activationHash=digest(activation))
            f.write(json.dumps(row, allow_nan=False) + '\n'); f.flush(); os.fsync(f.fileno())
            results.append(row)
            print('SC19E BIAS', i+1, '/', len(prepared), p['individual'], p['biasOwner'],
                  'expected', p['expected'], 'observed', row['observed'], flush=True)
    return evaluate(probes, results)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root', type=Path, required=True)
    p.add_argument('--ai16-plan', type=Path)
    p.add_argument('--seed', type=int, default=62027901)
    p.add_argument('--device', choices=('cpu', 'cuda'), default='cuda')
    p.add_argument('--threads', type=int, default=4)
    p.add_argument('--plan-only', action='store_true')
    a = p.parse_args(argv)
    if a.threads < 1 or (not a.plan_only and (not a.ai16_plan or not a.ai16_plan.is_file())):
        p.error('Live smoke requires an existing --ai16-plan and positive threads; no surrogate')
    words = dictionary(); individuals, forecasts, probes = deck(a.seed, words)
    a.root.mkdir(parents=True, exist_ok=False)
    write(a.root / 'bias-shards.json', {'schema': SCHEMA, 'seed': a.seed, 'individuals': individuals})
    write(a.root / 'plan.json', {'schema': SCHEMA, 'seed': a.seed, 'dictionaryHash': digest(words),
          'sourceSHA256': {Path(v).name: hashlib.sha256(Path(v).read_bytes()).hexdigest()
                           for v in (__file__, affix.__file__, composition.__file__)}, 'forecasts': forecasts,
          'probeDeckSHA256': digest(probes), 'probes': probes, 'plannedProbeCalls': len(probes)})
    report = {'schema': SCHEMA, 'status': 'PLAN_ONLY' if a.plan_only else 'RUNNING', 'probeCalls': 0,
              'plannedProbeCalls': len(probes), 'gameSimulationCalls': 0, 'productionModified': False,
              'qualification': 'CONTROLLED_PREFERENCE_TRANSFER_ONLY'}
    write(a.root / 'report.json', report)
    if a.plan_only:
        print('SC19E BIAS PLAN_ONLY', len(probes), a.root, flush=True); return 0
    os.environ['HF_HUB_OFFLINE'] = '1'; os.environ['TRANSFORMERS_OFFLINE'] = '1'
    try:
        from tools.nanojev_sc08b_competitive import native_head
        ctx, _ = native_head(a)
        with ctx as head:
            write(a.root / 'backbone.json', head.identity)
            measurements = run_probes(head, probes, a.root)
        report.update(status='COMPLETE', probeCalls=len(probes), measurements=measurements)
        write(a.root / 'report.json', report)
        print('SC19E BIAS', measurements['result'], a.root / 'report.json', flush=True)
        return 0 if measurements['result'] == 'CONTROLLED_DIRECTION_PASS' else 1
    except BaseException as e:
        path = a.root / 'observations.jsonl'
        completed = 0
        if path.exists():
            with path.open(encoding='utf-8') as f:
                completed = sum(1 for _ in f)
        report.update(status='FAILED', error=f'{type(e).__name__}: {e}', probeCalls=completed)
        write(a.root / 'report.json', report)
        raise


if __name__ == '__main__':
    raise SystemExit(main())
