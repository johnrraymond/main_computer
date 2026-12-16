"""Report classification and fail-closed evidence accounting."""
import json
from pathlib import Path
from tools import glr10b6_acceptance as driver


def test_counts_and_skips(tmp_path):
    p = tmp_path/'witness.xml'
    p.write_text('<testsuites><testsuite><testcase name="pass"/><testcase name="skip"><skipped message="unavailable"/></testcase><testcase name="fail"><failure/></testcase><testcase name="error"><error/></testcase></testsuite></testsuites>')
    counts, skips = driver.xml_result(p)
    assert counts == dict(passed=1,failed=1,errors=1,skipped=1)
    assert skips[0]['reason'] == 'unavailable'


def test_report_preserves_scope_and_incomplete(tmp_path, monkeypatch):
    monkeypatch.setattr(driver,'ROOT',tmp_path)
    monkeypatch.setattr(driver,'tests',lambda stage,folder,timeout: {'status':'PASS' if stage=='A' else 'INCOMPLETE'})
    monkeypatch.setattr(driver,'installed',lambda root:{'status':'PASS'})
    assert driver.main([])==1
    report=json.loads(next(tmp_path.glob('runtime/reports/glr10b6/*/report.json')).read_text())
    assert report['status']=='INCOMPLETE' and not report['qualification']['complete_campaign_qualified']
    assert report['qualification']['live_github_publication']=='NOT_RUN'
    assert driver.main(['--stage','A'])==0
    reports=[json.loads(p.read_text()) for p in tmp_path.glob('runtime/reports/glr10b6/*/report.json')]
    single=next(r for r in reports if r['requested_stages']==['A'])
    assert single['status']=='PASS_REQUESTED_SCOPE' and single['stages']['B']['status']=='NOT_RUN'


def test_stream_group_tee_and_heartbeat(tmp_path, capsys):
    import os
    import sys
    log = tmp_path/'progress.log'
    code = "import sys,time; print('test starting',end='',flush=True); time.sleep(0.7); print(' PASSED',flush=True); print('diagnostic',file=sys.stderr,flush=True)"
    rc = driver.stream_group([sys.executable,'-u','-c',code],cwd=tmp_path,
                             env=os.environ.copy(),log=log,timeout=10,stage='A',heartbeat=0.1)
    output = capsys.readouterr().out
    assert rc == 0
    assert 'test starting' in output and 'PASSED' in output and 'diagnostic' in output
    assert 'GLR10B6 A RUNNING' in output
    raw = log.read_text()
    assert 'test starting PASSED' in raw and 'diagnostic' in raw
    assert 'GLR10B6 A RUNNING' not in raw


def test_stream_group_timeout_retains_log(tmp_path, capsys):
    import os
    import subprocess
    import sys
    import pytest
    log = tmp_path/'timeout.log'
    with pytest.raises(subprocess.TimeoutExpired):
        driver.stream_group([sys.executable,'-u','-c',"import time; print('waiting',flush=True); time.sleep(60)"],
                            cwd=tmp_path,env=os.environ.copy(),log=log,timeout=2,stage='B',heartbeat=0.1)
    assert 'waiting' in log.read_text()
    assert 'waiting' in capsys.readouterr().out


def test_active_stage_saved_before_execution(tmp_path, monkeypatch):
    monkeypatch.setattr(driver,'ROOT',tmp_path)
    def inspect_running(stage, folder, timeout):
        report = json.loads((folder/'report.json').read_text())
        assert report['status'] == 'RUNNING'
        assert report['stages'][stage]['status'] == 'RUNNING'
        assert report['stages'][stage]['log'] == str(folder/(stage+'.log'))
        return {'status':'PASS'}
    monkeypatch.setattr(driver,'tests',inspect_running)
    assert driver.main(['--stage','A']) == 0
