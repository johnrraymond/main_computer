import json
import pytest
from game_projects.space_captain.tools.mcel_space_captain_origins_smoke import World, run
from nanojev.tools.sc29a_taguchi import design, validate

@pytest.fixture
def w():
    x=World(62028417,legacy=True)
    try:yield x
    finally:x.close()

def travel(w,p=0,target=None,min_ticks=1):
    a=next(a for a in w.view(p)['legal'] if a['kind']=='travel' and a['ticks']>=min_ticks and (target is None or a['target']==target))
    w.commit('captain-command',polity=p,action=a)
    return a

def test_origins_initial_and_fog(w):
    assert [sum(n['owner']==p for n in w.state['systems']) for p in range(3)]==[1,1,1]
    assert sum(n['owner']==-1 for n in w.state['systems'])==15
    for p in range(3):
        v=w.view(p);assert not v['contacts'];assert len(v['systems'])==6 and len(v['lanes'])==5
        assert all('kind' not in n and 'owner' not in n and 'stock' not in n for n in v['systems'] if n['level']=='signal')
        assert len(v['actors'])==6 and all(a['p']==p for a in v['actors'])
    assert w.state['t']==0

def test_movement_elapsed_time_and_exact_fuel(w):
    before=w.view(0);a=travel(w,min_ticks=2);v=w.view(0)
    assert v['captain']['systemId'] is None and v['captain']['xyz']==before['captain']['xyz']
    assert v['captain']['fuel']==before['captain']['fuel']-a['fuel'] and not v['legal']
    w.clock();v=w.view(0);assert v['captain']['systemId'] is None and v['captain']['xyz']!=before['captain']['xyz']
    for _ in range(a['ticks']-1):w.clock()
    v=w.view(0);assert v['captain']['systemId']==a['target'];n=next(n for n in v['systems'] if n['id']==a['target']);assert n['level']=='visited' and 'kind' not in n
    assert w.state['ledger']['sink']['energy']>=a['fuel'];assert w.replay()==len(w.records)

def test_survey_separate_from_travel_and_no_shared_omniscience(w):
    a=travel(w);target=a['target']
    for _ in range(a['ticks']):w.clock()
    s=next(x for x in w.view(0)['legal'] if x['kind']=='survey');w.commit('captain-command',polity=0,action=s)
    w.clock();assert next(n for n in w.view(0)['systems'] if n['id']==target)['level']=='visited'
    w.clock();n=next(n for n in w.view(0)['systems'] if n['id']==target);assert n['level']=='surveyed' and n['kind']==w.state['systems'][target]['kind']
    assert not any(n['id']==target and n['level']=='surveyed' for n in w.view(1)['systems'])

def test_refuel_conserves_energy_and_rejects_forged_orders(w):
    before=w.view(0);home=before['captain']['systemId'];fuel=before['captain']['fuel'];stock=w.state['systems'][home]['stock']['energy'];a=next(x for x in before['legal'] if x['kind']=='refuel')
    w.commit('captain-command',polity=0,action={**a,'amount':999});assert w.records[-1]['receipt']['action']==a
    assert w.state['systems'][home]['stock']['energy']==stock-a['amount'];assert w.view(0)['captain']['fuel']==fuel+a['amount']
    old=w.state;h=w.hash
    with pytest.raises(RuntimeError,match='CAPTAIN_ILLEGAL_COMMAND'):w.commit('captain-command',polity=0,action={'kind':'travel','target':17})
    with pytest.raises(RuntimeError,match='STALE_ORIGINS_STATE'):w.native.call('origins-clock',state=w.state,stateHash='bad')
    assert w.state==old and w.hash==h

def test_institution_boundary_native_orders_and_no_uncontacted_diplomacy(w):
    with pytest.raises(RuntimeError,match='CAPTAIN_CLOCK_REQUIRED'):w.native.call('legal',state=w.state,actor=0)
    for _ in range(4):w.commit('origins-clock')
    assert w.state['origins']['phase']=='institutions'
    with pytest.raises(RuntimeError,match='INSTITUTION_ROUND_REQUIRED'):w.commit('origins-clock')
    v=w.native.call('legal',state=w.state,actor=0)
    assert not any(a['k'] in ('offer','accept','break') for a in v['orders'])
    research=next(k for k in v['keys'] if k.startswith('research:'))
    w.commit('apply',actor=0,key=research,keys=v['keys']);assert w.state['polities'][0]['technology']==1
    for actor in range(1,18):
        v=w.native.call('legal',state=w.state,actor=actor)
        assert not any(a['k'] in ('recon','attack','raid','trade') for a in v['orders'])
        w.commit('apply',actor=actor,key=v['keys'][0],keys=v['keys'])
    w.commit('tick');assert w.state['t']==1 and w.state['origins']['phase']=='captains';assert all(n['capacity']==0 and not any(n['stock'].values()) for n in w.state['systems'] if n['owner']==-1)
    assert w.replay()==23

def test_hidden_resource_kind_does_not_leak(w):
    import copy
    state=copy.deepcopy(w.state);a,b=state['systems'][0],state['systems'][1];a['kind'],b['kind']=b['kind'],a['kind']
    assert w.native.call('captain-view',state=state,polity=0)==w.view(0)

def test_no_unqualified_planner_fallback(w):
    with pytest.raises(RuntimeError,match='ORIGINS_OPERATION_NOT_ADMITTED'):w.native.call('forecast',state=w.state,stateHash=w.hash,actor=0)

def test_l27_all_pairs_and_interaction_reservations():
    d=design();assert validate()['balancedPairs']==78 and not d['executionAdmitted']
    assert len(d['rows'])==27 and len(d['factors'])==8
    for r in d['rows']:
        a,b,c=(r[x]-1 for x in 'ABC');assert r['AB1']==1+(a+b)%3 and r['AB2']==1+(a+2*b)%3 and r['AC1']==1+(a+c)%3 and r['AC2']==1+(a+2*c)%3

def test_mechanics_smoke_replays(tmp_path):
    r=run(tmp_path/'smoke',62028417,8,legacy=True);assert r['status']=='MECHANICS_PASS' and r['surveyedUnclaimed']==[1,1,1] and r['transitions']==r['replayVerified']==52 and not r['earlyIntelligenceQualified']
    assert json.loads((tmp_path/'smoke'/'report.json').read_text())==r
