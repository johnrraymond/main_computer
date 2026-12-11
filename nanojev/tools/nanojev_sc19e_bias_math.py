"""SC19E2 exact preference reference and identifiability qualification (no model)."""
from __future__ import annotations
import argparse
from collections import Counter
from fractions import Fraction as Q
import itertools
import json
from pathlib import Path
import random
import numpy as np

FACULTIES = ('retention', 'population', 'food', 'energy', 'capacity', 'military', 'fleet')
SHAPE = (2, 4, 7)


def tensor(option):
    if len(option) != 2 or any(len(h) != 4 for h in option):
        raise ValueError('INVALID_FORECAST_SHAPE')
    rows = [r for h in option for r in h]
    if any(len(r) != 7 or any(type(v) is not int or not 0 <= v <= 1000 for v in r) for r in rows):
        raise ValueError('INVALID_FORECAST_SCORE')
    return rows


def weights(shard):
    w = shard['weights']
    if set(w) != set(FACULTIES) or any(type(v) is not int or v < 0 for v in w.values()):
        raise ValueError('INVALID_BIAS_WEIGHTS')
    return tuple(w[f] for f in FACULTIES)


def shard(w):
    return {'weights': dict(zip(FACULTIES, w, strict=True))}


def value(option, bias):
    w = weights(bias)
    return Q(sum(sum(wi * xi for wi, xi in zip(w, row)) for row in tensor(option)), 8)


def difference(a, b, bias):
    """Exact signed mean, in raw 0..1000 faculty units; no weight normalization."""
    return value(a, bias) - value(b, bias)


def contrast(a, b):
    """Independent sufficient-statistic calculation; integers before averaging."""
    aa, bb = np.asarray(tensor(a), dtype=np.int64), np.asarray(tensor(b), dtype=np.int64)
    return tuple(int(x) for x in (aa - bb).sum(axis=0))


def projected(d, w):
    return Q(sum(int(x) * int(y) for x, y in zip(d, w, strict=True)), 8)


def sign(x):
    return (x > 0) - (x < 0)


def eliminate(rows, rhs=None):
    """Exact Gauss-Jordan rank and (if unique and consistent) solution."""
    n = len(rows[0]); aug = [list(map(Q, row)) + ([] if rhs is None else [Q(rhs[i])]) for i, row in enumerate(rows)]
    k = 0; pivots = []
    for j in range(n):
        p = next((i for i in range(k, len(aug)) if aug[i][j]), None)
        if p is None:
            continue
        aug[k], aug[p] = aug[p], aug[k]
        z = aug[k][j]; aug[k] = [v / z for v in aug[k]]
        for i in range(len(aug)):
            if i != k:
                z = aug[i][j]
                aug[i] = [a - z*b for a,b in zip(aug[i], aug[k])]
        pivots.append(j); k += 1
    if rhs is None:
        return k, None
    if any(not any(row[:n]) and row[n] for row in aug):
        raise ValueError('INCONSISTENT_PREFERENCES')
    return k, tuple(aug[i][n] for i in range(n)) if k == n else None


def random_option(r):
    return [[[r.randrange(1001) for _ in FACULTIES] for _ in range(4)] for _ in range(2)]


def swapped(a, i, j):
    b = [[row.copy() for row in h] for h in a]
    for h in b:
        for row in h:
            row[i], row[j] = row[j], row[i]
    return b


def controlled(r, i, j):
    a = random_option(r)
    for h in a:
        for row in h:
            lo = r.randrange(0, 501); hi = r.randrange(lo+1, 1001)
            row[i], row[j] = hi, lo
    return a, swapped(a, i, j)


def constant(row):
    return [[list(row) for _ in range(4)] for _ in range(2)]


