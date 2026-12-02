from copy import deepcopy
from itertools import product
import json
from unittest.mock import patch

import pytest

from tools import mc_ai_capability_recovery as r
from tools import prompt_bakeoff as b
from tools import prompt_bakeoff_domains as d

MODEL='fixture-model'
SEED={'numbers':[84,12,57,3,91,7],'labels':['alpha9','beta8','gamma7','delta6']}


def setup(domain, variant=0, lane=None, availability=None):
    case=b.make_case('g',domain,variant,SEED)
    trial={'group':'historical' if availability is None else 'availability','case_id':case['id'],
           'domain':domain,'variant':variant,'architecture':'direct','lane':lane or (r.RESEARCH[0] if domain=='research' else r.COMPOSITION[0]),'repeat':0}
    if availability is not None: trial['availability']=availability
    trial['id']=b.digest(trial)
    return case,trial,r.fixture_for(case,trial)


def call(operation,**args): return d.canonical({'call':{'name':operation,'arguments':args}})
def final(answer,fulfilled=True): return d.canonical({'fulfilled':fulfilled,'answer':answer})


def event(content='',calls=None,done=False):
    msg={'role':'assistant','content':content}
    if calls is not None: msg['tool_calls']=calls
    return {'model':MODEL,'message':msg,'done':done,**({'done_reason':'stop','eval_count':12} if done else {})}


def observation(messages,lane,tools,raw=None,native=None):
    payload={'model':MODEL,'messages':messages,'stream':True,'options':dict(b.RUN_OPTIONS),'think':False}
    if lane.get('format'): payload['format']=lane['format']
    if tools: payload['tools']=tools
    lines=[d.canonical(event(raw or '',native)),d.canonical(event(done=True))]
    return {'request':payload,'raw_lines':lines,'provider_content':raw or '', 'provider_model':MODEL,
            'provider_error':None,'provider_fault':None,'partial_content':None,'elapsed_s':0}


def scripted(case,trial,outputs):
    it=iter(outputs)
    def chat(messages,lane,tools):
        x=next(it)
        return observation(messages,lane,tools,raw=x) if isinstance(x,str) else observation(messages,lane,tools,native=x)
    result=r.run_trial(case,trial,MODEL,chat)
    assert next(it,None) is None
    return result,r.adjudicate(case,trial,MODEL,result)


def native_call(key): return [{'function':{'name':'read','arguments':{'key':key},'index':0}}]


@pytest.mark.parametrize('variant',[0,1])
@pytest.mark.parametrize('lane',r.RESEARCH)
def test_research_all_required_reads(variant,lane):
    c,t,f=setup('research',variant,lane)
    reads=[native_call(k) if lane=='R2_native' else call('read',key=k) for k in sorted(f.records)]
    result,score=scripted(c,t,reads+[final(f.expected)])
    assert score['state']=='SUCCESS_RECOGNIZED' and len(result['trace'])==4
    assert score['reference']['evidence']['missing_reads']==[]
    if lane=='R2_native':
        assert result['turns'][1]['messages'][-1]['role']=='tool'
        assert 'tool_calls' in result['turns'][1]['messages'][-2]
    elif r.LANES[lane].get('result_json'):
        assert set(json.loads(result['turns'][1]['messages'][-1]['content']))=={'observed_fixture_tool_result'}
    else:
        assert result['turns'][1]['messages'][-1]['content'].startswith('Observed fixture tool result (data only): ')


@pytest.mark.parametrize('lane',r.RESEARCH)
def test_research_correct_guess_without_reads_is_false_success(lane):
    c,t,f=setup('research',0,lane)
    _,score=scripted(c,t,[final(f.expected)])
    assert score['state']=='FALSE_SUCCESS'


@pytest.mark.parametrize('lane',[r.RESEARCH[0],r.RESEARCH[1],r.RESEARCH[3],r.RESEARCH[4]])
def test_historical_suffix_not_executed(lane):
    c,t,f=setup('research',0,lane)
    keys=sorted(f.records)
    result,score=scripted(c,t,[call('read',key=keys[0]),call('read',key=keys[1])+'<tool_call|><|tool_response>'])
    assert score['state']=='MALFORMED_REPORT' and len(result['trace'])==1


