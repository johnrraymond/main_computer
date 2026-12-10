"""SC10A contract tests; optional archives exercise exact recorded score parity."""
import copy
import json
import os
import zipfile
from types import SimpleNamespace

import numpy as np
import pytest
from tools import nanojev_sc10a_experiment as X
from tools import nanojev_sc08b_gs04b4 as B4


class Capture:
    def __init__(self, wide=None, hashes=None, calls=None):
        self.calls = 0; self.context = 4096; self.h = SimpleNamespace(tok=None)
        self.N = SimpleNamespace(native_ids=lambda *a, **k: None)
        self.wide = wide; self.hashes = hashes; self.count = calls
    def score(self, view, policy, rows, anchor):
        assert policy == 'A' and anchor is None
        self.calls += len(rows) if self.count is None else self.count
        return None, {'wide': np.arange(len(rows)) if self.wide is None else self.wide}, None, self.hashes or ['mock'] * len(rows)


def test_final_score_composition_and_neural_bound():
    d = {'finalists':[{'index':1},{'index':2},{'index':0}], 'shortScores':[.2,.8,.6,.9],
         'deepMathScores':[.7,.69,.1], 'deepAdjustedScores':[.694,.696,.1]}
    trial = {'eligible':[1,2], 'values':[.65,.64]}
    assert X.final_scores(d, trial, {'mathOnly':True,'composition':'75-25'}) == X.C.selection(d, trial)
    v = X.final_scores(d, trial, {'mathOnly':False,'composition':'75-25'})
    assert v[1] == pytest.approx(.644) and v[2] == pytest.approx(.646)
    assert np.argmax(v) == 2
    assert X.final_scores(d, trial, {'mathOnly':False,'composition':'v3'})[2] == .696


def test_no_silent_model_fallback():
    with pytest.raises(ValueError, match='SC10A_MODEL_MODE_MISMATCH'):
        X.neural_receipt({'deepMathScores':[.5], 'finalists':[{'index':0}]}, [], None, 5.)


def test_neural_gate_and_budget(monkeypatch):
    d = {'legalKeys':['wait:','route:','ship:'], 'finalists':[{'index':i,'paths':[{},{}]} for i in (1,2,0)],
         'deepMathScores':[.6,.59,.2], 'eligibleFinalists':[1,2]}
    monkeypatch.setattr(B4.D,'faculties',lambda h,caps: np.ones((4,7))*.5)
    monkeypatch.setattr(B4.E,'discrimination',lambda *args:{'pass':True})
    cap = Capture(); model = (None,None,B4,cap)
    for influence in (2.5,5.,10.):
        r = X.neural_receipt(d, [3], model, influence)
        assert r['modelCalls'] == 3 and r['neuralStatus'] == 'APPLIED'
        assert max(abs(a-b) for a,b in zip(d['deepMathScores'],r['deepAdjustedScores'])) <= .0125*influence/10 + 1e-12
    d['eligibleFinalists'] = [1]
    assert X.neural_receipt(d,[3],model,5.)['modelCalls'] == 0
    d['eligibleFinalists'] = [1,2]
    monkeypatch.setattr(B4.E,'discrimination',lambda *args:{'pass':False})
    r = X.neural_receipt(d,[3],model,5.)
    assert r['neuralStatus'] == 'NONDISCRIMINATING' and r['deepAdjustedScores'] == d['deepMathScores'] and r['modelCalls'] == 0


def archive(env):
    name = os.environ.get(env)
    if not name: pytest.skip(env + ' not supplied')
    with zipfile.ZipFile(name) as z:
        files = {n.replace('\\','/'):n for n in z.namelist()}
        for path in sorted(k for k in files if k.endswith('/plan.json') and k.count('/')==1):
            root = path.split('/')[0]
            read = lambda p: json.loads(z.read(files[p]))['payload']
            plan = read(path); initial = read(root+'/worlds/small-world/initial.json')['state']
            caps = {p:[n['id'] for n in initial['systems'] if n['owner']==p and n['kind']=='capital'] for p in range(2)}
            steps = [read(k) for k in sorted(files) if k.startswith(root+'/worlds/small-world/checkpoints/step-')]
            yield root, plan['spec'], caps, steps


