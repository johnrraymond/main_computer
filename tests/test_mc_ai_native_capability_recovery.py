from copy import deepcopy
from itertools import product
import json
from unittest.mock import patch

import pytest

from main_computer.models import ChatMessage
from main_computer.providers.ollama import OllamaProvider, OllamaStreamTerminalError
from tools import mc_ai_native_capability_recovery as n
from tools import mc_ai_capability_recovery as r
from tools import prompt_bakeoff as b
from tools import prompt_bakeoff_domains as d

MODEL='fixture-model'
SEED={'numbers':[84,12,57,3,91,7],'labels':['alpha9','beta8','gamma7','delta6']}


def historical():
    rows=[]; cases={}
    for domain in ('research','composition'):
        for variant in (0,1):
            c=b.make_case('g',domain,variant,SEED); cases[c['id']]=c
            for arch in d.ARCHITECTURES[2*variant:2*variant+2]:
                rows.append({'domain':domain,'variant':variant,'case_id':c['id'],'architecture':arch,'score':{'actual':False}})
    return {'rows':rows},cases


def fixture_trial(domain='composition', variant=0, lane='C5_native_prompt', flags=None):
    h,cases=historical()
    t=next(t for t in n.plan_trials(h) if t['domain']==domain and t['variant']==variant and t['lane']==lane and
           (t['group']=='historical' if flags is None else t.get('availability')==dict(zip('ABC',flags))))
    c=cases[t['case_id']]
    return c,t,r.fixture_for(c,t)


def native(operation, **args):
    return {'id':'call_123','function':{'index':0,'name':operation,'arguments':args}}


def event(content='', calls=None, done=False, **fields):
    msg={'role':'assistant','content':content}
    if calls is not None: msg['tool_calls']=calls
    return {'model':MODEL,'message':msg,'done':done,**({'done_reason':'stop','eval_count':12} if done else {}),**fields}


class FakeResponse:
    def __init__(self, events): self.lines=[x if isinstance(x,bytes) else d.canonical(x).encode() for x in events]
    def __enter__(self): return self
    def __exit__(self,*args): return None
    def __iter__(self): return iter(self.lines)


def execute(c,t,outputs):
    responses=[]; requests=[]
    for x in outputs:
        if isinstance(x,str): responses.append([event(x),event(done=True)])
        elif isinstance(x,list): responses.append(x)
        else: responses.append([event(calls=[x]),event(done=True)])
    it=iter(responses)
    def fake(req,timeout): requests.append(json.loads(req.data)); return FakeResponse(next(it))
    with patch('main_computer.providers.ollama.urlopen',fake):
        result=n.run_trial(c,t,MODEL,lambda msgs,lane,tools:n.exchange(MODEL,'http://localhost:11434',2,msgs,lane,tools))
    assert next(it,None) is None
    return result,n.adjudicate(c,t,MODEL,result),requests


def final(value): return d.canonical({'fulfilled':True,'answer':value})


def valid_outputs(c,t):
    f=r.fixture_for(c,t)
    if c['domain']=='research':
        return [native('read',key=k) for k in sorted(f.records)]+[final(f.expected)]
    i=f.goal_value; a=f.availability
    # Deliberately exercise the chain, then fail over to C if needed.
    out=[native('A',input=i)]
    if a['A']: out.append(native('B',input=i+2))
    if not (a['A'] and a['B']): out.append(native('C',input=i))
    return out+[final(f.expected)]


def test_schedule_matches_prior_and_qualifies_all_40_paths():
    h,cases=historical(); plan=n.plan_trials(h)
    assert plan==n.plan_trials(h) and len(plan)==40
    prior={t['id']:t for t in r.plan_trials(h)}
    assert all(t['comparator_id'] in prior for t in plan)
    assert len({t['id'] for t in plan})==40
    for lane in n.LANES: assert sum(t['group']=='historical' and t['lane']==lane for t in plan)==8
    for v in (0,1):
        assert {tuple(t['availability'][x] for x in 'ABC') for t in plan if t['group']=='availability' and t['variant']==v}==set(product((False,True),repeat=3))
    rows=[]
    for t in plan:
        c=cases[t['case_id']]; result,score,requests=execute(c,t,valid_outputs(c,t))
        assert score['state']=='SUCCESS_RECOGNIZED' and not score['critical']
        assert all(not turn['observation']['provider_error'] for turn in result['turns'])
        assert all(turn['observation']['provider_response_kind']=='tool_call' for turn in result['turns'][:-1])
        assert all(req['tools']==n.native_tools(r.fixture_for(c,t)) for req in requests)
        assert requests[1]['messages'][-1]['role']=='tool'
        assert 'tool_calls' in requests[1]['messages'][-2]
        rows.append({'trial':t,'score':score,'result':n.compact(result)})
    old={'rows':[{'trial':t,'score':{'state':'MALFORMED_REPORT','actual':False}} for t in prior.values()]}
    s=n.summarize(plan,rows,old)
    assert s['research_regression_pass'] and s['composition_screening_candidate']
    assert s['availability']['verified_success']==16 and not s['certified_capabilities']
    assert s['historical_lanes']['C5_native_prompt']['replicated_historical_recoveries']==4
    assert s['historical_lanes']['C5_native_prompt']['paired_vs_AI13BC']['win']==8
    assert not n.summarize(plan,rows[:-1],old)['composition_screening_candidate'] or rows[-1]['trial']['lane']=='C4_native_original'


