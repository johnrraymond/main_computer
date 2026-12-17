import copy
import pytest
from game_projects.space_captain.tools import mcel_space_captain_action_audit as a


def decision(selected=a.WAIT, ranked=a.WAIT):
    wait=dict(survival=5,food=1,energy=2,fleet=4)
    ship=dict(survival=6,food=2,energy=0,fleet=3)
    return dict(clock=4,polity=0,actor=5,role='commerce',selected=selected,
        ranking=dict(selected=ranked,rows=[dict(id=a.WAIT,feasible=True,score=0),dict(id='ship',feasible=True,score=-1)]),
        conditionalOutcomes={a.WAIT:wait,'ship':ship})


def row(d):
    return dict(index=1,op='apply',decision=d,nativeArgs=dict(keys=[a.WAIT,'ship','recon']))


def test_wait_rejects_recorded_gain():
    r=a.findings([row(decision())])[0]
    assert 'WAIT_REJECTS_SURVIVAL_AND_FOOD_GAIN' in r['flags']
    assert a.alternatives(r)==[a.WAIT,'ship']


def test_selected_exhaustion_and_fleet():
    r=a.findings([row(decision('ship','ship'))])[0]
    assert set(r['flags'])=={'SELECTED_EXHAUSTS_ENERGY','SELECTED_REDUCES_FLEET'}
    assert a.alternatives(r)==['ship',a.WAIT]


def test_unranked_action_not_fabricated():
    r=a.findings([row(decision('recon'))])[0]
    assert {'SELECTED_OUTSIDE_RANKING','SELECTED_FORECAST_ABSENT','SELECTION_DIFFERS_FROM_RANKING'} <= set(r['flags'])
    assert a.alternatives(r)==['recon',a.WAIT]


def test_infeasible_forecast_is_not_alternative():
    d=decision();d['ranking']['rows'][1]['feasible']=False
    r=a.findings([row(d)])[0]
    assert r['flags']==['NO_RANKED_FEASIBLE_NONWAIT']
    assert a.alternatives(r)==[a.WAIT]


def test_recorded_native_keys_are_required():
    r=row(decision());r['nativeArgs']['keys']=[a.WAIT]
    assert a.alternatives(a.findings([r])[0])==[a.WAIT]


def archive():
    initial=dict(seed=7);final=dict(seed=7,t=1)
    actions=[dict(clock=0,polity=p,reason='wait') for p in range(3)]
    actions[0]['selected']=dict(kind='survey',target=5)
    receipt=dict(op='captain-command',before='a',after='b',polity=0,action=actions[0]['selected'])
    journal=[dict(op='captain-command',args=dict(polity=0,action=actions[0]['selected']),receipt=receipt),dict(op='origins-clock',args={},receipt=dict(op='origins-clock',before='b',after='c'))]
    return {'initial':initial,'final':final,'report':dict(schema='sc29i.native-intelligence.v1',seed=7,clock=1,transitions=2,replayVerified=2,initialDigest=a.digest(initial),finalDigest=a.digest(final)),'journal':journal,'captain-decisions':actions,'institution-decisions':[]}


def test_alignment_and_corruption():
    d=archive();assert len(a.align(d))==1
    d['journal'][1]['receipt']['before']='wrong'
    with pytest.raises(ValueError,match='Broken receipt chain'):a.align(d)


def test_alignment_checks_clock():
    d=archive();d['captain-decisions'][0]['clock']=1
    with pytest.raises(ValueError,match='Captain mismatch'):a.align(d)


def test_native_replay_requires_identical_final_state():
    d=archive()
    class Native:
        def call(self,op,**kw):
            if op=='captain-legal':return {'stateHash':'a'}
            r=next(r['receipt'] for r in d['journal'] if r['op']==op)
            return dict(receipt=r,stateHash=r['after'],state=d['final'] if op=='origins-clock' else d['initial'])
    assert a.replay(Native(),d,{0})[0]==(d['initial'],'a')
    d['final']={'other':1}
    class Bad(Native):
        def call(self,op,**kw):
            r=super().call(op,**kw)
            if op=='origins-clock':r['state']={}
            return r
    with pytest.raises(ValueError,match='Native final'):a.replay(Bad(),d,set())


def test_native_branch_matched_horizon_and_no_mutation():
    # Protocol fixture only: real engine qualification requires installed SC29I.
    state=dict(t=0,acted=[],actors=[{'id':0}],systems=[dict(id=5,owner=0,kind='capital',population=2,fleet=1,capacity=1,stock={'food':4,'energy':6})],origins=dict(clock=0,phase='captains',captains=[dict(fuel=3,systemId=5,activity=None,expedition=None)]))
    class Native:
        def call(self,op,**kw):
            s=copy.deepcopy(kw['state']);h=kw.get('stateHash')
            if op=='legal':return {'keys':[a.WAIT]}
            if op=='captain-command':s['origins']['captains'][0]['fuel']-=1
            elif op=='origins-clock':
                s['origins']['clock']+=1
                if s['origins']['clock']%4==0:s['origins']['phase']='institutions'
            elif op=='apply':s['acted'].append(kw['actor'])
            elif op=='tick':s['t']+=1;s['acted']=[];s['origins']['phase']='captains';s['systems'][0]['stock']['food']-=1
            nh=a.digest(s)
            return dict(state=s,stateHash=nh,receipt=dict(before=h,after=nh))
    case=dict(role='captain',decision=dict(polity=0,selected={'kind':'travel'}))
    h=a.digest(state)
    selected=a.branch(Native(),state,h,case,case['decision']['selected'],[4,8]);wait=a.branch(Native(),state,h,case,None,[4,8])
    assert state['origins']['clock']==0 and state['origins']['captains'][0]['fuel']==3
    assert selected['endpoints']['8']['captainFuel']==2
    assert wait['endpoints']['8']['captainFuel']==3
    assert wait['endpoints']['8']['home']['food']==2
    assert selected['endpoints']['4']['clock']==4
    assert all(x['receipt']['after']==y['receipt']['before'] for x,y in zip(selected['journal'],selected['journal'][1:]))
