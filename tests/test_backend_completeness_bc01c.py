import json, io
import pytest
from tools import backend_completeness as bc
from tools import backend_completeness_bc01c as c
from tools import backend_completeness_bc01c_probe as probe
from tools import backend_completeness_probe as base_probe


def test_approved_registry_exact_and_mapping():
    d=c.catalog(); rows=d['candidates']; assert d['approved_additions']==68
    assert len([x for x in rows if x['registration']=='APPROVED_CANDIDATE'])==68
    assert len({x['id'] for x in rows})==len(rows)==75
    assert {x['id'] for x in rows if x['qualification']=='IMPLEMENTED'}==set(c.SPECS)|set(c.EXTENDED)
    assert len({x['family'] for x in rows if x['registration']=='APPROVED_CANDIDATE'})==16
    assert all(x['managed_bakein']=='NOT_IMPLEMENTED' and x['licensing']=='REVIEW_REQUIRED' for x in rows)
    assert all(set(x['weakness_relevance']) <= {f'W{i:02}' for i in range(1,81)} and x['weakness_relevance'] for x in rows)
    assert {x for batch in c.BATCHES.values() for x in batch}==set(c.SPECS)

class DockerFixture:
    def __init__(self, failure=None, leak=False):
        self.resources={k:[] for k in ('container','network','volume')}; self.actions=[]; self.commands=[]; self.failure=failure; self.leak=leak
    def __call__(self,args,**kw):
        self.commands.append(args)
        if args[:2]==['image','inspect']:
            return '123456' if '{{.Size}}' in args else 'sha256:'+'a'*64
        if args[:2] in (['network','create'],['volume','create']):
            assert '--label' in args and 'mc.bc01c=' in args[args.index('--label')+1]
            if args[0]=='network': assert '--internal' in args
            self.resources[args[0]].append(args[-1]); return args[-1]
        if args[0]=='run':
            assert '--network' in args and '--pull' in args and '--memory' in args and '--cpus' in args
            assert not set(args)&{'--privileged','--publish','-p','--network=host','--pid=host','--cap-add'}
            assert '--label' in args and 'mc.bc01c=' in args[args.index('--label')+1]
            if args[1]=='-d':
                self.resources['container'].append(args[args.index('--name')+1]); return 'engine'
            if '-i' in args and 'python' in args and '-c' in args and kw.get('stdin'):
                action=args[-2]; self.actions.append(action)
                if action==self.failure: raise bc.Failed('PROBE_ASSERTION_FAILED')
                return 'BC01_PROBE_PASS'
            if 'psql' in args:
                sql=args[-1]; return '1' if sql=='SELECT 1' else self.nonce if sql=='SELECT v FROM bc_fixture' else ''
            if '--entrypoint' in args and '/bin/sh' in args or 'sh' in args: return 'BC01_PROBE_PASS'
            if '--entrypoint' in args and 'python' in args: return 'BC01_PROBE_PASS'
            raise AssertionError('unknown probe')
        if args[0] in ('restart','kill','start'): assert args[-1].startswith('mc-bc01c-'); return 'engine'
        if args[:2]==['ps','-aq'] or args[1:3]==['ls','-q']:
            assert args[-1].startswith('label=mc.bc01c=mc-bc01c-'); return '\n'.join(self.resources['container' if args[0]=='ps' else args[0]])
        if args[0]=='rm' or args[1]=='rm':
            kind='container' if args[0]=='rm' else args[0]; assert args[-1].startswith('mc-bc01c-')
            if not self.leak: self.resources[kind].remove(args[-1])
            return ''
        raise AssertionError(args[0])

@pytest.mark.parametrize('name',[x for x in c.SPECS if x!='postgresql']+list(c.EXTENDED))
def test_candidate_lifecycle(monkeypatch,name):
    fake=DockerFixture(); monkeypatch.setattr(bc,'docker',fake)
    r=c.run_candidate(name,False,lambda x:None,name in c.EXTENDED)
    assert r['status']=='PASS',r
    assert r['checks']['cleanup']['status']=='PASS' and not any(fake.resources.values())
    assert not r['promotion_authorized'] and not r['weakness_closure_authorized'] and r['managed_bakein']=='NOT_RUN'
    assert 'pull' not in [x[0] for x in fake.commands]
    if name in c.EXTENDED:
        assert fake.actions[:4]==['ready','append','read','deny']; assert any(x[0]=='kill' for x in fake.commands)
    if name=='dask': assert len([x for x in fake.commands if x[0]=='run' and '-d' in x])==2


