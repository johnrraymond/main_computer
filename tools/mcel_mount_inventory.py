"""MCA12A: read-only infrastructure authority and duplication inventory.

Source evidence only. A completed audit is not mount or release certification.
Run with python -m tools.mcel_mount_inventory from the repository root.
"""
from __future__ import annotations

import argparse
import ast
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import uuid

from main_computer import mcel_application_authority as authority

SCHEMA = 'mcel.mount-inventory.v1'
JS = 'main_computer/web/applications/scripts/'
PYTHON = 'main_computer/'
ROOT = Path(__file__).resolve().parents[1]

# These are probes of existing implementations, not a second app registry.
# Registry membership and actual semantic dispatch are read from MCA01.
PROBES = {
    'navigation': {
        'history-write': r'\bhistory\s*\.\s*(?:pushState|replaceState)\s*\(',
        'history-listener': r'addEventListener\s*\(\s*[\'\"]popstate[\'\"]',
        'document-navigation': r'\blocation\s*\.\s*(?:(?:assign|replace)\s*\(|href\s*=(?!=))',
    },
    'mount': {
        'operational-mount': r'McelSemanticOperationalRuntime\s*\.\s*mount\s*\(',
        'canonical-layout-mount': r'\b(?:mountCanonicalLayoutTree|mountCanonical)\s*\(',
        'presentation-attachment': r'\battach_inert_presentation\s*\(',
    },
    'lifecycle': {
        'timer-registration': r'\bset(?:Interval|Timeout)\s*\(',
        'timer-release': r'\bclear(?:Interval|Timeout)\s*\(',
        'observer-registration': r'\bnew\s+(?:[\w.]+\.)?(?:MutationObserver|ResizeObserver|IntersectionObserver)\s*\(',
        'page-exit': r'addEventListener\s*\(\s*[\'\"](?:pagehide|beforeunload|unload)[\'\"]',
        'unmount-call': r'\.unmount\s*\(',
    },
}

# Explicit consolidation targets; a source anchor must actually exist.
# Alternative implementations are not automatically defects.
AREAS = {
    'registry': ([(authority.REGISTRY, r'"runtimeApps"'),
                  (authority.REGISTRY_PY, r'^def read_registry\('),
                  (authority.STATE, r'^APPLICATION_ROUTE_NAMES\s*='),
                  (authority.STATE, r'^APPLICATION_ROUTE_ALIASES\s*='),
                  (authority.DISPATCH, r'^_SEMANTIC_CANONICAL_APPLICATIONS\s*='),
                  (authority.SURFACE, r'conformanceRequired'),
                  (authority.REQUIREMENTS, r'const PAYLOAD = Object.freeze\(')],
                 'Reuse read_registry, MCA01 reconciliation and canonical route validation; derive route, alias and enrollment views from a common identity contract.'),
    'navigation': ([(PYTHON+'mcel_navigation_contract.py', r'^def resolve_destination\('),
                    (JS+'mcel-applications-shell.js', r'function (?:childHref|candidateHref|select|currentId)\('),
                    (JS+'mcel-applications-shell.js', r'frame\.addEventListener\("load"'),
                    (JS+'mcel-semantic-operational-runtime.js', r'history\.pushState\('),
                    (JS+'app-routing.js', r'history\.(?:pushState|replaceState)\(')],
                   'Shell owns application URLs; introduce validated child requests and view synchronization using existing destination contract; preserve standalone/preview and external browser isolation.'),
    'mount': ([(authority.DISPATCH, r'^def _is_mcel_native_shell_child\('),
               (authority.DISPATCH, r'^def _legacy_app_child_html\('),
               (PYTHON+'mcel_applications_shell_host.py', r'^def render_applications_shell_candidate\('),
               (JS+'mcel-semantic-operational-runtime.js', r'function mount\(root, ir'),
               (JS+'mcel-semantic-application-shell.js', r'function mount\(host, ir'),
               (PYTHON+'mcel_applications_registry.py', r'^def attach_inert_presentation\(')],
              'Reuse outer shell, operational runtime and native composition adapters; standardize bootstrap/root ownership without requiring identical domain renderers.'),
    'composition': ([(PYTHON+'mcel_knowledge/semantic_template_pipeline.py', r'^def (?:plan|verify)_semantic_workspace(?:_plan)?\('),
                     (JS+'mcel-semantic-layout-inference.js', r'function (?:inferWorkspaceLayout|mountCanonicalLayoutTree|mountWorkspacePlan)\('),
                     (JS+'mcel-tab-workspace.js', r'function mount\(')],
                    'Use the existing verified layout contracts; distinguish operational workspaces, native region mounts and domain-specific surfaces.'),
    'presentation': ([(PYTHON+'mcel_applications_registry.py', r'^def (?:resolve_presentation|_load_core_presentation|attach_inert_presentation)\('),
                      (JS+'mcel-unified-presentation-controller.js', r'function apply(?:Operational|Native)Presentation\('),
                      (JS+'mcel-application-presentation-registry.js', r'applyNativePresentation\('),
                      (JS+'mcel-mount-selftests.js', r'function (?:record|release)\(')],
                     'Keep existing shared controller and mount self-tests; certify one active presentation owner per root and preserve native versus operational entry points.'),
    'lifecycle': ([(JS+'mcel-semantic-operational-runtime.js', r'unmount:\s*\(\)\s*=>'),
                   (JS+'mcel-semantic-operational-runtime.js', r'function (?:renderRegion|installMonitorRefresh)\('),
                   (PYTHON+'mcel_signal_scheduler_rollout.py', r'^def start_certified\('),
                   (JS+'mcel-mount-selftests.js', r'function release\(')],
                  'Converge bootstrap, update and disposal registration; preserve existing certified scheduler rollout and domain resource lifetimes.'),
}