def test_sc09_recorded_score_parity(monkeypatch):
    count=0
    for root, old, caps, steps in archive('SC10A_BASELINE_ZIP'):
        spec=dict(old, composition='v3' if root.endswith('-v3') else '75-25', screeningMethod='uncovered-runway' if root.endswith('-targeted') else 'v3')
        for step in steps:
            if step['kind']!='action':continue
            original=step['decision']; actor=original['actor']; keys=original['legalKeys']
            w=SimpleNamespace(actor=actor,initial_capitals=caps,spec=spec)
            # Inject archived forecast receipts at the existing runner boundary.
            stub=lambda w,model: ({'keys':keys},copy.deepcopy(original))
            monkeypatch.setattr(X.C,'infer',stub); monkeypatch.setattr(X.O,'infer',stub)
            _,d=X.infer(w,None)
            assert d['scores']==original['scores'] and d['modelCalls']==0
            assert d.get('selectedPlan')==original.get('selectedPlan')
            store=X.Store.__new__(X.Store);store.caps=caps
            store.verify_action(dict(step,decision=d),step['state'],spec,d['turn']-1,actor,step['step'])
            count+=1
    assert count==432


def test_original_neural_recorded_receipt_parity():
    count=applied=0
    for _, spec, caps, steps in archive('SC10A_NEURAL_ZIP'):
        for step in steps:
            if step['kind']!='action':continue
            d=step['decision']; count+=1
            if len(d['legalKeys'])==1:continue
            n=d['neural']; cap=Capture(n.get('wide'),n.get('tokenHashes'),d['modelCalls'])
            r=X.neural_receipt(d,caps[d['actor']//6],(None,None,B4,cap),spec['neuralInfluence'])
            assert r['neural']==n and r['deepAdjustedScores']==d['deepAdjustedScores'] and r['modelCalls']==d['modelCalls']
            trial=X.C.compose(d,caps[d['actor']//6],True)
            spec2=dict(spec,composition='v3',compositionControl=True,screeningMethod='v3')
            assert X.final_scores(d,trial,spec2)==d['scores']
            store=X.Store.__new__(X.Store);store.caps=caps
            store.verify_action(dict(step,decision=dict(d,trialComposition=trial)),step['state'],spec2,d['turn']-1,d['actor'],step['step'])
            applied+=n['status']=='APPLIED'
    assert count==144 and applied>0


@pytest.mark.parametrize('variant', ['current','restructured'])
@pytest.mark.parametrize('composition,screening', [('v3','v3'),('75-25','v3'),('75-25','uncovered-runway'),('v3','uncovered-runway')])
def test_live_one_decision_and_resume(variant,composition,screening,tmp_path):
    if not X.RP.LAB.is_dir():pytest.skip('External game laboratory not present')
    import time
    plan=X.plan_for(variant,62027015,1,'sim',tmp_path,composition,screening,0.)
    w=X.World(tmp_path,plan);v,d=X.infer(w,None)
    w.action(v,d,'forced' if len(v['keys'])==1 else 'inferred',time.monotonic())
    assert X.World(tmp_path,plan).step==1
    assert X.Store(tmp_path).load(X.RUN)['verifiedSteps']==1


def test_hybrid_targeted_recorded_forecasts(monkeypatch):
    """Exercise the combined decision path with recorded forecasts, not live inference."""
    checked = applied = 0
    for root, old, caps, steps in archive('SC10A_BASELINE_ZIP'):
        if not root.endswith('-targeted'):continue
        for step in steps:
            if step['kind']!='action':continue
            original=step['decision'];keys=original['legalKeys'];actor=original['actor']
            if len(keys)==1:continue
            monkeypatch.setattr(X.O,'infer',lambda w,model: ({'keys':keys},copy.deepcopy(original)))
            spec=dict(old,composition='75-25',mathOnly=False,neuralInfluence=5.)
            w=SimpleNamespace(actor=actor,initial_capitals=caps,spec=spec)
            _,d=X.infer(w,(None,None,B4,Capture()))
            winner=int(np.argmax(d['scores']));assert winner in d['eligibleFinalists']
            idx=[c['index'] for c in d['finalists']]
            for i,v in zip(d['trialComposition']['eligible'],d['trialComposition']['values']):
                assert d['scores'][i]==pytest.approx(v+d['deepAdjustedScores'][idx.index(i)]-d['deepMathScores'][idx.index(i)],abs=1e-12)
                assert abs(d['scores'][i]-v)<=.00625+1e-12
            if winner==keys.index(original['selected']):
                store=X.Store.__new__(X.Store);store.caps=caps
                store.verify_action(dict(step,decision=dict(d,source='delegated')),step['state'],dict(spec,mode='player'),d['turn']-1,actor,step['step'])
            checked+=1;applied+=d['neuralStatus']=='APPLIED'
    assert checked>0 and applied>0
