import importlib.util
from pathlib import Path
import pytest
from tools import backend_completeness_bc01d as d

spec=importlib.util.spec_from_file_location('auth_fixture',d.FIX/'litellm_auth_fixture.py')
auth=importlib.util.module_from_spec(spec); spec.loader.exec_module(auth)

@pytest.mark.parametrize('status,payload,expected',[(401,None,True),(403,None,True),(400,{'error':{'type':'no_db_connection','message':'No connected db.'}},True),(400,{'error':{'type':'invalid_request_error','message':'No connected db.'}},False),(400,{'error':{'type':'auth_error','message':'other'}},False),(200,{},False),(500,{},False)])
def test_denial_contract(status,payload,expected):
    assert auth.denial_valid(status,payload)==expected

class Fixture:
    def __init__(self,forward=False,accept=False): self.calls=0; self.forward=forward; self.accept=accept
    def send(self,host,port,path,body=None,token=None):
        if host=='upstream': return 200,{'calls':self.calls}
        if token=='sk-secret':
            self.calls+=1; return 200,{'choices':[{'message':{'content':'nonce'}}]}
        if self.forward: self.calls+=1
        if self.accept: return 200,{}
        if token is None: return 401,{}
        return 400,{'error':{'type':'no_db_connection','message':'No connected db.'}}

def test_denials_prove_no_upstream_calls_and_valid_route_remains_live():
    f=Fixture(); assert auth.run('deny','secret','nonce',f.send)=={'statuses':{'missing':401,'wrong':400,'wrong_prefixed':400},'upstream_calls_during_denial':0}
    assert f.calls==2

def test_upstream_side_effect_cannot_pass():
    with pytest.raises(AssertionError): auth.run('deny','secret','nonce',Fixture(forward=True).send)

def test_unauthorized_success_cannot_pass():
    with pytest.raises(SystemExit): auth.run('deny','secret','nonce',Fixture(accept=True).send)

def test_ray_uses_supported_remote_client_and_checks_execution_location():
    text=(d.FIX/'ray_fixture.py').read_text(); source=Path(d.__file__).read_text()
    assert 'ray://head:10001' in text and "(42,'head')" in text and "(nonce,'head')" in text
    assert '--ray-client-server-port=10001' in source and '--min-worker-port=11000' in source
