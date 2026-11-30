"""Local host tests of the actual generated source, not a CBMC certification."""
from pathlib import Path
import json
import shutil
import subprocess
from types import SimpleNamespace

import pytest
from tools.python3_to_bend2 import service_ledger_execution as e
from tools.python3_to_bend2 import service_ledger_composition as c


@pytest.fixture(scope='module')
def generated(tmp_path_factory):
    p=tmp_path_factory.mktemp('ledger-exec')/'candidate'
    e.compile_candidate(Path(__file__).resolve().parents[1],p)
    return e.pinned_source(p)


def test_actual_service_and_six_call_sites(generated):
    _,data=generated
    audit=e.service_audit(data)
    assert len(audit['calls'])==6 and len(audit['ffi'])==5
    assert audit['status']=='SOURCE_BOUND_CALL_PATHS_CHECKED'
    assert audit['serialization']['status']=='NOT_ESTABLISHED'
    assert audit['ownership']['status'].startswith('BLOCKED')
    assert audit['queue_accounting']['status']=='CONDITIONAL_NOT_ESTABLISHED'
    assert len(audit['paths'])==17


@pytest.mark.parametrize('name',e.OPS)
def test_original_body_preserved_and_compiles(generated,tmp_path,name):
    ledger,_=generated;source=e.harness(ledger,name)
    assert source.count(ledger.encode())==1
    assert b'#define PARITY_MAX_CLIENTS 64\n' in source
    assert all(x.encode() in source for x in e.REQUIRED[name])
    assert b'#define memcmp' not in source
    assert b'parity_find(const char *id,size_t n)' in source
    if not shutil.which('cc'):pytest.skip('host C compiler unavailable')
    p=tmp_path/'check.c';p.write_bytes(source)
    subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror','-fsyntax-only',str(p)],check=True)


def test_actual_original_c_ownership_counterexample(generated,tmp_path):
    if not shutil.which('cc'):pytest.skip('host C compiler unavailable')
    ledger,_=generated
    row=e.run_witness(e.witness_source(ledger),tmp_path,wsl=False,timeout=30)
    assert row['status']=='C_EXECUTION_COUNTEREXAMPLE_TO_ID_REUSE_SAFETY'
    assert '11 -> 4' in row['stdout']
    assert 'STALE_AUTH_CHANGED_NEW_OWNER' in row['stdout']
    assert 'STALE_RELEASE_REMOVED_NEW_OWNER' in row['stdout']


@pytest.mark.parametrize('name',e.OPS)
def test_source_mutation_refused(generated,name):
    ledger,_=generated
    with pytest.raises(c.Refused,match='unreviewed ledger'):e.harness(ledger+'\n',name)


def test_service_mutation_refused(generated):
    _,data=generated
    with pytest.raises(c.Refused,match='unreviewed service'):
        e.service_audit({**data,'service.bend':data['service.bend'].replace('ParityNative.release(id)','IO.pure(Unit,Unit{})',1)})


def cbmc_output(name,*,omit=False,extra=(),verdict='success'):
    props=sorted(e.REQUIRED[name]);props=props[1:] if omit else props
    return json.dumps([{'result':[{'description':p,'property':str(i),'status':'SUCCESS'} for i,p in enumerate(props)]+list(extra)}, {'cProverStatus':verdict}])


@pytest.mark.parametrize('name',e.OPS)
def test_checker_requires_all_properties(name):
    ok=e.checker_verdict(0,cbmc_output(name),'',name)
    assert ok['status']=='VERIFIED_ORIGINAL_C_REPRESENTATIVE_DOMAIN'
    missing=e.checker_verdict(0,cbmc_output(name,omit=True),'',name)
    assert missing['status']=='FAILED_OR_INCOMPLETE' and missing['missing_required_properties']


@pytest.mark.parametrize('status,code,verdict,expected',[
    ('UNKNOWN',0,'success','FAILED_OR_INCOMPLETE'),
    ('FAILURE',10,'failure','UNWIND_INCOMPLETE'),
    ('SUCCESS',1,'success','FAILED_OR_INCOMPLETE')])
def test_unwind_and_incomplete_refused(status,code,verdict,expected):
    row=e.checker_verdict(code,cbmc_output('lookup',extra=[{'description':'unwind loop','status':status}],verdict=verdict),'','lookup')
    assert row['status']==expected


def test_missing_report_preserves_gate(tmp_path):
    assert e.main(['--project-root',str(tmp_path)])==2
    report=json.loads(next((tmp_path/'runtime/reports/python3_to_bend2_ledger_execution').glob('*/report.json')).read_text())
    assert report['gate']=='NOT_VERIFIED' and report['production_promotion'] is False
    assert 'no accepted' in report['error']


@pytest.fixture
def context(tmp_path):
    path=tmp_path/'candidate'
    e.compile_candidate(Path(__file__).resolve().parents[1],path)
    return path


def test_exact_windows_generated_context_matches_accepted_pin(context):
    path=context/'bakeoff_effects.c'
    raw=path.read_bytes().replace(b'\r\n',b'\n')
    path.write_bytes(raw)
    expected=e.pinned_source(context)
    assert c.sha(raw)==e.WAKE_SHA
    windows=raw.replace(b'\n',b'\r\n')
    assert c.sha(windows)==e.WAKE_WINDOWS_SHA
    path.write_bytes(windows)
    actual=e.pinned_source(context)
    assert actual==expected
    assert path.read_bytes()==windows
    assert e.service_audit(actual[1])==e.service_audit(expected[1])


@pytest.mark.parametrize('variant', ['mutation','mixed','bare-cr','extra-line','bom'])
def test_other_wake_effect_bytes_are_refused(context,variant):
    path=context/'bakeoff_effects.c'
    raw=path.read_bytes().replace(b'\r\n',b'\n')
    windows=raw.replace(b'\n',b'\r\n')
    variants={'mutation':windows.replace(b'void',b'v0id',1),
              'mixed':windows.replace(b'\r\n',b'\n',1),
              'bare-cr':windows.replace(b'\r\n',b'\r',1),
              'extra-line':windows+b'\r\n', 'bom':b'\xef\xbb\xbf'+windows}
    assert variants[variant]!=windows
    path.write_bytes(variants[variant])
    with pytest.raises(c.Refused,match='actual sha256='):
        e.pinned_source(context)


@pytest.mark.parametrize('name',['service.bend','parity_effects.c','native_crypto.c'])
def test_other_sources_keep_strict_byte_pins(context,name):
    path=context/name
    path.write_bytes(path.read_bytes().replace(b'\r\n',b'\n').replace(b'\n',b'\r\n'))
    with pytest.raises(c.Refused,match='hash mismatch'):
        e.pinned_source(context)
