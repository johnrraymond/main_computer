"""SID03F qualification harness: resolution, comparison, negative control."""
import hashlib
import json
import os
from pathlib import Path
import tempfile
import time
import unittest

from tools.python3_to_bend2 import compile_service, sid03_qualify

FAKE_ELF = """#!/usr/bin/env python3
import runpy, sys
sys.argv = ['service-elf'] + sys.argv[1:]
runpy.run_module('main_computer.stable_hub', run_name='__main__')
"""

MUTATED_ELF = """#!/usr/bin/env python3
import sys
print('{"ok": false, "mutated": true}')
"""


def write_build(root, service, status, elf_text, mtime, digest=True):
    folder = Path(root) / sid03_qualify.SID03_REPORTS / f'run-{service}-{int(mtime)}'
    (folder / 'full').mkdir(parents=True)
    elf = folder / 'full' / 'linked.bin'
    elf.write_text(elf_text, encoding='utf-8')
    elf.chmod(0o755)
    sha = hashlib.sha256(elf.read_bytes()).hexdigest()
    report = {'service': service, 'status': status,
              'binary': {'sha256': sha if digest else '0' * 64}}
    receipt = folder / 'report.json'
    receipt.write_text(json.dumps(report), encoding='utf-8')
    os.utime(receipt, (mtime, mtime))
    return folder, report


class QualifyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.now = time.time()
        # Oracle imports the entry module from the repository tree.
        self.repo = Path(__file__).resolve().parents[1]

    def tearDown(self):
        self.tmp.cleanup()

    def test_resolve_built_picks_newest_matching_service(self):
        write_build(self.root, 'stable_hub',
                    'STABLE_HUB_PARTITIONED_ELF_BUILT_NOT_CERTIFIED',
                    FAKE_ELF, self.now - 100)
        newest, _ = write_build(
            self.root, 'stable_hub',
            'STABLE_HUB_PARTITIONED_ELF_BUILT_NOT_CERTIFIED',
            FAKE_ELF, self.now)
        write_build(self.root, 'seh', 'SEH_PARTITIONED_ELF_BUILT_NOT_CERTIFIED',
                    FAKE_ELF, self.now + 100)
        write_build(self.root, 'stable_hub',
                    'STABLE_HUB_PARTITION_PLAN_VERIFIED_NOT_NATIVE_CERTIFIED',
                    FAKE_ELF, self.now + 200)
        folder, report = sid03_qualify.resolve_built(self.root, 'stable_hub')
        self.assertEqual(folder, newest)
        self.assertIsNone(sid03_qualify.resolve_built(self.root, 'slh'))

    def test_compare_negative_control(self):
        expected = {'exit': 0, 'stdout': '{"ok": true}', 'stderr_last': '',
                    'probes': {}}
        mutated = dict(expected, stdout='{"ok": false}')
        self.assertEqual(sid03_qualify.compare(expected, expected), [])
        self.assertEqual(sid03_qualify.compare(expected, mutated), ['stdout'])

    def test_fake_elf_qualifies_against_oracle(self):
        folder, report = write_build(
            self.root, 'stable_hub',
            'STABLE_HUB_PARTITIONED_ELF_BUILT_NOT_CERTIFIED',
            FAKE_ELF, self.now)
        receipt = sid03_qualify.run_qualification(
            self.repo, 'stable_hub', folder, report, timeout=60)
        self.assertEqual(receipt['status'],
                         'STABLE_HUB_ELF_QUALIFIED_NOT_CERTIFIED')
        self.assertEqual(receipt['passed'], receipt['total'])
        self.assertEqual(receipt['total'], 4)

    def test_mutated_elf_fails_qualification(self):
        folder, report = write_build(
            self.root, 'stable_hub',
            'STABLE_HUB_PARTITIONED_ELF_BUILT_NOT_CERTIFIED',
            MUTATED_ELF, self.now)
        receipt = sid03_qualify.run_qualification(
            self.repo, 'stable_hub', folder, report, timeout=60)
        self.assertEqual(receipt['status'],
                         'STABLE_HUB_ELF_QUALIFICATION_FAILED')
        self.assertLess(receipt['passed'], receipt['total'])

    def test_digest_mismatch_blocks(self):
        folder, report = write_build(
            self.root, 'stable_hub',
            'STABLE_HUB_PARTITIONED_ELF_BUILT_NOT_CERTIFIED',
            FAKE_ELF, self.now, digest=False)
        receipt = sid03_qualify.run_qualification(
            self.repo, 'stable_hub', folder, report, timeout=60)
        self.assertEqual(receipt['status'],
                         'STABLE_HUB_ELF_QUALIFICATION_BLOCKED')
        self.assertEqual(receipt['cases'], [])

    def test_compile_qualify_dispatch(self):
        seen = {}

        def fake_qualify(argv, root=None):
            seen['argv'] = argv
            seen['root'] = root
            return 0

        code = compile_service.main(
            ['--service', 'stable-hub', '--qualify', '--keep-runs', '2'],
            root=self.root, qualify_main=fake_qualify)
        self.assertEqual(code, 0)
        self.assertEqual(seen['argv'],
                         ['--service', 'stable_hub', '--keep-runs', '2'])

    def test_cases_declared_for_all_services(self):
        for service in ('slh', 'stable_hub', 'seh'):
            names = [case[0] for case in sid03_qualify.cases_for(service)] \
                if service != 'seh' else None
            if service == 'seh':
                # Bound-key case needs cryptography, present in the guest.
                try:
                    names = [case[0] for case in
                             sid03_qualify.cases_for(service)]
                except ImportError:
                    self.skipTest('cryptography unavailable backend')
            self.assertGreaterEqual(len(names), 3, service)


if __name__ == '__main__':
    unittest.main()


def test_trace_summary_names_events_and_top_targets(tmp_path):
    (tmp_path / 'bridge-trace.jsonl').write_text(
        '{"event":"submit","target":421,"pending":3}\n'
        '{"event":"submit","target":421,"pending":4}\n'
        '{"event":"claim","target":421,"pending":4}\n')
    summary = sid03_qualify._trace_summary(tmp_path, 120)
    assert "'submit': 2" in summary and 'pending=4' in summary
    assert '(421, 2)' in summary