def qualify(seeds=range(62027901, 62027921)):
    from tools import nanojev_sc19e_bias_smoke as old
    from tools import strategic_composition as composition
    seeds = list(seeds); c = Counter(); examples = []; original_rows = []
    def check(name, ok):
        if not ok:
            raise AssertionError(name)
        c[name] += 1
    def parity(a, b, w):
        d = difference(a,b,shard(w))
        check('independent_exact_parity', d == projected(contrast(a,b),w))
        check('identity', difference(a,a,shard(w)) == 0)
        check('reversal', d == -difference(b,a,shard(w)))
        # Strict comparisons preserve zero when examined in both directions.
        check('paired_binary_encoding', int(d > 0)-int(-d > 0) == sign(d))
        return d
    design = []
    for seed in seeds:
        r = random.Random(seed)
        inds = old.generate(seed, old.dictionary())
        for case in old.cases(seed):
            a,b = case['A'],case['B']; original_rows.append(contrast(a,b))
            for owner in inds:
                bias = owner['biasShard']; w = weights(bias); d = parity(a,b,w)
                check('historical_sign_parity', old.expected(case,bias) == sign(d))
                for individual in inds:
                    # Affix identity is metadata; no affix token enters the explicit math.
                    record = dict(individual, biasShard=bias)
                    check('crossed_affix_reference', difference(a,b,record['biasShard']) == d)
        for i,j in itertools.combinations(range(7),2):
            a,b = controlled(r,i,j); dx = Q(contrast(a,b)[i],8)
            x = np.array([a,b],float)/1000
            features = composition.features(x,np.full((2,2),.5))
            check('anonymous_math_tie', all(abs(v[0]-v[1]) <= 1e-12 for v in features.values()))
            for s in range(-5,6):
                w = [1]*7; w[i] += max(s,0); w[j] += max(-s,0)
                d = parity(a,b,w)
                check('signed_strength_exact', d == s*dx)
                check('bias_swap', difference(a,b,shard([w[j] if k==i else w[i] if k==j else w[k] for k in range(7)])) == -d)
                if not s: check('neutral_tie', d==0)
            if not design or seed==seeds[0]: design.append(contrast(a,b))
            if seed==seeds[0] and (i,j)==(1,6):
                examples = [{'strength':s,'exact':str(s*dx),'decimal':float(s*dx)} for s in range(-5,6)]
        for _ in range(50):
            a,b,z = [random_option(r) for _ in range(3)]
            w,v = [[r.randrange(7) for _ in FACULTIES] for _ in range(2)]
            d = parity(a,b,w)
            check('superposition', difference(a,b,shard([x+y for x,y in zip(w,v)])) == d + difference(a,b,shard(v)))
            check('positive_homogeneity', difference(a,b,shard([3*x for x in w])) == 3*d)
            check('transitivity', d+difference(b,z,shard(w))==difference(a,z,shard(w)))
            p = r.sample(range(7),7)
            perm = lambda t: [[[row[k] for k in p] for row in h] for h in t]
            check('faculty_permutation', difference(perm(a),perm(b),shard([w[k] for k in p])) == d)
            check('scenario_permutation', difference(a[::-1],b[::-1],shard(w))==d)
            check('zero_vector', difference(a,b,shard([0]*7))==0)
    # All swap contrasts lie in the zero-sum subspace. Add a nonzero-sum anchor.
    anchor = contrast(constant([600]*7),constant([500]*7))
    full_design = design + [anchor]
    ranks = {'original_population_fleet':eliminate(original_rows)[0], 'all_21_axis_swaps':eliminate(design)[0], 'swaps_plus_anchor':eliminate(full_design)[0]}
    check('original_rank_one', ranks['original_population_fleet']==1)
    check('swap_rank_six', ranks['all_21_axis_swaps']==6)
    check('anchored_rank_seven', ranks['swaps_plus_anchor']==7)
    for seed in seeds:
        r = random.Random(seed+910000)
        for _ in range(10):
            w = [r.randrange(7) for _ in FACULTIES]
            y = [sum(a*b for a,b in zip(row,w)) for row in full_design]
            rank, fitted = eliminate(full_design,y)
            check('exact_shard_recovery', rank==7 and fitted==tuple(w))
            check('swap_common_offset_invisible', all(projected(row,w)==projected(row,[v+2 for v in w]) for row in design))
            for _ in range(5):
                a,b = random_option(r),random_option(r)
                check('unseen_forecast_recovery', projected(contrast(a,b),fitted)==difference(a,b,shard(w)))
                check('sign_scale_ambiguity', sign(difference(a,b,shard(w)))==sign(difference(a,b,shard([3*x for x in w]))))
    return {'status':'EXACT_MATHEMATICAL_REFERENCE_PASS','seeds':seeds,'checks':dict(c),'total_checks':sum(c.values()),'ranks':ranks,'strength_example':examples,'neural_calls':0,'production_modified':False,'limitations':['Synthetic forecasts; no strategic outcome qualification.','Full magnitude observations identify the seven weights only at full rank; binary signs alone cannot identify scale.','Bias weights are explicit nonnegative integers; signed direction is a relative preference, not negative absolute weight.']}


def threshold_qualification():
    """Binary comparisons at known thresholds recover magnitude, not just sign.

    Controlled domain: each nonnegative integral weight <=6; 8*D integral.
    Oracle is exact mathematics, not a model. Search upper bound is derived from
    the contrast and weight domain, without seeing the hidden weights.
    """
    def recover(row, oracle):
        bound = 6*sum(abs(x) for x in row)
        lo, hi = -bound, bound; calls = 0
        while lo < hi:
            mid = (lo+hi)//2
            calls += 1
            if oracle(mid): lo = mid+1
            else: hi = mid
        return lo, calls
    r = random.Random(62027901+1200000)
    design = [contrast(*controlled(r,i,6)) for i in range(6)]
    design.append(contrast(constant([600]*7),constant([500]*7)))
    recovered = queries = preferences = heldout = 0
    for _ in range(200):
        w = [r.randrange(7) for _ in FACULTIES]
        answers = []
        for row in design:
            truth = sum(x*y for x,y in zip(row,w))
            result, calls = recover(row, lambda q: truth > q)
            assert result == truth
            answers.append(result); queries += calls; preferences += 1
        rank, fitted = eliminate(design,answers)
        assert rank==7 and fitted==tuple(w)
        recovered += 1
        for _ in range(5):
            a,b = random_option(r),random_option(r)
            assert projected(contrast(a,b),fitted)==difference(a,b,shard(w))
            heldout += 1
    return {'status':'EXACT_BINARY_THRESHOLD_RECOVERY_PASS','recoveredShards':recovered,
            'recoveredMagnitudes':preferences,'binaryQueries':queries,'heldoutForecasts':heldout,
            'oracle':'exact mathematics, no model','thresholdUnits':'eight times raw mean preference',
            'weightDomain':'integer 0..6', 'designRank':7}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,required=True);a=p.parse_args()
    report=qualify();a.root.mkdir(parents=True,exist_ok=False)
    (a.root/'report.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    threshold = threshold_qualification()
    (a.root/'threshold-report.json').write_text(json.dumps(threshold,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'reference':report,'threshold':threshold},indent=2))

if __name__=='__main__':main()
