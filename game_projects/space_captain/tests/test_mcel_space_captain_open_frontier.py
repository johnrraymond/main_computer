"""SC29H2 native open-frontier authority, without neural admission."""
import copy
import math
from pathlib import Path
import pytest
from game_projects.space_captain.tools.mcel_space_captain_origins_smoke import World
from game_projects.space_captain.tools.mcel_space_captain_origins_math import pilot, native_decision
from game_projects.space_captain.mcel_space_captain_origins_replay import read_origins_replay

@pytest.fixture
def w():
    x=World(62028417)
    try:yield x
    finally:x.close()

def order(w,p,kind,target=None):
    a=next(a for a in w.view(p)['legal'] if a['kind']==kind and (target is None or a['target']==target))
    w.commit('captain-command',polity=p,action=a)
    return a

def reach(w,p,target):
    a=order(w,p,'travel',target)
    for _ in range(a['ticks']):w.clock()
    assert w.view(p)['captain']['systemId']==target
    return a

def test_initial_ownership_and_astronomy(w):
    assert w.state['origins']['schema']=='sc29h2.origins.v2'
    assert not w.state['links']
    assert sum(n['owner']==-1 for n in w.state['systems'])==15
    for p in range(3):
        v=w.view(p);home=v['captain']['systemId']
        assert [n['id'] for n in w.state['systems'] if n['owner']==p]==[home]
        assert len(v['astronomy'])==18 and len(v['navigation'])==153
        assert len(v['systems'])==1 and not v['lanes'] and not v['contacts']
        assert all(set(n)=={'id','xyz'} for n in v['astronomy'])
        assert not any(a['kind']=='claim' for a in v['legal'])
        pos={n['id']:n['xyz'] for n in v['astronomy']}
        expected={i:max(1,math.ceil(math.dist(pos[home],xyz)/25)) for i,xyz in pos.items() if i!=home}
        assert {a['target']:a['fuel'] for a in v['legal'] if a['kind']=='travel'}=={i:t for i,t in expected.items() if t<=v['captain']['fuel']}
    assert w.view(0)['astronomy']==w.view(1)['astronomy']==w.view(2)['astronomy']

def test_nonlocal_destination_and_no_claim_before_arrival(w):
    home=w.view(0)['captain']['systemId'];foreign_home=w.view(1)['captain']['systemId']
    old=w.state
    with pytest.raises(RuntimeError,match='CAPTAIN_ILLEGAL_COMMAND'):w.commit('captain-command',polity=0,action={'kind':'claim','target':foreign_home})
    a=order(w,0,'travel',foreign_home)
    assert a['ticks']>=2 and not w.state['links'] and not w.view(0)['legal']
    for _ in range(a['ticks']):w.clock()
    assert w.view(0)['captain']['systemId']==foreign_home
    assert w.state['systems'][foreign_home]['owner']==1
    assert {x['id'] for x in w.view(0)['contacts']}=={1}
    assert not any(x['kind']=='claim' for x in w.view(0)['legal'])
    assert len(w.state['links'])==1 and len(w.view(0)['lanes'])==1 and not w.view(2)['lanes']
    assert w.replay()==len(w.records)

def test_claim_requires_visit_and_is_not_colonization(w):
    home=w.view(0)['captain']['systemId'];target=next(n['id'] for n in w.state['systems'] if n['owner']==-1)
    order(w,0,'load-expedition');assert w.view(0)['captain']['expedition']['population']==1
    reach(w,0,target);assert w.state['systems'][target]['owner']==-1
    order(w,0,'claim',target);n=w.state['systems'][target]
    assert n['owner']==0 and n['population']==n['capacity']==0 and not any(n['stock'].values())
    assert not any(a['kind']=='colonize' for a in w.view(0)['legal'])
    order(w,0,'survey',target);w.clock();w.clock()
    order(w,0,'colonize',target);n=w.state['systems'][target]
    assert n['owner']==0 and n['population']==n['capacity']==1 and not w.view(0)['captain']['expedition']
    assert n['stock']['parts']==n['stock']['equipment']==1
    assert w.replay()==len(w.records)

def test_competing_captains_can_visit_same_system(w):
    target=next(n['id'] for n in w.state['systems'] if n['owner']==-1)
    a=order(w,0,'travel',target);b=order(w,1,'travel',target)
    for _ in range(max(a['ticks'],b['ticks'])):w.clock()
    assert all(w.view(p)['captain']['systemId']==target for p in (0,1))
    assert all(any(x['kind']=='claim' for x in w.view(p)['legal']) for p in (0,1))
    order(w,1,'claim',target)
    assert w.state['systems'][target]['owner']==1
    assert next(n for n in w.view(0)['systems'] if n['id']==target)['owner']==1
    with pytest.raises(RuntimeError,match='CAPTAIN_ILLEGAL_COMMAND'):w.commit('captain-command',polity=0,action={'kind':'claim','target':target})
    assert w.replay()==len(w.records)

def test_observation_and_math_not_dependent_on_hidden_kind(w):
    v=w.view(0);changed=copy.deepcopy(w.state);a,b=[n for n in changed['systems'] if n['owner']==-1][:2];a['kind'],b['kind']=b['kind'],a['kind']
    other=w.native.call('captain-view',state=changed,polity=0)
    assert v==other and native_decision(v)==native_decision(other)

def test_native_campaign_and_replay(tmp_path):
    r=pilot(tmp_path,62028417,16,settlement=True)
    assert r['territory']==[2,2,2] and r['colonized']==[1,1,1]
    assert r['replayVerified']==r['transitions'] and not r['earlyIntelligenceQualified'] and r['neuralCalls']==0
    d=read_origins_replay(tmp_path/'report.json');fs=d['worlds']['origins']
    assert d['originsVersion']==2 and len(fs)==r['transitions']+1
    assert not fs[0]['state']['links'] and fs[-1]['state']['links']
    assert all(len(k['astronomy'])==18 for f in fs for k in f['knowledge'])
    assert {f['event']['action']['kind'] for f in fs if f['kind']=='captain-command'} >= {'travel','survey','claim','load-expedition','colonize'}
