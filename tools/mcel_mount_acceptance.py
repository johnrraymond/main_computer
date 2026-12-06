"""MCA12E: scoped combined infrastructure acceptance, not application release certification."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
import time
import uuid
import xml.etree.ElementTree as ET

from tools import mcel_mount_inventory

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = 'mcel.mount-acceptance.v1'
# Each file appears once. Floors are from the MCA12A-D locally verified suites.
GROUPS = (
    ('navigation', 18, ('test_mcel_shell_view_navigation', 'test_mcel_task_manager_navigation_layout', 'test_mcel_mount_inventory')),
    ('composition', 24, ('test_mcel_phase2b_semantic_runtime', 'test_mcel_task_manager_operational_workspace', 'test_mcel_deterministic_semantic_layout_pipeline')),
    ('presentation', 16, ('test_mcel_presentation_lifecycle_contract', 'test_mcel_mount_presentation_selftest', 'test_mcel_operational_mount_contract', 'test_mcel_mouse_buffer')),
    ('task-manager-pilot', 3, ('test_mcel_task_manager_mount_convergence',)),
    ('sparkle', 3, ('test_mcel_mouse_buffer_sparkle_lifecycle', 'test_mcel_tng_glass_optics')),
    ('navigation-view-protocol', 13, ('test_mcel_navigation_view_protocol',)),
    ('resource-navigation-foundation', 40, ('test_mcel_resource_navigation',)),
    ('shared-exit-contract', 3, ('test_mcel_shared_exit_contract',)),
    ('resource-activation-pilot', 7, ('test_mcel_resource_activation_pilot',)),
    ('shell-history-restoration', 2, ('test_mcel_shell_history_restoration',)),
    ('nested-navigation-enrollment', 4, ('test_mcel_nested_navigation_enrollment',)),
    ('durable-export-receipts', 10, ('test_mcel_durable_export_receipts',)),
    ('durable-export-gateway', 1, ('test_mcel_durable_export_gateway',)),
    ('durable-export-browser', 4, ('test_mcel_durable_export_browser',)),
    ('task-manager-reference-navigation', 11, ('test_mcel_task_manager_reference_navigation',)),
    ('workspace-address-authority', 3, ('test_mcel_workspace_address_authority',)),
    ('resource-workspace-convergence', 7, ('test_mcel_workspace_convergence_resources',)),
    ('calculator-workspace-convergence', 26, ('test_mcel_calculator_workspace_e2b',)),
)
REQUIRED = {'TASK_SUBROUTE_SHARED_AUTHORITY', 'TASK_SHELL_VIEW_BRIDGE_PRESENT'}
FORBIDDEN = {'TASK_SUBROUTE_DECLARATION_DRIFT', 'TASK_SHELL_AND_CHILD_HISTORY_WRITERS'}
LIMITS = [
    'Scoped shared infrastructure acceptance; no universal application migration or release certification.',
    'No live gateway, financial, provider, or installed-product acceptance.',
    'Comparative live pointer performance and application-specific lifecycle migrations remain outstanding.',
    'The separate Calculator Form suite has two previously reproduced baseline failures (390px geometry and retired host projection); not part of this scoped gate. Re-run tests/test_mcel_semantic_form_presentation.py to investigate; no xfail or suppression is installed.',
    'Other application navigation ownership sites, global authority findings and historical cleanup debt are not certified by this gate.',
]


def inventory_problems(report):
    problems = list(report.get('errors', []))
    if report.get('status') != 'STATIC_INVENTORY_COMPLETE':
        problems.append('Static inventory incomplete')
    codes = {item['code'] for item in report.get('findings', []) if item.get('status') == 'STATIC_CONFIRMED'}
    if REQUIRED - codes:
        problems.append('Missing shared navigation witnesses: '+', '.join(sorted(REQUIRED-codes)))
    if FORBIDDEN & codes:
        problems.append('Known navigation defects remain: '+', '.join(sorted(FORBIDDEN & codes)))
    return problems


def junit_counts(path):
    root = ET.parse(path).getroot()
    if root.tag not in ('testsuites', 'testsuite'):
        raise ValueError('Not a JUnit test report')
    cases = list(root.iter('testcase'))
    counts = dict(passed=0, failed=0, errors=0, skipped=0)
    identities = set()
    for case in cases:
        identity = (case.get('classname'), case.get('name'))
        if not all(identity) or identity in identities:
            raise ValueError('Missing or duplicate test identity: '+repr(identity))
        identities.add(identity)
        for tag, key in (('error','errors'), ('failure','failed'), ('skipped','skipped')):
            if case.find(tag) is not None:
                counts[key] += 1
                break
        else:
            counts['passed'] += 1
    # Some collection errors are represented at suite level, not as ordinary cases.
    for suite in root.iter('testsuite'):
        if int(suite.get('errors', '0')) or int(suite.get('failures', '0')) or int(suite.get('skipped', '0')):
            if not any(counts[k] for k in ('failed','errors','skipped')):
                raise ValueError('JUnit summary reports nonpassing cases without case evidence')
    return counts


def run_group(repo, out, group, timeout):
    name, minimum, modules = group
    xml = out / (name+'.xml')
    command = [sys.executable, '-m', 'pytest', '-q', '-o', 'addopts=', '-p', 'no:cacheprovider', '--junitxml', str(xml), *('tests/'+m+'.py' for m in modules)]
    start = time.monotonic()
    result = {'group':name, 'minimumCases':minimum, 'command':command, 'junit':xml.name, 'problems':[], 'counts':None, 'returncode':None}
    print('MCA12E', name, 'BEGIN', flush=True)
    try:
        result['returncode'] = subprocess.run(command, cwd=repo, timeout=timeout, check=False).returncode
        if result['returncode']:
            result['problems'].append('pytest returned '+str(result['returncode']))
        counts = result['counts'] = junit_counts(xml)
        if counts['passed'] < minimum or any(counts[k] for k in ('failed','errors','skipped')):
            result['problems'].append('Minimum passing cases or zero-failure/error/skip contract not satisfied')
    except (OSError, ValueError, ET.ParseError, subprocess.TimeoutExpired) as exc:
        result['problems'].append(f'{type(exc).__name__}: {exc}')
    result['elapsedSeconds'] = round(time.monotonic()-start, 3)
    result['status'] = 'FAIL' if result['problems'] else 'PASS'
    print('MCA12E', name, result['status'], result['counts'], result['problems'], flush=True)
    return result


def run(repo, timeout):
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:8]
    out = repo/'runtime'/'reports'/'mcel_mount_acceptance'/stamp
    out.mkdir(parents=True, exist_ok=False)
    report = {'schema':SCHEMA, 'status':'INCOMPLETE', 'scope':'MCA12A-G combined infrastructure regression (including pilot and acquisition sparkle)', 'groups':[], 'staticProblems':[], 'limits':LIMITS}
    def save():
        path = out/'report.json'
        temp = out/'report.tmp'
        temp.write_text(json.dumps(report, indent=2)+'\n', encoding='utf-8')
        temp.replace(path)
    save()
    print('MCA12E BEGIN report='+str(out/'report.json'), flush=True)
    try:
        inventory = mcel_mount_inventory.inventory(repo)
        (out/'inventory.json').write_text(json.dumps(inventory, indent=2)+'\n', encoding='utf-8')
        report['staticProblems'] = inventory_problems(inventory)
    except (OSError, ValueError, SyntaxError, KeyError, StopIteration, TypeError) as exc:
        report['staticProblems'] = [f'{type(exc).__name__}: {exc}']
    print('MCA12E static', 'FAIL' if report['staticProblems'] else 'PASS', report['staticProblems'], flush=True)
    save()
    for group in GROUPS:
        report['groups'].append(run_group(repo,out,group,timeout))
        save()
    report['testTotals'] = {key:sum(g['counts'][key] for g in report['groups'] if g['counts'] is not None) for key in ('passed','failed','errors','skipped')}
    report['status'] = ('PASS_SCOPED_INFRASTRUCTURE' if not report['staticProblems'] and all(g['status']=='PASS' for g in report['groups']) else 'FAIL_INFRASTRUCTURE_ACCEPTANCE')
    save()
    print('MCA12E',report['status'],report['testTotals'],'report='+str(out/'report.json'),flush=True)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--timeout', type=int, default=900, help='Per-group timeout in seconds')
    args = parser.parse_args(argv)
    if args.timeout <= 0:
        parser.error('--timeout must be positive')
    return int(run(ROOT, args.timeout)['status'] != 'PASS_SCOPED_INFRASTRUCTURE')


if __name__ == '__main__':
    raise SystemExit(main())
