from pathlib import Path
import hashlib
import socket
import pytest
from tools.python3_to_bend2.production_lowering import lower_production,limits
from tools.python3_to_bend2.relay_lowering import lower_relay
from tools.python3_to_bend2.seh_bound_docker import disposable_identity
from tools.python3_to_bend2.seh_production_docker import RESOURCE_ARGS
ROOT=Path(__file__).resolve().parents[1]
SOURCES=tuple((ROOT/p).read_text(encoding='utf-8') for p in ('main_computer/seh/relay.py','main_computer/slh/authenticator.py','main_computer/seh/stream_writer.py'))


def test_isolated_production_generation():
    baseline=lower_relay(*SOURCES)
    code=lower_production(*SOURCES)
    assert code==lower_production(*SOURCES)
    assert baseline==lower_relay(*SOURCES)
    assert 'TCP.listen("127.0.0.1",18081)' in baseline
    assert 'TCP.listen("0.0.0.0",8080)' in code
    assert 'def LabWire.large_size(' in code and 'op <> 127 <> 0 <> 0 <> 0 <> 0 <> 0' in code
    assert 'U32.is_le(n,2105344)' in code
    assert code.count('Nat.is_le(List.length(&2,U32,bytes),1048576n)')==2
    assert 'PyJSON.decode_bounded(h, text, Nat.is_le(String.length(text), 2105344n))' in code
    assert 'case 0n:\n      LabBound.serve(4096n,listener,key,state,slots)' in code
    assert 'Nat.is_lt(List.length(&2,RelayStream,items),16n)' in code
    assert RESOURCE_ARGS==('--memory','1g','--memory-swap','1g','--cpus','2')
    assert limits(SOURCES[0])['MAX_CLIENTS']==64


@pytest.mark.parametrize('case,limit',[('benchmark',0),('extended_frame',0),('max_frame',1048576),('fragmentation',0),('pending_capacity',16),('stream_capacity',64),('lab_isolation',0)])
def test_real_reference_production(case,limit):
    pytest.importorskip('websockets'); pytest.importorskip('cryptography')
    ns={}; directory=ROOT/'tools/python3_to_bend2'
    for p in ('seh_bound_probe.py','seh_relay_probe.py','seh_production_probe.py'):
        exec((directory/p).read_text(),ns)
    with socket.socket() as s: s.bind(('127.0.0.1',0)); port=s.getsockname()[1]
    private,public=disposable_identity()
    with ns['reference'](port,public):
        result=ns['production_probe'](port,private,case,limit)
    assert result


def test_production_docker_reports_failures_and_keeps_scope(tmp_path):
    import json, subprocess
    from tools.python3_to_bend2.seh_docker import Docker
    from tools.python3_to_bend2.seh_production_docker import run_production
    docker=Docker('docker','test',5); calls=[]
    def call(*args,**kw):
        calls.append((args,kw))
        def r(out='',code=0,err=''): return subprocess.CompletedProcess(args,code,out,err)
        if args[0]=='inspect': return r('base:test\n')
        if 'readlink' in args: return r('/usr/local/bin/seh-native\n')
        if args[0]=='stats': return r('{}')
        if args[0]=='exec' and 'cat' in args: return r(code=1)
        if kw.get('input'):
            if any('candidate-fragmentation' in a for a in args): return r(code=1,err='closed')
            return r(json.dumps({'ok':True}))
        return r()
    docker.call=call
    report={'service_gate':'BLOCKED_NOT_LINKED'}
    run_production(docker,ROOT,tmp_path,'toolchain',report)
    assert report['production_gate']=='EXPERIMENTS_INCOMPLETE'
    assert report['service_gate']=='BLOCKED_NOT_LINKED'
    assert len(report['production_cases'])==9
    assert next(r for r in report['production_cases'] if r['name']=='fragmentation')['status']=='CANDIDATE_FAILED'
    assert next(r for r in report['production_cases'] if r['name']=='listener_endurance')['status']=='VERIFIED'
    assert all('PRIVATE KEY' not in str(a) for a,k in calls)
    for a,k in calls:
        if a[0]=='run' and '-d' in a:
            assert '--read-only' in a and a[a.index('--network')+1]=='none'
            assert '--memory' in a and '--cpus' in a and '-p' not in a
    assert 'python' not in (tmp_path/'production'/'Dockerfile').read_text().lower()
