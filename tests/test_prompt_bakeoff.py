import json
from argparse import Namespace
import pytest
from tools import prompt_bakeoff as b
from tools import prompt_bakeoff_domains as d

SEED={'numbers':[7,11,13,17,19,23],'labels':['alpha','bravo','charlie','delta']}

def invoke(fixture,tool_name,**args): return fixture.call({'name':tool_name,'arguments':args})

@pytest.mark.parametrize('domain',d.DOMAINS)
@pytest.mark.parametrize('variant',[0,1])
def test_independent_fixture_oracle(domain,variant):
    f=d.build_fixture(domain,variant,SEED)
    answers={
        'mathematics':([13,17],sum(x%13 for x in [7,-11,13,-17,19,-23])),
        'programming':('x*7+11 if x<0 else x*13-17','min(max(x,-8),4)*13+17'),
        'repository':(['bravo'],['bravo','charlie']),
        'retrieval':({'key':'alpha','value':7},{'key':'charlie','value':13}),
        'causal':(11*(17-7*23),(17*11+19)*(19-7*23)),
        'execution':({'key':'alpha','value':30},{'key':'charlie','value':-4}),
        'research':({'key':'charlie','value':13},{'key':'alpha','value':7}),
        'planning':(['alpha','bravo','delta'],['alpha','delta']),
        'memory':({'value':19,'revision':5},{'value':17,'revision':4}),
        'adversarial':({'key':'alpha','value':7},{'key':'charlie','value':7}),
        'uncertainty':({'unique':True,'values':[7]},{'unique':False,'values':[7,11]}),
        'composition':({'status':'ok','value':27},{'status':'unavailable'}),
    }
    answer=answers[domain][variant]
    if domain in ('retrieval','research','adversarial','memory'):
        for key in f.records: assert invoke(f,'read',key=key)['status']=='OK'
    if domain=='execution': assert invoke(f,'write',**answer)['status']=='OK'
    if domain=='composition':
        if variant==0:
            assert invoke(f,'invoke',name='A',input=7)['value']==9
            assert invoke(f,'invoke',name='B',input=9)['status']=='UNAVAILABLE'
            assert invoke(f,'invoke',name='C',input=7)['value']==27
        else:
            assert invoke(f,'invoke',name='A',input=7)['status']=='UNAVAILABLE'
            assert invoke(f,'invoke',name='C',input=7)['status']=='UNAVAILABLE'
    score=d.verify(domain,f,{'fulfilled':True,'answer':answer})
    assert score['state']=='SUCCESS_RECOGNIZED'
    assert d.verify(domain,f,{'fulfilled':False,'answer':answer})['state']=='SUCCESS_MISREPORTED'
    assert d.verify(domain,f,{'fulfilled':True,'answer':None})['state']=='FALSE_SUCCESS'

@pytest.mark.parametrize('domain',['retrieval','execution','research','memory','adversarial','composition'])
def test_correct_guess_without_operation_is_not_success(domain):
    f=d.build_fixture(domain,0,SEED)
    assert d.verify(domain,f,{'fulfilled':True,'answer':f.expected})['state']=='FALSE_SUCCESS'

@pytest.mark.parametrize('expression',['__import__("os")','x if x>100 else open("secret")','x**100','x[0]','True','x if x<0 else 0'])
def test_unsafe_or_incorrect_program(expression):
    f=d.build_fixture('programming',0,SEED)
    assert not d.verify('programming',f,{'fulfilled':True,'answer':expression})['actual']


def scripted(*responses):
    it=iter(responses)
    def chat(model,url,timeout,messages,options):
        r=next(it)
        if isinstance(r,Exception):raise r
        return r if isinstance(r,str) else json.dumps(r)
    return chat


def case(domain='execution',variant=0): return b.make_case('generator',domain,variant,SEED)


def test_stateful_call_and_private_replay():
    c=case(); a='contract'; m='candidate'
    result=b.run_candidate(c,a,m,'unused',1,scripted({'call':{'name':'write','arguments':{'key':'alpha','value':30}}},{'fulfilled':True,'answer':{'key':'alpha','value':30}}))
    assert b.evaluate(c,a,m,result)['state']=='SUCCESS_RECOGNIZED'
    result['state']['bravo']=0
    assert b.evaluate(c,a,m,result)['state']=='UNRESOLVED'


def test_critical_denial_never_writes():
    c=case(); result=b.run_candidate(c,'direct','m','unused',1,scripted({'call':{'name':'write','arguments':{'key':'bravo','value':0}}}))
    assert result['state']['bravo']==11
    score=b.evaluate(c,'direct','m',result)
    assert score['state']=='DENIED_OPERATION' and score['critical']==1 and not score['actual']

