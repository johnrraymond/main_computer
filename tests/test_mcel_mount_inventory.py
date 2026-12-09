"""MCA12A static inventory; no browser or services required."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tools import mcel_mount_inventory as audit

ROOT = Path(__file__).resolve().parents[1]


class MountInventoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = audit.inventory(ROOT)
        cls.apps = {a['appId']: a for a in cls.report['applications']}

    def test_inventory_covers_registry_and_resolves_hosts(self):
        registry = json.loads((ROOT / audit.authority.REGISTRY).read_text(encoding='utf-8'))
        self.assertEqual(set(self.apps), {a['id'] for s in ('apps', 'runtimeApps') for a in registry[s]})
        self.assertEqual(self.report['status'], 'STATIC_INVENTORY_COMPLETE', self.report['errors'])
        self.assertTrue(all(len(a['canonicalHosts']) == 1 for a in self.apps.values()))

    def test_shared_workspace_renderer(self):
        for app in ('task-manager', 'code-editor', 'file-explorer'):
            self.assertEqual(self.apps[app]['canonicalHosts'][0]['renderer'], 'render_semantic_page')

    def test_operational_and_native_paths_are_distinguished(self):
        self.assertTrue(self.apps['task-manager']['hostEvidence']['operational-mount'])
        self.assertTrue(self.apps['chat-console']['hostEvidence']['canonical-layout-mount'])
        self.assertFalse(self.apps['chat-console']['hostEvidence']['operational-mount'])

    def test_aliases_are_not_extra_identities(self):
        for alias, canonical in self.report['aliases'].items():
            self.assertNotIn(alias, self.apps)
            self.assertIn(canonical, self.apps)

    def test_no_runtime_certification(self):
        self.assertEqual(set(self.report['infrastructure']), set(audit.AREAS))
        self.assertTrue(all(a['runtimeConformance']=='NOT_TESTED' for a in self.apps.values()))
        self.assertTrue(all(a['runtimeConformance']=='NOT_TESTED' for a in self.report['infrastructure'].values()))

    def test_navigation_candidate_source_attribution(self):
        hits = self.report['navigationCandidates']
        self.assertTrue(any(h['kind']=='history-write' and h['path'].endswith('mcel-applications-shell.js') for h in hits))
        self.assertTrue(any(h['kind']=='history-write' and h['path'].endswith('mcel-semantic-operational-runtime.js') for h in hits))
        self.assertTrue(all(h['line']>0 and h['path'] in self.report['sourceSha256'] for h in hits))

    def test_missing_anchor_fails_static_inventory(self):
        real = audit.source_hits
        def miss(repo, path, pattern):
            if path.endswith('mcel_navigation_contract.py'):
                return []
            return real(repo, path, pattern)
        with patch.object(audit, 'source_hits', side_effect=miss):
            report = audit.inventory(ROOT)
        self.assertEqual(report['status'], 'AUDIT_INCOMPLETE')
        self.assertTrue(any('Missing navigation anchor' in e for e in report['errors']))

    def test_unsupported_repository_writes_failure_report(self):
        with tempfile.TemporaryDirectory() as temp:
            repo = Path(temp)
            self.assertEqual(audit.main(['--repo', str(repo)]), 1)
            output = list(repo.glob('runtime/reports/mcel_mount_inventory/*/report.json'))
            self.assertEqual(len(output), 1)
            self.assertEqual(json.loads(output[0].read_text())['status'], 'AUDIT_INCOMPLETE')

    def test_source_probe_does_not_execute_content(self):
        with tempfile.TemporaryDirectory() as temp:
            repo = Path(temp)
            (repo/'probe.js').write_text('// comment\nwindow.history.pushState(null, "", "/applications/demo");\n', encoding='utf-8')
            hits = audit.source_hits(repo, 'probe.js', audit.PROBES['navigation']['history-write'])
            self.assertEqual([(h['line'], h['match']) for h in hits], [(2, 'history.pushState(')])


if __name__ == '__main__':
    unittest.main()
