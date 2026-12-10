"""SC11B fixed-reference scoring contracts; archived evidence is optional."""
import copy
import json
import os
import zipfile
from types import SimpleNamespace

import numpy as np
import pytest
from tools import nanojev_sc11b_experiment as X
from tools import nanojev_sc10a_experiment as A
from tools import nanojev_sc08b_gs04b4 as B4


class Capture:
    def __init__(self, wide, hashes, calls):
        self.calls = 0
        self.context = 4096
        self.h = SimpleNamespace(tok=None)
        self.N = SimpleNamespace(native_ids=lambda *a, **k: None)
        self.wide, self.hashes, self.count = wide, hashes, calls

    def score(self, view, policy, rows, anchor):
        assert policy == 'A' and anchor is None
        self.calls += self.count
        return None, {'wide': self.wide}, None, self.hashes


@pytest.mark.parametrize('influence', [0., 2.5, 5., 10.])
def test_wait_reference_bound_and_monotonicity(influence):
    wide = [-10., .0002, 0., 10., .0004]
    ids = [1, 2, 0, 3, 4]
    a = X.wait_adjustments(wide, ids, influence)
    assert a[2] == 0
    assert np.max(np.abs(a)) <= .0125 * influence / 10
    assert a[0] <= a[2] <= a[1] <= a[4] <= a[3]
    assert a[1] == pytest.approx(.0125 * influence / 10 * np.tanh(.0002 / X.WAIT_SCALE))
    assert np.array_equal(a[[4,2,0]], X.wait_adjustments([wide[i] for i in (4,2,0)], [ids[i] for i in (4,2,0)], influence))


@pytest.mark.parametrize('wide,ids', [([1.], [1]), ([1.,2.],[0,0]), ([float('nan')],[0]), ([1.,2.],[0])])
def test_invalid_reference(wide,ids):
    with pytest.raises(ValueError, match='SC11B_INVALID_WIDE_REFERENCE'):
        X.wait_adjustments(wide,ids,5.)


def test_reuses_gate_and_calls(monkeypatch):
    d = {'legalKeys':['wait:','route:','ship:'], 'finalists':[{'index':i,'paths':[{},{}]} for i in (1,2,0)],
         'deepMathScores':[.6,.59,.2], 'eligibleFinalists':[1,2]}
    monkeypatch.setattr(B4.D,'faculties',lambda h,caps: np.ones((4,7))*.5)
    monkeypatch.setattr(B4.E,'discrimination',lambda *args:{'pass':True})
    def run(method):
        return X.neural_receipt(d,[3],(None,None,B4,Capture([.002,.003,.001],['a','b','c'],3)),5.,method)
    rank, fixed = run('rank'), run('wait-relative')
    evidence = fixed['neural'].pop('scoring')
    assert rank['neural'] == fixed['neural']
    assert rank['modelCalls'] == fixed['modelCalls'] == 3
    assert evidence['referenceWide'] == .001 and evidence['offsets'][2] == 0
    assert fixed['deepAdjustedScores'][2] == .2
    monkeypatch.setattr(B4.E,'discrimination',lambda *args:{'pass':False})
    assert run('rank') == run('wait-relative')
    assert run('wait-relative')['modelCalls'] == 0
    assert X.neural_receipt(d,[3],None,0.,'rank') == X.neural_receipt(d,[3],None,0.,'wait-relative')


def archive(env):
    path = os.environ.get(env)
    if not path: pytest.skip(env+' not supplied')
    with zipfile.ZipFile(path) as z:
        names = {n.replace('\\','/'):n for n in z.namelist()}
        read = lambda n: json.loads(z.read(names[n]))['payload']
        for n in sorted(names):
            if not n.endswith('/plan.json') or n.count('/') != 1: continue
            root = n.split('/')[0]
            spec = read(n)['spec']
            initial = read(root+'/worlds/small-world/initial.json')['state']
            caps = {p:[n['id'] for n in initial['systems'] if n['owner']==p and n['kind']=='capital'] for p in range(2)}
            for k in sorted(names):
                if k.startswith(root+'/worlds/small-world/checkpoints/step-'):
                    step = read(k)
                    if step['kind']=='action': yield root,spec,caps,step


