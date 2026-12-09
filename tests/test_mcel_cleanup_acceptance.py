"""Exercise closure decisions without starting services or contacting a network."""
import copy
import json
from pathlib import Path
import xml.etree.ElementTree as ET

import pytest

from tools import mcel_cleanup_acceptance as acceptance


@pytest.fixture
def baseline():
    ledger = json.loads(acceptance.LEDGER.read_text(encoding='utf-8'))
    report = {
        'status': 'REVIEW_REQUIRED', 'deletionCount': 104, 'deletionStates': {'ABSENT': 104},
        'deletions': [{'path': r['path'], 'state': 'ABSENT'} for r in ledger['retired']],
        'grossKnownAbsentBytes': acceptance.GROSS_BYTES,
        'applications': [{'appId': app, 'status': 'PASS', 'authorityErrors': [], 'authorityWarnings': [], 'remainingPaths': []} for app in acceptance.APPS],
        'directProductionReferences': [], 'scanErrors': [], 'nonDeferredExternalErrors': [],
        'productionReferencesForReview': [{'source': src, 'target': target} for src, target in acceptance.ALLOWED_REFERENCES],
        'desktopCandidateIncludes': [{'path': path} for path in acceptance.RETAINED_INCLUDES],
        'authority': {'status': 'FAIL', 'findings': [{'appId': app, 'severity': severity, 'code': code} for app, severity, code in sorted(acceptance.ALLOWED_FINDINGS)]},
        'references': [{'source': 'tools/mc_ai_v1_acceptance.py', 'scope': 'tooling', 'target': 'retired controller'}],
    }
    return ledger, report


def test_scoped_pass_preserves_global_failure_and_outstanding_evidence(baseline):
    ledger, report = baseline
    result = acceptance.evaluate_static(report, ledger)
    assert result['status'] == 'PASS'
    assert result['globalAuthorityStatus'] == 'FAIL'
    assert len(result['authorityFindings']) == 4
    assert len(result['productionReferenceDispositions']) == 1
    assert len(result['aiAcceptanceReferences']) == 1


@pytest.mark.parametrize('mutation', ['restore', 'swap_path', 'new_reference', 'duplicate_reference', 'new_finding', 'scan_error', 'direct_reference', 'missing_include', 'new_include', 'app_warning'])
def test_static_fails_closed(baseline, mutation):
    ledger, report = baseline
    if mutation == 'restore':
        report['deletionStates'] = {'ABSENT': 103, 'PRESENT': 1}
        report['deletions'][0]['state'] = 'PRESENT'
    elif mutation == 'swap_path':
        ledger['retired'][0]['path'] = report['deletions'][0]['path'] = 'main_computer/not_the_retired_file.py'
    elif mutation == 'new_reference':
        report['productionReferencesForReview'].append({'source': 'new.py', 'target': 'old.py'})
    elif mutation == 'duplicate_reference':
        report['productionReferencesForReview'].append(copy.deepcopy(report['productionReferencesForReview'][0]))
    elif mutation == 'new_finding':
        report['authority']['findings'].append({'appId': 'email', 'severity': 'error', 'code': 'NEW_DEFECT'})
    elif mutation == 'scan_error':
        report['scanErrors'].append('unreadable')
    elif mutation == 'direct_reference':
        report['directProductionReferences'].append({'source': 'live.py'})
    elif mutation == 'missing_include':
        report['desktopCandidateIncludes'].pop()
    elif mutation == 'new_include':
        report['desktopCandidateIncludes'].append({'path': 'new-shadow.js'})
    elif mutation == 'app_warning':
        report['applications'][0]['authorityWarnings'].append({'code': 'unexpected'})
    assert acceptance.evaluate_static(report, ledger)['status'] == 'FAIL'


def test_known_defects_may_be_fixed_without_breaking_acceptance(baseline):
    ledger, report = baseline
    report['productionReferencesForReview'] = []
    report['authority'] = {'status': 'PASS', 'findings': []}
    assert acceptance.evaluate_static(report, ledger)['status'] == 'PASS'


def junit(tmp_path, *, skip=None, failure=False, cls='tests.test_fixture'):
    suite = ET.Element('testsuite', tests='1', errors='0', failures=str(int(failure)))
    case = ET.SubElement(suite, 'testcase', classname=cls, name='test_symlink_is_not_absent' if skip else 'test_ok')
    if skip:
        ET.SubElement(case, 'skipped', message=skip)
    if failure:
        ET.SubElement(case, 'failure', message='failed')
    path = tmp_path / 'result.xml'
    ET.ElementTree(suite).write(path, encoding='utf-8')
    return path


def test_junit_pass_requires_returncode_count_and_module(tmp_path):
    path = junit(tmp_path)
    assert acceptance.evaluate_junit(path, 0, 1, ['test_fixture'])['status'] == 'PASS'
    assert acceptance.evaluate_junit(path, 1, 1, ['test_fixture'])['status'] == 'FAIL'
    assert acceptance.evaluate_junit(path, 0, 2, ['test_fixture'])['status'] == 'FAIL'
    assert acceptance.evaluate_junit(path, 0, 1, ['test_missing'])['status'] == 'FAIL'
    assert acceptance.evaluate_junit(path, 0, 1, ['test_fixture', 'test_missing'])['status'] == 'FAIL'