def test_postgresql_independent_client(monkeypatch):
    fake=DockerFixture(); original=fake.__call__
    def adapter(args,**kw):
        if 'psql' in args and args[-1].startswith('CREATE TABLE'): fake.nonce=args[-1].split("'")[1]
        return original(args,**kw)
    monkeypatch.setattr(bc,'docker',adapter)
    r=c.run_candidate('postgresql',False,lambda x:None)
    assert r['status']=='PASS',r


def test_failed_probe_preserves_unknown_and_cleans(monkeypatch):
    fake=DockerFixture('write'); monkeypatch.setattr(bc,'docker',fake)
    r=c.run_candidate('qdrant',False,lambda x:None)
    assert r['status']=='FAIL' and r['checks']['write']['status']=='FAIL' and r['checks']['independent_read']['status']=='NOT_RUN'
    assert r['checks']['cleanup']['status']=='PASS'; assert r['score']['upper']<100


def test_cleanup_failure_is_not_pass(monkeypatch):
    fake=DockerFixture(leak=True); monkeypatch.setattr(bc,'docker',fake)
    r=c.run_candidate('qdrant',False,lambda x:None)
    assert r['status']=='FAIL' and r['checks']['cleanup']['status']=='FAIL'


def test_missing_image_no_resource_mutation(monkeypatch):
    def missing(*a,**k): raise bc.Blocked('IMAGE_NOT_LOCAL')
    monkeypatch.setattr(bc,'docker',missing)
    r=c.run_candidate('qdrant',False,lambda x:None)
    assert r['status']=='BLOCKED' and r['score']=={'passed':0,'total':7,'lower':0.0,'upper':100.0}


def test_coverage_retains_failure_and_success(tmp_path):
    for rid,status in [('20260101','FAIL'),('20260102','PASS')]:
        dest=tmp_path/'runtime/reports/backend-discovery/BC01'/rid/'report.json';dest.parent.mkdir(parents=True)
        dest.write_text(json.dumps({'schema':'mc.backend-completeness.bc01.v1','run_id':rid,'mode':'smoke','incumbents':[{'target':'testnet/a','finalists':[{'uuid':'u','name':'redis','kind':'service_database'}]}],'candidates':{'nats':{'status':status,'checks':{'cold_ready':{'status':status}}}}}))
    data=c.coverage(tmp_path); nats=next(x for x in data['candidates'] if x['id']=='nats'); kafka=next(x for x in data['candidates'] if x['id']=='kafka')
    assert len(nats['observations'])==2 and nats['local_pass_observed'] and nats['latest_observation']['status']=='PASS'
    assert not kafka['local_pass_observed'] and kafka['latest_observation'] is None
    assert len(data['incumbent_entries'])==1 and len(data['weaknesses'])==80
    assert all(x['closure']=='NOT_AUTHORIZED' for x in data['weaknesses']) and not data['promotion_authorized']


def test_http_expected_status_not_any_error(monkeypatch):
    import urllib.error
    def denied(*a,**kw): raise urllib.error.HTTPError('http://engine',403,'forbidden',{},io.BytesIO(b'denied'))
    monkeypatch.setattr(probe.urllib.request,'urlopen',denied)
    assert probe.http('engine',123,'/',expected=(401,403))==b'denied'
    with pytest.raises(AssertionError): probe.http('engine',123,'/')


def test_mqtt_packet_decode():
    data=bytes([0x20,2,0,0]); assert probe.mqtt_read(io.BytesIO(data))==(0x20,b'\x00\x00')
    with pytest.raises(AssertionError): probe.mqtt_read(io.BytesIO(bytes([0x20,3,0])))


def test_nats_probe_source_uses_prior_wire_clients():
    s=bc.PROBE.read_text().split("if __name__ == '__main__':")[0]+'\n'+c.SOURCE.read_text()
    compile(s,'probe','exec')
    assert s.count('class NATS:')==1 and s.count("if __name__=='__main__':")==1


def test_qdrant_read_demands_correct_nearest_neighbor(monkeypatch):
    monkeypatch.setattr(probe,'js',lambda *a,**kw:{'result':[{'id':1,'payload':{'v':'expected'}}]})
    probe.web_work('qdrant','engine','pw','read','expected')
    with pytest.raises(AssertionError): probe.web_work('qdrant','engine','pw','read','wrong')


