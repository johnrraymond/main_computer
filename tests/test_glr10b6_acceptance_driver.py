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
