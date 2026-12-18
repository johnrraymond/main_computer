from copy import deepcopy
from datetime import datetime, timezone
import json
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from main_computer.chat_execution_contract import ChatContractError, normalize_chat_request, preview_chat_offer
from main_computer.model_execution_contract import ModelContractError, request_contract, market_supports
from main_computer.worker_market_contract import normalize_worker_market_profile, StableHubWorkerSessionError
from tools.stable_hub_lab import stateful_chat as lab


def test_stage_a_and_future_gates(tmp_path):
    a = lab.qualify('A', root=tmp_path)
    assert a['ok'] and len(a['events']) == 12
    assert all(e['status']=='PASS' for e in a['events'])
    assert not a['native_inference_executed'] and not a['production_chat_enabled']
    assert a['baseline'][1]['request_bytes'] > a['baseline'][0]['request_bytes']
    assert json.loads(open(a['report_path'], encoding='utf-8').read()) == a
    for stage in ('B','all'):
        r=lab.qualify(stage,root=tmp_path)
        assert not r['ok'] and r['stages']['B']=='NOT_RUN'


@pytest.mark.parametrize('key,value',[('retention_seconds',True),('retention_seconds',0),
    ('contract_version',2),('available_until','2030-01-01T00:00:00'),
    ('available_until','2030-01-01T00:00:00-05:00'),('available_context_capacity',16385),
    ('runtime_qualification_id',''),('retention_policy','unqualified-policy')])
def test_offer_validation(key,value):
    raw,_=lab.fixture_inputs(); offer=deepcopy(raw[2]);offer['chat_qos'][key]=value
    with pytest.raises(StableHubWorkerSessionError):normalize_worker_market_profile(offer,chat_preview=True)


def test_preview_never_enables_legacy_dispatch():
    raw,req=lab.fixture_inputs(); o=normalize_worker_market_profile(raw[2],chat_preview=True)
    assert preview_chat_offer(o,req,now=datetime(2030,1,1,tzinfo=timezone.utc))
    with pytest.raises(StableHubWorkerSessionError):normalize_worker_market_profile(o)
    for work in ({'model':'fixture-model','operation':'chat'}, {'model':'fixture-model','capabilities':['chat']},
                 {'model':'fixture-model','operation':'chat.completions','capabilities':['chat.completions','chat']}):
        with pytest.raises(ModelContractError):request_contract(work)
        assert not market_supports(o,work)
    assert request_contract({'model':'fixture-model','input':{'kind':'chat'}})[1]=='chat.completions'


def test_fenced_action_shapes():
    _,start=lab.fixture_inputs()
    assert normalize_chat_request(start)==start
    identity={'chat_id':'chat-1','lineage_id':'line-1','expected_revision':1,
              'expected_history_digest':'sha256:'+'a'*64,'lease_id':'lease-1','lease_generation':1}
    cont={'contract_version':1,'action':'continue','request_id':'fixture-r2',**identity,
          'messages':[{'role':'user','content':'What was the number?'}],'max_output_tokens':128}
    assert normalize_chat_request(cont)==cont
    release={k:v for k,v in cont.items() if k not in ('messages','max_output_tokens')};release['action']='release'
    assert normalize_chat_request(release)==release
    recover={**start,**identity,'action':'recover','recovery_quote_id':'quote-1'}
    assert normalize_chat_request(recover)==recover
    for bad in ({**cont,'expected_revision':True},{**cont,'lease_generation':0},
                {**cont,'expected_history_digest':'abc'}, {**cont,'messages':[{'role':'system','content':'changed'}]},
                {**cont,'model':'other'}, {**start,'max_output_tokens':4096}):
        with pytest.raises(ChatContractError):normalize_chat_request(bad)


def test_interactive_host_uses_shared_campaign_and_authority(tmp_path,monkeypatch):
    from tools.byzantine_agent_smoke import Host
    qualify=lab.qualify
    monkeypatch.setattr(lab,'qualify',lambda stage:qualify(stage,root=tmp_path/'chat'))
    host=Host(tmp_path/'host')
    try:
        with urlopen(host.url,timeout=5) as res:
            page=res.read();assert b'id="ba-chat-open"' in page and b'id="ba-chat-page"' in page
        def request(token,stage):
            return Request(host.url+'api/stateful-chat',data=json.dumps({'action':'qualify','stage':stage}).encode(),
                headers={'Content-Type':'application/json','Origin':host.url.rstrip('/'),'X-BA-Token':token})
        with pytest.raises(HTTPError) as exc:urlopen(request('wrong','A'),timeout=5)
        assert exc.value.code==403
        with pytest.raises(HTTPError) as exc:urlopen(request(host.token,'B'),timeout=5)
        assert exc.value.code==400
        with urlopen(request(host.token,'A'),timeout=5) as res:
            report=json.load(res);assert report['ok'] and report['stage']=='A'
    finally:host.close()
