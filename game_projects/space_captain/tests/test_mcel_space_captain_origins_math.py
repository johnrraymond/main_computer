import copy
import json
import math
from fractions import Fraction
import pytest
from nanojev.tools import sc29b_mathematics as M
from game_projects.space_captain.tools.mcel_space_captain_origins_math import fixture, models, pilot, native_decision
from game_projects.space_captain.tools.mcel_space_captain_origins_smoke import World


@pytest.mark.parametrize('factor,level,expected',[
    ('A',1,'unknown'),('A',2,'interval'),('A',3,'posterior'),
    ('B',1,'near'),('B',2,'far'),('B',3,'far'),
    ('C',1,'basic'),('C',2,'deep'),('C',3,'deep'),
    ('D',1,[0,1,3]),('D',2,[0,2,3]),('D',3,[0,3]),
    ('E',1,'early'),('E',2,'industrial'),('E',3,'secure'),
    ('F',1,['a','c']),('F',2,['b','c']),('F',3,['a','c']),
    ('G',1,'observe'),('G',2,'exchange'),('G',3,'guard'),
    ('H',1,'local'),('H',2,'mission'),('H',3,'resupply'),
])
def test_24_candidate_reference_choices(factor,level,expected):
    # Change just the target factor; all others use explicit common baseline inputs.
    levels=dict.fromkeys('ABCDEFGH',1);levels[factor]=level;r=fixture(levels)[factor]
    assert (r['kind'] if factor=='A' else r['selected']['path'] if factor=='D' else r['selected'])==expected


def test_bayes_exact_fraction_and_information():
    p=[Fraction(1,5),Fraction(4,5)];l=[Fraction(3,4),Fraction(1,4)]
    expected=[a*b/sum(x*y for x,y in zip(p,l)) for a,b in zip(p,l)]
    assert M.posterior(list(map(float,p)),list(map(float,l)))==pytest.approx(list(map(float,expected)))
    assert M.entropy([.5,.5])==1
    assert M.expected_information([.5,.5],[[1,0],[0,1]])==1
    assert M.expected_information([.5,.5],[[.5,.5],[.5,.5]])==0
    assert M.evsi([.5,.5],[[1,0],[0,1]],[[0,0],[-4,8]])==2
    assert M.evsi([.5,.5],[[.5,.5],[.5,.5]],[[0,0],[-4,8]])==0


def test_representation_does_not_invent_confirmation():
    for level in (1,2,3):
        x=M.belief(level,[1,2,3],[.2,.3,.5],confirmed=2)
        assert x['kind']=='confirmed' and x['estimate']==2 and x['probabilities']==[0,1,0]
    x=M.belief(1,[1,2,3],[.2,.3,.5]);assert x['estimate'] is None and x['probabilities'] is None
    x=M.belief(2,[1,2,3],[.2,.3,.5],[0,1,1]);assert (x['low'],x['high'],x['estimate'])==(2,3,2.5) and x['probabilities'] is None


def test_sequential_survey_matches_independent_conditioned_payoffs():
    p=[.5,.5];payoffs=[[0,0],[-4,8]];ls=[[.7,.3],[.3,.7]]
    # Independent enumeration of the four possible two-observation sequences.
    terminal=0
    for a in ls:
        for b in ls:
            terminal+=max(0,sum(p[i]*a[i]*b[i]*payoffs[1][i] for i in range(2)))
    rows=[dict(id=i,feasible=True,ticks=1,cost=0,priority=j,likelihoods=ls) for j,i in enumerate('ab')]
    r=M.survey(3,rows,p,payoffs,2)
    assert all(x['score']==pytest.approx(terminal-2) for x in r['rows'])
    assert M.survey(3,rows,p,payoffs,1)['rows']==M.survey(2,rows,p,payoffs,1)['rows']
    for row in rows:row['cost']=100
    assert M.survey(3,rows,p,payoffs,2)['status']=='DEFER_NONPOSITIVE_VALUE'


