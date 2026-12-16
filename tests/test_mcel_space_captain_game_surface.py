"""Protocol fixture only. Real native + Chromium qualification is --browser-test."""
from copy import deepcopy
import pytest
from main_computer.mcel_question_surface import QuestionSurface, POLICIES
from tools.mcel_space_captain_game_surface import Session, Rejected, WAIT, group_questions, sha


def initial():
    return dict(seed=1,t=0,acted=[],polities=[dict(id=p,name=f'Polity {p}') for p in range(3)],
        actors=[dict(p=p,role='commerce',objective='sustain') for p in range(3)],
        systems=[dict(id=p,owner=p,kind='capital',stock={'energy':20,'food':20}) for p in range(3)],
        origins=dict(clock=0,phase='captains',captains=[dict(polity=p,id=f'captain-{p}',systemId=p,fuel=12,activity=None,xyz=[p,0,0]) for p in range(3)]))


class Protocol:
    def __init__(self,state=None):self.initial=state or initial()
    def call(self,op,**kw):
        if op=='start':return deepcopy(self.initial)
        s=deepcopy(kw['state']);h=sha(s)
        if op=='captain-legal':return {'stateHash':h}
        if op=='captain-view':
            p=kw['polity'];c=s['origins']['captains'][p]
            return dict(polity=s['polities'][p],captain=c,systems=[dict(n,level='surveyed') for n in s['systems'] if n['owner']==p],contacts=[],lanes=[],astronomy=[dict(id=n['id']) for n in s['systems']],legal=[] if c['activity'] or s['origins']['phase']!='captains' else [dict(kind='refuel',target=c['systemId'],amount=1),dict(kind='travel',target=(p+1)%3,ticks=1,fuel=1)])
        if op=='legal':return {'keys':[WAIT,'ship:0:1:food:'],'orders':[dict(k='wait'),dict(k='ship',i=0,j=1,g='food')]}
        assert kw['stateHash']==h
        if op=='captain-command':
            p=kw['polity'];a=kw['action'];c=s['origins']['captains'][p]
            if a['kind']=='refuel':c['fuel']+=1
            else:c['activity']=dict(kind='travel',from_=c['systemId'],to=a['target']);c['fuel']-=1
        elif op=='origins-clock':
            s['origins']['clock']+=1
            for c in s['origins']['captains']:
                if c['activity']:c['systemId']=c['activity']['to'];c['activity']=None
            if s['origins']['clock']%4==0:s['origins']['phase']='institutions'
        elif op=='apply':s['acted'].append(kw['actor'])
        elif op=='tick':s['acted']=[];s['t']+=1;s['origins']['phase']='captains'
        else:raise AssertionError(op)
        return dict(state=s,stateHash=sha(s),receipt=dict(op=op,before=h,after=sha(s)))


def session(tmp_path,mode='hotseat',limit=4):
    return Session(Protocol(),tmp_path,1,mode,0,limit,lambda s:{},lambda a,b:[],lambda p,d:None)


def command(s,action,index=None):return s.command(dict(revision=s.revision,action=action,index=index))


def test_grouping_and_unknown_kind():
    rows=group_questions([dict(kind=k,value=k) for k in ('route','ship','expand','new-op','wait')],'commerce',3)
    assert len(rows)==4 and {q['workspace'] for q in rows}=={'Economy','Other · new-op'}


def test_policy_options_and_channel_persistence():
    a=QuestionSurface();q=[dict(id='a',workspace='A',alternatives=[1])];r=a.observe(0,0,q,'captain');assert r[0]['opened']
    a.observe(0,0,[dict(id='b',workspace='B',alternatives=[2])],'industry')
    r=a.observe(0,1,q,'captain');assert not r[0]['opened'] and r[0]['features']['persistenceClocks']==1
    assert all(a.compete(0,1,r,p)['winner']=='A' for p in POLICIES)
    assert a.compete(0,1,r,'forecast-survival')['reason']=='unknown-scores-stable-fallback'


def test_no_command_from_stale_or_invalid_revision(tmp_path):
    s=session(tmp_path)
    with pytest.raises(Rejected):s.command(dict(revision=-1,action='choose',index=0))
    with pytest.raises(Rejected):command(s,'choose',99)
    with pytest.raises(Rejected):command(s,'advance')
    assert not s.records and s.revision==0


def test_human_actions_and_clock_boundary(tmp_path):
    s=session(tmp_path);command(s,'choose',0);assert s.records[0]['op']=='captain-command' and s.presentation['polity']==1
    command(s,'pass');command(s,'pass');assert s.presentation['boundary'] and s.clock==0
    command(s,'advance');assert s.clock==1 and s.presentation['polity']==0
    assert s.verify()==2


def test_focal_control_and_institution_phase(tmp_path):
    s=session(tmp_path,'focal-control')
    for clock in range(4):
        assert s.presentation['polity']==0;command(s,'pass');assert s.presentation['boundary'];command(s,'advance')
    assert s.presentation['role']=='commerce' and s.clock==4
    command(s,'choose',1);assert s.presentation['boundary']
    assert len([r for r in s.records if r['op']=='apply'])==3
    command(s,'advance');assert s.presentation['finished'] and s.verify()==8
    assert all(d['action'] is None for d in s.decisions if d['authority']=='passive-control')


def test_snapshot_does_not_execute_and_telemetry(tmp_path):
    s=session(tmp_path);a=s.snapshot();b=s.snapshot();assert a==b and s.revision==0
    s.telemetry(dict(revision=0,event='workspace',value='Frontier'));assert len(s.interactions)==1 and not s.records
    with pytest.raises(Rejected):s.telemetry(dict(revision=0,event='choose',value='1'))
