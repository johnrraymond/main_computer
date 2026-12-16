"""Diagnostic-only failure retention, with no live deployment or payment."""
import json
import subprocess
import sys

import pytest

from main_computer import release_diagnostics as d
from tools import release_acceptance as r
from tools import fa04_seh_acceptance as fa04


def test_stream_capture_failure_and_secret_masking(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv('EXAMPLE_SECRET', 'fixture-sensitive-value')
    code = "import sys; print('before failure'); print('fixture-sensitive-value', file=sys.stderr); print('password=hidden-fixture', file=sys.stderr); sys.exit(7)"
    result = d.run_observed([sys.executable, '-S', '-u', '-c', code], cwd=tmp_path,
                            check=False, timeout=10, log_dir=tmp_path/'logs')
    assert result.returncode == 7
    assert 'before failure' in (tmp_path/'logs/stdout.log').read_text()
    err = (tmp_path/'logs/stderr.log').read_text()
    assert 'fixture-sensitive-value' not in err and 'hidden-fixture' not in err
    assert '[REDACTED]' in err
    assert 'before failure' in capsys.readouterr().out


def test_timeout_retains_partial_stdout_and_stderr(tmp_path):
    code = "import sys,time; print('partial stdout',flush=True); print('partial stderr',file=sys.stderr,flush=True); time.sleep(30)"
    with pytest.raises(subprocess.TimeoutExpired):
        d.run_observed([sys.executable, '-S', '-u', '-c', code], cwd=tmp_path,
                        check=False, timeout=1, log_dir=tmp_path/'logs')
    assert 'partial stdout' in (tmp_path/'logs/stdout.log').read_text()
    assert 'partial stderr' in (tmp_path/'logs/stderr.log').read_text()


def test_shared_junit_failure_details_survive_temp_cleanup(tmp_path, monkeypatch):
    monkeypatch.setattr(fa04,'ROOT',tmp_path)
    def execute(argv, **kwargs):
        from pathlib import Path
        path = Path(argv[argv.index('--junitxml')+1])
        path.write_text('<testsuite><testcase classname="test_demo" name="test_preview[one]"><failure message="assert failed">Traceback: expected preview</failure><system-err>diagnostic stderr</system-err></testcase></testsuite>')
        return subprocess.CompletedProcess(argv,1)
    monkeypatch.setattr(fa04.subprocess,'run',execute)
    row = fa04.run_tests(('tests/test_demo.py',))
    assert row['returncode'] == 1
    assert row['cases'][0]['name'] == 'test_preview[one]'
    assert 'expected preview' in row['cases'][0]['detail']
    assert row['cases'][0]['system-err'] == 'diagnostic stderr'
    assert not fa04.tests_valid(row, ('tests/test_demo.py',), {'test_preview'})


def test_rejected_producer_receipt_and_logs_in_final_observations(tmp_path, monkeypatch):
    key = 'fa10b-native-worker'
    monkeypatch.setattr(r,'REQUIRED_PROOFS',{'G/a':(key,)})
    receipt = tmp_path/'runtime/reports/fa06-fa08-acceptance/native-worker.json'
    d.atomic_json(receipt, {'status':'PASS','tests':{'cases':[{'name':'old'}]}})
    def execute(argv, *, log_dir, **kw):
        log_dir.mkdir(parents=True)
        (log_dir/'stdout.log').write_text('test executed')
        (log_dir/'stderr.log').write_text('guard failure traceback')
        d.atomic_json(receipt, {'status':'BLOCKED','reason':'GUARD_POSTCONDITIONS_INVALID','tests':{'cases':[{'name':'test_new','detail':'actual assertion'}]}})
        return subprocess.CompletedProcess(argv,2)
    monkeypatch.setattr(r,'run_observed',execute)
    monkeypatch.setattr(r,'historical',lambda root:({key:{}},[]))
    found,_,rows = r.refresh_missing_proofs(tmp_path,{},[])
    row=rows[key]
    assert key not in found and row['status']=='EXECUTION_FAILED'
    assert 'guard failure traceback' in row['stderr']
    assert row['producer_receipts'][0]['observed']['tests']['cases'][0]['detail']=='actual assertion'
    journal=json.loads((tmp_path/row['journal_path']).read_text())
    assert journal['certification_evidence'] is False
    assert journal['proofs'][key]['status']=='EXECUTION_FAILED'


def test_interrupt_retains_run_owned_checkpoint(tmp_path, monkeypatch):
    key='fa10b-native-worker'
    monkeypatch.setattr(r,'REQUIRED_PROOFS',{'G/a':(key,)})
    def interrupt(argv, *, log_dir, **kw):
        log_dir.mkdir(parents=True)
        (log_dir/'stdout.log').write_text('last test before interrupt')
        raise KeyboardInterrupt
    monkeypatch.setattr(r,'run_observed',interrupt)
    with pytest.raises(KeyboardInterrupt):
        r.refresh_missing_proofs(tmp_path,{},[])
    journal=next((tmp_path/r.BASE/'diagnostics').glob('*/proofs.json'))
    row=json.loads(journal.read_text())['proofs'][key]
    assert row['status']=='INTERRUPTED'
    assert 'last test' in (tmp_path/row['stdout_path']).read_text()