def source_hits(repo, path, pattern):
    source = (repo / path).read_text(encoding='utf-8')
    regex = re.compile(pattern)
    return [{'path': path, 'line': n, 'match': m.group(0),
             'excerpt': line[max(0, m.start()-65):m.end()+100].strip()}
            for n, line in enumerate(source.splitlines(), 1) for m in regex.finditer(line)]


def renderer_map(repo, routes):
    """Use MCA01 dispatcher helpers, not a hardcoded per-app host map."""
    tree = authority.tree(repo, authority.DISPATCH)
    dispatch = authority.function(tree, 'dispatch_get')
    blocks = [n for n in dispatch.body if isinstance(n, ast.If)]
    promoted = next(n for n in blocks if isinstance(n.test, ast.Compare)
                    and isinstance(n.test.left, ast.Name) and n.test.left.id == 'promoted')
    branch = next(n for n in promoted.body if isinstance(n, ast.If)
                  and isinstance(n.test, ast.Compare) and isinstance(n.test.left, ast.Name)
                  and n.test.left.id == 'name')
    named = {}
    while True:
        named[ast.literal_eval(branch.test.comparators[0])] = authority.renderer_imports(branch.body)
        if len(branch.orelse) == 1 and isinstance(branch.orelse[0], ast.If):
            branch = branch.orelse[0]
        else:
            fallback = authority.renderer_imports(branch.orelse)
            break
    result = {}
    for app, info in routes['semantic'].items():
        target = info['target']
        if app in named or app in routes['semanticConstant'] and app != 'slh':
            imports = named.get(target, fallback)
        else:
            imports = [pair for block in blocks if app in authority.exact_routes(block.test)
                       for pair in authority.renderer_imports(block.body)]
        result[app] = imports
    for app in ('browser', 'desktop'):
        if app == 'desktop':
            result[app] = [(m, f) for block in blocks for m, f in authority.renderer_imports(block.body)
                           if f == 'render_applications_shell_candidate']
        else:
            result[app] = [pair for block in blocks if app in authority.exact_routes(block.test)
                           for pair in authority.renderer_imports(block.body)]
    return {app: sorted(set(pairs)) for app, pairs in result.items()}


