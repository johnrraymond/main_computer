"""Protocol fixtures; actual native qualification requires the game_projects tree."""
import copy
import pytest
from game_projects.space_captain.tools import mcel_space_captain_closed_loop as c
from game_projects.space_captain.tools import mcel_space_captain_action_audit as a

ORDER = {'kind':'refuel','target':0,'amount':1}
BOOST = 'boost:0:-1::'


def initial(clock=0, acted=()):
    return dict(t=0, acted=list(acted), actors=[dict(p=p,role='industry') for p in range(3)],
        routes=[], systems=[dict(id=p, owner=p, kind='capital', population=2, fleet=1,
            capacity=1, stock=dict(food=4,energy=6)) for p in range(3)],
        origins=dict(clock=clock, phase='institutions' if clock==4 else 'captains',
            captains=[dict(fuel=0,systemId=p,activity=None,expedition=None) for p in range(3)],
            knowledge=[dict(systems={str(p):dict(level='surveyed')}) for p in range(3)]))


class Native:
    def call(self, op, **kw):
        s=copy.deepcopy(kw['state']); h=a.digest(s); p=kw.get('polity',0)
        order={**ORDER,'target':p}
        if op=='captain-view':
            return dict(clock=s['origins']['clock'],legal=[order],polity=p,
                        fuel=s['origins']['captains'][p]['fuel'])
        if op=='captain-legal':return dict(orders=[order],stateHash=h)
        if op=='origins-economy':return dict(energy=s['systems'][p]['stock']['energy'])
        if op=='legal':return dict(keys=[a.WAIT,BOOST],orders=[],stateHash=h)
        if op=='origins-forecast':return dict(stateHash=h, fuel=s['origins']['captains'][kw['actor']]['fuel'])
        assert kw['stateHash']==h
        rec=dict(op=op,before=h)
        if op=='captain-command':
            assert kw['action']==order
            s['origins']['captains'][p]['fuel']+=1
            rec.update(polity=p,action=order)
        elif op=='origins-clock':
            s['origins']['clock']+=1
            if s['origins']['clock']%4==0:s['origins']['phase']='institutions'
        elif op=='apply':
            actor=kw['actor'];assert actor==(s['t']+len(s['acted']))%3
            s['acted'].append(actor)
            if kw['key']==BOOST:s['systems'][actor]['stock']['energy']+=3
            rec.update(actor=actor,key=kw['key'])
        elif op=='tick':
            assert len(s['acted'])==3
            s['t']+=1;s['acted']=[];s['origins']['phase']='captains'
        else:raise AssertionError(op)
        nh=a.digest(s);rec['after']=nh
        return dict(state=s,stateHash=nh,receipt=rec)


@pytest.fixture(autouse=True)
def policy(monkeypatch):
    monkeypatch.setattr(c,'captain_decision',lambda v,e:(v['legal'][0] if v['fuel']<2 else None,{}))
    monkeypatch.setattr(c,'institution_decision',lambda l,f:(BOOST if f['fuel']>=2 else a.WAIT,{}))


def test_captain_fork_consumes_one_slot_and_continues_all_polities():
    s=initial();case=dict(index=0,clock=0,polity=1,role='captain',decision=dict(selected={**ORDER,'target':1}))
    arm=c.closed_branch(Native(),s,a.digest(s),case,case['decision']['selected'],[1,4,5])
    other=c.closed_branch(Native(),s,a.digest(s),case,None,[1,4,5])
    assert [(d['clock'],d['polity']) for d in arm['decisions'][:2]]==[(0,1),(0,2)]
    assert [(d['clock'],d['polity']) for d in other['decisions'][:2]]==[(0,1),(0,2)]
    assert other['decisions'][0]['action'] is None
    assert len([d for d in arm['decisions'] if d['authority']=='intervention'])==1
    assert arm['replayVerified']==len(arm['journal'])
    assert arm['endpoints']['4']['1']['ownedEnergy']==9
    assert other['endpoints']['1']['1']['captainFuel']==0
    assert c.compare(arm,other)['1']['1']['captainFuel']==-1
    assert s==initial()


def test_institution_fork_resumes_exact_actor_and_round():
    s=initial(4,[0]);case=dict(index=0,clock=4,polity=1,role='industry',
        decision=dict(actor=1,selected=BOOST),nativeArgs=dict(keys=[a.WAIT,BOOST]))
    arm=c.closed_branch(Native(),s,a.digest(s),case,BOOST,[1,4])
    assert [(d['clock'],d['actor']) for d in arm['decisions'][:2]]==[(4,1),(4,2)]
    assert arm['journal'][2]['op']=='tick'
    assert arm['endpoints']['1']['1']['ownedEnergy']==9
    assert arm['trajectory'][0]['clock']==4
    assert arm['replayVerified']==len(arm['journal'])


def test_control_requires_exact_historical_prefix_and_complete_boundary():
    s=initial();case=dict(index=0,clock=0,polity=0,role='captain',decision=dict(selected=ORDER))
    arm=c.closed_branch(Native(),s,a.digest(s),case,ORDER,[4])
    data=dict(report=dict(clock=4),journal=arm['journal'])
    assert c.historical_control(data,case,arm,4)['fullHorizon']
    broken=copy.deepcopy(arm);broken['journal'][0]['receipt']['after']='bad'
    with pytest.raises(ValueError,match='diverges'):c.historical_control(data,case,broken,4)
    extra=copy.deepcopy(arm);extra['journal'].append(extra['journal'][-1])
    with pytest.raises(ValueError,match='count drift'):c.historical_control(data,case,extra,4)


def test_unoffered_intervention_rejected():
    s=initial();case=dict(clock=0,polity=0,role='captain',decision=dict(selected=ORDER))
    with pytest.raises(ValueError,match='Unoffered'):c.closed_branch(Native(),s,a.digest(s),case,{'kind':'fake'},[1])


def test_changed_captain_action_changes_subsequent_institution_policy():
    s=initial(3);s['origins']['captains'][0]['fuel']=1
    case=dict(index=0,clock=3,polity=0,role='captain',decision=dict(selected=ORDER))
    chosen=c.closed_branch(Native(),s,a.digest(s),case,ORDER,[1])
    skipped=c.closed_branch(Native(),s,a.digest(s),case,None,[1])
    def next_institution(arm):
        return next(d for d in arm['decisions'] if d['role']=='industry' and d['polity']==0)
    assert next_institution(chosen)['action']==BOOST
    assert next_institution(skipped)['action']==a.WAIT
    assert next_institution(chosen)['authority']==next_institution(skipped)['authority']==c.POLICY
    assert c.compare(chosen,skipped)['1']['0']['ownedEnergy']==-3
