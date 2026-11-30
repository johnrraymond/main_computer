"""Report-only MCA01 acceptance runner; no pytest or browser required."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
import time

from main_computer.mcel_application_authority import audit

ROOT = Path(__file__).resolve().parents[1]
REPORT_ROOT = Path('runtime/reports/mcel_application_authority_acceptance')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--stage', choices=['MCA01'], default='MCA01')
    parser.add_argument('--node', help='Explicit Node executable (otherwise use existing MCEL resolver)')
    args = parser.parse_args(argv)
    start = time.monotonic()
    stamp = datetime.now(timezone.utc)
    run = ROOT / REPORT_ROOT / f'{stamp:%Y%m%dT%H%M%S}_{time.time_ns()}'
    run.mkdir(parents=True, exist_ok=False)
    report = {'schema': 'mcel.application-authority-acceptance.v1', 'stage': args.stage,
              'startedAt': stamp.isoformat(), 'status': 'BLOCKED'}
    try:
        print('MCA01 isolated-fixtures BEGIN', flush=True)
        result = subprocess.run([sys.executable, '-m', 'unittest', 'discover', '-v',
                                 '-s', 'tests', '-p', 'test_mcel_application_authority.py'],
                                cwd=ROOT, capture_output=True, text=True, encoding='utf-8',
                                errors='replace', timeout=120)
        log = result.stdout + result.stderr
        (run / 'fixtures.txt').write_text(log, encoding='utf-8')
        # unittest returns success for zero tests; require an actual nonempty run.
        import re
        count = re.search(r'Ran (\d+) tests?', log)
        n = int(count.group(1)) if count else 0
        fixture_ok = result.returncode == 0 and n > 0
        report['fixtures'] = {'status': 'PASS' if fixture_ok else 'FAIL',
                              'testCount': n, 'returnCode': result.returncode, 'log': 'fixtures.txt'}
        print(f'MCA01 isolated-fixtures {report["fixtures"]["status"]} tests={n}', flush=True)
        print('MCA01 repository-inventory BEGIN', flush=True)
        inventory = audit(ROOT, node=args.node)
        report['inventory'] = inventory
        print(f'MCA01 repository-inventory {inventory["status"]} canonical={inventory["canonicalCount"]} '
              f'semantic={inventory["semanticRouteCount"]} active={inventory["semanticActiveCount"]} '
              f'packages={inventory["packageCount"]} truth={inventory["truthInventoryCount"]}', flush=True)
        for finding in inventory['findings']:
            print(f'MCA01 {finding["severity"].upper()} {finding["appId"] or "repository"} '
                  f'{finding["code"]} expected={json.dumps(finding["expected"], ensure_ascii=True)} '
                  f'observed={json.dumps(finding["observed"], ensure_ascii=True)}', flush=True)
        report['status'] = 'PASS' if fixture_ok and inventory['status'] == 'PASS' else 'FAIL'
    except Exception as exc:
        report['blocker'] = {'type': type(exc).__name__, 'message': str(exc)}
        print(f'MCA01 BLOCKED {type(exc).__name__}: {exc}', flush=True)
    finally:
        report['elapsedMs'] = round((time.monotonic() - start) * 1000)
        destination = run / 'report.json'
        destination.write_text(json.dumps(report, indent=2, sort_keys=True, ensure_ascii=True) + '\n', encoding='utf-8')
        print(f'MCA01 {report["status"]} report={destination}', flush=True)
    return {'PASS': 0, 'FAIL': 1, 'BLOCKED': 2}[report['status']]


if __name__ == '__main__':
    raise SystemExit(main())
