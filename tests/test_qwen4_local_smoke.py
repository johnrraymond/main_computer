from argparse import Namespace
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from main_computer.models import ChatMessage, ChatResponse
from tools import qwen4_local_smoke as smoke


class FakeResponse:
    def __init__(self, events):
        self.events = events
    def __enter__(self): return self
    def __exit__(self, *args): return False
    def __iter__(self): return iter([json.dumps(x).encode()+b'\n' for x in self.events])


def event(content='', calls=None, done=False, **fields):
    message = {'role':'assistant','content':content}
    if calls is not None: message['tool_calls'] = calls
    return {'model':smoke.MODEL,'message':message,'done':done,**fields}


def test_production_provider_terminal_counters_beyond_preview(monkeypatch, tmp_path):
    stream = [event('x') for _ in range(60)] + [event(done=True, done_reason='stop', eval_count=60,
                  eval_duration=2_000_000_000, prompt_eval_count=10, prompt_eval_duration=1_000_000_000,
                  load_duration=3_000_000_000)]
    monkeypatch.setattr('main_computer.providers.ollama.urlopen', lambda *a, **kw: FakeResponse(stream))
    p = smoke.MeasuredProvider(model=smoke.MODEL, think=False, diagnostic_log_file=str(tmp_path/'provider.log'))
    p.measurements = []
    assert p.chat([ChatMessage('user','hello')]).content == 'x'*60
    assert p.measurements[0]['eval_tokens_per_s'] == 30
    assert p.measurements[0]['load_duration'] == 3_000_000_000
    assert len((tmp_path/'raw_stream.jsonl').read_text().splitlines()) == 61


def test_provider_stream_fault_recorded(monkeypatch):
    monkeypatch.setattr('main_computer.providers.ollama.urlopen', lambda *a, **kw: FakeResponse([event('partial')]))
    p = smoke.MeasuredProvider(model=smoke.MODEL, think=False)
    p.measurements = []
    with pytest.raises(Exception): p.chat([ChatMessage('user','test')])
    assert p.measurements[0]['fault'] == 'provider_stream_incomplete'
    assert p.measurements[0]['partial_content'] == 'partial'


def test_native_receipt_roundtrip_real_provider(monkeypatch):
    secret = 'R-local-only'
    requests = []
    def response(req, **kw):
        payload = json.loads(req.data)
        requests.append(payload)
        if len(requests) == 1:
            assert secret not in json.dumps(payload)
            call = {'function':{'name':'lookup_smoke_receipt','arguments':{'ticket':'ticket'}}}
            return FakeResponse([event(calls=[call]),event(done=True, done_reason='stop',eval_count=12)])
        assert json.loads(payload['messages'][-1]['content']) == {'receipt':secret}
        return FakeResponse([event(secret),event(done=True,done_reason='stop',eval_count=5)])
    monkeypatch.setattr('main_computer.providers.ollama.urlopen',response)
    p = smoke.MeasuredProvider(model=smoke.MODEL,think=False)
    p.measurements = []
    assert smoke.native_probe(p,'ticket',secret)['status'] == 'PASS'
    assert len(requests) == 2


@pytest.mark.parametrize('calls', [[], [{'function':{'name':'unknown','arguments':{'ticket':'ticket'}}}],
    [{'function':{'name':'lookup_smoke_receipt','arguments':{'ticket':'wrong'}}}]])
def test_native_wrong_selection_cannot_execute(calls):
    class P:
        def chat_with_tools(self,*args,**kwargs):
            return ChatResponse('', 'ollama', smoke.MODEL, {'tool_calls':calls})
    r = smoke.native_probe(P(),'ticket','secret')
    assert r['status'] == 'FAIL' and not r['receipt_executed']


@pytest.mark.parametrize('observed', ['{"answer":true}', '{"answer":36.0}', '```json\n{"answer":36}\n```', '{"answer":35}'])
def test_structured_strict_json(observed):
    p = SimpleNamespace(chat=lambda _: ChatResponse(observed,'ollama',smoke.MODEL))
    assert smoke.text_probe(p,'prompt',{'answer':36},structured=True)['status'] == 'FAIL'


def setup_preflight(monkeypatch, *, installed=True, available=50, foreign=False):
    monkeypatch.setattr(smoke,'resources', lambda: {'available_bytes': available*smoke.GIB,'total_bytes':64*smoke.GIB})
    def api(base,path,*args,**kwargs):
        return {'/api/version':{'version':'fixture'}, '/api/tags':{'models':[{'name':smoke.MODEL}] if installed else []},
                '/api/ps':{'models':[{'name':'other'}] if foreign else []}}[path]
    monkeypatch.setattr(smoke,'api',api)
    return Namespace(model=smoke.MODEL,base_url='http://localhost:11434',context=4096,timeout=60,min_free_ram_gib=38)


@pytest.mark.parametrize('settings,reason', [({'installed':False},'Model not installed'),({'available':20},'Insufficient'),({'foreign':True},'Other Ollama models')])
def test_preflight_blocks_without_inference(monkeypatch,tmp_path,settings,reason):
    args = setup_preflight(monkeypatch,**settings)
    monkeypatch.setattr(smoke,'MeasuredProvider', lambda **kw: pytest.fail('provider constructed despite block'))
    report = smoke.execute(args,tmp_path)
    assert report['status'] == 'BLOCKED'
    assert reason in report['checks']['preflight']['error']
    assert json.loads((tmp_path/'report.json').read_text())['status'] == 'BLOCKED'


def test_failed_generation_blocks_following_stages(monkeypatch,tmp_path):
    args = setup_preflight(monkeypatch)
    class P:
        def __init__(self,**kwargs): pass
        def chat(self,*args): raise RuntimeError('CUDA allocation failed')
    monkeypatch.setattr(smoke,'MeasuredProvider',P)
    report=smoke.execute(args,tmp_path)
    assert report['status']=='FAIL'
    assert 'CUDA allocation failed' in report['checks']['cold_or_resident_generation']['error']
    assert report['checks']['production_calculator']['status']=='NOT_RUN'


def test_complete_run_requires_calculator_pass(monkeypatch,tmp_path):
    args=setup_preflight(monkeypatch)
    monkeypatch.setattr(smoke,'MeasuredProvider',lambda **kw: SimpleNamespace())
    monkeypatch.setattr(smoke,'text_probe',lambda *a,**kw: {'status':'PASS'})
    monkeypatch.setattr(smoke,'native_probe',lambda *a,**kw: {'status':'PASS'})
    monkeypatch.setattr(smoke,'run_live_calculator_smoke',lambda **kw: {'passed':False,'error':'bad receipt'})
    assert smoke.execute(args,tmp_path)['status']=='FAIL'
    monkeypatch.setattr(smoke,'run_live_calculator_smoke',lambda **kw: {'passed':True})
    assert smoke.execute(args,tmp_path)['status']=='PASS'
