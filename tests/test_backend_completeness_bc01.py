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


def test_safe_http_diagnostics():
    class SEHDeploymentError(Exception): pass
    class RFCError(Exception): pass
    assert bc.safe_error(SEHDeploymentError('Coolify returned HTTP 401 for GET /api/v1/services'))['http_status']==401
    assert bc.safe_error(RFCError('EMAIL_RFC_COOLIFY_HTTP_403'))['http_status']==403
    assert 'private-secret' not in json.dumps(bc.safe_error(RuntimeError('private-secret')))


def test_registered_default_and_explicit_local(monkeypatch,tmp_path):
    monkeypatch.setattr(bc,'ROOT',tmp_path)
    calls=[]
    monkeypatch.setattr(bc,'registered_targets',lambda root,rid,network:[('mainnet','coolify-a'),('test','coolify-a')])
    def inv(root,network,host,rid):
        calls.append((network,host)); return {'target':network+'/'+host,'status':'PASS','finalists':[]}
    monkeypatch.setattr(bc,'registered_inventory',inv)
    monkeypatch.setattr(bc,'coolify_inventory',lambda label: {'target':label,'status':'PASS','finalists':[]})
    assert bc.main(['inventory'])==0
    assert calls==[('mainnet','coolify-a'),('test','coolify-a')]
    assert bc.main(['inventory','--target','local'])==0
    assert len(calls)==2
    assert bc.main(['inventory','--host','coolify-missing'])==1


def test_registry_failure_does_not_fallback(monkeypatch,tmp_path):
    monkeypatch.setattr(bc,'ROOT',tmp_path)
    def blocked(*a): raise RuntimeError('private-secret')
    monkeypatch.setattr(bc,'registered_targets',blocked)
    monkeypatch.setattr(bc,'coolify_inventory',lambda *a: pytest.fail('unsafe fallback'))
    assert bc.main(['inventory'])==1
    reports=list(tmp_path.rglob('report.json'))
    assert len(reports)==1 and 'private-secret' not in reports[0].read_text()


def test_nats_connect_wire_credentials(monkeypatch):
    import io
    class Socket:
        def __init__(self): self.sent=[]; self.incoming=io.BytesIO(b'INFO {"auth_required":true}\r\nPONG\r\n')
        def settimeout(self, seconds): pass
        def makefile(self, mode): return self.incoming
        def sendall(self, data): self.sent.append(data)
        def close(self): pass
    sock=Socket()
    monkeypatch.setattr(probe.socket, 'create_connection', lambda *a: sock)
    c=probe.NATS('engine', 'test-secret')
    try:
        connect, ping, _=sock.sent[0].split(b'\r\n')
        assert ping==b'PING'
        fields=json.loads(connect.removeprefix(b'CONNECT '))
        assert fields['user']=='bc' and fields['pass']=='test-secret'
        assert 'password' not in fields and fields['tls_required'] is False
    finally: c.close()


@pytest.mark.parametrize('stdout,expected',[('BC01_PROBE_FAIL AUTH_REJECTED','PROBE_AUTH_REJECTED'),('BC01_PROBE_FAIL private-secret','docker run exit 1')])
def test_probe_diagnostics_allowlist(monkeypatch, stdout, expected):
    import subprocess
    monkeypatch.setattr(bc.subprocess,'run',lambda *a,**k:subprocess.CompletedProcess([],1,stdout,'private-secret'))
    with pytest.raises(bc.Failed) as exc:
        bc.docker(['run','-i','python','-c','probe'],stdin='private-secret')
    assert str(exc.value)==expected