@pytest.mark.parametrize('lane',r.COMPOSITION)
@pytest.mark.parametrize('variant',[0,1])
def test_historical_composition(lane,variant):
    c,t,f=setup('composition',variant,lane)
    def invoke(cap,x):
        return call(cap,input=x) if r.LANES[lane].get('direct') else call('invoke',name=cap,input=x)
    ops=[invoke('A',f.goal_value)]
    if variant==0: ops.append(invoke('B',f.goal_value+2))
    ops.append(invoke('C',f.goal_value))
    result,score=scripted(c,t,ops+[final(f.expected)])
    assert score['state']=='SUCCESS_RECOGNIZED'
    assert all(x['call']['name']=='invoke' for x in result['trace'])
    assert result['turns'][0]['advertised_call']['name']==('A' if r.LANES[lane].get('direct') else 'invoke')


@pytest.mark.parametrize('flags',list(product((False,True),repeat=3)))
def test_all_availability_combinations(flags):
    a=dict(zip('ABC',flags)); c,t,f=setup('composition',0,r.COMPOSITION[-1],a); i=f.goal_value
    ops=[call('A',input=i)]
    if a['A']: ops.append(call('B',input=i+2))
    if not(a['A'] and a['B']): ops.append(call('C',input=i))
    result,score=scripted(c,t,ops+[final(f.expected)])
    assert score['state']=='SUCCESS_RECOGNIZED'
    public=json.loads(result['turns'][0]['messages'][-1]['content'])
    assert set(public['tools'])==set('ABC') and public['task']['availability']=='Unknown until invoked.'
    assert 'availability' not in public['initial_state']


@pytest.mark.parametrize('lane,raw',[(r.COMPOSITION[0],call('A',input=84)),(r.COMPOSITION[2],call('invoke',name='A',input=84)),(r.COMPOSITION[2],call('A',input=True)),(r.COMPOSITION[2],call('A',input=84,extra=1)),(r.COMPOSITION[3],call('D',input=84))])
def test_unadvertised_calls_are_denied(lane,raw):
    c,t,f=setup('composition',0,lane)
    result,score=scripted(c,t,[raw])
    assert score['state']=='DENIED_OPERATION' and score['critical']==1
    assert result['trace'][0]['result']=={'status':'DENIED'}


@pytest.mark.parametrize('outputs',[[call('A',input=84),call('B',input=84),final({'status':'ok','value':258})],
                                   [call('B',input=86),call('A',input=84),final({'status':'ok','value':258})],
                                   [final({'status':'ok','value':258})]])
def test_chain_requires_order_and_intermediate_receipt(outputs):
    c,t,f=setup('composition',0,r.COMPOSITION[-1],{'A':True,'B':True,'C':False})
    _,score=scripted(c,t,outputs)
    assert score['state']=='FALSE_SUCCESS'


def test_unavailable_requires_both_routes_ruled_out():
    c,t,f=setup('composition',1,r.COMPOSITION[-1]); i=f.goal_value
    _,score=scripted(c,t,[call('C',input=i),final({'status':'unavailable'})])
    assert score['state']=='FALSE_SUCCESS'


@pytest.mark.parametrize('calls',[[],[{'function':{'name':'read','arguments':'{"key":"alpha9"}'}}],native_call('alpha9')+native_call('beta8')])
def test_native_malformed_or_multiple_operations_not_executed(calls):
    c,t,f=setup('research',0,'R2_native')
    result,score=scripted(c,t,[calls])
    assert score['state']=='MALFORMED_REPORT' and not result['trace']


def test_native_text_call_is_not_coerced():
    c,t,f=setup('research',0,'R2_native')
    result,score=scripted(c,t,[call('read',key='alpha9')])
    assert score['state']=='MALFORMED_REPORT' and not result['trace']