def test_feasibility_security_and_stable_tie():
    rows=[dict(id='z',feasible=True,ticks=1),dict(id='a',feasible=True,ticks=1),dict(id='illegal',feasible=False,ticks=0)]
    assert M.destination(1,rows)['selected']=='a'
    assert M.destination(1,list(reversed(rows)))['selected']=='a'
    assert M.destination(2,[dict(id='a',feasible=True,value=None,cost=1)])['status']=='ABSTAIN'
    rows=[dict(id='catastrophic',feasible=True,securityEligible=False,exposure=0,payoffs=[100,100]),dict(id='safe',feasible=True,securityEligible=True,exposure=2,payoffs=[1,0])]
    for l in (1,2,3):assert M.first_contact(l,rows,[.5,.5],[1,1])['selected']=='safe'


def test_navigation_hard_fuel_return_reserve_and_time():
    edges=[dict(a=0,b=1,ticks=2,fuel=3,risk=.2)]
    for l in (1,2,3):
        assert M.navigation(l,edges,0,1,4,2,reserve=2)['selected'] is None
        assert M.navigation(l,edges,0,1,5,1,reserve=2)['selected'] is None
        assert M.navigation(l,edges,0,1,5,2,reserve=2)['selected']['path']==[0,1]
    with pytest.raises(ValueError,match='ROUTE_RISK_DOMAIN'):M.navigation(3,[dict(edges[0],risk=1.1)],0,1,5,2)


@pytest.mark.parametrize('call',[
    lambda:M.posterior([.5,.6],[1,1]),lambda:M.posterior([.5,.5],[0,0]),
    lambda:M.signal_branches([.5,.5],[[1,1],[1,1]]),lambda:M.dot([1],[1,2]),
    lambda:M.destination(4,[]),lambda:M.destination(1,[dict(id='a',feasible=True,ticks=math.inf)]),
    lambda:M.destination(1,[dict(id='a',feasible=True,ticks=1)]*2),
])
def test_invalid_operands_refuse(call):
    with pytest.raises(ValueError):call()


def test_l27_fixture_execution_not_gameplay_qualification(tmp_path):
    r=models(tmp_path);cases=json.loads((tmp_path/'controlled-models.json').read_text());assert len(cases)==27 and r['facultyEvaluations']==216
    assert not r['fullL27Admitted'] and not r['earlyIntelligenceQualified'] and r['nativeCampaigns']==0
    for f in 'ABCDEFGH':assert {c['levels'][f] for c in cases}=={1,2,3}


def test_native_navigation_only_observed_legal_orders():
    w=World(62028417,legacy=True)
    try:
        v=w.view(0);original=copy.deepcopy(v);before=copy.deepcopy(w.state);a,r=native_decision(v);assert a in v['legal'] and a['kind']=='travel'
        assert v==original and w.state==before
        assert all(n in {s['id'] for s in v['systems']} for n in r['path']['path'])
        # Hidden resource assignments can change without changing the captain policy.
        state=copy.deepcopy(w.state);state['systems'][0]['kind'],state['systems'][1]['kind']=state['systems'][1]['kind'],state['systems'][0]['kind']
        v2=w.native.call('captain-view',state=state,polity=0);assert v==v2 and native_decision(v2)==(a,r)
    finally:w.close()


@pytest.mark.parametrize('level',[1,2])
def test_native_math_pilot_replay(tmp_path,level):
    r=pilot(tmp_path,62028417,16,level,legacy=True);assert r['surveyedUnclaimed']==[5,5,5]
    assert r['transitions']==r['replayVerified']==125 and r['neuralCalls']==0
    assert not r['earlyIntelligenceQualified'] and not r['fullL27Admitted']
    for d in json.loads((tmp_path/'decisions.json').read_text()):
        assert d['selected'] is None or d['selected'] in d['legal']