def test_sanitized_exception_only():
    assert c.safe_reason(RuntimeError('private-secret'))=='RuntimeError'
    assert c.safe_reason(bc.Failed('PROBE_ASSERTION_FAILED'))=='PROBE_ASSERTION_FAILED'

@pytest.mark.parametrize('name,memory,pids', [('typesense','1024m','256'),('clickhouse','2048m','1024'),('browserless','1536m','256')])
def test_bc01c1_bounded_resource_profiles(monkeypatch,name,memory,pids):
    fake=DockerFixture(); monkeypatch.setattr(bc,'docker',fake)
    r=c.run_candidate(name,False,lambda x:None)
    cmd=next(a for a in fake.commands if a[:2]==['run','-d'])
    assert cmd[cmd.index('--memory')+1]==memory
    assert cmd[cmd.index('--pids-limit')+1]==pids
    assert cmd[cmd.index('--cpus')+1]=='1'
    assert r['resource_limits']['memory']==memory and r['resource_limits']['pids']==int(pids)
    assert r['qualification_revision']=='BC01C1'
    if name=='typesense': assert '--thread-pool-size=4' in cmd and '--num-collections-parallel-load=1' in cmd
    if name=='browserless': assert cmd[cmd.index('--shm-size')+1]=='512m'


def test_bc01c1_browserless_direct_json_contract(monkeypatch):
    calls=[]
    def http(host,port,path,method,data,headers,expected):
        calls.append((path,expected)); assert path.startswith('/chromium/function?token=')
        assert 'return result;' in data and 'JSON.stringify(result)' not in data
        assert 'page.setContent' in data and 'page.evaluate' in data
        return b'{"v":"fixture","n":42}' if expected==(200,) else b'denied'
    monkeypatch.setattr(probe,'http',http)
    for action in ('ready','write','read','deny'): probe.web_work('browserless','engine','pw',action,'fixture')
    assert calls[-1]==('/chromium/function?token=wrongpw',(401,403))
    with pytest.raises(AssertionError): probe.web_work('browserless','engine','pw','read','wrong')


def test_bc01c1_http_status_and_secret_sanitization(monkeypatch):
    import urllib.error
    def error(*a,**kw): raise urllib.error.HTTPError('http://engine',503,'secret',{},io.BytesIO(b'private-body'))
    monkeypatch.setattr(probe.urllib.request,'urlopen',error)
    with pytest.raises(probe.HTTPStatusMismatch) as e: probe.http('engine',123,'/')
    assert e.value.status==503 and 'private-body' not in str(e.value)
    class P: returncode=1; stdout='BC01_PROBE_FAIL HTTP_STATUS_503'; stderr='secret'
    monkeypatch.setattr(bc.subprocess,'run',lambda *a,**kw:P())
    with pytest.raises(bc.Failed,match='^PROBE_HTTP_STATUS_503$'): bc.docker(['run','-i','python','-c','probe'])
    assert c.safe_reason(bc.Failed('PROBE_HTTP_STATUS_503'))=='PROBE_HTTP_STATUS_503'
    assert c.safe_reason(bc.Failed('PROBE_HTTP_STATUS_503 secret'))=='Failed'


def test_bc01c1_diagnostics_before_cleanup(monkeypatch):
    fake=DockerFixture('ready')
    def adapter(args,**kw):
        if args[0]=='inspect':
            assert args[-1] in fake.resources['container']
            return json.dumps({'Status':'exited','ExitCode':137,'OOMKilled':True,'Error':'secret'})
        if args[0]=='logs':
            assert args[-1] in fake.resources['container'] and kw['include_stderr']
            return 'Cannot create thread: resource temporarily unavailable; private-token'
        return fake(args,**kw)
    ticks=iter(range(0,10000,101)); monkeypatch.setattr(c.time,'monotonic',lambda:next(ticks)); monkeypatch.setattr(bc,'docker',adapter)
    r=c.run_candidate('clickhouse',False,lambda x:None)
    assert r['status']=='FAIL' and r['checks']['write']['status']=='NOT_RUN'
    assert r['diagnostics']=={'state':'exited','exit_code':137,'oom_killed':True,'log_signals':['THREAD_RESOURCE_LIMIT']}
    assert 'private-token' not in json.dumps(r) and 'secret' not in json.dumps(r)
    assert r['checks']['cleanup']['status']=='PASS' and not any(fake.resources.values())
