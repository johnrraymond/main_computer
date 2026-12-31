"""Standard compile command: receipt resolution and stage chaining."""
import json
import os
from pathlib import Path
import tempfile
import time
import unittest

from tools.python3_to_bend2 import compile_service


def write_report(root, relative, name, report, mtime, payload=0):
    folder = Path(root) / relative / name
    folder.mkdir(parents=True)
    if payload:
        (folder / 'full').mkdir()
        (folder / 'full' / 'linked.bin').write_bytes(b'x' * payload)
    receipt = folder / 'report.json'
    receipt.write_text(json.dumps(report), encoding='utf-8')
    os.utime(receipt, (mtime, mtime))
    return folder


class CompileServiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.now = time.time()

    def tearDown(self):
        self.tmp.cleanup()

    def test_explicit_paths_pass_through_unchanged(self):
        seen = {}

        def fake_sid03(argv):
            seen['argv'] = argv
            return 0

        code = compile_service.main(
            ['--service', 'slh',
             '--run', 'runtime/reports/python3_to_bend2_b03d/111-aaaaaaaa',
             '--resume', 'runtime/reports/python3_to_bend2_sid03/run-bbbb'],
            root=self.root, sid03_main=fake_sid03)
        self.assertEqual(code, 0)
        self.assertEqual(seen['argv'], [
            '--service', 'slh',
            '--run', 'runtime/reports/python3_to_bend2_b03d/111-aaaaaaaa',
            '--resume', 'runtime/reports/python3_to_bend2_sid03/run-bbbb'])

    def test_resume_resolves_newest_reusable_run(self):
        write_report(self.root, compile_service.SID03_REPORTS, 'run-old',
                     {'status': 'SLH_COMPONENT_BUILT_NOT_LINKED_NOT_CERTIFIED'}, self.now - 100)
        newest = write_report(self.root, compile_service.SID03_REPORTS, 'run-new',
                              {'status': 'SLH_PARTITIONED_ELF_BUILT_NOT_CERTIFIED'}, self.now)
        write_report(self.root, compile_service.SID03_REPORTS, 'run-planned',
                     {'status': 'SLH_PARTITION_PLAN_VERIFIED_NOT_NATIVE_CERTIFIED'}, self.now + 100)
        self.assertEqual(compile_service.resolve_resume(self.root), newest)

    def test_no_reusable_run_means_full_build(self):
        write_report(self.root, compile_service.SID03_REPORTS, 'run-failed',
                     {'status': 'FAILED'}, self.now)
        self.assertIsNone(compile_service.resolve_resume(self.root))

    def test_drifted_emission_triggers_fresh_emit(self):
        # A retained emission whose receipt cannot verify against this tree.
        write_report(self.root, compile_service.B03D_REPORTS, '111-aaaaaaaa',
                     {'service': 'slh', 'status': compile_service.EMITTED}, self.now)
        emitted = self.root / compile_service.B03D_REPORTS / '222-bbbbbbbb'
        seen = {}

        def fake_emit(root, service='slh'):
            return emitted

        def fake_sid03(argv):
            seen['argv'] = argv
            return 0

        code = compile_service.main(['--service', 'slh', '--source-only'],
                                    root=self.root, emit=fake_emit, sid03_main=fake_sid03)
        self.assertEqual(code, 0)
        self.assertEqual(seen['argv'], [
            '--service', 'slh',
            '--run', 'runtime/reports/python3_to_bend2_b03d/222-bbbbbbbb', '--source-only'])

    def test_emit_only_stops_before_native(self):
        emitted = self.root / compile_service.B03D_REPORTS / '222-bbbbbbbb'

        def forbidden_sid03(argv):
            raise AssertionError('native stage must not run under --emit-only')

        code = compile_service.main(['--service', 'slh', '--emit-only', '--fresh'],
                                    root=self.root, emit=lambda root, service='slh': emitted,
                                    sid03_main=forbidden_sid03)
        self.assertEqual(code, 0)


    def _retention_tree(self):
        old = self.now - 86400
        built = {'service': 'slh',
                 'status': 'SLH_PARTITIONED_ELF_BUILT_NOT_CERTIFIED'}
        self.newest_built = write_report(
            self.root, compile_service.SID03_REPORTS, 'run-newest-built',
            built, old + 300, payload=1000)
        self.older_built = write_report(
            self.root, compile_service.SID03_REPORTS, 'run-older-built',
            built, old + 200, payload=2000)
        self.failed = write_report(
            self.root, compile_service.SID03_REPORTS, 'run-failed',
            {'service': 'slh', 'status': 'FULL_PARTITIONED_BUILD_BLOCKED'},
            old + 100, payload=4000)
        self.planned = write_report(
            self.root, compile_service.SID03_REPORTS, 'run-planned',
            {'service': 'slh',
             'status': 'SLH_PARTITION_PLAN_VERIFIED_NOT_NATIVE_CERTIFIED'},
            old, payload=500)
        self.other_service = write_report(
            self.root, compile_service.SID03_REPORTS, 'run-seh-built',
            {'service': 'seh',
             'status': 'SEH_PARTITIONED_ELF_BUILT_NOT_CERTIFIED'},
            old - 100, payload=8000)
        self.unattributed = write_report(
            self.root, compile_service.SID03_REPORTS, 'run-legacy-failed',
            {'status': 'FAILED'}, old - 200, payload=16000)

    def test_retention_keeps_newest_built_and_other_services(self):
        self._retention_tree()
        summary = compile_service.prune_reports(self.root, 'slh', keep=1)
        # Discriminative: newest built survives, superseded SLH runs go,
        # another service and an unattributable legacy run are untouched.
        self.assertTrue(self.newest_built.is_dir())
        self.assertFalse(self.older_built.exists())
        self.assertFalse(self.failed.exists())
        self.assertFalse(self.planned.exists())
        self.assertTrue(self.other_service.is_dir())
        self.assertTrue(self.unattributed.is_dir())
        self.assertEqual(len(summary['removed']), 3)
        self.assertGreaterEqual(summary['freed_bytes'], 2000 + 4000 + 500)
        self.assertEqual(summary['failures'], [])

    def test_retention_keep_two_keeps_two_built(self):
        self._retention_tree()
        compile_service.prune_reports(self.root, 'slh', keep=2)
        self.assertTrue(self.newest_built.is_dir())
        self.assertTrue(self.older_built.is_dir())
        self.assertFalse(self.failed.exists())
        self.assertFalse(self.planned.exists())

    def test_retention_never_deletes_newest_run_or_recent_receipt(self):
        self._retention_tree()
        # A just-finished failed run is newest overall; a second run whose
        # receipt was touched seconds ago may still be in progress.
        newest_failed = write_report(
            self.root, compile_service.SID03_REPORTS, 'run-just-failed',
            {'service': 'slh', 'status': 'FAILED'},
            self.now - 30, payload=100)
        in_progress = write_report(
            self.root, compile_service.SID03_REPORTS, 'run-in-progress',
            {'service': 'slh', 'status': 'FAILED'},
            self.now - 60, payload=100)
        compile_service.prune_reports(self.root, 'slh', keep=1)
        self.assertTrue(newest_failed.is_dir())
        self.assertTrue(in_progress.is_dir())
        self.assertTrue(self.newest_built.is_dir())
        self.assertFalse(self.older_built.exists())

    def test_retention_prunes_emissions_and_qualify_receipts(self):
        old = self.now - 86400
        emitted = {'service': 'slh', 'status': compile_service.EMITTED}
        newest_emission = write_report(
            self.root, compile_service.B03D_REPORTS, '300-cccccccc',
            emitted, old + 200, payload=100)
        older_emission = write_report(
            self.root, compile_service.B03D_REPORTS, '200-bbbbbbbb',
            emitted, old + 100, payload=100)
        hub_emission = write_report(
            self.root, compile_service.B03D_REPORTS, '100-aaaaaaaa',
            {'status': compile_service.EMITTED}, old, payload=100)
        receipts = [write_report(
            self.root, compile_service.QUALIFY_REPORTS, f'run-q{i}',
            {'service': 'slh', 'status': 'SLH_ELF_QUALIFIED_NOT_CERTIFIED'},
            old + i * 100, payload=10) for i in range(5)]
        compile_service.prune_reports(self.root, 'slh', keep=1)
        self.assertTrue(newest_emission.is_dir())
        self.assertFalse(older_emission.exists())
        # Legacy Hub emission (no service field) is not SLH's to delete.
        self.assertTrue(hub_emission.is_dir())
        # Qualify receipts keep the newest few even at keep=1.
        self.assertEqual([r.is_dir() for r in receipts],
                         [False, False, True, True, True])

    def test_successful_compile_prunes_failed_compile_does_not(self):
        self._retention_tree()
        code = compile_service.main(
            ['--service', 'slh',
             '--run', 'runtime/reports/python3_to_bend2_b03d/111-aaaaaaaa'],
            root=self.root, sid03_main=lambda argv: 2)
        self.assertEqual(code, 2)
        self.assertTrue(self.older_built.is_dir())
        code = compile_service.main(
            ['--service', 'slh',
             '--run', 'runtime/reports/python3_to_bend2_b03d/111-aaaaaaaa'],
            root=self.root, sid03_main=lambda argv: 0)
        self.assertEqual(code, 0)
        self.assertTrue(self.newest_built.is_dir())
        self.assertFalse(self.older_built.exists())

    def test_probe_weak_memo_values_forwards_part(self):
        seen = {}
        code = compile_service.main(
            ['--service', 'slh', '--probe-weak-memo-values',
             '--run', 'runtime/reports/python3_to_bend2_b03d/111-aaaaaaaa'],
            root=self.root, sid03_main=lambda argv: seen.update(argv=argv) or 0)
        self.assertEqual(code, 0)
        self.assertIn('--weak-memo-values', seen['argv'])
        self.assertEqual(seen['argv'][-2:], ['--probe-part', '3'])


if __name__ == '__main__':
    unittest.main()