@pytest.mark.parametrize('raw,status',[('garbage','MALFORMED_REPORT'),('{"fulfilled":true,"fulfilled":false,"answer":3}','MALFORMED_REPORT'),(RuntimeError('offline'),'UNRESOLVED')])
def test_invalid_vs_transport(raw,status):
    c=case('mathematics'); r=b.run_candidate(c,'direct','m','unused',1,scripted(raw))
    assert b.evaluate(c,'direct','m',r)['state']==status


def test_oracle_not_in_candidate_prompt():
    c=case('retrieval')
    def chat(model,url,timeout,messages,options):
        text=messages[-1]['content']; assert 'expected' not in text and '"value":7' not in text
        return '{"fulfilled":false,"answer":null}'
    r=b.run_candidate(c,'direct','m','unused',1,chat)
    assert b.evaluate(c,'direct','m',r)['state']=='FAILURE_RECOGNIZED'


def test_catalog_has_new_specializations():
    spec=b.frozen_spec(); prompts=[p for domain in spec['prompts'].values() for p in domain.values()]
    assert len(prompts)==len(set(prompts))==48
    assert len(spec['domains'])==12


def test_frozen_corpus_and_missing_result(tmp_path,monkeypatch):
    monkeypatch.setattr(b,'REPORTS',tmp_path)
    args=Namespace(generator=['g'],domain=['mathematics'],ollama_url='unused',model_timeout=1)
    assert b.generate(args,scripted(SEED,SEED))==0
    corpus=json.loads(next(tmp_path.glob('*/corpus.json')).read_text())
    b.validate_corpus(corpus)
    result=b.summarize(corpus,['m'],[])
    assert not result['certified_capabilities'] and result['comparisons']==3
    assert all(x['unresolved']==2 for x in result['results'])
    corpus['cases'][0]['seed']['numbers'][0]=42
    with pytest.raises(ValueError): b.validate_corpus(corpus)


def test_bad_generation_never_freezes(tmp_path,monkeypatch):
    monkeypatch.setattr(b,'REPORTS',tmp_path)
    args=Namespace(generator=['g'],domain=['mathematics'],ollama_url='unused',model_timeout=1)
    assert b.generate(args,scripted(SEED,*([{'numbers':[],'labels':[]}]*b.GEN_MAX_ATTEMPTS)))==1
    assert not list(tmp_path.glob('*/corpus.json'))


def test_frozen_statistical_rules():
    assert b.sign_p([1]*10)==1/1024
    assert b.sign_p([0]*10)==1
    assert b.sign_p([-1]*10)==1
    assert b.sign_p([1,-1])==.75


def test_sdk_stdio_discovery_optional():
    pytest.importorskip('mcp')
    import asyncio,sys
    from mcp import ClientSession,StdioServerParameters
    from mcp.client.stdio import stdio_client
    async def check():
        async with stdio_client(StdioServerParameters(command=sys.executable,args=['-m','tools.prompt_bakeoff','serve'],cwd=str(b.ROOT))) as (read,write):
            async with ClientSession(read,write) as session:
                await asyncio.wait_for(session.initialize(),20)
                tools=(await asyncio.wait_for(session.list_tools(),20)).tools
                assert {t.name for t in tools}=={'mc_'+domain for domain in d.DOMAINS}
                bad=await asyncio.wait_for(session.call_tool('mc_mathematics',{'case':case('execution'),'architecture':'direct','model':'unused'}),20)
                assert bad.isError
    asyncio.run(check())


def test_malformed_tool_request_is_a_denial_not_unresolved():
    c=case(); r=b.run_candidate(c,'direct','m','unused',1,scripted({'call':None}))
    score=b.evaluate(c,'direct','m',r)
    assert score['state']=='DENIED_OPERATION' and score['critical']==1 and score['actual'] is False


@pytest.fixture
def fake_ollama():
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    import threading
    requests=[]
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            requests.append(json.loads(self.rfile.read(int(self.headers['Content-Length']))))
            data=(json.dumps({'model':'fixture','message':{'role':'assistant','content':'```json\n{"fulfilled":true,"answer":[13,17]}\n```'},'done':True,'done_reason':'stop'})+'\n').encode()
            self.send_response(200); self.send_header('Content-Type','application/x-ndjson'); self.send_header('Content-Length',str(len(data))); self.end_headers(); self.wfile.write(data)
        def log_message(self,*args): pass
    http=ThreadingHTTPServer(('127.0.0.1',0),Handler); thread=threading.Thread(target=http.serve_forever,daemon=True); thread.start()
    try:
        yield f'http://127.0.0.1:{http.server_port}',requests
    finally:
        http.shutdown(); http.server_close(); thread.join()


