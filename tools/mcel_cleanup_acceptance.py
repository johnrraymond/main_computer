"""MCA11D: scoped cleanup acceptance (extends MCA14F); no live operations or source changes.
Run from the repository with python -m tools.mcel_cleanup_acceptance.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

from tools.mcel_application_reconciliation import LEDGER, ROOT, path_state, reconcile, validate_ledger

SCHEMA = 'mcel.cleanup-acceptance.v1'
APPS = ('calculator', 'chat-console', 'code-editor', 'document', 'file-explorer', 'onlyoffice', 'slh', 'task-manager', 'terminal', 'wallet', 'worker')
DEFERRED = ('email',)
LEDGER_COUNT = 104
GROSS_BYTES = 1779313
# This digest locks the actual 104-path retirement inventory, not merely its count.
PATH_DIGEST = 'a4a8dc19e89c3f28fb6b78d092fd79c2e2ed45eba4076a1b3e467193c4a47a28'
SCRIPT_ROOT = 'main_computer/web/applications/scripts/'
RETAINED_INCLUDES = (SCRIPT_ROOT + 'mcel-reactivity-shadow-plugin.js', SCRIPT_ROOT + 'mcel-task-manager-notebook-candidate-ir.js')
ALLOWED_REFERENCES = {
    ('main_computer/onlyoffice_deployment.py', SCRIPT_ROOT + 'onlyoffice-app.js'): 'Intentional deployment compatibility check for retired fingerprint.',
}
ALLOWED_FINDINGS = {
    ('email', 'error', 'MISSING_TRUTH_ENROLLMENT'),
    ('email', 'warning', 'REQUIREMENTS_REGISTRY_MISSING'),
    ('email', 'error', 'TRUTH_CLASSIFICATION_MISMATCH'),
    ('layout-builder', 'warning', 'ALIAS_TRUTH_IDENTITY'),
}
GROUPS = (
    ('runner', 20, ('test_mcel_cleanup_acceptance',)),
    ('detachment', 30, (
        'test_mcel_task_manager_shadow_detachment', 'test_mcel_reactivity_shadow_plugin',
        'test_mcel_task_manager_retirement', 'test_mcel_task_manager_notebook_lab',
        'test_mcel_task_manager_navigation_layout', 'test_mcel_task_manager_operational_workspace',
        'test_mcel_chat_console_promoted_embed_host',
    )),
    ('references', 26, (
        'test_mcel_reference_reconciliation', 'test_mcel_concern_core',
        'test_mcel_file_basket_model', 'test_mcel_project_concern_workbench',
        'test_git_tools_file_basket_contract_view', 'test_mcel_file_basket_runtime_probe',
    )),
    ('purge', 48, (
        'test_mcel_transition_production_purge', 'test_mcel_application_reconciliation',
        'test_mcel_transition_audit', 'test_mcel_patch13_live_shadow',
    )),
    ('calculator', 17, (
        'test_mcel_calculator_proof_retirement', 'test_mcel_calculator_functional_parity_frob',
        'test_mcel_calculator_completion_contracts', 'test_mcel_calculator_acceptance',
        'test_mcel_host_bound_source_integrity',
    )),
    ('slh', 63, (
        'test_mcel_slh_consolidation',
        'test_mcel_semantic_color_contract_v3::test_official_dsl_transmits_only_semantic_color_declarations',
        'test_mcel_slh_canonical_enrollment', 'test_mcel_slh_software_authenticator_ui',
        'test_mcel_slh_declared_semantic_updates::test_slh_owns_update_declarations_for_every_tab_and_identity_row',
        'test_mcel_slh_persistent_identity_target_context', 'test_mcel_slh_network_connection_integration',
        'test_mcel_application_authority',
    )),
)


def ledger_errors(ledger):
    validate_ledger(ledger)
    rows = ledger['retired']
    digest = hashlib.sha256('\n'.join(sorted(r['path'] for r in rows)).encode()).hexdigest()
    problems = []
    if sorted(ledger['completed']) != list(APPS) or sorted(ledger['deferred']) != list(DEFERRED):
        problems.append('Application scope differs from MCA11C')
    if len(rows) != LEDGER_COUNT or digest != PATH_DIGEST:
        problems.append('Retirement path inventory differs from MCA11C')
    if any(r['originalBytes'] is None for r in rows) or sum(r['originalBytes'] or 0 for r in rows) != GROSS_BYTES:
        problems.append('Retirement byte inventory differs from MCA11C')
    return problems


def evaluate_static(report, ledger):
    problems = ledger_errors(ledger)
    if report['status'] not in ('PASS', 'REVIEW_REQUIRED'):
        problems.append('Underlying reconciliation failed')
    if report['deletionCount'] != LEDGER_COUNT or report['deletionStates'] != {'ABSENT': LEDGER_COUNT}:
        problems.append('Not all 104 retired paths are absent')
    observed_paths = Counter(r['path'] for r in report['deletions'] if r['state'] == 'ABSENT')
    if observed_paths != Counter(r['path'] for r in ledger['retired']):
        problems.append('Individual retirement witnesses do not match ledger')
    if report['grossKnownAbsentBytes'] != GROSS_BYTES:
        problems.append('Gross absent byte witness differs from baseline')
    apps = report['applications']
    if sorted(a['appId'] for a in apps) != list(APPS) or any(a['status'] != 'PASS' or a['authorityErrors'] or a['authorityWarnings'] or a['remainingPaths'] for a in apps):
        problems.append('Completed application authority gate failed')
    if report['directProductionReferences'] or report['scanErrors'] or report['nonDeferredExternalErrors']:
        problems.append('Direct retired dependency, scanning error or non-deferred authority error')
    refs = Counter((r['source'], r['target']) for r in report['productionReferencesForReview'])
    extra_refs = refs - Counter(ALLOWED_REFERENCES.keys())
    if extra_refs:
        problems.append('Unexpected or repeated production reference: ' + str(dict(extra_refs)))
    includes = Counter(r['path'] for r in report['desktopCandidateIncludes'])
    if includes != Counter(RETAINED_INCLUDES):
        problems.append('Desktop candidate/shadow includes differ from accepted set')
    findings = Counter((r['appId'], r['severity'], r['code']) for r in report['authority']['findings'])
    extra_findings = findings - Counter(ALLOWED_FINDINGS)
    if extra_findings:
        problems.append('New or repeated authority finding: ' + str(dict(extra_findings)))
    # Known findings may be independently fixed; never require a defect to remain.
    return {'status': 'FAIL' if problems else 'PASS', 'problems': problems,
            'productionReferenceDispositions': [dict(r, disposition=ALLOWED_REFERENCES.get((r['source'], r['target']), 'UNEXPECTED')) for r in report['productionReferencesForReview']],
            'retainedIncludes': report['desktopCandidateIncludes'],
            'globalAuthorityStatus': report['authority']['status'],
            'authorityFindings': report['authority']['findings'],
            'aiAcceptanceReferences': [r for r in report['references'] if r['source'] == 'tools/mc_ai_v1_acceptance.py'],
            'otherToolingReferences': [r for r in report['references'] if r['scope'] == 'tooling' and r['source'] != 'tools/mc_ai_v1_acceptance.py']}


def evaluate_junit(path, returncode, minimum, modules, *, allow_symlink_skip=False):
    result = {'status': 'FAIL', 'returncode': returncode, 'minimumCases': minimum,
              'counts': {}, 'skips': [], 'problems': []}
    problems = result['problems']
    if returncode != 0:
        problems.append(f'pytest exit code {returncode}')
    try:
        xml = ET.parse(path).getroot()
        suites = [xml] if xml.tag == 'testsuite' else list(xml.findall('testsuite'))
        if not suites:
            raise ValueError('No JUnit testsuite')
        cases = list(xml.iter('testcase'))
        totals = Counter()
        represented = set()
        for case in cases:
            cls, name = case.get('classname', ''), case.get('name', '')
            for module in modules:
                if module in cls.split('.'):
                    represented.add(module)
            if case.find('error') is not None:
                totals['errors'] += 1
            elif case.find('failure') is not None:
                totals['failed'] += 1
            elif (skip := case.find('skipped')) is not None:
                totals['skipped'] += 1
                reason = skip.get('message', '') + ' ' + (skip.text or '')
                allowed = (allow_symlink_skip and cls in ('tests.test_mcel_application_reconciliation.TestMCA14', 'test_mcel_application_reconciliation.TestMCA14')
                           and name == 'test_symlink_is_not_absent' and 'symlink creation unavailable' in reason)
                result['skips'].append({'class': cls, 'name': name, 'reason': reason, 'allowed': allowed})
                if not allowed:
                    problems.append(f'Unexpected skip: {cls}::{name}')
            else:
                totals['passed'] += 1
        result['counts'] = {k: totals[k] for k in ('passed', 'failed', 'errors', 'skipped')}
        # Pytest can report collection/teardown failures even when a testcase looks successful.
        if totals['failed'] or totals['errors'] or any(int(s.get('failures', '0')) or int(s.get('errors', '0')) for s in suites):
            problems.append('JUnit reports failure or error')
        if sum(int(s.get('tests', '0')) for s in suites) != len(cases):
            problems.append('JUnit aggregate count differs from testcase records')
        if len(cases) < minimum or totals['passed'] < minimum - int(allow_symlink_skip):
            problems.append(f'Insufficient executed tests: {len(cases)} cases, {totals["passed"]} passed')
        if totals['skipped'] > int(allow_symlink_skip):
            problems.append('Too many skipped tests')
        if set(modules) != represented:
            problems.append('Missing test modules: ' + ', '.join(sorted(set(modules) - represented)))
    except (OSError, ET.ParseError, ValueError) as exc:
        problems.append(f'Invalid or missing JUnit evidence: {exc}')
    result['status'] = 'FAIL' if problems else 'PASS'
    return result


def run_group(root, run, group):
    label, minimum, modules = group
    # A group may name a specific pytest node rather than unrelated tests in the same file.
    paths = [f'tests/{spec.partition("::")[0]}.py' + ("::" + spec.partition("::")[2] if "::" in spec else "") for spec in modules]
    expected_modules = tuple(dict.fromkeys(spec.partition('::')[0] for spec in modules))
    xml = run / f'{label}.xml'
    command = [sys.executable, '-m', 'pytest', '-q', '-o', 'addopts=', '--junitxml', str(xml), *paths]
    print(f'MCA11D {label} BEGIN ({len(paths)} test files)', flush=True)
    env = os.environ.copy()
    env.pop('PYTEST_ADDOPTS', None)
    start = time.monotonic()
    proc = subprocess.run(command, cwd=root, env=env, check=False)
    result = evaluate_junit(xml, proc.returncode, minimum, expected_modules, allow_symlink_skip=(label == 'purge' and os.name == 'nt'))
    result.update(group=label, command=command, junit=xml.name, elapsedSeconds=round(time.monotonic()-start, 3))
    print(f'MCA11D {label} {result["status"]} {result["counts"]} {result["problems"]}', flush=True)
    return result


def write_report(run, result):
    temporary = run / 'report.tmp'
    temporary.write_text(json.dumps(result, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    temporary.replace(run / 'report.json')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--node', help='Explicit Node executable for MCA01')
    scopes = parser.add_mutually_exclusive_group()
    scopes.add_argument('--calculator-only', action='store_true', help='Reconcile all paths and run runner and canonical Calculator acceptance groups')
    scopes.add_argument('--slh-only', action='store_true', help='Reconcile all 104 paths and run the runner and SLH groups; prior MCA14 regression groups are not rerun')
    args = parser.parse_args(argv)
    run = ROOT / 'runtime/reports/mcel_cleanup_acceptance' / f'{datetime.now(timezone.utc):%Y%m%dT%H%M%S}_{time.time_ns()}'
    run.mkdir(parents=True, exist_ok=False)
    result = {'schema': SCHEMA, 'status': 'INCOMPLETE', 'groups': [], 'scope': 'MCA02–MCA14E and MCA11A–MCA11C completed application cleanup; not product release certification',
              'deferredApps': list(DEFERRED), 'regressionScope': 'slh-and-runner' if args.slh_only else 'calculator-and-runner' if args.calculator_only else 'all-cleanup-groups', 'outstanding': ['Historical Phase 2C candidate and portable-equivalence certification are outside this cleanup scope.',
              'Historical Code Editor audit suites had seven failures and eight errors in both reconstructed baselines; not rerun here.',
              'No live financial, deployment, installed-product or provider acceptance performed.']}
    print(f'MCA11D BEGIN report={run}', flush=True)
    write_report(run, result)
    try:
        ledger = json.loads(LEDGER.read_text(encoding='utf-8'))
        errors = ledger_errors(ledger)
        if errors:
            raise ValueError('; '.join(errors))
        report = reconcile(ROOT, ledger, node=args.node, progress=lambda msg: print('MCA11D ' + msg, flush=True))
        (run / 'reconciliation.json').write_text(json.dumps(report, indent=2, sort_keys=True)+'\n', encoding='utf-8')
        result['static'] = evaluate_static(report, ledger)
        result['reconciliationReport'] = 'reconciliation.json'
        print(f'MCA11D static {result["static"]["status"]} retired={report["deletionStates"]} global={report["authority"]["status"]}', flush=True)
        for problem in result['static']['problems']:
            print(f'MCA11D static problem: {problem}', flush=True)
        print(f'MCA11D outstanding production references={len(result["static"]["productionReferenceDispositions"])} AI-tool references={len(result["static"]["aiAcceptanceReferences"])} authority findings={len(result["static"]["authorityFindings"])}', flush=True)
        write_report(run, result)
        if result['static']['status'] == 'PASS':
            for group in GROUPS:
                if args.slh_only and group[0] not in ('runner', 'slh'):
                    continue
                if args.calculator_only and group[0] not in ('runner', 'calculator'):
                    continue
                result['groups'].append(run_group(ROOT, run, group))
                write_report(run, result)
            result['postTestRetirementProblems'] = [dict(path=r['path'], **s) for r in ledger['retired'] if (s := path_state(ROOT, r['path']))['state'] != 'ABSENT']
            result['status'] = ('PASS_SCOPED_SLH_CLEANUP' if args.slh_only else 'PASS_SCOPED_CALCULATOR_CLEANUP' if args.calculator_only else 'PASS_SCOPED_CLEANUP') if all(g['status'] == 'PASS' for g in result['groups']) and not result['postTestRetirementProblems'] else 'FAIL'
        else:
            result['status'] = 'FAIL'
    except KeyboardInterrupt:
        result['status'] = 'BLOCKED'
        result['blocker'] = 'Interrupted by operator'
    except Exception as exc:
        result['status'] = 'BLOCKED'
        result['blocker'] = f'{type(exc).__name__}: {exc}'
    counts = Counter()
    for group in result['groups']:
        counts.update(group['counts'])
    result['testTotals'] = dict(counts)
    write_report(run, result)
    print(f'MCA11D {result["status"]} tests={dict(counts)} report={run / "report.json"}', flush=True)
    return {'PASS_SCOPED_CLEANUP': 0, 'PASS_SCOPED_SLH_CLEANUP': 0, 'PASS_SCOPED_CALCULATOR_CLEANUP': 0, 'FAIL': 1, 'BLOCKED': 2}[result['status']]


if __name__ == '__main__':
    raise SystemExit(main())
