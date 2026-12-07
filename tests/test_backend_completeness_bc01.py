import json
from pathlib import Path
import pytest
from tools import backend_completeness as bc
from tools import backend_completeness_probe as probe

class Client:
    def __init__(self, blocked=False): self.calls=[]; self.blocked=blocked
    def request(self,method,path):
        self.calls.append((method,path)); assert method=='GET'
        if path.endswith('/services'): return [{'uuid':'s1','name':'stack','secret':'never-save'}]
        if path.endswith('/s1/applications'): return [{'id':3,'name':'child','environment':'never-save'}]
        if path.endswith('/s1/databases'): return []
        if path.endswith('/applications'): return [{'uuid':'a1','name':'app','token':'never-save'}]
        if path.endswith('/databases'):
            if self.blocked: raise RuntimeError('never-save')
            return [{'uuid':'d1','name':'db'}]
        if path.endswith('/resources'): return [{'uuid':'s1'},{'uuid':'a1'},{'uuid':'d1'},{'uuid':'extra'}]
        raise AssertionError(path)


def test_finalist_inventory_no_secret_no_mutation():
    client=Client(); result=bc.inventory(client,'local')
    assert result['status']=='PASS'
    assert {r['uuid'] for r in result['finalists']}=={'s1','a1','d1','extra','s1-applications-3'}
    assert all(r['admission']=='INCUMBENT_FINALIST' and r['certification']=='NOT_RUN' for r in result['finalists'])
    assert 'never-save' not in json.dumps(result)


def test_partial_inventory_is_not_pass():
    result=bc.inventory(Client(True),'local')
    assert result['status']=='INCOMPLETE'
    assert 'never-save' not in json.dumps(result)


def test_missing_image_is_blocked(monkeypatch):
    def fake(*a,**k): raise bc.Failed('not found')
    monkeypatch.setattr(bc,'docker',fake)
    result=bc.smoke('nats',False,lambda x:None)
    assert result['status']=='BLOCKED' and result['score']['lower']==0 and result['score']['upper']==100
    assert not result['promotion_authorized']


@pytest.mark.parametrize('candidate',list(bc.CANDIDATES))
def test_smoke_protocol_and_cleanup(monkeypatch,candidate):
    commands=[]; actions=[]; resources={k:[] for k in ('container','network','volume')}
    def fake(args,**kwargs):
        commands.append(args)
        if args[:2]==['image','inspect']: return 'sha256:'+'1'*64
        if args[:2] in (['network','create'],['volume','create']): resources[args[0]].append(args[-1]); return args[-1]
        if args[0]=='run':
            assert '--network' in args and '--pull' in args and '--privileged' not in args and '-p' not in args and '--publish' not in args
            if '-d' in args: resources['container'].append(args[args.index('--name')+1]); return 'engine'
            actions.append(args[-2]); assert kwargs['stdin']; return 'BC01_PROBE_PASS'
        if args[0]=='restart': return 'engine'
        if args[:2]==['ps','-aq']: return '\n'.join(resources['container'])
        if args[1:3]==['ls','-q']: return '\n'.join(resources[args[0]])
        if args[0]=='rm': resources['container'].remove(args[-1]); return ''
        if args[1]=='rm': resources[args[0]].remove(args[-1]); return ''
        raise AssertionError(args)
    monkeypatch.setattr(bc,'docker',fake)
    r=bc.smoke(candidate,False,lambda x:None)
    assert r['status']=='PASS',r
    assert actions==['ready','append','read','deny','ready','read']
    assert not any(resources.values())
    assert all(x['status']=='PASS' for x in r['checks'].values())
    assert not r['promotion_authorized']


def test_catalog_retains_80_weaknesses_and_untested_candidates():
    data=json.loads(bc.CATALOG.read_text())
    assert [x['id'] for x in data['weaknesses']]==[f'W{i:02}' for i in range(1,81)]
    assert any(x['name']=='Temporal' and x['status']=='NOT_RUN' for x in data['families']['durable_execution'])


def test_resp_decoder():
    import io
    c=probe.RESP.__new__(probe.RESP); c.file=io.BytesIO(b'*2\r\n$3\r\nabc\r\n:2\r\n')
    assert c.read()==['abc',2]
