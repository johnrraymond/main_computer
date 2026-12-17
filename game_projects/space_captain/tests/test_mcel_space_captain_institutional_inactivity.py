import copy
import pytest
from game_projects.space_captain.tools.mcel_space_captain_inference_selftest import (
    WAIT, audit_institution, summarize_institution_audit, merge_institution_audits,
    reference_proposals, check_institution, IntegrityError,
)
from test_mcel_space_captain_inference_selftest import fixture, SHIP, CANCEL


def sample(role='industry'):
    legal,f,d=fixture()
    f['economy']['actors'][0]['role']=role
    for row in f['rows']:
        for snap in row['path']:snap['actors'][0]['role']=role
    return legal,f,d


def audit(legal,f,d,selected=WAIT):
    return audit_institution(legal,f,selected,d,dict(seed=123,clock=4,actor=5,polity=0,stateHash='fixture'))


def test_no_native_action():
    legal,f,d=sample();legal['keys']=[WAIT];legal['orders']=legal['orders'][:1];f['rows']=f['rows'][:1];d['ranking']['rows']=d['ranking']['rows'][:1]
    r=audit(legal,f,d);assert r['reason']=='no_native_nonwait_action' and r['candidates']==[]


def test_native_exclusion_distinguishes_policy_scope_and_masked_legality():
    legal,f,d=sample();f['rows']=f['rows'][:1];legal['keys'].append('attack:1:2::');legal['orders'].append({'k':'attack'})
    r=audit(legal,f,d);assert r['reason']=='all_native_actions_unforecast'
    assert r['candidateCounts']=={'admitted_missing_from_local_forecast':2,'outside_forecast_scope':1}


def test_zero_utility_and_unselected_positive_are_distinct():
    legal,f,d=sample();r=audit(legal,f,d)
    assert r['reason']=='wait_despite_positive_affordable'
    assert r['candidateCounts']=={'positive_affordable':1,'nonpositive_utility':1}
    d['ranking']['rows'][1]['score']=0
    assert audit(legal,f,d)['reason']=='no_positive_affordable_utility'


def test_infeasibility_gate_detail():
    legal,f,d=sample('military');legal['orders'][1]={'k':'recruit'};legal['keys'][1]='recruit:5:-1::';f['rows'][1]['key']=legal['keys'][1]
    f['rows'][1]['path']=copy.deepcopy(f['rows'][1]['path']);f['rows'][1]['path'][1]['metrics']['populationLost']=1
    r=audit(legal,f,d);c=r['candidates'][0]
    assert c['category']=='policy_infeasible'
    assert set(c['gates'])=={'population_loss_vs_wait','recruit_fleet_threshold','recruit_food_floor'}


def test_positive_but_unaffordable():
    legal,f,d=sample();f['rows'][1]['path']=copy.deepcopy(f['rows'][1]['path']);f['rows'][1]['path'][0]['actors'][0]['credits']=-1
    assert audit(legal,f,d)['reason']=='positive_but_unaffordable'


def test_active_and_aggregate_reconcile():
    legal,f,d=sample();r=audit(legal,f,d,SHIP);assert r['reason']=='active'
    s=summarize_institution_audit([r,audit(legal,f,d)])
    m=merge_institution_audits([{'institutionalInactivity':s},{'institutionalInactivity':s}])['industry']
    assert m['decisions']==4 and m['waits']==2 and m['active']==2
    assert sum(m['slotReasons'].values())==4
    assert m['byActionKind']['ship']['positive_affordable']==4
    assert m['byActionKind']['ship']['selected']==2
    assert m['candidateExamples']['ship:positive_affordable']['context']['seed']==123


def test_positive_wait_still_fails_original_selection_check():
    legal,f,d=fixture();d['selected']=WAIT
    with pytest.raises(IntegrityError,match='SELECTION_MISMATCH'):check_institution(legal,f,WAIT,d)
