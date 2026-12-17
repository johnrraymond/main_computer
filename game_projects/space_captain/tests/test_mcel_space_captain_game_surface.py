"""Protocol fixture only. Real native + Chromium qualification is --browser-test."""
from copy import deepcopy
import pytest
from main_computer.mcel_question_surface import QuestionSurface, POLICIES
from game_projects.space_captain.tools.mcel_space_captain_game_surface import Session, Rejected, WAIT, group_questions, sha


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
        if op=='origins-economy':return {'polity':s['polities'][kw['polity']]}
        if op=='origins-forecast':return {'stateHash':h,'actor':kw['actor'],'horizon':kw['horizon']}
        if op=='legal':return {'stateHash':h,'keys':[WAIT,'ship:0:1:food:'],'orders':[dict(k='wait'),dict(k='ship',i=0,j=1,g='food')]}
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


def test_all_cards_ranked_with_one_recommendation():
    a=QuestionSurface();rows=a.observe(0,0,[dict(id='refuel',workspace='Endurance',alternatives=[1]),dict(id='travel',workspace='Frontier',alternatives=[1,2,3]),dict(id='load',workspace='Settlement',alternatives=[1,2])])
    for policy in POLICIES:
        rec=a.compete(0,0,rows,policy,0)
        assert set(rec['cardOrder'])=={'refuel','travel','load'} and len(rec['cardOrder'])==3
        assert rec['recommendedQuestion']==rec['cardOrder'][0]
        assert next(q['workspace'] for q in rows if q['id']==rec['recommendedQuestion'])==rec['winner']
    assert a.compete(0,0,rows,'agency',0)['cardOrder']==['travel','load','refuel']
    assert a.compete(0,0,[],'agency',0)['recommendedQuestion'] is None


def test_retained_recommendation_only_promotes_one_card():
    a=QuestionSurface();rows=a.observe(0,0,[dict(id='x',workspace='A',alternatives=[1]),dict(id='y',workspace='A',alternatives=[1]),dict(id='z',workspace='B',alternatives=[1])]);a.compete(0,0,rows,'agency',2)
    rows=a.observe(0,1,[dict(id='x',workspace='A',alternatives=[1]),dict(id='y',workspace='A',alternatives=[1,2]),dict(id='z',workspace='B',alternatives=[1,2,3])]);rec=a.compete(0,1,rows,'agency',2)
    assert rec['reason']=='retention' and rec['cardOrder']==['y','z','x']


def test_unknown_forecasts_remain_visible():
    a=QuestionSurface();rows=a.observe(0,0,[dict(id='unknown',workspace='U',alternatives=[1]),dict(id='negative',workspace='N',alternatives=[1],forecastSurvivalGain=-2),dict(id='positive',workspace='P',alternatives=[1],forecastSurvivalGain=3)])
    assert a.compete(0,0,rows,'forecast-survival',0)['cardOrder']==['positive','negative','unknown']


@pytest.fixture
def math_policy(monkeypatch):
    from game_projects.space_captain.tools import mcel_space_captain_game_surface as game
    calls=[]
    def captain(view,economy):
        assert view['polity']==economy['polity']
        calls.append(('captain',view['polity']['id']))
        return view['legal'][-1],{'reason':'fixture-travel'}
    def institution(legal,forecast):
        assert legal['stateHash']==forecast['stateHash'] and forecast['horizon']==4
        calls.append(('institution',forecast['actor']))
        return legal['keys'][-1],{'reason':'fixture-ship'}
    monkeypatch.setattr(game,'load_opponent_policy',lambda:(captain,institution,4))
    return calls


def test_default_union_rivals_act_through_native_engine(tmp_path,math_policy):
    from game_projects.space_captain.tools.mcel_space_captain_game_surface import DEFAULT_MODE
    assert DEFAULT_MODE=='focal-ai'
    s=session(tmp_path,DEFAULT_MODE)
    for clock in range(4):
        assert s.presentation['polity']==0
        command(s,'pass');assert s.presentation['boundary'] and s.clock==clock
        assert s.snapshot()['configuration']['opponentPolicy']=='SC29I-math-deterministic'
        command(s,'advance')
    assert s.presentation['polity']==0 and s.presentation['role']=='commerce'
    command(s,'choose',1);assert s.presentation['boundary']
    assert len([r for r in s.records if r['op']=='apply'])==3
    assert ('institution',1) in math_policy and ('institution',2) in math_policy
    assert ('captain',0) not in math_policy and ('institution',0) not in math_policy
    assert all(d['authority']=='math-deterministic' and d['action'] is not None and d['policyEvidence'] for d in s.decisions if d['polity']!=0)
    assert all(p['polity'] in (0,None) for p in s.presentation_history)
    command(s,'advance');assert s.finished and s.verify()==len(s.records)


