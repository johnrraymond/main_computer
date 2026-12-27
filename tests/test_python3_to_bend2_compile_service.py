"""Standard compile command: receipt resolution and stage chaining."""
import json
import os
from pathlib import Path
import tempfile
import time
import unittest

from tools.python3_to_bend2 import compile_service


def write_report(root, relative, name, report, mtime):
    folder = Path(root) / relative / name
    folder.mkdir(parents=True)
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
