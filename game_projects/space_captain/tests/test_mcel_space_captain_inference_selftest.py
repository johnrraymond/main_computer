import copy
import json
import pytest
from game_projects.space_captain.tools.mcel_space_captain_inference_selftest import (
    WAIT, IntegrityError, check_institution, check_captain, reference_proposals,
    projection_differences, run_suite,
)

SHIP='ship:8:5:food:'
CANCEL='cancel-route:5:8:energy:'

def fixture():
    actor=dict(id=5,p=0,role='commerce',credits=10,loyalty=60)
    def snap(food):
        return dict(systems=[dict(id=5,kind='capital',population=10,capacity=1,fleet=4,stock=dict(food=food,energy=4,ore=0,parts=0,equipment=0))],actors=[actor.copy()],polity=dict(legitimacy=65,unrest=15,technology=0),metrics=dict(populationLost=0,shortages=0,overthrows=0))
    a=snap(2);b=snap(3)
    legal=dict(keys=[WAIT,SHIP,CANCEL],orders=[dict(k='wait'),dict(k='ship',i=8,j=5,g='food'),dict(k='cancel-route')])
    f=dict(actor=5,horizon=1,economy=dict(actors=[actor],reports={}),rows=[dict(key=WAIT,path=[a,a]),dict(key=SHIP,path=[b,b]),dict(key=CANCEL,path=[a,a])])
    _,_,ps=reference_proposals(legal,f)
    rows=[dict(id=k,score=x['score'],feasible=x['feasible']) for k,x in ps.items()]
    ranked=sorted(ps,key=lambda k:(-ps[k]['score'],k))
    d=dict(selected=SHIP,ranking=dict(rows=rows,ranking=ranked,selected=SHIP),conditionalOutcomes={k:x['last'] for k,x in ps.items()},baseline=ps[WAIT]['last'],excluded=[],allocation=dict(selected=[SHIP],cost=0,value=ps[SHIP]['score']))
    return legal,f,d

def test_consistent_score_and_allocation():
    legal,f,d=fixture();assert check_institution(legal,f,SHIP,d)==(3,0)
    assert d['allocation']['value']==pytest.approx(5.2*(1+1/1.1))

def test_wrong_score_detected():
    legal,f,d=fixture();d['ranking']['rows'][1]['score']+=1
    with pytest.raises(IntegrityError,match='SCORE_OR_FEASIBILITY_MISMATCH'):check_institution(legal,f,SHIP,d)

def test_wrong_selection_detected():
    legal,f,d=fixture();d['selected']=WAIT
    with pytest.raises(IntegrityError,match='SELECTION_MISMATCH'):check_institution(legal,f,WAIT,d)

def test_zero_score_cancel_is_not_a_failure():
    legal,f,d=fixture();f['rows'][1]['path']=f['rows'][0]['path'];_,_,ps=reference_proposals(legal,f)
    for r in d['ranking']['rows']:r['score']=0
    ranked=sorted(ps);d.update(selected=WAIT,ranking=dict(rows=d['ranking']['rows'],ranking=ranked,selected=ranked[0]),conditionalOutcomes={k:x['last'] for k,x in ps.items()},allocation=dict(selected=[],cost=0,value=0))
    assert check_institution(legal,f,WAIT,d)==(3,0)

def test_missing_forecast_path_detected():
    legal,f,d=fixture();f['rows'][1]['path']=f['rows'][1]['path'][:1]
    with pytest.raises(IntegrityError,match='FORECAST_PATH_LENGTH'):check_institution(legal,f,SHIP,d)

def test_emergency_risk_is_not_a_failure():
    a=dict(kind='travel',target=2,ticks=1,fuel=1);view=dict(legal=[a],captain=dict(systemId=1,fuel=3,expedition=True),polity=dict(id=0),systems=[],navigation=[dict(a=1,b=2,fuel=1,ticks=1)])
    e=dict(systems=[dict(id=1,kind='capital',capacity=1,stock=dict(energy=0))]);d=dict(selected=a,returnFuelReserved=False)
    check_captain(view,e,dict(orders=[a]),a,d)
    d['returnFuelReserved']=True
    with pytest.raises(IntegrityError,match='RETURN_RESERVE_ARITHMETIC'):check_captain(view,e,dict(orders=[a]),a,d)

def test_native_projection_mismatch():
    _,f,_=fixture();a=f['rows'][0]['path'][0];b=copy.deepcopy(a);b['systems'][0]['stock']['food']+=1
    assert projection_differences(a,b)[0]['field']=='stock'

def test_suite_continues_after_seed_failure(tmp_path):
    def writer(path,value):path.write_text(json.dumps(value))
    def runner(seed,clocks,folder,write):
        if seed==1:raise RuntimeError('broken native')
        return dict(seed=seed,status='PASS',counts={'captainDecisions':12})
    r=run_suite(tmp_path,[1,2],4,runner=runner,writer=writer)
    assert r['status']=='FAIL' and r['failedSeeds']==[1] and r['seedsCompleted']==2
    assert r['counts']['captainDecisions']==12
    assert json.loads((tmp_path/'report.json').read_text())==r

def test_captain_wrong_exploration_score_detected():
    a=dict(kind='travel',target=2,ticks=1,fuel=1)
    view=dict(legal=[a],captain=dict(systemId=1,fuel=3,expedition=True),polity=dict(id=0),systems=[],navigation=[dict(a=1,b=2,fuel=1,ticks=1)])
    e=dict(systems=[dict(id=1,kind='capital',capacity=1,stock=dict(energy=0))])
    d=dict(selected=a,ranking=dict(selected='2',ranking=['2'],rows=[dict(id='2',score=2,feasible=True)]),returnFuelReserved=False)
    check_captain(view,e,dict(orders=[a]),a,d)
    d['ranking']['rows'][0]['score']=99
    with pytest.raises(IntegrityError,match='CAPTAIN_SCORE_MISMATCH'):check_captain(view,e,dict(orders=[a]),a,d)
