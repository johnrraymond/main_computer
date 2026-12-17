"""Pure observation and host protocol qualification; native browser is separate."""
from copy import deepcopy
from collections import deque
from threading import RLock
from types import SimpleNamespace
import pytest
from game_projects.space_captain.mcel_space_captain_preparation import generate, generate_holodeck, grade, digest
from game_projects.space_captain.mcel_space_captain_play import atomic_json
from game_projects.space_captain.tools.mcel_space_captain_game_surface import Host, Rejected


def observation():
    return dict(clock=7, captain=dict(id='captain-0',polity=0,systemId=0,fuel=9,activity=None),
        systems=[dict(id=0,owner=0,stock={'energy':20}),dict(id=1),dict(id=2)],
        navigation=[dict(a=a,b=b,fuel=c,ticks=c) for a,b,c in [(0,1,2),(1,2,1),(0,2,3)]],
        legal=[dict(kind='travel',target=1,fuel=2,ticks=2),dict(kind='travel',target=2,fuel=3,ticks=3)])


def paths(plan, scenario):
    pending=deque([(0,[])])
    seen=set(); outcomes={}
    while pending:
        i,path=pending.popleft()
        if i in seen:continue
        seen.add(i); node=scenario['nodes'][i]
        if 'end' in node:
            outcomes[node['end']]=path
            assert grade(plan,scenario['id'],path)['result']==node['end']
        else:
            assert node['choices']
            pending.extend((a['next'],path+[j]) for j,a in enumerate(node['choices']))
    assert len(seen)==len(scenario['nodes'])
    assert set(outcomes)=={'complete','failed'}
    return outcomes


def test_stationary_click_creates_executable_projected_flight():
    view=observation(); before=deepcopy(view)
    assert generate(view) is None
    first=generate_holodeck(view,1); second=generate_holodeck(view,2)
    assert view==before
    assert first['facts']['context']=='hypothetical-departure'
    assert first['facts']['sourceObservation']==digest(view)
    assert first['facts']['target']==1 and first['facts']['fuel']==7
    assert second['facts']['target']==2 and second['facts']['fuel']==6
    assert first['id']!=second['id']
    assert first==generate_holodeck(view,1)
    for plan in (first,second):
        assert plan['selected'] in {s['id'] for s in plan['queue']}
        for scenario in plan['queue']:paths(plan,scenario)


def test_active_flight_uses_debited_fuel_and_real_destination():
    view=observation(); c=view['captain'];c.update(systemId=None,fuel=7,activity={'kind':'travel','from':0,'to':1,'startedAt':6,'endsAt':8})
    plan=generate_holodeck(view,1)
    assert plan['facts']['context']=='committed-arrival'
    assert plan['facts']['fuel']==7 and plan['eta']==1 and plan['facts']['target']==1
    assert generate(view)['facts']['fuel']==7


def test_no_legal_flight_still_generates_local_emergency():
    view=observation();view['legal']=[]
    plan=generate_holodeck(view,1)
    assert plan['facts']['context']=='local-emergency'
    assert plan['facts']['target']==0 and plan['facts']['fuel']==9
    for scenario in plan['queue']:paths(plan,scenario)


def test_host_generates_persists_grades_and_rejects_superseded_plan(tmp_path):
    view=observation();before=deepcopy(view)
    host=Host.__new__(Host);host.lock=RLock()
    session=host.session=SimpleNamespace(preparation=None,holodeck_plan=None,holodeck_generation=0,views=[view],focal=0,revision=3,h='live',records=[],folder=tmp_path,rehearsals=[],write=atomic_json)
    assert host.holodeck_request({'op':'prepare'})=={'plan':None}
    first=host.holodeck_request({'op':'generate'})['plan']
    scenario=next(s for s in first['queue'] if s['id']==first['selected'])
    body=dict(op='grade',plan=first['id'],id=scenario['id'],actions=paths(first,scenario)['complete'],elapsedMs=1)
    receipt=host.holodeck_request(body)
    assert receipt['generation']==1 and receipt['result']=='complete'
    second=host.holodeck_request({'op':'generate'})['plan']
    assert second['id']!=first['id'] and session.holodeck_generation==2
    with pytest.raises(Rejected):host.holodeck_request(body)
    assert len(list((tmp_path/'holodeck').glob('generation-*.json')))==2
    assert (tmp_path/'rehearsals.json').exists()
    assert (session.h,session.revision,session.records,view)==('live',3,[],before)


def test_unavailable_destination_blocks_without_fabricating_scenario(tmp_path):
    view=observation();view['navigation']=[];view['captain']['systemId']=None
    host=Host.__new__(Host);host.lock=RLock()
    host.session=SimpleNamespace(preparation=None,holodeck_plan=None,holodeck_generation=0,views=[view],focal=0,folder=tmp_path,write=atomic_json)
    with pytest.raises(Rejected,match='No observed destination'):host.holodeck_request({'op':'generate'})
    assert host.session.holodeck_generation==0


def test_spatial_rescue_is_causal_and_viable_across_generations():
    from game_projects.space_captain.mcel_space_captain_preparation import generate_spatial_rescue
    view=observation();view['captain'].update(systemId=None,fuel=7,activity={'kind':'travel','from':5,'to':11,'startedAt':7,'endsAt':9})
    before=deepcopy(view)
    for generation in range(1,101):
        plan=generate_spatial_rescue(view,generation);s=plan['queue'][0]
        assert s['kind']=='spatial-rescue' and plan['facts']['target']==11
        assert plan['facts']['context']=='committed-arrival' and plan['facts']['fuel']==7
        assert s['viableFirstMoves']>0
        outcomes=paths(plan,s)
        for i,n in enumerate(s['nodes']):
            if n.get('end')=='complete':assert n['rescue']['recovered']==[1,2]
            if n.get('end'):continue
            if not n['rescue']['bulkheadOpen']:
                assert 'rescue-person-2' not in {c['action'] for c in n['choices']}
            for c in n['choices']:
                new=s['nodes'][c['next']];assert new['ticks']==n['ticks']-1
                assert new['rescue']['air']==max(0,n['rescue']['air']-(not new['rescue']['powered']))
                assert set(n['rescue']['recovered'])<=set(new['rescue']['recovered'])
        assert outcomes['complete']!=outcomes['failed']
    assert view==before
