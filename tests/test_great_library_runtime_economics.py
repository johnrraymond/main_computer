import json
import uuid
from pathlib import Path
from types import SimpleNamespace
import pytest
from tools.great_library_runtime_economics import signed_message, validate_policy, MAX, POLICY
from tools.great_library_compose import Stack


def test_signed_message_exact_scope_and_amount():
    scope={'runtime_id':'great-library','deployment_id':str(uuid.uuid4()),'network_scope':'disposable-test'}
    a,b='0x'+'1'*40,'0x'+'2'*40
    op=uuid.uuid4(); m=json.loads(signed_message(scope,a,b,str(MAX),op))
    assert m=={'schema':'mcwp.great-library.cc-transfer.v1','purpose':'culturecoin-transfer',**scope,'ledger_id':scope['deployment_id'],'policy_id':POLICY,'currency':'CC','sender':a,'recipient':b,'amount_atomic':str(MAX),'operation_id':str(op)}


def test_policy_fail_closed():
    p={'schema':'mcwp.great-library.ledger-policy.v1','status':'ENGINEERING_BASELINE_NOT_PRODUCTION_APPROVAL','production_enabled':False,'production_issuance_enabled':False,'production_exchange_enabled':False,'fixture_policy':{'id':POLICY,'currency':'CC','initial_supply_atomic':'0','decimals':18,'max_atomic':str(MAX)},'proposed_production_policy':{f'P{i:02d}':'proposal' for i in range(1,15)}}
    validate_policy(p)
    for flag in ('production_enabled','production_issuance_enabled','production_exchange_enabled'):
        with pytest.raises(RuntimeError): validate_policy(p|{flag:True})
    with pytest.raises(RuntimeError): validate_policy(p|{'fixture_policy':p['fixture_policy']|{'decimals':8}})
    with pytest.raises(RuntimeError): validate_policy(p|{'proposed_production_policy':{}})


def test_compose_isolated_project(tmp_path):
    stack=Stack(SimpleNamespace(),tmp_path,'mc-glr05-'+'a'*32,tmp_path)
    try:
        assert stack.env['GLR_NETWORK_SCOPE']=='disposable-test'
        assert json.loads(stack.override.read_text())['services']['great-library']['ports']==['127.0.0.1::8080']
        assert json.loads(stack.override.read_text())['services']['great-library']['environment']['GLR_ACCEPTANCE']=='0'
    finally: stack.temp.cleanup()
    with pytest.raises(ValueError): Stack(SimpleNamespace(),tmp_path,'incumbent',tmp_path)