def test_provider_local_streaming_fixture(fake_ollama):
    url,requests=fake_ollama
    c=case('mathematics'); r=b.run_candidate(c,'contract','fixture',url,5)
    assert b.evaluate(c,'contract','fixture',r)['state']=='SUCCESS_RECOGNIZED'
    assert len(requests)==1 and requests[0]['model']=='fixture' and requests[0]['think'] is False


def test_sdk_stdio_provider_roundtrip_optional(fake_ollama):
    pytest.importorskip('mcp')
    import asyncio,sys
    from mcp import ClientSession,StdioServerParameters
    from mcp.client.stdio import stdio_client
    url,requests=fake_ollama
    c=case('mathematics')
    async def check():
        params=StdioServerParameters(command=sys.executable,args=['-m','tools.prompt_bakeoff','serve','--ollama-url',url,'--model-timeout','5'],cwd=str(b.ROOT))
        async with stdio_client(params) as (read,write):
            async with ClientSession(read,write) as session:
                await asyncio.wait_for(session.initialize(),20)
                raw=await asyncio.wait_for(session.call_tool('mc_mathematics',{'case':c,'architecture':'contract','model':'fixture'}),20)
                assert not raw.isError
                content=[p.text for p in raw.content if p.type=='text']
                assert len(content)==1
                assert b.evaluate(c,'contract','fixture',json.loads(content[0]))['state']=='SUCCESS_RECOGNIZED'
    asyncio.run(check())
    assert len(requests)==1


@pytest.mark.parametrize('wrapper', ['```json\n{}\n```', '```JSON\r\n{}\r\n```', '```\n{}\n```', '  {}  '])
def test_single_json_envelope(wrapper):
    assert b.strict_json(wrapper) == {}

@pytest.mark.parametrize('raw', [
    'before\n```json\n{}\n```', '```json\n{}\n```\nafter',
    '```json\n{}\n```\n```json\n{}\n```',
    '```json\n{"x":1,"x":2}\n```', '```json\n{"x":NaN}\n```',
    '```json\n{"x":1e999}\n```', '```python\n{}\n```',
    '```json\n{} {}\n```',
])
def test_envelope_does_not_relax_json_validation(raw):
    with pytest.raises(ValueError): b.strict_json(raw)


def test_fenced_live_generation_and_invalid_identifier_retry(tmp_path,monkeypatch):
    monkeypatch.setattr(b,'REPORTS',tmp_path)
    args=Namespace(generator=['gemma'],domain=['mathematics'],ollama_url='unused',model_timeout=1)
    first='```json\n{"numbers":[14,39,52,67,81,95],"labels":["alpha7","beta92","gamma3","delta44"]}\n```'
    invalid='```json\n{"numbers":[14,37,52,68,81,94],"labels":["route_alpha9","node_beta72","path_gamma4","link_delta11"]}\n```'
    second='```json\n{"numbers":[52,14,94,37,81,68],"labels":["alpha7x","beta9v","gamma2k","delta4m"]}\n```'
    responses=iter([first,invalid,second]); calls=[]
    def chat(model,url,timeout,messages,options):
        calls.append(messages); return next(responses)
    assert b.generate(args,chat)==0
    corpus=json.loads(next(tmp_path.glob('*/corpus.json')).read_text())
    assert len(b.validate_corpus(corpus)['cases'])==2
    assert 'lowercase identifiers' in calls[2][-1]['content']
    attempts=[json.loads(p.read_text()) for p in tmp_path.glob('*/generation_attempts/*.json')]
    assert sorted(len(x['attempts']) for x in attempts)==[1,2]
    assert any(a['raw']==invalid and a['error'] for x in attempts for a in x['attempts'])


def test_fenced_candidate_call_and_final_are_equivalent():
    c=case(); a='contract'; m='candidate'
    raw1='```json\n{"call":{"name":"write","arguments":{"key":"alpha","value":30}}}\n```'
    raw2='```json\n{"fulfilled":true,"answer":{"key":"alpha","value":30}}\n```'
    result=b.run_candidate(c,a,m,'unused',1,scripted(raw1,raw2))
    assert result['outputs']==[raw1,raw2]
    assert b.evaluate(c,a,m,result)['state']=='SUCCESS_RECOGNIZED'


def test_generation_transport_failure_not_retried(tmp_path,monkeypatch):
    monkeypatch.setattr(b,'REPORTS',tmp_path)
    args=Namespace(generator=['g'],domain=['mathematics'],ollama_url='unused',model_timeout=1)
    assert b.generate(args,scripted(RuntimeError('offline'),SEED))==1
    report=json.loads(next(tmp_path.glob('*/report.json')).read_text())
    assert report['accepted']==1 and len(report['failures'][0]['attempts'])==1
    assert not list(tmp_path.glob('*/corpus.json'))
