import json
import sys
import subprocess
from types import SimpleNamespace
from unittest.mock import patch
import pytest
from tools import nanojev_sc08_set1_honest_smoke as H


@pytest.fixture(autouse=True)
def stopping_api(monkeypatch):
    # Test policy without downloading or loading a model.
    class Criteria: pass
    monkeypatch.setitem(sys.modules,'transformers',SimpleNamespace(StoppingCriteria=Criteria,StoppingCriteriaList=list))


def reader_for(raw,stop=True,timeout=None):
    torch=pytest.importorskip('torch')
    class Tok:
        pad_token_id=0
        eos_token_id=2
        def apply_chat_template(self,messages,**kwargs):
            assert messages[0]['content']==H.PROMPT
            assert messages[1]['content']=='Ordered affix words: one two'
            assert kwargs['enable_thinking'] is False
            return 'chat'
        def __call__(self,*a,**kw):return {'input_ids':[10,11]}
        def decode(self,*a,**kw):return raw
    def generate(**kw):
        assert kw['temperature']==0.2 and kw['do_sample'] is True
        assert 'max_time' not in kw and kw['max_new_tokens']==H.PREDICT
        assert len(kw['stopping_criteria'])==1
        assert kw['input_ids'].tolist()==[[10,11]]
        assert torch.initial_seed()==42
        return torch.tensor([[10,11,12,2 if stop else 13]])
    return SimpleNamespace(torch=torch,tok=Tok(),a=SimpleNamespace(device='cpu'),stops=[2],model=SimpleNamespace(config=SimpleNamespace(max_position_embeddings=4096),generate=generate))


def test_native_request_preserves_experiment(tmp_path):
    model={'name':H.MODEL,'revision':H.REVISION}
    expected=H.calibration(None)
    assert H.request_reading(reader_for(json.dumps(expected)),model,['one','two'],tmp_path,None,42)==expected
    req=json.loads((tmp_path/'request.json').read_text())
    assert req['seed']==42 and req['revision']==H.REVISION
    assert json.loads((tmp_path/'response.json').read_text())['terminated']


@pytest.mark.parametrize('raw,stop,reason',[('not json',True,'INVALID_NATIVE_JSON'),('{}',False,'DID_NOT_TERMINATE'),('[]',True,'EXPECTED_JSON_OBJECT')])
def test_native_rejects_without_repair(tmp_path,raw,stop,reason):
    with pytest.raises(ValueError,match=reason):
        H.request_reading(reader_for(raw,stop),{'name':H.MODEL,'revision':H.REVISION},['one','two'],tmp_path,None,42)
    assert (tmp_path/'response.json').exists()


def test_timeout_records_partial_node_output(tmp_path):
    with patch.object(H.subprocess,'run',side_effect=subprocess.TimeoutExpired('node',10,output=b'partial',stderr=b'error')):
        with pytest.raises(RuntimeError,match='NODE_TIMEOUT.*partial.*error'):H.node({},tmp_path,'preflight',10)
    assert (tmp_path/'preflight.stdout.json').read_text()=='partial'
    assert (tmp_path/'preflight.stderr.log').read_text()=='error'


def test_default_no_wall_clock_limit():
    assert H.MAX_REQUEST_SECONDS is None


def test_optional_timeout_and_partial_output(tmp_path,monkeypatch):
    reader=reader_for('{}',False)
    def generate(**kw):
        ids=reader.torch.tensor([[10,11,12]])
        assert kw['stopping_criteria'][0](ids,None).item()
        return ids
    reader.model.generate=generate
    clock=iter([0,121,122,123])
    monkeypatch.setattr(H.time,'monotonic',lambda:next(clock))
    with pytest.raises(TimeoutError):
        H.request_reading(reader,{'name':H.MODEL,'revision':H.REVISION},['one','two'],tmp_path,120,42)
    assert json.loads((tmp_path/'response.json').read_text())['stopReason']=='TIME_LIMIT'


def test_cancel_keeps_partial_output(tmp_path):
    reader=reader_for('{}')
    def generate(**kw):
        kw['stopping_criteria'][0](reader.torch.tensor([[10,11,12]]),None)
        raise KeyboardInterrupt
    reader.model.generate=generate
    with pytest.raises(KeyboardInterrupt):
        H.request_reading(reader,{'name':H.MODEL,'revision':H.REVISION},['one','two'],tmp_path,None,42)
    r=json.loads((tmp_path/'response.json').read_text())
    assert r['stopReason']=='OPERATOR_CANCELLED' and r['token_ids']==[12]


def test_token_budget_is_not_success(tmp_path):
    reader=reader_for('{}',False)
    reader.model.generate=lambda **kw:reader.torch.tensor([[10,11]+[12]*H.PREDICT])
    with pytest.raises(ValueError,match='TOKEN_BUDGET'):
        H.request_reading(reader,{'name':H.MODEL,'revision':H.REVISION},['one','two'],tmp_path,None,42)


def test_default_continues_past_old_deadline(tmp_path,monkeypatch):
    reader=reader_for(json.dumps(H.calibration(None)))
    def generate(**kw):
        ids=reader.torch.tensor([[10,11,12]])
        assert not kw['stopping_criteria'][0](ids,None).item()
        progress=json.loads((tmp_path/'response.json').read_text())
        assert progress['stopReason']=='RUNNING' and progress['generatedTokens']==1
        return reader.torch.tensor([[10,11,12,2]])
    reader.model.generate=generate
    clock=iter([0,121,122,123])
    monkeypatch.setattr(H.time,'monotonic',lambda:next(clock))
    H.request_reading(reader,{'name':H.MODEL,'revision':H.REVISION},['one','two'],tmp_path,None,42)
    final=json.loads((tmp_path/'response.json').read_text())
    assert final['stopReason']=='NATURAL_TERMINATION' and final['seconds']>120
