from copy import deepcopy
from contextlib import closing
import gzip
import json
import pytest

from game_projects.space_captain import mcel_space_captain_arrival_experiment as lab
from game_projects.space_captain.tools.mcel_space_captain_arrival_experiment import run, neural_arms
from game_projects.space_captain.mcel_space_captain_play import Native


def context():
    return dict(id='test',seed=1,target=2,polity=0,arrival=2,fuel=5,returnFuel=3,observedDestination={},
                mayHypothesizeIndependent=True,hypotheticalCargo=4,hypotheticalLocalFuel=4,
                hypotheticalLocalFood=4,hypotheticalPopulation=5,hypotheticalRivalCargo=3,hypotheticalAlignmentThreshold=2)


def proposal(**kw):
    return dict(dict(inhabited=True,rival='competitive',shortage=False,hazard=False,discovery=False,objective='alliance'),**kw)


def test_rival_pursues_alliance_even_when_player_leaves():
    c=context(); p=proposal(); s=lab.initial(c,p)
    t,e=lab.step(c,p,s,'withdraw'); assert t.left and e['rival']=='aid'
    t,e=lab.step(c,p,t,'absent'); assert t.access=='rival' and e['rival']=='offer'
    result=lab.evaluate(c,p); assert result['viable'] and result['significant'] and result['rivalAlliancePossible']
    assert any(x['outcome']['access']=='player' for x in result['trajectories'])
    assert all(len(x['steps'])==lab.HORIZON for x in result['trajectories'])


def test_alliance_changes_native_like_access_not_just_label():
    c=context(); p=proposal(rival='none'); s=lab.initial(c,p)
    assert 'resupply' not in lab.legal(c,p,s)
    s,_=lab.step(c,p,s,'trade'); s,_=lab.step(c,p,s,'offer')
    assert s.access=='player' and 'resupply' in lab.legal(c,p,s)
    t,_=lab.step(c,p,s,'resupply'); assert t.fuel==s.fuel+1 and t.stock==s.stock-1


def test_joint_compound_emergency_conserves_supplies():
    c=context();p=proposal(rival='cooperative',shortage=True,hazard=True,objective='joint')
    s=lab.initial(c,p);t,e=lab.step(c,p,s,'joint');assert t.hazard==0 and t.joint
    assert t.spent_supplies==2
    assert lab.evaluate(c,p)['viable']


def test_no_fabricated_settlement_or_authority():
    c=context();c['mayHypothesizeIndependent']=False
    with pytest.raises(ValueError):lab.evaluate(c,proposal())
    with pytest.raises(ValueError):lab.evaluate(context(),proposal(inhabited=False))
    with pytest.raises(ValueError):lab.evaluate(context(),proposal(shortage=1))
    with pytest.raises(ValueError):lab.evaluate(context(),dict(proposal(),outcome='success'))


def test_return_safety_and_illegal_action():
    c=context();c['fuel']=0;c['returnFuel']=10
    p=proposal(inhabited=False,rival='none',discovery=True,objective='survey')
    result=lab.evaluate(c,p);assert not result['viable']
    with pytest.raises(ValueError):lab.step(c,p,lab.initial(c,p),'withdraw')


def test_math_reproducible_bounded_four_candidates():
    c=context(); before=deepcopy(c)
    r=lab.mathematical(c);assert r==lab.mathematical(c) and c==before
    assert r['candidatesEvaluated']==4


def test_neural_first_vs_validated_same_pool():
    c=context(); valid=proposal();bad=proposal(inhabited=False)
    raw=json.dumps([bad,valid,proposal(rival='none'),proposal(rival='cooperative',discovery=True,objective='joint')]);calls=[]
    def infer(prompt):calls.append(prompt);return raw,'fixture'
    a,b,e=neural_arms(c,infer);assert a['status']=='REJECTED' and b['viable'] and b['significant']
    assert len(calls)==1 and len(e['proposals'])==4
    a,b,e=neural_arms(c,lambda _:('not json','fixture')); assert a['status']==b['status']=='REJECTED'


def test_native_contexts_reports_and_no_fake_neural(tmp_path):
    with closing(Native()) as native:
        r=run(native,tmp_path,62028417,2,2)
    assert r['contexts']==4 and r['sourceStable'] and r['neuralCalls']==0
    assert r['arms']['C_neural_first']['skipped']==4 and r['arms']['D_neural_validated']['skipped']==4
    with gzip.open(tmp_path/'trajectories.jsonl.gz','rt',encoding='utf-8') as f:rows=[json.loads(x) for x in f]
    assert len(rows)==4 and all(r['context']['id']==lab.digest(r['observation']) for r in rows)
    assert all(r['context']['observedDestination']=={} for r in rows)


def test_paired_subset_counts_attempts_and_rejections(tmp_path):
    calls=[]
    def infer(prompt):
        calls.append(prompt)
        return json.dumps([proposal(), proposal(rival='none'),
                           proposal(rival='cooperative', discovery=True, objective='joint'),
                           proposal(rival='competitive', discovery=True, objective='survey')]), 'fixture'
    with closing(Native()) as native:
        r=run(native,tmp_path,62028417,2,2,infer=infer,neural_contexts=2)
    assert len(calls)==r['neuralCalls']==r['pairedNeuralSubset']['contexts']==2
    assert r['arms']['C_neural_first']['skipped']==2
    assert r['arms']['D_neural_validated']['skipped']==2
    assert not r['neuralQualified'] and not r['liveMechanicsQualified']
