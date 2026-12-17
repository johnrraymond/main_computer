from copy import deepcopy
import pytest
from game_projects.space_captain.mcel_space_captain_holodeck import briefs, scene, validate_choice, LocalHolodeckAgent, ACTIONS
from game_projects.space_captain.tools.mcel_space_captain_game_surface import Host, Rejected
from threading import RLock
from types import SimpleNamespace


def frame():
    return {'step':1,'kind':'captain-command','event':{'polity':0,'action':{'kind':'travel','target':1,'fuel':3,'ticks':2},'fromSystem':0,'receipt':{'after':'native-after'}},'state':{'t':0,'origins':{'clock':0},'systems':[{'id':0,'name':'Home'},{'id':1,'name':'Hidden name'}],'polities':[{'id':0,'name':'Union'},{'id':1,'name':'Other'}]},'knowledge':[{'polity':0,'systems':[{'id':0,'name':'Home'}]},{'polity':1,'systems':[]}], 'changes':[{'path':['origins','captains',0,'fuel'],'before':12,'after':9}]}


def test_projection_fog_and_receipt():
    f=frame();a=briefs(f)[0];b=briefs(f,0)[0]
    assert a['facts']['target']=='Hidden name' and b['facts']['target']=='System 1'
    assert a['effects'][0]['after']==9 and b['effects']==[]
    assert b['receipt']=='native-after' and a['id']!=b['id']
    assert briefs(f,1)==[] and f==frame()
    assert b['family']=='transit' and 'not arrival' in b['meaning']


def test_completion_and_no_wait():
    f=frame();f.update(kind='origins-clock',completedActivities=[{'kind':'travel','polity':0,'systemId':1}],event={'receipt':{'after':'clock-after'}})
    assert briefs(f,0)[0]['facts']['action']=='arrival'
    f.update(kind='action',event={'polity':0,'order':{'k':'wait'}})
    assert not briefs(f)


@pytest.mark.parametrize('raw',['{"camera":"wide","focus":"meaning","extra":1}','{"camera":"wide","camera":"detail","focus":"meaning"}','{"camera":"attack","focus":"action"}','{"camera":[],"focus":"action"}','not JSON'])
def test_invalid_choice(raw):
    with pytest.raises(ValueError):validate_choice(raw)


def test_agent_bound_and_cached(tmp_path):
    calls=[]
    def fake(prompt):calls.append(prompt);return '{"camera":"detail","focus":"meaning"}','fixture'
    agent=LocalHolodeckAgent(tmp_path,tmp_path/'holodeck',fake);b=briefs(frame(),0)[0];original=deepcopy(b)
    result=agent.refine(b)
    assert result==agent.refine(b) and len(calls)==1 and 'Hidden name' not in calls[0]
    assert result['source']=='agent-refined' and result['brief']==original==b and result['camera']=='detail'
    assert (tmp_path/'holodeck'/(b['id']+'.json')).exists()


def test_host_never_accepts_client_supplied_facts(tmp_path):
    host=Host.__new__(Host);host.lock=RLock();host.session=SimpleNamespace(frames=[dict(frame(),step=0,kind='initial'),frame()],revision=4,h='untouched',failed=False)
    host.holodeck=LocalHolodeckAgent(tmp_path,tmp_path/'holodeck',lambda p: ('{"camera":"wide","focus":"action"}','fixture'))
    r=host.holodeck_request({'op':'list','step':1,'perspective':0})['scenes'][0]
    assert r['source']=='native-local'
    with pytest.raises(Rejected):host.holodeck_request({'op':'refine','step':1,'perspective':1,'id':r['brief']['id']})
    x=host.holodeck_request({'op':'refine','step':1,'perspective':0,'id':r['brief']['id'],'facts':{'target':'fabrication'}})
    assert x['brief']==r['brief'] and host.session.h=='untouched' and host.session.revision==4 and not host.session.failed
