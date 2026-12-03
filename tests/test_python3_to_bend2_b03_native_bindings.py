from pathlib import Path
from types import SimpleNamespace
import os
import re
import shutil
import subprocess
import pytest
from tools.python3_to_bend2.b03_native_bindings import transaction_gate,credit_gate,transaction_source
from tools.python3_to_bend2.service_objects import Compiler
from tools.python3_to_bend2.syntax import TranslationError
ROOT=Path(__file__).resolve().parents[1]

def test_actual_safety_routine_callback_source(tmp_path):
    row=transaction_gate(ROOT,tmp_path,SimpleNamespace(source_only=True,timeout=60))
    assert row['status']=='FDB_CALLBACK_SOURCE_EMITTED_NOT_VERIFIED'
    code=(tmp_path/'program.bend').read_text()
    for name in ('fdb_require_module','fdb_bound_call','fdb_commit','fdb_on_error','is_fdb_error','fdb_error_code','fdb_require_transaction','ctx_attrset:transaction','ctx_getattr_default','gc_park','gc_pin','gc_unpin'):
        assert '"'+name+'"' in code,name
    assert 'def SOFdb.transaction_run(' in code
    # Bend 2.0.40 requires a parameter/field scrutinee, not a call.
    # Check every match in the emitted callback probe, not only the first
    # rejected function. Also verify explicit ownership of reused values.
    scrutinees = re.findall(r'^\s*match (.+):\s*$', code, re.MULTILINE)
    assert scrutinees
    invalid = [x for x in scrutinees if not re.fullmatch(r'[A-Za-z_][A-Za-z_0-9.]*(?:[ \t]+[A-Za-z_][A-Za-z_0-9.]*)*', x)]
    assert not invalid, invalid
    assert 'def SOFdb.await(+future: String)' in code
    assert 'SOFdb.await_choose(Service.is_error(future),future)' in code
    assert 'def SOFdb.await_choose(bad: Bool,future: String)' in code
    assert 'def SOFdb.transaction_start(context: String,cb: String,+tr: String)' in code
    assert 'SOFdb.transaction_start_choose(Service.is_error(tr),context,cb,tr)' in code
    assert 'def SOFdb.transaction_start_choose(bad: Bool,context: String,cb: String,tr: String)' in code
    assert code.count('"gc_pin"')==code.count('"gc_unpin"')>0

def test_actual_credit_library_service_abi(tmp_path):
    row=credit_gate(ROOT,tmp_path,SimpleNamespace(source_only=True,timeout=60))
    assert row['status']=='CREDIT_SERVICE_ABI_EMITTED_NOT_VERIFIED'
    assert row['cases']==117 and row['excluded_non_scalar_cases']==2 and len(row['oracle'])==117
    assert (tmp_path/'credit_units.py').read_bytes()==(ROOT/'main_computer/credit_units.py').read_bytes()

def test_transaction_callback_cannot_escape():
    code='''import fdb\ndef main(db):\n    @fdb.transactional\n    def f(tr):\n        return 1\n    return f\n'''
    with pytest.raises(TranslationError,match='may only be called directly'):Compiler(code,'escape.py').compile(cases=[('main',[None])])

def test_sdk_and_task_local_native_c(tmp_path):
    cc=shutil.which('cc')
    if not cc or os.name!='posix':pytest.skip('POSIX C compiler required')
    fixtures=ROOT/'tests/fixtures/python3_to_bend2';header=ROOT/'tools/python3_to_bend2';exe=tmp_path/'probe'
    subprocess.run([cc,'-std=gnu11','-O2','-pthread','-I',str(header),str(fixtures/'fdb_transaction_bindings.c'),'-ldl','-o',str(exe)],check=True,capture_output=True)
    subprocess.run([str(exe)],check=True,capture_output=True,timeout=30)
    subprocess.run([cc,'-std=c11','-shared','-fPIC','-pthread',str(fixtures/'fdb_transaction_sdk_fixture.c'),'-o',str(tmp_path/'libfdb_c.so')],check=True,capture_output=True)