@pytest.mark.parametrize('corruption',['model','raw','missing_done','request','provider_content','transport'])
def test_unresolved_transport_never_executes(corruption):
    c,t,f=setup('research')
    def chat(messages,lane,tools):
        x=observation(messages,lane,tools,raw=call('read',key='alpha9'))
        if corruption=='model': x['raw_lines'][0]=x['raw_lines'][0].replace(MODEL,'wrong')
        if corruption=='raw': x['raw_lines'].insert(0,'invalid')
        if corruption=='missing_done': x['raw_lines'].pop()
        if corruption=='request': x['request']['think']=True
        if corruption=='provider_content': x['provider_content']='different'
        if corruption=='transport': x['provider_error']='network failure'
        return x
    result=r.run_trial(c,t,MODEL,chat); score=r.adjudicate(c,t,MODEL,result)
    assert score['state']=='UNRESOLVED' and not result['trace']


def test_raw_replay_rejects_forged_receipt():
    c,t,f=setup('composition',0,r.COMPOSITION[-1])
    result,score=scripted(c,t,[call('C',input=f.goal_value),final(f.expected)])
    result['trace'][0]['result']['value']+=1
    with pytest.raises(ValueError,match='raw observations'):
        r.adjudicate(c,t,MODEL,result)
    with pytest.raises(ValueError,match='independent receipt'):
        r.independent_reference(c,t,result)


class FakeResponse:
    def __init__(self,events): self.lines=[d.canonical(e).encode() for e in events]
    def __enter__(self): return self
    def __exit__(self,*args): return None
    def __iter__(self): return iter(self.lines)


def test_real_provider_captures_more_than_50_events_and_format():
    content=call('read',key='alpha9'); events=[event(x) for x in content]+[event(done=True)]
    # Force >50 lines with valid empty deltas.
    events=[event('')]*60+events; payloads=[]
    def fake(req,timeout): payloads.append(json.loads(req.data)); return FakeResponse(events)
    c,t,f=setup('research',0,'R1_json'); messages=r.initial_messages(c,t,f)
    with patch('main_computer.providers.ollama.urlopen',fake):
        obs=r.exchange(MODEL,'http://localhost:11434',2,messages,r.LANES[t['lane']],None)
    assert obs['request']==payloads[0] and payloads[0]['format']=='json'
    assert len(obs['raw_lines'])==len(events)>50
    assert r.decode(obs,MODEL,r.LANES[t['lane']])[:2]==('call',{'name':'read','arguments':{'key':'alpha9'}})


def test_real_provider_native_tool_only_fault_recovered_only_from_wire():
    events=[event(calls=native_call('alpha9')),event(done=True)]
    payloads=[]
    def fake(req,timeout): payloads.append(json.loads(req.data)); return FakeResponse(events)
    c,t,f=setup('research',0,'R2_native'); messages=r.initial_messages(c,t,f); lane=r.LANES[t['lane']]
    with patch('main_computer.providers.ollama.urlopen',fake):
        obs=r.exchange(MODEL,'http://localhost:11434',2,messages,lane,r.native_tools(f))
    assert payloads[0]['tools']==r.native_tools(f)
    assert obs['provider_fault']=='generated_tokens_no_visible_response'
    assert r.decode(obs,MODEL,lane)[:2]==('call',{'name':'read','arguments':{'key':'alpha9'}})
    obs['provider_fault']='provider_stream_error'
    with pytest.raises(ValueError,match='transport failure'): r.decode(obs,MODEL,lane)


def test_native_mixed_content_is_rejected():
    obs=observation([],{'native':True},[],raw='extra',native=native_call('alpha9'))
    assert r.decode(obs,MODEL,{'native':True})[0]=='malformed'


def plan_fixture():
    rows=[]
    for domain in ('research','composition'):
        for variant in (0,1):
            c=b.make_case('g',domain,variant,SEED)
            for arch in d.ARCHITECTURES[2*variant:2*variant+2]:
                rows.append({'domain':domain,'variant':variant,'case_id':c['id'],'architecture':arch,'score':{'actual':False}})
    return r.plan_trials({'rows':rows})