def test_other_focal_player_does_not_control_union(tmp_path,math_policy):
    s=Session(Protocol(),tmp_path,1,'focal-ai',2,4,lambda s:{},lambda a,b:[],lambda p,d:None)
    assert s.presentation['polity']==2 and len(s.records)==2
    assert math_policy==[('captain',0),('captain',1)]
    assert all(d['authority']=='math-deterministic' for d in s.decisions)


def test_rival_illegal_choice_refuses_without_silent_wait(tmp_path,monkeypatch):
    from game_projects.space_captain.tools import mcel_space_captain_game_surface as game
    monkeypatch.setattr(game,'load_opponent_policy',lambda:(lambda v,e:({'kind':'unoffered'},{}),None,4))
    s=session(tmp_path,'focal-ai')
    with pytest.raises(RuntimeError,match='unoffered'):command(s,'pass')
    assert not s.records and not any(d['authority']=='passive-control' for d in s.decisions)


def test_browser_plan_is_read_only_and_binds_exact_native_alternative(tmp_path,math_policy):
    from game_projects.space_captain.tools.mcel_space_captain_game_surface import browser_plan
    s=session(tmp_path,'focal-ai')
    before=s.snapshot();h=s.h
    plan=browser_plan(s)
    assert plan['action']=='choose' and plan['question']=='captain:captain:travel'
    assert plan['value']==s.presentation['actions'][plan['index']]['value']
    assert s.snapshot()==before and s.h==h and not s.records
    command(s,'choose',plan['index'])
    assert browser_plan(s)['action']=='advance'


def test_browser_campaign_drives_entire_protocol_via_controls(tmp_path,math_policy):
    """Simulated browser transport, not native Chromium qualification."""
    import json
    from types import SimpleNamespace
    from game_projects.space_captain.tools.mcel_space_captain_game_surface import browser_campaign
    s=session(tmp_path,'focal-ai')
    written={};s.write=lambda p,d:written.update({p.name:deepcopy(d)})
    class Control:
        def __init__(self,selector):self.selector=selector
        def wait_for(self,**kw):
            if 'data-sc-revision=' in self.selector:assert str(s.revision) in self.selector
            if self.selector=='Campaign complete':assert s.finished
        def count(self):return 1
        def locator(self,selector):return Control(self.selector+selector)
        def select_option(self,value,**kw):page.selected=int(value)
        def input_value(self):return str(page.selected)
        def click(self,**kw):
            action='advance' if self.selector=='Advance time' else 'pass' if self.selector=='Pass decision' else 'choose'
            body=dict(revision=s.revision,action=action,index=page.selected if action=='choose' else None)
            if action=='choose':
                assert any(q['id'] in self.selector and s.presentation['actions'][page.selected]['value'] in q['alternatives'] for q in s.presentation['questions'])
            result=s.command(body)
            page.pending.value=SimpleNamespace(request=SimpleNamespace(post_data_json=body),ok=True,json=lambda:deepcopy(result),text=lambda:json.dumps(result))
    class Page:
        selected=None
        def locator(self,selector):return Control(selector)
        def get_by_role(self,role,name,exact):return Control(name)
        def expect_response(self,predicate,**kw):
            class Expect:
                def __enter__(self):page.pending=SimpleNamespace();return page.pending
                def __exit__(self,*args):return False
            return Expect()
    page=Page()
    result=browser_campaign(page,s,tmp_path)
    assert result['status']=='PASS' and s.finished and s.clock==4
    assert s.revision==result['submitted'] and s.verify()==len(s.records)
    assert any(d['role']=='commerce' and d['authority']=='human' for d in s.decisions)
    evidence=written['browser-playthrough.json']
    assert evidence['status']=='PLAY_COMPLETE' and len(evidence['steps'])==s.revision
    assert all(d['authority']=='math-deterministic' for d in s.decisions if d['polity']!=0)
    assert browser_campaign(page,s,tmp_path)['submitted']==0


def test_browser_plan_passes_only_when_policy_abstains(tmp_path,math_policy):
    from game_projects.space_captain.tools.mcel_space_captain_game_surface import browser_plan
    s=session(tmp_path,'focal-ai');_,institution,horizon=s.opponent_policy
    s.opponent_policy=(lambda view,economy:(None,{'reason':'no-safe-mission'}),institution,horizon)
    assert browser_plan(s)==dict(action='pass',index=None,question=None,value=None,reason='no-safe-mission')
    assert s.revision==0 and not s.records


