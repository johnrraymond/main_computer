"""MCA01 negative fixtures: no browser, pytest dependency, or live services."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

from main_computer.mcel_application_authority import (
    DISPATCH, REGISTRY_PY, SHELL_HTML, STATE,
    explicit_candidate, reconcile, route_inventory,
)


def fixture():
    app = {'id': 'demo', 'route': '/applications/demo', 'mount': 'semantic'}
    legacy = {'id': 'old', 'route': '/applications/old', 'mount': 'legacy'}
    registry = {'schema': 'mcel.applications-shell.registry.v1', 'apps': [app, legacy]}
    routes = {'routes': {'demo', 'old'}, 'aliases': {'old-alias': 'old'},
              'semantic': {'demo': {'target': 'demo', 'source': DISPATCH,
                                    'active': True, 'rendererResolved': True}},
              'legacy': {'old'}, 'semanticConstant': {'demo'}, 'findings': []}
    packages = [{'appId': 'demo', 'source': 'mcel_apps/demo/mcel.app.json', 'valid': True,
                 'candidate': False, 'acceptanceBindings': 'mcel_apps/demo/tests/bindings.json'}]
    truth = [{'appId': 'demo', 'surface': {'conformanceRequired': True, 'registryState': 'surface-aware'},
              'requirements': {'present': True}},
             {'appId': 'old', 'surface': {'conformanceRequired': False, 'registryState': 'legacy'}}]
    bindings = {'demo': ['demo.acceptance']}
    return registry, routes, packages, truth, bindings


class ReconciliationTests(unittest.TestCase):
    def setUp(self):
        self.registry, self.routes, self.packages, self.truth, self.bindings = fixture()

    def report(self):
        return reconcile(self.registry, self.routes, self.packages, self.truth, self.bindings)

    def assert_finding(self, code, app_id, severity='error'):
        report = self.report()
        self.assertIn((code, app_id, severity), [(f['code'], f['appId'], f['severity']) for f in report['findings']])
        if severity == 'error':
            self.assertEqual(report['status'], 'FAIL')

    def test_baseline_legacy_alias_and_semantic(self):
        self.assertEqual(self.report()['status'], 'PASS')
        self.assertEqual(self.report(), self.report())

    def test_missing_truth_enrollment(self):
        self.truth.pop(0)
        self.assert_finding('MISSING_TRUTH_ENROLLMENT', 'demo')

    def test_false_enrollment_and_legacy_classification(self):
        self.truth[0]['surface'] = {'conformanceRequired': False, 'registryState': 'legacy'}
        self.assert_finding('MISSING_TRUTH_ENROLLMENT', 'demo')
        self.assert_finding('TRUTH_CLASSIFICATION_MISMATCH', 'demo')

    def test_native_candidate_is_not_deployed_enrollment(self):
        self.truth[0]['surface'] = {'conformanceRequired': False, 'registryState': 'native-candidate'}
        self.assert_finding('TRUTH_CLASSIFICATION_MISMATCH', 'demo')

    def test_duplicate_identity_across_sections(self):
        self.registry['runtimeApps'] = [deepcopy(self.registry['apps'][0])]
        self.assert_finding('DUPLICATE_APP_ID', 'demo')

    def test_duplicate_route(self):
        self.registry['apps'][1]['route'] = '/applications/demo'
        self.assert_finding('DUPLICATE_APP_ROUTE', 'old')

    def test_unregistered_semantic_dispatch(self):
        self.routes['semantic']['rogue'] = {'target': 'rogue', 'source': DISPATCH, 'active': True}
        self.assert_finding('UNREGISTERED_SEMANTIC_ROUTE', 'rogue')
        self.assert_finding('SEMANTIC_ROUTE_NOT_ALLOWLISTED', 'rogue')

    def test_route_allowlisted_but_unregistered(self):
        self.routes['routes'].add('rogue')
        self.assert_finding('UNREGISTERED_CANONICAL_ROUTE', 'rogue')

    def test_registered_route_missing(self):
        self.routes['routes'].remove('demo')
        self.assert_finding('REGISTERED_ROUTE_MISSING', 'demo')

    def test_registered_route_without_implementation(self):
        del self.routes['semantic']['demo']
        self.assert_finding('ROUTE_IMPLEMENTATION_UNRESOLVED', 'demo')
        self.assert_finding('ROUTE_CLASSIFICATION_MISMATCH', 'demo')

    def test_route_classifier_conflict(self):
        self.registry['apps'][0]['mount'] = 'legacy'
        self.assert_finding('ROUTE_CLASSIFICATION_MISMATCH', 'demo')
        self.assert_finding('SEMANTIC_CONSTANT_MISMATCH', 'demo')

    def test_valid_legacy_alias_in_truth_is_diagnostic(self):
        self.truth.append({'appId': 'old-alias', 'surface': {'registryState': 'legacy'}})
        self.assert_finding('ALIAS_TRUTH_IDENTITY', 'old-alias', 'warning')
        self.assertEqual(self.report()['status'], 'PASS')

    def test_broken_alias(self):
        self.routes['aliases']['old-alias'] = 'unknown'
        self.assert_finding('INVALID_ALIAS', 'old-alias')

    def test_package_route_mismatch(self):
        self.packages[0]['nativeRoute'] = '/applications/other'
        self.assert_finding('PACKAGE_ROUTE_MISMATCH', 'demo')

    def test_package_without_identity(self):
        self.packages.append({'appId': 'orphan', 'source': 'mcel_apps/orphan/mcel.app.json', 'valid': True})
        self.assert_finding('PACKAGE_WITHOUT_CANONICAL_IDENTITY', 'orphan')

    def test_explicit_non_live_candidate(self):
        manifest = {'promotion': {'promotionExecuted': False}, 'projection': {
            'hostBoundRuntimeActive': False, 'liveRuntimeChanged': False}}
        self.assertTrue(explicit_candidate(manifest))
        self.assertFalse(explicit_candidate({}))
        self.packages.append({'appId': 'candidate', 'source': 'mcel_apps/candidate/mcel.app.json',
                              'valid': True, 'candidate': explicit_candidate(manifest)})
        self.assert_finding('UNDEPLOYED_PACKAGE_CANDIDATE', 'candidate', 'info')
        self.assertEqual(self.report()['status'], 'PASS')
        self.routes['routes'].add('candidate')
        self.assert_finding('PACKAGE_WITHOUT_CANONICAL_IDENTITY', 'candidate')

    def test_package_optional_for_generated_route(self):
        self.packages.clear()
        self.assertEqual(self.report()['status'], 'PASS')
        self.assertIsNone(self.report()['applications'][0]['package'])

    def test_release_scope_excludes_only_production_retired_identities(self):
        self.registry['apps'].append({'id': 'git-tools', 'route': '/applications/git-tools', 'mount': 'legacy'})
        self.routes['routes'].add('git-tools')
        self.truth.extend([{'appId': 'git-tools', 'surface': {}},
                           {'appId': 'website-builder', 'surface': {}}])
        self.bindings['website-builder'] = ['historical.acceptance']
        self.assertEqual(self.report()['status'], 'FAIL')
        scoped = reconcile(self.registry, self.routes, self.packages, self.truth,
                           self.bindings, release_scope=True)
        self.assertEqual(scoped['status'], 'PASS')
        self.assertEqual(scoped['retiredApplications'], ['git-tools', 'website-builder'])
        self.assertEqual(scoped['rawCanonicalCount'], 3)
        self.assertEqual(scoped['canonicalCount'], 2)
        self.assertEqual(scoped['truthInventoryCount'], 2)
        self.assertEqual([a['appId'] for a in scoped['applications']], ['demo', 'old'])
        self.truth.append({'appId': 'orphan', 'surface': {}})
        self.routes['legacy'].remove('old')
        scoped = reconcile(self.registry, self.routes, self.packages, self.truth,
                           self.bindings, release_scope=True)
        self.assertEqual(scoped['status'], 'FAIL')
        self.assertIn(('ORPHAN_TRUTH_IDENTITY', 'orphan'),
                      [(f['code'], f['appId']) for f in scoped['findings']])
        self.assertIn(('ROUTE_IMPLEMENTATION_UNRESOLVED', 'old'),
                      [(f['code'], f['appId']) for f in scoped['findings']])

    def test_stale_truth_identity(self):
        self.truth.append({'appId': 'orphan', 'surface': {}})
        self.assert_finding('ORPHAN_TRUTH_IDENTITY', 'orphan')

    def test_stale_acceptance_binding(self):
        self.bindings['orphan'] = ['orphan.acceptance']
        self.assert_finding('NONCANONICAL_ACCEPTANCE_ID', 'orphan')

    def test_rollback_is_not_unknown_application(self):
        self.routes['semantic']['demo'].update(active=False, routeMode='legacy')
        self.assert_finding('SEMANTIC_ROUTE_ROLLBACK_ACTIVE', 'demo', 'warning')
        self.assertEqual(self.report()['status'], 'PASS')
        self.assertEqual(self.report()['semanticActiveCount'], 0)


class RouteSourceTests(unittest.TestCase):
    """Mutate isolated copies of the real dispatcher; don't import or serve it."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        source = Path(__file__).resolve().parents[1]
        # Only the static authority and renderer source files are required.
        paths = [STATE, DISPATCH, REGISTRY_PY, SHELL_HTML]
        paths += [str(p.relative_to(source)) for p in (source / 'main_computer').glob('mcel*.py')]
        paths += [str(p.relative_to(source)) for p in (source / 'main_computer/web/applications/apps').glob('*.html')]
        for relative in set(paths):
            target = self.root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes((source / relative).read_bytes())

    def replace(self, path, before, after):
        target = self.root / path
        text = target.read_text(encoding='utf-8')
        self.assertIn(before, text)
        target.write_text(text.replace(before, after, 1), encoding='utf-8')

    def test_semantic_route_discovery_from_sources(self):
        data = route_inventory(self.root)
        self.assertIn('slh', data['semantic'])
        self.assertIn('worker', data['semantic'])
        self.assertEqual(data['semantic']['file-explorer']['target'], 'file-manager')
        self.assertTrue(data['semantic']['calculator']['rendererResolved'])
        self.assertIn('browser', data['legacy'])
        self.assertFalse(data['findings'])

    def test_injected_semantic_route_is_discovered(self):
        self.replace(DISPATCH, '_SEMANTIC_CANONICAL_APPLICATIONS = {',
                     '_SEMANTIC_CANONICAL_APPLICATIONS = {\n    "rogue": "calculator",')
        data = route_inventory(self.root)
        self.assertIn('rogue', data['semantic'])
        args = fixture()
        report = reconcile(args[0], data, args[2], args[3], args[4])
        self.assertTrue(any(f['code'] == 'UNREGISTERED_SEMANTIC_ROUTE' and f['appId'] == 'rogue' for f in report['findings']))

    def test_direct_semantic_route_is_discovered(self):
        self.replace(DISPATCH, '    # Native SLH application:',
                     '    if route_path == "/applications/rogue":\n'
                     '        from main_computer.mcel_wallet_application import render_wallet_page\n'
                     '        self._send_text(render_wallet_page())\n'
                     '        return\n    # Native SLH application:')
        data = route_inventory(self.root)
        self.assertTrue(data['semantic']['rogue']['rendererResolved'])

    def test_legacy_missing_pane_is_not_implemented(self):
        (self.root / 'main_computer/web/applications/apps/ai-control.html').unlink()
        self.assertNotIn('ai-control', route_inventory(self.root)['legacy'])

    def test_missing_renderer_source(self):
        (self.root / 'main_computer/mcel_calculator_expanded_host.py').unlink()
        data = route_inventory(self.root)
        self.assertFalse(data['semantic']['calculator']['rendererResolved'])
        self.assertTrue(any(f['code'] == 'ROUTE_RENDERER_UNRESOLVED' and f['appId'] == 'calculator' for f in data['findings']))

    def test_retired_worker_rollback_state_cannot_change_route(self):
        target = self.root / 'runtime/state/mcel_worker_canonical_route.json'
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text('{"schema":"mcel.worker.canonical-route.v1","mode":"legacy"}', encoding='utf-8')
        self.assertTrue(route_inventory(self.root)['semantic']['worker']['active'])


if __name__ == '__main__':
    unittest.main()
