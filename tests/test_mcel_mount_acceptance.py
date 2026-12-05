"""Test the MCA12E gate itself without running browser suites twice."""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from tools import mcel_mount_acceptance as gate


def inventory():
    return {'status':'STATIC_INVENTORY_COMPLETE','errors':[], 'findings':[{'code':c,'status':'STATIC_CONFIRMED'} for c in gate.REQUIRED]}


def test_inventory_requires_positive_witnesses_and_no_old_defects():
    report = inventory()
    assert not gate.inventory_problems(report)
    report['findings'].pop()
    assert gate.inventory_problems(report)
    report = inventory()
    report['findings'].append({'code':'TASK_SUBROUTE_DECLARATION_DRIFT','status':'STATIC_CONFIRMED'})
    assert gate.inventory_problems(report)
    report = inventory()
    report['errors'] = ['missing source']
    assert gate.inventory_problems(report)


def test_no_duplicate_test_modules_and_expected_floor():
    modules = [m for _,_,files in gate.GROUPS for m in files]
    assert len(modules) == len(set(modules))
    assert sum(n for _,n,_ in gate.GROUPS) == 169
    assert all((gate.ROOT/'tests'/f'{m}.py').is_file() for m in modules)


@pytest.mark.parametrize('body,rc,status', [('',0,'PASS'),('<skipped/>',0,'FAIL'),('<failure/>',1,'FAIL'),('<error/>',1,'FAIL'),('',1,'FAIL')])
def test_group_requires_real_passing_evidence(tmp_path,body,rc,status):
    def fake(command, **kwargs):
        Path(command[command.index('--junitxml')+1]).write_text(f'<testsuites><testsuite><testcase classname="x" name="y">{body}</testcase></testsuite></testsuites>')
        return SimpleNamespace(returncode=rc)
    with patch.object(gate.subprocess,'run',side_effect=fake):
        report = gate.run_group(tmp_path,tmp_path,('sample',1,('test_example',)),30)
    assert report['status'] == status


def test_missing_and_empty_reports_fail(tmp_path):
    with patch.object(gate.subprocess,'run',return_value=SimpleNamespace(returncode=0)):
        assert gate.run_group(tmp_path,tmp_path,('sample',1,('test_example',)),30)['status'] == 'FAIL'
        (tmp_path/'sample.xml').write_text('<testsuites/>')
        assert gate.run_group(tmp_path,tmp_path,('sample',1,('test_example',)),30)['status'] == 'FAIL'


def test_duplicate_junit_cases_refused(tmp_path):
    path = tmp_path/'duplicate.xml'
    path.write_text('<testsuite><testcase classname="a" name="b"/><testcase classname="a" name="b"/></testsuite>')
    with pytest.raises(ValueError):
        gate.junit_counts(path)


def test_campaign_status_and_report(tmp_path):
    def fake_group(repo,out,group,timeout):
        return {'status':'PASS','counts':dict(passed=group[1],failed=0,errors=0,skipped=0)}
    with patch.object(gate.mcel_mount_inventory,'inventory',return_value=inventory()), patch.object(gate,'run_group',side_effect=fake_group):
        result=gate.run(tmp_path,30)
    assert result['status']=='PASS_SCOPED_INFRASTRUCTURE'
    assert result['testTotals']['passed']==169
    assert len(list(tmp_path.glob('runtime/reports/mcel_mount_acceptance/*/report.json')))==1
    with patch.object(gate.mcel_mount_inventory,'inventory',return_value={'status':'AUDIT_INCOMPLETE'}), patch.object(gate,'run_group',side_effect=fake_group):
        assert gate.run(tmp_path,30)['status']=='FAIL_INFRASTRUCTURE_ACCEPTANCE'