def test_junit_failure_and_missing_evidence_are_not_pass(tmp_path):
    path = junit(tmp_path, failure=True)
    assert acceptance.evaluate_junit(path, 0, 1, ['test_fixture'])['status'] == 'FAIL'
    assert acceptance.evaluate_junit(tmp_path/'absent.xml', 0, 1, ['test_fixture'])['status'] == 'FAIL'
    path.write_text('<broken')
    assert acceptance.evaluate_junit(path, 0, 1, ['test_fixture'])['status'] == 'FAIL'


def test_only_exact_symlink_skip_is_allowed(tmp_path):
    module = 'test_mcel_application_reconciliation'
    cls = f'tests.{module}.TestMCA14'
    path = junit(tmp_path, skip='symlink creation unavailable', cls=cls)
    assert acceptance.evaluate_junit(path, 0, 1, [module], allow_symlink_skip=True)['status'] == 'PASS'
    assert acceptance.evaluate_junit(path, 0, 1, [module])['status'] == 'FAIL'
    path = junit(tmp_path, skip='browser unavailable', cls=cls)
    assert acceptance.evaluate_junit(path, 0, 1, [module], allow_symlink_skip=True)['status'] == 'FAIL'
    path = junit(tmp_path, skip='symlink creation unavailable')
    assert acceptance.evaluate_junit(path, 0, 1, ['test_fixture'], allow_symlink_skip=True)['status'] == 'FAIL'


@pytest.mark.parametrize('mode,expected_code,expected_status', [
    ('success', 0, 'PASS_SCOPED_CLEANUP'),
    ('test_failure', 1, 'FAIL'),
    ('static_failure', 1, 'FAIL'),
])
def test_runner_writes_scoped_outcome_and_never_runs_tests_on_failed_static_gate(tmp_path, monkeypatch, baseline, mode, expected_code, expected_status):
    ledger, report = baseline
    ledger_path = tmp_path / 'ledger.json'
    ledger_path.write_text(json.dumps(ledger))
    monkeypatch.setattr(acceptance, 'ROOT', tmp_path)
    monkeypatch.setattr(acceptance, 'LEDGER', ledger_path)
    if mode == 'static_failure':
        report['scanErrors'].append('read failure')
    monkeypatch.setattr(acceptance, 'reconcile', lambda *args, **kwargs: report)
    calls = []

    def fake_group(root, run, group):
        calls.append(group[0])
        return {'status': 'FAIL' if mode == 'test_failure' else 'PASS', 'counts': {'passed': 1}, 'group': group[0]}

    monkeypatch.setattr(acceptance, 'run_group', fake_group)
    assert acceptance.main([]) == expected_code
    path, = tmp_path.glob('runtime/reports/mcel_cleanup_acceptance/*/report.json')
    result = json.loads(path.read_text())
    assert result['status'] == expected_status
    assert result['static']['globalAuthorityStatus'] == 'FAIL'
    assert calls == ([] if mode == 'static_failure' else [g[0] for g in acceptance.GROUPS])
    assert path.with_name('reconciliation.json').exists()


def test_slh_scope_runs_only_current_groups(tmp_path, monkeypatch, baseline):
    ledger, report = baseline
    ledger_path = tmp_path / 'ledger.json'
    ledger_path.write_text(json.dumps(ledger))
    monkeypatch.setattr(acceptance, 'ROOT', tmp_path)
    monkeypatch.setattr(acceptance, 'LEDGER', ledger_path)
    monkeypatch.setattr(acceptance, 'reconcile', lambda *args, **kwargs: report)
    calls = []
    def fake_group(root, run, group):
        calls.append(group[0])
        return {'status': 'PASS', 'counts': {'passed': 1}, 'group': group[0]}
    monkeypatch.setattr(acceptance, 'run_group', fake_group)
    assert acceptance.main(['--slh-only']) == 0
    path, = tmp_path.glob('runtime/reports/mcel_cleanup_acceptance/*/report.json')
    result = json.loads(path.read_text())
    assert calls == ['runner', 'slh']
    assert result['status'] == 'PASS_SCOPED_SLH_CLEANUP'
    assert result['regressionScope'] == 'slh-and-runner'
    assert result['deferredApps'] == ['email']


def test_calculator_scope_runs_only_current_groups(tmp_path, monkeypatch, baseline):
    ledger, report = baseline
    ledger_path = tmp_path / 'ledger.json'
    ledger_path.write_text(json.dumps(ledger))
    monkeypatch.setattr(acceptance, 'ROOT', tmp_path)
    monkeypatch.setattr(acceptance, 'LEDGER', ledger_path)
    monkeypatch.setattr(acceptance, 'reconcile', lambda *args, **kwargs: report)
    calls = []
    def fake_group(root, run, group):
        calls.append(group[0])
        return {'status': 'PASS', 'counts': {'passed': 1}, 'group': group[0]}
    monkeypatch.setattr(acceptance, 'run_group', fake_group)
    assert acceptance.main(['--calculator-only']) == 0
    path, = tmp_path.glob('runtime/reports/mcel_cleanup_acceptance/*/report.json')
    result = json.loads(path.read_text())
    assert calls == ['runner', 'calculator']
    assert result['status'] == 'PASS_SCOPED_CALCULATOR_CLEANUP'
    assert result['regressionScope'] == 'calculator-and-runner'
    assert result['static']['globalAuthorityStatus'] == 'FAIL'