def inventory(repo: Path) -> dict:
    repo = repo.resolve()
    registry = json.loads((repo / authority.REGISTRY).read_text(encoding='utf-8'))
    route_data = authority.route_inventory(repo)
    renderers = renderer_map(repo, route_data)
    apps = []
    errors = []
    for section in ('apps', 'runtimeApps'):
        for row in registry.get(section, []):
            app = row['id']
            pairs = renderers.get(app, [])
            hosts = []
            if pairs:
                for mod, fn in pairs:
                    path = mod.replace('.', '/')+'.py'
                    definition = authority.function(authority.tree(repo, path), fn)
                    hosts.append({'path': path, 'renderer': fn, 'line': definition.lineno})
            elif app in route_data['legacy']:
                path = authority.DISPATCH
                definition = authority.function(authority.tree(repo, path), '_legacy_app_child_html')
                hosts.append({'path': path, 'renderer': definition.name, 'line': definition.lineno})
            else:
                errors.append('Unresolved host: '+app)
            if len(hosts) != 1:
                errors.append('Expected one statically recognized canonical host: '+app)
            if app in route_data['semantic'] and not route_data['semantic'][app]['rendererResolved']:
                errors.append('MCA01 renderer unresolved: '+app)
            host_hits = {kind: [] for group in PROBES.values() for kind in group}
            # Restrict evidence to the actual renderer body, not unrelated preview methods.
            for host in hosts:
                definition = authority.function(authority.tree(repo, host['path']), host['renderer'])
                for group in PROBES.values():
                    for kind, pattern in group.items():
                        host_hits[kind].extend(h for h in source_hits(repo, host['path'], pattern)
                                               if definition.lineno <= h['line'] <= definition.end_lineno)
            apps.append({'appId': app, 'classification': row['mount'], 'registrySection': section,
                         'route': row['route'], 'canonicalHosts': hosts,
                         'packageSourcePresent': (repo/'mcel_apps'/app/'application.js').is_file(),
                         'hostEvidence': host_hits, 'runtimeConformance': 'NOT_TESTED'})
    ids = [a['appId'] for a in apps]
    if len(ids) != len(set(ids)) or set(ids) != route_data['routes']:
        errors.append('Registry and route membership disagree or duplicate identities exist')
    if set(route_data['semantic']) != {a['appId'] for a in apps if a['classification']=='semantic'}:
        errors.append('Registry and actual semantic route membership disagree')
    if route_data['semanticConstant'] != set(route_data['semantic']):
        errors.append('SEMANTIC_APPS constant and semantic dispatch disagree')
    if any(alias in ids or target not in ids for alias, target in route_data['aliases'].items()):
        errors.append('Alias conflicts with registry or has unresolved target')
    errors.extend(str(x) for x in route_data['findings'])
    areas = {}
    for area, (anchors, action) in AREAS.items():
        evidence = []
        for path, pattern in anchors:
            found = source_hits(repo, path, pattern)
            if not found:
                errors.append(f'Missing {area} anchor: {path}: {pattern}')
            evidence.extend(found[:3])
        areas[area] = {'anchors': evidence, 'proposedAction': action, 'runtimeConformance': 'NOT_TESTED'}
    # Broad candidate scan. Matches are lexical, not proof of active execution.
    paths = sorted({str(p.relative_to(repo).as_posix()) for p in (repo/JS).rglob('*.js')}
                   | {h['path'] for a in apps for h in a['canonicalHosts']})
    nav = [dict(h, kind=kind) for path in paths for kind, pattern in PROBES['navigation'].items()
           for h in source_hits(repo, path, pattern)]
    # Compare actual declarations rather than merely counting text occurrences.
    contract_path = PYTHON+'mcel_navigation_contract.py'
    def assignment(tree, name):
        return next(n.value for n in tree.body if isinstance(n, ast.Assign) and
                    any(isinstance(t, ast.Name) and t.id == name for t in n.targets))
    state_expr = assignment(authority.tree(repo, authority.STATE), 'APPLICATION_TASK_MANAGER_TABS')
    dispatch_expr = assignment(authority.tree(repo, authority.DISPATCH), '_SEMANTIC_TASK_TABS')
    shared_state = ast.unparse(state_expr) == 'frozenset(TASK_MANAGER_VIEW_TABS)'
    shared_dispatch = ast.unparse(dispatch_expr) == 'TASK_MANAGER_VIEW_TABS'
    shared = authority.literal(authority.tree(repo, contract_path), 'TASK_MANAGER_VIEW_TABS') if shared_state or shared_dispatch else {}
    declared_tabs = shared if shared_state else ast.literal_eval(state_expr)
    dispatch_tabs = shared if shared_dispatch else ast.literal_eval(dispatch_expr)
    findings = []
    if set(declared_tabs) != set(dispatch_tabs):
        findings.append({'code': 'TASK_SUBROUTE_DECLARATION_DRIFT', 'status': 'STATIC_CONFIRMED',
                         'onlyAdmission': sorted(set(declared_tabs)-set(dispatch_tabs)),
                         'onlySemanticDispatch': sorted(set(dispatch_tabs)-set(declared_tabs)),
                         'evidence': source_hits(repo, authority.STATE, r'^APPLICATION_TASK_MANAGER_TABS\s*=')+
                                     source_hits(repo, authority.DISPATCH, r'^_SEMANTIC_TASK_TABS\s*=')})
    shell = JS+'mcel-applications-shell.js'
    runtime = JS+'mcel-semantic-operational-runtime.js'
    nav_host = PYTHON+'mcel_semantic_other_apps_host.py'
    nav_anchors = [(shell, r'history\.pushState\('), (shell, r'frame\.addEventListener\("load"'),
                   (runtime, r'global\.history\.pushState\('),
                   (nav_host, r'"operations": "/applications/task-manager/operations"')]
    evidence = [h for p, pattern in nav_anchors for h in source_hits(repo, p, pattern)]
    if all(source_hits(repo, p, pattern) for p, pattern in nav_anchors):
        findings.append({'code': 'TASK_SHELL_AND_CHILD_HISTORY_WRITERS', 'status': 'STATIC_CONFIRMED',
                         'evidence': evidence, 'runtimeImpact': 'NOT_TESTED',
                         'action': 'Converge embedded navigation with shell ownership; preserve standalone navigation and test same-app view continuity.'})
    if shared_state and shared_dispatch:
        findings.append({'code': 'TASK_SUBROUTE_SHARED_AUTHORITY', 'status': 'STATIC_CONFIRMED',
                         'evidence': source_hits(repo, contract_path, r'^TASK_MANAGER_VIEW_TABS\s*=')+
                                     source_hits(repo, authority.STATE, r'^APPLICATION_TASK_MANAGER_TABS\s*=')+
                                     source_hits(repo, authority.DISPATCH, r'^_SEMANTIC_TASK_TABS\s*=')})
    bridge_anchors = [(shell, r'function registerViewNavigation\('),
                      (shell, r'function requestNavigation\('),
                      (runtime, r'viewRegistration\.requestNavigation\('),
                      (runtime, r'parentShell\.registerViewNavigation\(')]
    if all(source_hits(repo, p, pattern) for p, pattern in bridge_anchors):
        findings.append({'code': 'TASK_SHELL_VIEW_BRIDGE_PRESENT', 'status': 'STATIC_CONFIRMED',
                         'evidence': [h for p, pattern in bridge_anchors for h in source_hits(repo, p, pattern)],
                         'runtimeImpact': 'NOT_TESTED'})
    # Fingerprint evidence sources for reproducibility, not deployment attestation.
    fingerprints = sorted(set(paths) | {authority.REGISTRY} |
                          {p for anchors, _ in AREAS.values() for p, _ in anchors})
    return {'schema': SCHEMA, 'status': 'AUDIT_INCOMPLETE' if errors else 'STATIC_INVENTORY_COMPLETE',
            'counts': {'registryIdentities': len(apps), 'classifications': dict(Counter(a['classification'] for a in apps)),
                       'distinctCanonicalHostRenderers': len({(h['path'],h['renderer']) for a in apps for h in a['canonicalHosts']}),
                       'navigationCandidateSites': len(nav)},
            'applications': sorted(apps, key=lambda x:x['appId']), 'aliases': route_data['aliases'],
            'infrastructure': areas, 'findings': findings, 'navigationCandidates': nav,
            'sourceSha256': {p: hashlib.sha256((repo/p).read_bytes()).hexdigest() for p in fingerprints},
            'errors': errors,
            'limits': ['Static lexical probes may include comments, diagnostic or unused code; no claim of active execution.',
                       'Host probes inspect renderer bodies, not transitive dependencies or generated browser HTML.',
                       'No browser, live service, performance, security or lifecycle acceptance; no application changes.',
                       'MCA01 truth and requirements reconciliation remains a separate acceptance authority.']}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', type=Path, default=ROOT)
    args = parser.parse_args(argv)
    repo = args.repo.resolve()
    try:
        report = inventory(repo)
    except (OSError, ValueError, SyntaxError, KeyError, StopIteration, TypeError) as exc:
        report = {'schema': SCHEMA, 'status': 'AUDIT_INCOMPLETE', 'counts': {},
                  'errors': [f'{type(exc).__name__}: {exc}']}
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:8]
    out = repo/'runtime'/'reports'/'mcel_mount_inventory'/stamp/'report.json'
    out.parent.mkdir(parents=True, exist_ok=False)
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False)+'\n', encoding='utf-8')
    print('MCA12A', report['status'], json.dumps(report['counts'], sort_keys=True))
    for error in report['errors']:
        print('MCA12A ERROR', error)
    print('MCA12A report='+str(out))
    return int(bool(report['errors']))


if __name__ == '__main__':
    raise SystemExit(main())
