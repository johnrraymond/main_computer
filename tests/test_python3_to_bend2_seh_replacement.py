import socket
from pathlib import Path
import pytest
from tools.python3_to_bend2.seh_replacement_docker import (
    inventory, classify, finalize_replacement, UNVERIFIED_REQUIREMENTS, SOURCE_FILES)
from tools.python3_to_bend2.seh_profile_docker import PROBE_FILES
from tools.python3_to_bend2.seh_bound_docker import disposable_identity

ROOT=Path(__file__).resolve().parents[1]
DIRECTORY=ROOT/'tools/python3_to_bend2'


def test_source_derived_inventory():
    rows=inventory((ROOT/SOURCE_FILES[0]).read_text())
    assert len(rows)==18 and len(dict(rows))==18
    assert dict(rows)['stream_capacity']==64
    assert dict(rows)['admin_capacity']==8
    assert dict(rows)['worker_expiry']==30
    assert dict(rows)['admin_expiry']==90
    assert dict(rows)['lab_capacity']==2


@pytest.mark.parametrize('r,c,expected',[('FAIL','FAIL','REFERENCE_FAILED'),('PASS','FAIL','CANDIDATE_FAILED'),('PASS','PASS','VERIFIED')])
def test_differential_classification(r,c,expected):
    assert classify({'reference':{'status':r,'result':{}},'candidate':{'status':c,'result':{}}})==expected
    assert classify({'reference':{'status':'PASS','result':{'x':1}},'candidate':{'status':'PASS','result':{'x':2}}})=='DIFFERENTIAL_FAILED'


def test_fail_closed_even_if_lab_is_green():
    report={'replacement_inventory':['regression'],'replacement_cases':[{'name':'regression','status':'VERIFIED'}],
            'replacement_image_contract':{'status':'VERIFIED'},'replacement_measurement_gate':'MEASURED',
            'source_integrity':'PASS','cleanup_errors':[]}
    finalize_replacement(report)
    assert report['replacement_gate']=='NOT_REPLACEABLE'
    assert report['production_promotion'] is False
    assert set(report['replacement_blockers'])==set(UNVERIFIED_REQUIREMENTS)
    finalize_replacement({})


def namespace():
    ns={}
    exec('\n'.join((DIRECTORY/p).read_text() for p in (*PROBE_FILES,'seh_replacement_probe.py')),ns)
    return ns


@pytest.mark.parametrize('case,limit',[('stream_capacity',64),('admin_capacity',8),('lab_capacity',2),('lab_capabilities',0),('runtime_port',0),('oversize_downstream',1048576),('fragmentation',0),('pending_capacity',16),('lab_isolation',0),('large_frame_endurance',65536)])
def test_real_python_reference(case,limit):
    pytest.importorskip('websockets'); pytest.importorskip('cryptography')
    ns=namespace()
    with socket.socket() as s:s.bind(('127.0.0.1',0));port=s.getsockname()[1]
    private,public=disposable_identity()
    with ns['reference'](port,public):
        assert ns['replacement_probe'](port,private,case,limit)


def test_unbound_reference():
    import subprocess,os,sys
    ns=namespace()
    with socket.socket() as s:s.bind(('127.0.0.1',0));port=s.getsockname()[1]
    env=os.environ.copy();env.pop('SEH_SLH_PUBLIC_KEY_B64',None)
    proc=subprocess.Popen([sys.executable,'-m','main_computer.seh.relay','--host','127.0.0.1','--port',str(port)],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        assert ns['replacement_unbound'](port)['refused_routes']==5
    finally:
        proc.terminate();proc.wait(timeout=10)
