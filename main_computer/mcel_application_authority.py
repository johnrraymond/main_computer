"""MCA01: read-only reconciliation of existing application authorities.

No authority is modified; the shell inventory is the identity baseline, not
proof of the implementation. Route evidence is static source evidence, not a
live mount or security witness. No runtime/acceptance proof is admitted here.
"""
from __future__ import annotations

import ast
from collections import Counter
import json
from pathlib import Path
import re
from typing import Any

REGISTRY = 'tools/fixtures/mcel_semantic_applications_shell/registry.json'
REGISTRY_PY = 'main_computer/mcel_applications_registry.py'
STATE = 'main_computer/viewport_state.py'
DISPATCH = 'main_computer/viewport_route_dispatch.py'
BINDINGS = 'main_computer/mcel_acceptance_bindings.json'
SURFACE = 'main_computer/web/applications/scripts/mcel-app-surface-registry.js'
REQUIREMENTS = 'main_computer/web/applications/scripts/mcel-requirements-registry.js'
SHELL_HTML = 'main_computer/web/applications.html'
SLUG = re.compile(r'^[a-z][a-z0-9-]*$')
SCHEMA = 'mcel.application-authority-audit.v1'


def issue(code, app_id, source, expected, observed, *, severity='error'):
    return dict(code=code, appId=app_id, source=source, expected=expected,
                observed=observed, severity=severity)


def tree(repo, path):
    return ast.parse((repo / path).read_text(encoding='utf-8'), filename=path)


def assignment(module, name):
    matches = [s.value for s in module.body if isinstance(s, ast.Assign)
               and any(isinstance(t, ast.Name) and t.id == name for t in s.targets)]
    if len(matches) != 1:
        raise ValueError(f'Expected exactly one assignment to {name}')
    return matches[0]


def literal(module, name):
    value = assignment(module, name)
    if isinstance(value, ast.Dict):
        keys = [ast.literal_eval(k) for k in value.keys]
        if len(keys) != len(set(keys)):
            raise ValueError(f'Duplicate keys in {name}')
    if isinstance(value, ast.Set):
        values = [ast.literal_eval(k) for k in value.elts]
        if len(values) != len(set(values)):
            raise ValueError(f'Duplicate members in {name}')
    return ast.literal_eval(value)


def function(module, name):
    matches = [n for n in module.body if isinstance(n, ast.FunctionDef) and n.name == name]
    if len(matches) != 1:
        raise ValueError(f'Expected exactly one function {name}')
    return matches[0]


def names(node):
    return {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}


