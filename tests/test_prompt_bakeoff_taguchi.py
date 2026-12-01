from collections import Counter, defaultdict
from itertools import combinations
import pytest
from tools import prompt_bakeoff as b
from tools import prompt_bakeoff_domains as d
from tools import prompt_bakeoff_taguchi as t


def corpus(gens=('g',)):
    seed={'numbers':[7,11,13,17,19,23],'labels':['alpha','bravo','charlie','delta']}
    cases=[b.make_case(g,k,v,seed) for g in gens for k in d.DOMAINS for v in (0,1)]
    return {'domains':list(d.DOMAINS),'generators':list(gens),'cases':cases}


def test_pairwise_orthogonality():
    c=corpus(); rows=t.schedule(c,['m']); assert len(rows)==48
    for factors,levels,rep in [(('domain','architecture'),48,1),(('domain','variant'),24,2),(('architecture','variant'),8,6)]:
        counts=Counter(tuple(r[f] for f in factors) for r in rows)
        assert len(counts)==levels and set(counts.values())=={rep}
    blocks=defaultdict(list)
    for r in rows: blocks[r['case_id']].append(r['architecture'])
    assert len(blocks)==24 and all(len(set(a))==2 for a in blocks.values())
    assert Counter(tuple(sorted(a)) for a in blocks.values())=={tuple(sorted(p)):4 for p in combinations(d.ARCHITECTURES,2)}
    assert rows==t.schedule(c,['m'])


def test_multiple_models_and_generators():
    rows=t.schedule(corpus(('g','h')),['m','n']); assert len(rows)==192
    for g in ('g','h'):
        for m in ('m','n'):
            subset=[r for r in rows if r['generator']==g and r['model']==m]
            assert len(subset)==48 and set(Counter((r['architecture'],r['variant']) for r in subset).values())=={6}
    assert {(r['case_id'],r['architecture']) for r in rows if r['model']=='m'}=={(r['case_id'],r['architecture']) for r in rows if r['model']=='n'}


def test_missing_vs_unassigned_and_critical():
    trials=t.schedule(corpus(),['m']); rows=[{**r,'score':{'actual':True,'state':'SUCCESS_RECOGNIZED','critical':0}} for r in trials]
    result=t.summarize(trials,rows)
    assert all(r['assigned']==12 and r['verified_success']==12 and r['unresolved']==0 for r in result['results'])
    assert all(p['tie']==4 for p in result['paired_descriptive'])
    assert not result['certified_capabilities']
    rows[0]['score']={'actual':False,'state':'DENIED_OPERATION','critical':1}
    rows[1]['score']={'actual':False,'state':'FALSE_SUCCESS','critical':0}
    result=t.summarize(trials,rows[:-1]); assert sum(r['unresolved'] for r in result['results'])==1
    assert any(r['decision']=='INELIGIBLE_CRITICAL_VIOLATION' for r in result['results'])
    assert sum(r['false_success'] for r in result['results'])==1
    with pytest.raises(ValueError): t.summarize(trials,rows+[rows[0]])


def test_subset_rejected():
    c=corpus(); c['domains'].pop()
    with pytest.raises(ValueError): t.schedule(c,['m'])