def test_recorded_hybrid_controls_and_fixed_scoring(monkeypatch):
    count = applied = removed = changed = overrides = 0
    scale_data = []
    for root,old,caps,step in archive('SC11B_HYBRID_ZIP'):
        d=step['decision']; actor=d['actor']; count+=1
        rank_spec=dict(old,neuralScoring='rank',neuralScale=None)
        fixed_spec=dict(old,neuralScoring='wait-relative',neuralScale=X.WAIT_SCALE)
        store=X.Store.__new__(X.Store);store.caps=caps
        store.verify_action(step,step['state'],rank_spec,d['turn']-1,actor,step['step'])
        if len(d['legalKeys'])==1:continue
        n=d['neural']; model=(None,None,B4,Capture(n.get('wide'),n.get('tokenHashes'),d['modelCalls']))
        r=X.neural_receipt(d,caps[actor//6],model,old['neuralInfluence'],'rank')
        assert all(r[k]==d[k] for k in r)
        r=X.neural_receipt(d,caps[actor//6],model,old['neuralInfluence'],'wait-relative')
        fixed=dict(d,**r); fixed['scores']=X.final_scores(fixed,d['trialComposition'],fixed_spec)
        # Exercise the actual common-runner entry point at the recorded
        # forecast boundary; no game transition or fresh model inference.
        stub=lambda w,model: ({'keys':d['legalKeys']},copy.deepcopy(d))
        monkeypatch.setattr(X.C,'infer',stub);monkeypatch.setattr(X.O,'infer',stub)
        w=SimpleNamespace(spec=fixed_spec,actor=actor,initial_capitals=caps)
        _,actual=X.infer(w,(None,None,B4,Capture(n.get('wide'),n.get('tokenHashes'),d['modelCalls'])))
        assert actual['scores']==fixed['scores'] and actual['neural']==fixed['neural']
        chosen=next(c for c in d['finalists'] if c['index']==int(np.argmax(fixed['scores'])))
        assert actual['selectedPlan']==[{'hypothesis':k,'responseHypothesis':h['responseHypothesis'],
                                          'conditionalOrders':h['orders'],'potential':h['values']}
                                         for k,h in enumerate(chosen['paths'])]
        winner=int(np.argmax(fixed['scores'])); original=d['legalKeys'].index(d['selected'])
        assert winner in d['eligibleFinalists']
        if n['status']!='APPLIED':assert fixed['scores']==d['scores'];continue
        applied+=1; changed+=winner!=original
        math_winner=int(np.argmax(X.C.selection(d,d['trialComposition'])))
        overrides+=winner!=math_winner
        idx=[c['index'] for c in d['finalists']]; wide=np.asarray(n['wide']); offsets=X.wait_adjustments(wide,idx,5.)
        delta=abs(wide-wide[idx.index(0)]);scale_data.extend(delta[delta!=0])
        # Preserve wait, winner and at least one eligible competitor; verify
        # retained fixed-reference offsets and selection are invariant.
        for j in range(len(idx)):
            if idx[j] in (0,winner) or len(set(d['eligibleFinalists'])-{idx[j]})<2:continue
            keep=[k for k in range(len(idx)) if k!=j]; ids=[idx[k] for k in keep]
            a=X.wait_adjustments(wide[keep],ids,5.)
            assert np.array_equal(a,offsets[keep])
            removed+=1
            eligible=[i for i in d['eligibleFinalists'] if i in ids]
            assert max(eligible,key=lambda i:fixed['scores'][i])==winner
        if winner==original:
            store.verify_action(dict(step,decision=fixed),step['state'],fixed_spec,d['turn']-1,actor,step['step'])
            bad=copy.deepcopy(fixed);bad['neural']['scoring']['offsets'][0]+=.0001
            with pytest.raises(ValueError,match='SC11B_SCORING_RECEIPT_DRIFT'):
                store.verify_action(dict(step,decision=bad),step['state'],fixed_spec,d['turn']-1,actor,step['step'])
    assert count==432 and applied==248 and changed==17 and overrides==45
    assert np.median(scale_data)==X.WAIT_SCALE
    print(f'Hybrid receipts={count}, applied={applied}, changed={changed}, overrides={overrides}, removal checks={removed}')


def test_recorded_mathematical_controls():
    count=0
    for root,old,caps,step in archive('SC11B_MATH_ZIP'):
        d=step['decision'];actor=d['actor'];count+=1
        if len(d['legalKeys'])==1:continue
        spec=dict(old,composition='v3' if root.endswith('-v3') else '75-25',neuralScoring='wait-relative',neuralScale=X.WAIT_SCALE)
        r=X.neural_receipt(d,caps[actor//6],None,0.,'wait-relative')
        assert X.final_scores(dict(d,**r),d['trialComposition'],spec)==d['scores']
    assert count==432


def test_old_schema_dispatch(monkeypatch,tmp_path):
    monkeypatch.setattr(X.RP,'envelope',lambda p:{'payload':{'schema':A.SCHEMA}})
    marker=object()
    monkeypatch.setattr(A,'Store',lambda root,mode:marker)
    assert X.open_store(tmp_path) is marker