def test_civopedia_standings_ties_missing_values_and_reserves():
    from game_projects.space_captain.mcel_space_captain_standings import standings, CORE, GOODS
    s=initial();s['routes']=[dict(i=0,j=3),dict(i=0,j=1)];s['metrics']={'production':42}
    for p in s['polities']:p.update(technology=2,legitimacy=4,unrest=3)
    for n in s['systems']:n.update(population=3,capacity=2,fleet=1,stock={g:10 for g in GOODS})
    s['systems'].append(dict(id=3,owner=0,kind='farm',population=1,capacity=1,fleet=0,stock={g:5 for g in GOODS}))
    s['polities'][0]['unrest']=1
    views=[Protocol(s).call('captain-view',state=s,polity=p) for p in range(3)]
    for v in views:v['navigation']=[]
    before=deepcopy(s);result=standings(s,views,7);assert s==before
    a,b,c=result['civilizations'];assert (a['overallRank'],b['overallRank'],c['overallRank'])==(1,2,2)
    assert a['values']['population']==4 and a['values']['colonies']==1 and a['values']['routes']==1
    assert a['values']['food']==15 and a['ranks']['unrest']==1 and b['ranks']['unrest']==2
    assert a['values']['reserve']==10 and result['core']==list(CORE) and result['worldMetrics']['production']==42
    del s['polities'][1]['technology'];result=standings(s,views,8)
    assert all(r['ranks']['technology'] is None and r['overallRank'] is None for r in result['civilizations'])
    assert result['civilizations'][0]['ranks']['population']==1


def test_civopedia_native_receipt_timeline_and_audit(tmp_path,math_policy):
    from game_projects.space_captain.mcel_space_captain_standings import campaign_audit
    s=session(tmp_path,'focal-ai');before=s.frames[0]['standings'];h=s.h
    assert s.snapshot()['frames'][0]['standings']==before and s.h==h
    command(s,'choose',0)
    final=s.frames[-1]['standings'];assert final['civilizations'][0]['values']['fuel']==13
    assert before['civilizations'][0]['values']['fuel']==12
    steps=[dict(revision=0,clock=0,reason='conditional-reactor-bootstrap-or-emergency-search',value={'kind':'travel'},beforeHash=h)]
    audit=campaign_audit(s.frames,s.decisions,s.focal,steps)
    assert audit['initial']==before and audit['final']==final and audit['clockCheckpoints']==[final]
    assert len(audit['receiptTimeline'])==len(s.records)+1 and audit['riskDecisions'][0]['beforeHash']==h
    assert audit['focalPolicyReasons']=={'conditional-reactor-bootstrap-or-emergency-search':1}
    assert audit['firstNegativeMeasuredReserve'] is None


def test_spaceopedia_strategic_depot_and_warning_evidence():
    from game_projects.space_captain.mcel_space_captain_standings import standings, GOODS, campaign_audit
    s=initial();s['routes']=[]
    for p in s['polities']:p.update(technology=0,legitimacy=65,unrest=15)
    for n in s['systems']:n.update(population=30,capacity=1,fleet=4,stock={g:10 for g in GOODS})
    def snap(frame,base=None):
        views=[Protocol(s).call('captain-view',state=s,polity=p) for p in range(3)]
        for v in views:v['navigation']=[]
        return standings(s,views,frame,base)
    start=snap(0);s['systems'][0]['stock']['energy']=0;s['systems'][0]['fleet']=0;s['systems'][0]['population']=25
    final=snap(1,start);d=final['civilizations'][0]['strategic']
    assert d['eligibleDepots']==0 and d['reserveStatus']=='no-policy-depot' and d['delta']['energy']==-10
    assert d['delta']['population']==-5 and d['delta']['fleet']==-4 and d['rankChange']==-2
    assert d['grossProduction'] is None and d['grossConsumption'] is None
    assert {'energy-empty','capital-energy-low','no-policy-depot','fleet-zero','population-decline'} <= {w['code'] for w in d['warnings']}
    a=campaign_audit([{'standings':start},{'standings':final}],[],0)
    assert a['strategicComparison'][0]['delta']['energy']==-10
    assert next(w for w in a['firstStrategicWarnings'] if w['code']=='energy-empty')['frame']==1
    s['systems'].append(dict(id=7,owner=0,kind='reactor',capacity=2,population=1,fleet=0,stock={g:0 for g in GOODS}))
    reactor=snap(2,start)['civilizations'][0]['strategic'];assert reactor['eligibleDepots']==1 and reactor['specializedCapacity']['energy']==2
    del s['systems'][3]['capacity'];unknown=snap(3,start)['civilizations'][0]['strategic'];assert unknown['eligibleDepots'] is None and unknown['specializedCapacity']['energy'] is None

