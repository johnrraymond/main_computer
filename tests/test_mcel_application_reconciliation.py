"""Isolated fixtures exercise MCA14 gates without touching production files."""
import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from tools.mcel_application_reconciliation import LEDGER, path_state, reconcile, scan, validate_ledger


class TestMCA14(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.retired = 'main_computer/web/applications/scripts/worker.js'
        self.module = 'main_computer/mcel_worker_route_promotion.py'
        self.old = b'old controller'
        self.ledger = {'schema': 'mcel.application-retirement-ledger.v1', 'completed': ['worker'], 'deferred': ['email', 'slh'], 'retired': [self.row(self.retired), self.row(self.module)]}
        self.authority = {'status': 'FAIL', 'applications': [{'appId': 'worker', 'declaredMount': 'semantic', 'routeEvidence': {'active': True, 'rendererResolved': True}, 'package': {'valid': True}, 'surface': {'conformanceRequired': True}, 'requirementsRegistered': True, 'acceptanceBindings': ['worker.test']}], 'findings': [{'appId': 'email', 'severity': 'error'}]}

    def row(self, p):
        return {'path': p, 'appId': 'worker', 'originalSha256': [hashlib.sha256(self.old).hexdigest()], 'originalBytes': len(self.old)}

    def write(self, p, data):
        path = self.root / p
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data if isinstance(data, bytes) else data.encode())
        return path

    def audit(self):
        return reconcile(self.root, self.ledger, authority_loader=lambda root, node=None: self.authority)

    def test_real_ledger(self):
        ledger = json.loads(LEDGER.read_text())
        validate_ledger(ledger)
        self.assertEqual(len(ledger['retired']), 115)
        self.assertEqual(len(ledger['completed']), 12)
        self.assertEqual(sum(r['originalBytes'] for r in ledger['retired']), 1785158)

    def test_absence_and_deferred_failure(self):
        report = self.audit()
        self.assertEqual(report['status'], 'PASS')
        self.assertEqual(report['deletionStates'], {'ABSENT': 2})
        self.assertEqual(report['authority']['status'], 'FAIL')
        self.assertEqual(report['grossKnownAbsentBytes'], 2 * len(self.old))

    def test_restored_original(self):
        self.write(self.retired, self.old)
        report = self.audit()
        self.assertEqual(report['status'], 'FAIL')
        self.assertTrue(report['deletions'][0]['matchesOriginal'])

    def test_restored_modified(self):
        self.write(self.retired, 'new content')
        report = self.audit()
        self.assertEqual(report['status'], 'FAIL')
        self.assertFalse(report['deletions'][0]['matchesOriginal'])

    def test_direct_include_and_import(self):
        self.write('main_computer/web/applications.html', '<!-- @include applications/scripts/worker.js -->')
        self.write('main_computer/start.py', 'from main_computer.mcel_worker_route_promotion import foo')
        report = self.audit()
        self.assertEqual(report['status'], 'FAIL')
        self.assertEqual({r['kind'] for r in report['directProductionReferences']}, {'direct-import', 'direct-include'})

    def test_reference_review_not_mount_proof(self):
        self.write('main_computer/foo.py', f'path = "{self.retired}"')
        report = self.audit()
        self.assertEqual(report['status'], 'REVIEW_REQUIRED')
        self.assertEqual(len(report['productionReferencesForReview']), 1)

    def test_fixture_reference_separate(self):
        self.write('tools/fixtures/old/test.py', f'path = "{self.retired}"')
        self.write('mcel_apps/worker/tests/test_example.py', f'path = "{self.retired}"')
        report = self.audit()
        self.assertEqual(report['status'], 'PASS')
        self.assertEqual({r['scope'] for r in report['references']}, {'test-or-fixture'})

    def test_no_substring_false_positive(self):
        self.write('main_computer/example.js', '"fixtures/scripts/worker.js"; "applications/scripts/worker.js.backup"; "mcel-marketplace-worker.js";')
        self.assertEqual(self.audit()['references'], [])

    def test_candidate_inventory_is_not_deletion(self):
        self.write('main_computer/web/applications/scripts/mcel-worker-shadow.js', '// diagnostic')
        self.write('main_computer/web/applications.html', '<!-- @include applications/scripts/mcel-worker-shadow.js -->')
        report = self.audit()
        self.assertEqual(report['status'], 'REVIEW_REQUIRED')
        self.assertEqual(len(report['desktopCandidateIncludes']), 1)
        self.assertTrue((self.root / report['desktopCandidateIncludes'][0]['path']).exists())

    def test_authority_enrollment_failure(self):
        self.authority['applications'][0]['surface']['conformanceRequired'] = False
        self.assertEqual(self.audit()['status'], 'FAIL')

    def test_missing_package(self):
        self.authority['applications'][0]['package'] = None
        self.assertEqual(self.audit()['status'], 'FAIL')

    def test_unrelated_error_is_not_suppressed(self):
        self.authority['findings'].append({'appId': None, 'severity': 'error'})
        self.assertEqual(self.audit()['status'], 'FAIL')

    def test_unsafe_ledger_paths_rejected(self):
        for p in ('../escape', '/absolute', 'C:/abs', 'foo/../bar', 'a\\b'):
            ledger = copy.deepcopy(self.ledger)
            ledger['retired'][0]['path'] = p
            with self.assertRaises(ValueError):
                validate_ledger(ledger)

    def test_duplicate_retirement_rejected(self):
        self.ledger['retired'].append(self.row(self.retired.upper()))
        with self.assertRaises(ValueError):
            validate_ledger(self.ledger)

    def test_nonregular_path_is_not_absent(self):
        (self.root / self.retired).mkdir(parents=True)
        self.assertEqual(path_state(self.root, self.retired)['state'], 'NOT_REGULAR_FILE')
        self.assertEqual(self.audit()['status'], 'FAIL')

    def test_symlink_is_not_absent(self):
        target = self.write('target.txt', 'do not read')
        link = self.root / self.retired
        link.parent.mkdir(parents=True, exist_ok=True)
        try:
            link.symlink_to(target)
        except (OSError, NotImplementedError):
            self.skipTest('symlink creation unavailable')
        self.assertEqual(path_state(self.root, self.retired)['state'], 'UNSAFE_PATH')
        self.assertEqual(self.audit()['status'], 'FAIL')

    def test_bad_encoding_is_not_silent_pass(self):
        self.write('main_computer/unreadable.py', b'\xff\xff')
        self.assertEqual(self.audit()['status'], 'REVIEW_REQUIRED')
        self.assertEqual(len(self.audit()['scanErrors']), 1)

    def test_generated_patch_history_is_not_source(self):
        self.write('tools/patching/reports/new_patch_runs/run/bundle/main_computer/old.py', f'path = "{self.retired}"')
        self.write('tools/patching/live.py', f'path = "{self.retired}"')
        self.write('main_computer/reports/live.py', f'path = "{self.retired}"')
        messages = []
        report = reconcile(self.root, self.ledger, authority_loader=lambda root, node=None: self.authority, progress=messages.append)
        self.assertEqual(report['scannedFileCount'], 2)
        self.assertEqual(report['generatedSourceExclusions'], ['tools/patching/reports'])
        self.assertEqual({r['source'] for r in report['references']}, {'tools/patching/live.py', 'main_computer/reports/live.py'})
        self.assertTrue(any('excluding generated patch history:' in msg for msg in messages))
        self.assertTrue(any('source scan BEGIN' in msg for msg in messages))
        self.assertTrue(any('MCA01 authority BEGIN' in msg for msg in messages))
        self.assertTrue(any('MCA01 authority END' in msg for msg in messages))

    def test_slh_retired_package_relative_path(self):
        target = 'mcel_apps/slh/network/application.js'
        self.write('mcel_apps/slh/application.js', 'load("./network/application.js")')
        report = scan(self.root, [self.row(target)], ['slh'])
        self.assertEqual([(r['source'], r['target']) for r in report['references']], [('mcel_apps/slh/application.js', target)])

    def test_slh_retired_renderer_symbol_and_short_import(self):
        target = 'main_computer/mcel_slh_network_host.py'
        self.write('main_computer/consumer.py', 'from main_computer import mcel_slh_network_host\nrender_network_slh_page()')
        report = scan(self.root, [self.row(target)], ['slh'])
        self.assertEqual([r['target'] for r in report['references']], [target, target])
        self.assertTrue(all(r['scope'] == 'production-tree' for r in report['references']))

    def test_slh_contract_names_do_not_match_other_apps(self):
        target = 'mcel_apps/slh/contracts/domain.js'
        self.write('mcel_apps/worker/mcel.app.json', '{"domain":"contracts/domain.js"}')
        self.write('mcel_apps/slh/tests/test_example.py', 'path = "contracts/domain.js"')
        report = scan(self.root, [self.row(target)], ['slh'])
        self.assertEqual(len(report['references']), 1)
        self.assertEqual(report['references'][0]['scope'], 'test-or-fixture')