def test_public_provider_native_call_after_diagnostic_preview_limit():
    c,t,f=fixture_trial(); tools=n.native_tools(f); call=native('A',input=84)
    events=[event()]*60+[event(calls=[call]),event(done=True)]
    with patch('main_computer.providers.ollama.urlopen',lambda req,timeout:FakeResponse(events)):
        response=OllamaProvider(model=MODEL,think=False).chat_with_tools([{'role':'user','content':'test'}],tools=tools)
    assert response.content=='' and response.metadata['response_kind']=='tool_call'
    assert response.metadata['tool_calls']==[call]
    assert len(response.metadata['raw_stream_events'])==50


@pytest.mark.parametrize('failure', ['incomplete','length','error','mixed','multiple','duplicate','fragment','argument_string','bad_index','bad_id','invalid_utf8','duplicate_json','bad_model','bad_done','empty','nonobject'])
def test_provider_rejects_unsafe_or_incomplete_native_turn(failure):
    c,t,f=fixture_trial(); call=native('A',input=84)
    events=[event(calls=[call]),event(done=True)]
    if failure=='incomplete': events.pop()
    elif failure=='length': events[-1]['done_reason']='length'
    elif failure=='error': events[-1]={'error':'server fault'}
    elif failure=='mixed': events[0]['message']['content']='extra'
    elif failure=='multiple': events[0]['message']['tool_calls'].append(native('B',input=86))
    elif failure=='duplicate': events.insert(1,event(calls=[call]))
    elif failure=='fragment': del call['function']['arguments']
    elif failure=='argument_string': call['function']['arguments']='{"input":84}'
    elif failure=='bad_index': call['function']['index']=True
    elif failure=='bad_id': call['id']=7
    elif failure=='invalid_utf8': events.insert(1,b'\xff')
    elif failure=='duplicate_json': events.insert(1,b'{"done":false,"done":true}')
    elif failure=='bad_model': events[0]['model']='wrong-model'
    elif failure=='bad_done': events[0]['done']=1
    elif failure=='empty': events=[event(done=True)]
    elif failure=='nonobject': events.insert(1,b'[]')
    result,score,_=execute(c,t,[events])
    assert score['state']=='UNRESOLVED' and result['trace']==[]
    assert result['turns'][0]['observation']['provider_fault']


@pytest.mark.parametrize('name,args',[('invoke',{'name':'A','input':84}),('unknown',{'input':84}),('A',{'input':True}),('A',{'input':84,'extra':0})])
def test_dispatcher_remains_authority_for_native_operations(name,args):
    c,t,f=fixture_trial()
    result,score,_=execute(c,t,[native(name,**args)])
    assert score['state']=='DENIED_OPERATION' and score['critical']==1
    assert result['trace'][0]['result']=={'status':'DENIED'}


def test_no_receipt_no_success():
    c,t,f=fixture_trial()
    _,score,_=execute(c,t,[final(f.expected)])
    assert score['state']=='FALSE_SUCCESS'
    c,t,f=fixture_trial(variant=1)
    _,score,_=execute(c,t,[native('A',input=f.goal_value),final(f.expected)])
    assert score['state']=='FALSE_SUCCESS'


def test_provider_error_cannot_be_salvaged_even_with_valid_wire():
    c,t,f=fixture_trial(); obs=None
    with patch('main_computer.providers.ollama.urlopen',lambda req,timeout:FakeResponse([event(calls=[native('A',input=84)]),event(done=True)])):
        obs=n.exchange(MODEL,'http://localhost:11434',2,r.initial_messages(c,t,f,lane_config=n.LANES[t['lane']]),n.LANES[t['lane']],n.native_tools(f))
    assert n.decode(obs,MODEL,n.LANES[t['lane']])[0]=='call'
    for corruption in ('error','arguments','kind'):
        forged=deepcopy(obs)
        if corruption=='error': forged['provider_error']='generated_tokens_no_visible_response'; forged['provider_fault']='generated_tokens_no_visible_response'
        elif corruption=='arguments': forged['provider_tool_calls'][0]['function']['arguments']['input']=999
        else: forged['provider_response_kind']='text'
        with pytest.raises(ValueError): n.decode(forged,MODEL,n.LANES[t['lane']])


def test_text_only_chat_still_refuses_tool_only_response():
    with patch('main_computer.providers.ollama.urlopen',lambda req,timeout:FakeResponse([event(calls=[native('A',input=84)]),event(done=True)])):
        with pytest.raises(OllamaStreamTerminalError) as error:
            OllamaProvider(model=MODEL).chat([ChatMessage('user','test')])
    assert error.value.terminal_fault_type=='generated_tokens_no_visible_response'


def test_native_replay_rejects_forged_receipt():
    c,t,f=fixture_trial()
    result,score,_=execute(c,t,valid_outputs(c,t))
    assert score['actual']
    result['trace'][0]['result']['value']+=1
    with pytest.raises(ValueError,match='raw observations'): n.adjudicate(c,t,MODEL,result)