def renderer_imports(nodes):
    """Find renderer imports actually called in the given dispatch branch."""
    calls = {n.func.id for body in nodes for n in ast.walk(body)
             if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
    return [(n.module, a.name) for body in nodes for n in ast.walk(body)
            if isinstance(n, ast.ImportFrom) and n.module and n.module.startswith('main_computer.')
            for a in n.names if (a.asname or a.name) in calls and a.name.startswith('render_')]


def exact_routes(test):
    """Only exact top-level canonical paths, not diagnostic/subview prefixes."""
    paths = set()
    for n in ast.walk(test):
        if not isinstance(n, ast.Compare) or not isinstance(n.left, ast.Name) or n.left.id != 'route_path':
            continue
        if len(n.ops) != 1:
            continue
        try:
            value = ast.literal_eval(n.comparators[0])
        except (ValueError, TypeError):
            continue
        if isinstance(n.ops[0], ast.Eq) and isinstance(value, str):
            paths.add(value)
        elif isinstance(n.ops[0], ast.In) and isinstance(value, (set, list, tuple)):
            paths.update(v for v in value if isinstance(v, str))
    return {p.split('/')[-1] for p in paths if re.fullmatch(r'/applications/[a-z][a-z0-9-]*', p)}


def route_inventory(repo: Path):
    """Inspect the actual canonical dispatcher and its renderer declarations.

    Unsupported changes to the dispatcher shape are reported, not guessed.
    This is deliberately not a general Python control-flow interpreter.
    """
    findings = []
    state = tree(repo, STATE)
    routes = literal(state, 'APPLICATION_ROUTE_NAMES')
    aliases = literal(state, 'APPLICATION_ROUTE_ALIASES')
    registry_py = tree(repo, REGISTRY_PY)
    semantic_constant = assignment(registry_py, 'SEMANTIC_APPS')
    if not (isinstance(semantic_constant, ast.Call) and isinstance(semantic_constant.func, ast.Name)
            and semantic_constant.func.id == 'frozenset' and len(semantic_constant.args) == 1):
        raise ValueError('Unsupported SEMANTIC_APPS declaration')
    duplicate_inventory = set(ast.literal_eval(semantic_constant.args[0]))
    dispatch = tree(repo, DISPATCH)
    mapping = literal(dispatch, '_SEMANTIC_CANONICAL_APPLICATIONS')
    selector = function(dispatch, '_semantic_canonical_route')
    get = function(dispatch, 'dispatch_get')
    if '_SEMANTIC_CANONICAL_APPLICATIONS' not in names(selector):
        raise ValueError('Semantic route map no longer used by selector')
    dispatch_blocks = [n for n in get.body if isinstance(n, ast.If)]
    promoted = [n for n in dispatch_blocks if isinstance(n.test, ast.Compare)
                and isinstance(n.test.left, ast.Name) and n.test.left.id == 'promoted']
    if len(promoted) != 1 or '_semantic_canonical_route' not in names(get):
        raise ValueError('Canonical promoted dispatch branch not found')
    # Verify named render branches and the workbench fallback against source.
    branches = [n for n in promoted[0].body if isinstance(n, ast.If) and
                isinstance(n.test, ast.Compare) and isinstance(n.test.left, ast.Name) and n.test.left.id == 'name']
    renderers = {}
    fallback = []
    for branch in branches:
        while True:
            test = branch.test
            if not (isinstance(test, ast.Compare) and len(test.ops) == 1 and isinstance(test.ops[0], ast.Eq)):
                raise ValueError('Unsupported canonical renderer branch')
            target = ast.literal_eval(test.comparators[0])
            renderers[target] = renderer_imports(branch.body)
            if len(branch.orelse) == 1 and isinstance(branch.orelse[0], ast.If):
                branch = branch.orelse[0]
            else:
                fallback = renderer_imports(branch.orelse)
                break
    fallback_targets = set()
    if len(fallback) == 1:
        module, _ = fallback[0]
        fallback_targets = set(literal(tree(repo, module.replace('.', '/') + '.py'), 'APPS'))

    def validate_renderer(app_id, imports):
        if len(imports) != 1:
            findings.append(issue('ROUTE_RENDERER_UNRESOLVED', app_id, DISPATCH,
                                  'one called renderer', imports))
            return False
        module, name = imports[0]
        path = module.replace('.', '/') + '.py'
        try:
            function(tree(repo, path), name)
        except (OSError, SyntaxError, ValueError) as exc:
            findings.append(issue('ROUTE_RENDERER_UNRESOLVED', app_id, path,
                                  name, str(exc)))
            return False
        return True

    semantic = {}
    for app_id, target in sorted(mapping.items()):
        imports = renderers.get(target, fallback if target in fallback_targets else [])
        semantic[app_id] = {'target': target, 'source': DISPATCH,
                            'rendererResolved': validate_renderer(app_id, imports), 'active': True}
    # SLH (and future direct semantic branches) bypasses the promoted selector.
    # Preview routes have reserved mcel-semantic-* names, not canonical IDs.
    # Browser has a separate non-semantic backend host by design.
    for branch in dispatch_blocks:
        imports = renderer_imports(branch.body)
        if not imports:
            continue
        for app_id in sorted(exact_routes(branch.test)):
            if app_id.startswith('mcel-semantic-') or app_id in {'mcel-semantic-shell', 'browser'}:
                continue
            if not any('mcel_' in module for module, _ in imports):
                continue
            if app_id in semantic:
                findings.append(issue('DUPLICATE_SEMANTIC_ROUTE', app_id, DISPATCH,
                                      'one canonical semantic route owner', 'map and direct branch'))
            semantic[app_id] = {'target': app_id, 'source': DISPATCH,
                                'rendererResolved': validate_renderer(app_id, imports), 'active': True}
    # Legacy route evidence is the allowlist, the generic dispatch fallback and
    # launcher markup. It is not proof that a browser mounts the legacy pane.
    legacy_dispatch = '_legacy_app_child_html' in names(get) and '_application_route_target' in names(get)
    markup = (repo / SHELL_HTML).read_text(encoding='utf-8')
    launchers = set(re.findall(r'\bdata-app="([a-z][a-z0-9-]*)"', markup))
    includes = set(re.findall(r'@include\s+applications/apps/([a-z][a-z0-9-]*)\.html', markup))
    legacy = {app_id for slug in includes
              if (repo / f'main_computer/web/applications/apps/{slug}.html').is_file()
              for app_id in [aliases.get(slug, slug)] if app_id in launchers} if legacy_dispatch else set()
    if legacy_dispatch and 'webgl' in launchers and '@game-bundle surface' in markup:
        legacy.add('webgl')
    browser = next((b for b in dispatch_blocks if 'browser' in exact_routes(b.test)
                    and renderer_imports(b.body)), None)
    if browser is not None and validate_renderer('browser', renderer_imports(browser.body)):
        legacy.add('browser')
    if 'render_applications_shell_candidate' in names(get):
        legacy.add('desktop')
    return {'routes': set(routes), 'aliases': aliases, 'semantic': semantic,
            'legacy': legacy, 'semanticConstant': duplicate_inventory, 'findings': findings}


def explicit_candidate(manifest):
    """Only recognize explicit non-live package metadata, not missing routes alone."""
    promotion = manifest.get('promotion') or {}
    projection = manifest.get('projection') or {}
    return (promotion.get('promotionExecuted') is False and
            projection.get('hostBoundRuntimeActive') is False and
            projection.get('liveRuntimeChanged') is False)


def retired_application_ids():
    """Project the existing production retirement boundaries, not a release waiver.

    Historical registry entries and fixtures remain valid for diagnostics.
    A redirect or retired API must not create an independent release obligation.
    """
    from main_computer.revision_service.cutover import retired_path
    from main_computer.web_studio_retirement import replacement, retired_api
    retired = set()
    if retired_path('/applications/git-tools') and retired_path('/api/applications/git'):
        retired.add('git-tools')
    if (replacement('/applications/website-builder') == '/applications/web-studio'
            and retired_api('/api/applications/website-builder')
            and retired_api('/api/applications/websites')):
        retired.add('website-builder')
    return frozenset(retired)


def reconcile(registry, route_data, packages, truth, bindings, *, release_scope=False):
    """Pure, deterministic inventory comparison; usable with isolated fixtures."""
    retired = retired_application_ids() if release_scope else frozenset()
    findings = list(route_data.get('findings', []))
    def add(code, app, source, expected, observed, severity='error'):
        findings.append(issue(code, app, source, expected, observed, severity=severity))
    apps = {}
    route_owners = {}
    for section in ('apps', 'runtimeApps'):
        rows = registry.get(section, [])
        if not isinstance(rows, list):
            add('INVALID_REGISTRY_SECTION', None, REGISTRY, 'list', section)
            continue
        for row in rows:
            if not isinstance(row, dict) or not isinstance(row.get('id'), str) or not SLUG.fullmatch(row['id']):
                add('INVALID_APP_ID', None, REGISTRY, 'valid app slug', row)
                continue
            app_id = row['id']
            if app_id in apps:
                add('DUPLICATE_APP_ID', app_id, REGISTRY, 'one identity', section)
                continue
            apps[app_id] = row
            route = row.get('route')
            expected = '/applications' if app_id == 'desktop' else '/applications/' + app_id
            if route != expected:
                add('NONCANONICAL_ROUTE', app_id, REGISTRY, expected, route)
            if isinstance(route, str):
                if route in route_owners:
                    add('DUPLICATE_APP_ROUTE', app_id, REGISTRY, 'one route owner', route_owners[route])
                route_owners[route] = app_id
    if registry.get('schema') != 'mcel.applications-shell.registry.v1':
        add('REGISTRY_SCHEMA_INVALID', None, REGISTRY, 'mcel.applications-shell.registry.v1', registry.get('schema'))
    canonical = set(apps)
    routes = route_data['routes']
    semantics = route_data['semantic']
    aliases = route_data['aliases']
    for alias, target in sorted(aliases.items()):
        if alias in canonical or target not in canonical or target not in routes or alias in routes:
            add('INVALID_ALIAS', alias, STATE, 'alias outside canonical inventory with canonical target', target)
    for app_id in sorted(routes - canonical):
        add('UNREGISTERED_CANONICAL_ROUTE', app_id, STATE, 'canonical identity', 'route allowlisted')
    for app_id in sorted(set(semantics) - canonical):
        add('UNREGISTERED_SEMANTIC_ROUTE', app_id, DISPATCH, 'canonical identity', semantics[app_id]['target'])
    for app_id in sorted(set(semantics) - routes):
        add('SEMANTIC_ROUTE_NOT_ALLOWLISTED', app_id, DISPATCH, 'canonical route allowlist entry', 'missing')
    declared = {a for a, r in apps.items() if r.get('mount') == 'semantic'}
    for app_id in sorted(declared ^ route_data['semanticConstant']):
        add('SEMANTIC_CONSTANT_MISMATCH', app_id, REGISTRY_PY, app_id in declared,
            app_id in route_data['semanticConstant'])
    package_map = {}
    for p in packages:
        app_id = p.get('appId')
        if not app_id:
            add('PACKAGE_ID_UNRESOLVED', None, p['source'], 'valid package identity', p.get('errors', []))
            continue
        if app_id in package_map:
            add('DUPLICATE_PACKAGE_ID', app_id, p['source'], 'one package', package_map[app_id]['source'])
        package_map[app_id] = p
        if p.get('nativeRoute') is not None and app_id in apps and p['nativeRoute'] != apps[app_id].get('route'):
            add('PACKAGE_ROUTE_MISMATCH', app_id, p['source'], apps[app_id].get('route'), p['nativeRoute'])
        if not p.get('valid'):
            add('PACKAGE_CATALOG_INVALID', app_id, p['source'], 'valid catalog record', p.get('errors', []))
        if app_id not in canonical:
            if p.get('candidate') and app_id not in semantics and app_id not in routes and app_id not in aliases:
                add('UNDEPLOYED_PACKAGE_CANDIDATE', app_id, p['source'], 'not live', 'explicit non-live metadata', 'info')
            else:
                add('PACKAGE_WITHOUT_CANONICAL_IDENTITY', app_id, p['source'], 'canonical identity or explicit candidate', 'missing')
    by_truth = {}
    for t in truth:
        app_id = t['appId']
        if app_id in by_truth:
            add('DUPLICATE_TRUTH_ID', app_id, SURFACE, 'one truth identity', 'duplicate')
        by_truth[app_id] = t
    for app_id in sorted(set(by_truth) - canonical - retired):
        if app_id in aliases:
            add('ALIAS_TRUTH_IDENTITY', app_id, SURFACE, aliases[app_id], app_id, 'warning')
        elif package_map.get(app_id, {}).get('candidate') and app_id not in routes and app_id not in semantics:
            add('CANDIDATE_TRUTH_IDENTITY', app_id, SURFACE, 'noncanonical candidate', app_id, 'info')
        else:
            add('ORPHAN_TRUTH_IDENTITY', app_id, SURFACE, 'canonical identity or explicit candidate', app_id)
    for app_id in sorted(set(bindings) - canonical - retired):
        if not (package_map.get(app_id, {}).get('candidate') and app_id not in routes and app_id not in semantics):
            add('NONCANONICAL_ACCEPTANCE_ID', app_id, BINDINGS, 'canonical identity', aliases.get(app_id, 'unknown'))
    inventory = []
    for app_id, app in sorted(apps.items()):
        if app_id in retired:
            add('RETIRED_APPLICATION_OUTSIDE_RELEASE', app_id, DISPATCH,
                'production retirement', 'historical identity retained', 'info')
            continue
        mount = app.get('mount')
        semantic = semantics.get(app_id)
        t = by_truth.get(app_id, {})
        surface = t.get('surface', {})
        package = package_map.get(app_id)
        if app_id not in routes:
            add('REGISTERED_ROUTE_MISSING', app_id, STATE, 'allowlisted route', 'missing')
        if mount not in {'semantic', 'legacy', 'overview'} or (mount == 'overview') != (app_id == 'desktop'):
            add('INVALID_MOUNT_CLASSIFICATION', app_id, REGISTRY, 'semantic/legacy or desktop overview', mount)
        if (mount == 'semantic') != bool(semantic):
            add('ROUTE_CLASSIFICATION_MISMATCH', app_id, [REGISTRY, DISPATCH], mount,
                'semantic' if semantic else 'not semantic')
        if not semantic and app_id not in route_data['legacy']:
            add('ROUTE_IMPLEMENTATION_UNRESOLVED', app_id, DISPATCH, 'source-backed route', 'missing')
        if semantic and not semantic['active']:
            add('SEMANTIC_ROUTE_ROLLBACK_ACTIVE', app_id, semantic['source'], 'promoted', semantic.get('routeMode'), 'warning')
        if mount == 'semantic' or semantic:
            if not t:
                add('MISSING_TRUTH_ENROLLMENT', app_id, SURFACE, 'conformanceRequired=true', 'absent')
            elif surface.get('conformanceRequired') is not True:
                add('MISSING_TRUTH_ENROLLMENT', app_id, SURFACE, 'conformanceRequired=true', False)
            if surface.get('registryState') in {'legacy', 'native-candidate'}:
                add('TRUTH_CLASSIFICATION_MISMATCH', app_id, SURFACE, 'deployed semantic route', surface['registryState'])
            if not t.get('requirements', {}).get('present'):
                add('REQUIREMENTS_REGISTRY_MISSING', app_id, REQUIREMENTS, 'requirements enrollment', 'absent', 'warning')
            if not bindings.get(app_id) and not (package or {}).get('acceptanceBindings'):
                add('ACCEPTANCE_ENROLLMENT_NOT_OBSERVED', app_id, BINDINGS, 'binding declaration', 'absent', 'warning')
        inventory.append({'appId': app_id, 'route': app.get('route'), 'declaredMount': mount,
                          'routeEvidence': semantic or {'source': DISPATCH, 'legacyOrOverviewObserved': app_id in route_data['legacy']},
                          'package': package, 'truthKnown': bool(t), 'surface': surface or None,
                          'requirementsRegistered': bool(t.get('requirements', {}).get('present')),
                          'domainAdapterRegistered': bool(t.get('adapter', {}).get('registered')),
                          'acceptanceBindings': sorted(bindings.get(app_id, []))})
    findings.sort(key=lambda x: (x['appId'] or '', x['code'], json.dumps(x, sort_keys=True)))
    counts = Counter(f['severity'] for f in findings)
    return {'schema': SCHEMA, 'status': 'FAIL' if counts['error'] else 'PASS',
            'canonicalCount': len(inventory), 'semanticDeclaredCount': len(declared - retired),
            'semanticRouteCount': len(set(semantics) - retired), 'semanticActiveCount': sum(bool(s['active']) for a, s in semantics.items() if a not in retired),
            'packageCount': len(packages), 'truthInventoryCount': sum(t['appId'] not in retired for t in truth),
            **({'retiredApplications': sorted(retired), 'rawCanonicalCount': len(apps)} if release_scope else {}),
            'findingCounts': dict(sorted(counts.items())), 'aliases': dict(sorted(aliases.items())),
            'applications': inventory, 'findings': findings}


def audit(repo: Path, *, node=None, release_scope=False):
    """Collect existing authorities without changing them or admitting live proof."""
    from main_computer.mcel_application_packages import build_application_package_catalog
    from main_computer.mcel_truth_audit import run_truth_gate
    repo = repo.resolve()
    registry = json.loads((repo / REGISTRY).read_text(encoding='utf-8'))
    route_data = route_inventory(repo)
    catalog = build_application_package_catalog(repo)
    packages = []
    for p in catalog.packages:
        manifest = json.loads((repo / p.manifest).read_text(encoding='utf-8')) if p.valid else {}
        packages.append({'appId': p.app_id, 'source': p.manifest, 'valid': p.valid,
                         'candidate': explicit_candidate(manifest), 'acceptanceBindings': p.acceptance_bindings,
                         'nativeRoute': manifest.get('nativeRoute'),
                         'errors': [e.to_dict() for e in p.errors]})
    for e in catalog.errors:
        route_data['findings'].append(issue('PACKAGE_CATALOG_ERROR', None, e.path, 'valid catalog', e.to_dict()))
    result = run_truth_gate(repo=repo, runtime_evidence=None, acceptance_evidence=None,
                            now='2000-01-01T00:00:00Z', max_evidence_age_ms=0, node_executable=node)
    for entry in result['loaderDiagnostics']:
        if entry['status'] != 'loaded':
            route_data['findings'].append(issue('TRUTH_AUTHORITY_LOAD_FAILED', None, entry['path'], 'loaded', entry.get('error')))
    bindings = {}
    for binding in json.loads((repo / BINDINGS).read_text(encoding='utf-8'))['bindings']:
        bindings.setdefault(binding['appId'], []).append(binding['id'])
    report = reconcile(registry, route_data, packages, result['truthSnapshot']['apps'], bindings, release_scope=release_scope)
    report['scope'] = 'static-source-inventory-and-declared-enrollment-only'
    report['limits'] = ['No live route requests, browser mounts, functional tests or security tests.',
                        'No acceptance/runtime proof admitted; no certification decision.',
                        'Route recognition covers the current dispatcher patterns; unsupported structures require auditor review.',
                        'Package acceptance binding presence is not proof of executable or sufficient tests.']
    return report