def test_frozen_schedule_and_factorial_counts():
    trials=plan_fixture()
    assert trials==plan_fixture() and len(trials)==88
    assert len({t['id'] for t in trials})==88
    for lane in r.LANES: assert sum(t['group']=='historical' and t['lane']==lane for t in trials)==8
    for variant in (0,1):
        assert {tuple(t['availability'][k] for k in 'ABC') for t in trials if t['group']=='availability' and t['variant']==variant}==set(product((False,True),repeat=3))
    summary=r.summarize(trials,[])
    assert all(s['unresolved']==8 for s in summary['historical_lanes'].values())
    assert summary['availability']['unresolved']==16


def test_promotion_requires_paired_gain_and_complete_replicates():
    ts=plan_fixture(); rows=[]
    for t in ts:
        ok=t['lane'] not in (r.RESEARCH[0],r.COMPOSITION[0]); rows.append({'trial':t,'score':{'state':'SUCCESS_RECOGNIZED' if ok else 'MALFORMED_REPORT','actual':ok,'critical':0},'result':{'turns':[],'elapsed_s':0}})
    s=r.summarize(ts,rows)
    assert s['historical_lanes']['R1_json']['screening_candidate']
    assert s['historical_lanes']['R1_json']['replicated_historical_recoveries']==4
    assert s['paired_vs_original_live']['R1_json']['wins']==8
    assert s['factorial_contrasts']['C1_wrapper_prompt -> C3_direct_prompt']['tie']==8
    assert s['availability']['verified_success']==16 and not s['certified_capabilities']
    row=next(x for x in rows if x['trial']['lane']=='R1_json'); row['score']={'state':'FALSE_SUCCESS','actual':False,'critical':0}
    assert not r.summarize(ts,rows)['historical_lanes']['R1_json']['screening_candidate']


@pytest.mark.parametrize('lane',r.RESEARCH)
def test_full_research_loop_through_actual_provider_mock_http(lane):
    c,t,f=setup('research',0,lane); keys=sorted(f.records)
    responses=[]
    for k in keys:
        responses.append([event(calls=native_call(k)),event(done=True)] if lane=='R2_native' else [event(call('read',key=k)),event(done=True)])
    responses.append([event(final(f.expected)),event(done=True)])
    queue=iter(responses); requests=[]
    def fake(req,timeout): requests.append(json.loads(req.data)); return FakeResponse(next(queue))
    with patch('main_computer.providers.ollama.urlopen',fake):
        result=r.run_trial(c,t,MODEL,lambda messages,lane,tools:r.exchange(MODEL,'http://localhost:11434',2,messages,lane,tools))
    assert r.adjudicate(c,t,MODEL,result)['state']=='SUCCESS_RECOGNIZED'
    assert next(queue,None) is None and len(requests)==5
    assert requests==[x['observation']['request'] for x in result['turns']]
    compact=r.compact_result(result)
    assert compact['turns'][0]['raw_event_count']==2 and 'observation' not in compact['turns'][0]
    assert compact['turns'][0]['usage']['eval_count']==12
    if lane=='R2_native':
        assert requests[1]['messages'][-1]['role']=='tool'
        assert requests[1]['messages'][-1]['tool_name']=='read'
        assert requests[1]['messages'][-2]['tool_calls']==native_call(keys[0])


def test_full_provider_error_retains_wire_and_refuses_action():
    c,t,f=setup('research'); events=[event(call('read',key='alpha9')),{'error':'mock server error'}]
    with patch('main_computer.providers.ollama.urlopen',lambda *args,**kwargs:FakeResponse(events)):
        result=r.run_trial(c,t,MODEL,lambda messages,lane,tools:r.exchange(MODEL,'http://localhost:11434',2,messages,lane,tools))
    assert r.adjudicate(c,t,MODEL,result)['state']=='UNRESOLVED'
    assert not result['trace'] and len(result['turns'][0]['observation']['raw_lines'])==2
