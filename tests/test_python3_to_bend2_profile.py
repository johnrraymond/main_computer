from pathlib import Path
import hashlib
import json
import socket
import subprocess
import pytest
from tools.python3_to_bend2.production_lowering import lower_production
from tools.python3_to_bend2.seh_bound_docker import disposable_identity
from tools.python3_to_bend2.seh_profile_docker import (POLL_INTERVALS, POLL_CALL, PROBE_FILES,
    WORKLOADS, TRACE_LAUNCH, poll_variant, summarize, delta, run_profile)
from tools.python3_to_bend2.seh_docker import Docker

ROOT=Path(__file__).resolve().parents[1]
DIR=ROOT/'tools/python3_to_bend2'
SOURCES=tuple((ROOT/p).read_text(encoding='utf-8') for p in ('main_computer/seh/relay.py','main_computer/slh/authenticator.py','main_computer/seh/stream_writer.py'))


def test_only_poll_changes_and_source_drift_fails_closed():
    baseline=lower_production(*SOURCES)
    for ms in POLL_INTERVALS:
        code=poll_variant(baseline,ms)
        assert code.replace(f'TCP.try_recv_bytes(s,1,{ms})',POLL_CALL)==baseline
        assert code.count(f'TCP.try_recv_bytes(s,1,{ms})')==1
    assert poll_variant(baseline,10)==baseline
    with pytest.raises(Exception): poll_variant(baseline.replace(POLL_CALL,'other'),5)
    with pytest.raises(ValueError): poll_variant(baseline,3)


@pytest.mark.parametrize('size,streams,rounds',[(64,1,4),(1024,4,5),(1024,8,5),(65536,1,2),(1048576,1,1)])
def test_reference_profile_workload(size,streams,rounds):
    pytest.importorskip('websockets'); pytest.importorskip('cryptography')
    ns={}
    exec('\n'.join((DIR/p).read_text() for p in PROBE_FILES),ns)
    with socket.socket() as sock: sock.bind(('127.0.0.1',0)); port=sock.getsockname()[1]
    private,public=disposable_identity()
    with ns['reference'](port,public):
        result=ns['profile_probe'](port,private,size,streams,rounds)
    assert result['verified_roundtrips']==streams*rounds
    assert result['payload_bytes_total']==2*size*streams*rounds
    assert result['compression'] is False
    assert result['aggregate_payload_bytes_per_second']>0


def test_summary_and_missing_cpu():
    assert delta({'cpu_usage_usec':5},{'cpu_usage_usec':10})==5
    assert delta({}, {}) is None
    assert delta({'cpu_usage_usec':10},{'cpu_usage_usec':5}) is None
    result={'aggregate_payload_bytes_per_second':100,'median_roundtrip_ms':1,'p95_roundtrip_ms':2}
    data=summarize([{'variant':'poll_10','workload':'baseline','status':'MEASURED','result':result},
                    {'variant':'poll_10','workload':'baseline','status':'FAIL'}])
    assert data[0]['measured']==1 and data[0]['attempted']==2
    assert 'container_cpu_delta_usec_median' not in data[0]


def test_trace_shell_syntax():
    import shutil
    if not shutil.which('sh'): pytest.skip('POSIX shell unavailable')
    assert subprocess.run(['sh','-n'],input=TRACE_LAUNCH,text=True).returncode==0


def test_matrix_mocked_docker(tmp_path,monkeypatch):
    import tools.python3_to_bend2.seh_profile_docker as mod
    docker=Docker('docker','test',5); calls=[]
    monkeypatch.setattr(mod.time,'sleep',lambda s:None)
    monkeypatch.setattr(mod,'idle_sample',lambda *a,**kw:{'average_cpu_cores':0.1,'scope':kw.get('scope','listener')})
    monkeypatch.setattr(mod,'connected_idle',lambda *a,**kw:{'average_cpu_cores':0.2,'scope':'authenticated'})
    def call(*args,**kw):
        calls.append((args,kw))
        def r(out='',code=0,err=''): return subprocess.CompletedProcess(args,code,out,err)
        if args[0]=='inspect': return r('base:test\n')
        if 'readlink' in args: return r('/usr/local/bin/seh-native\n')
        if args[0]=='exec' and 'cat' in args: return r(code=1)
        if kw.get('input'):
            import ast
            expr=ast.parse(kw['input']).body[-1].value.args[0].args[0]
            size,streams,rounds=[ast.literal_eval(v) for v in expr.args[-3:]]
            if 'poll_0' in str(args) and streams==8: return r(code=1,err='diagnostic timeout')
            return r(json.dumps({'verified_roundtrips':streams*rounds,'payload_bytes':size,'streams':streams,'compression':False,'aggregate_payload_bytes_per_second':100,'median_roundtrip_ms':1,'p95_roundtrip_ms':2}))
        return r()
    docker.call=call
    report={'service_gate':'BLOCKED_NOT_LINKED'}
    run_profile(docker,ROOT,tmp_path,'toolchain',report,repeats=1,profile=False)
    assert len(report['profile_cases'])==6*len(WORKLOADS)
    assert len(report['profile_builds'])==5
    assert len(report['profile_idle'])==12
    assert report['profile_gate']=='EXPERIMENTS_INCOMPLETE'
    assert report['native_profile_gate']=='NOT_REQUESTED'
    assert report['service_gate']=='BLOCKED_NOT_LINKED'
    assert all('PRIVATE KEY' not in str(a) for a,k in calls)
    for a,k in calls:
        if a[0]=='run' and '-d' in a:
            assert '--read-only' in a and a[a.index('--network')+1]=='none'
            assert '--cap-drop' in a and '--privileged' not in a and '-p' not in a
    assert (tmp_path/'poll_10'/'service.bend').read_text()==lower_production(*SOURCES)


def test_real_reference_idle_probe(capfd):
    pytest.importorskip('websockets'); pytest.importorskip('cryptography')
    ns={}
    exec('\n'.join((DIR/p).read_text() for p in PROBE_FILES),ns)
    with socket.socket() as sock: sock.bind(('127.0.0.1',0)); port=sock.getsockname()[1]
    private,public=disposable_identity()
    with ns['reference'](port,public):
        ns['profile_idle_probe'](port,private)
    assert capfd.readouterr().out.splitlines()==['PROFILE_IDLE_READY','PROFILE_IDLE_END','PROFILE_IDLE_COMPLETE']
