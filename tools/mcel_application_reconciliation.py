"""MCA14: read-only source reconciliation. Writes only its runtime report.
No deployment, deletion, network, test execution or certification is performed.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import time

LEDGER = Path(__file__).with_name('mcel_application_retirement_ledger.json')
ROOT = Path(__file__).resolve().parents[1]
SHELL = 'main_computer/web/applications.html'
WEB_PREFIX = 'main_computer/web/'
TEXT_SUFFIXES = {'.py', '.js', '.mjs', '.cjs', '.ts', '.tsx', '.jsx', '.html', '.css', '.json', '.md', '.toml', '.yaml', '.yml', '.ps1', '.sh', '.txt'}
SKIP = {'.git', '__pycache__', 'node_modules', '.venv', 'venv', '.pytest_cache', 'runtime', 'dist', 'build'}
# Generated patch-run bundles contain historical copies, not current sources.
GENERATED_SOURCE_EXCLUSIONS = {'tools/patching/reports'}
REPARSE = getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 0x400)
INCLUDE = re.compile(r'@include\s+([^\s<>]+)')
CANDIDATE = re.compile(r'(?:^|[-_])(?:candidate|shadow|rollback|promotion)(?:[-_.]|$)', re.I)
# Unique former SLH entry points can also be referenced via short imports.
SLH_RETIRED_SYMBOLS = {
    'main_computer/mcel_slh_network_host.py': ('mcel_slh_network_host', 'compile_network_slh_application', 'render_network_slh_page'),
    'tools/mcel_slh_target_tabs_patch_builder.py': ('mcel_slh_target_tabs_patch_builder', 'tools.mcel_slh_target_tabs_patch_builder'),
}
APP_MARKERS = {'file-explorer': ('file-explorer', 'file-manager'), 'chat-console': ('chat-console',), 'task-manager': ('task-manager',)}


def safe_relative(value):
    p = PurePosixPath(value)
    if not value or '\\' in value or p.is_absolute() or any(x in ('', '.', '..') for x in value.split('/')) or ':' in value:
        raise ValueError(f'Invalid ledger path: {value!r}')
    return p


def is_link(info):
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, 'st_file_attributes', 0) & REPARSE)


def path_state(root, relative):
    p = root
    for part in safe_relative(relative).parts:
        p = p / part
        try:
            info = p.lstat()
        except FileNotFoundError:
            return {'state': 'ABSENT'}
        except OSError as exc:
            return {'state': 'UNREADABLE', 'error': str(exc)}
        if is_link(info):
            return {'state': 'UNSAFE_PATH', 'component': str(p.relative_to(root))}
    if not stat.S_ISREG(info.st_mode):
        return {'state': 'NOT_REGULAR_FILE'}
    try:
        return {'state': 'PRESENT', 'bytes': info.st_size, 'sha256': hashlib.sha256(p.read_bytes()).hexdigest()}
    except OSError as exc:
        return {'state': 'UNREADABLE', 'error': str(exc)}


def validate_ledger(ledger):
    if ledger['schema'] != 'mcel.application-retirement-ledger.v1':
        raise ValueError('Unknown retirement ledger schema')
    completed = set(ledger['completed'])
    if not completed or completed & set(ledger['deferred']):
        raise ValueError('Invalid completed/deferred scope')
    seen = set()
    for row in ledger['retired']:
        path = str(safe_relative(row['path']))
        if path.casefold() in seen or row['appId'] not in completed:
            raise ValueError(f'Duplicate or out-of-scope retirement: {path}')
        seen.add(path.casefold())
        if not row['originalSha256'] or not all(re.fullmatch('[0-9a-f]{64}', h) for h in row['originalSha256']):
            raise ValueError(f'Invalid source digest: {path}')
        if row['originalBytes'] is not None and (type(row['originalBytes']) is not int or row['originalBytes'] < 0):
            raise ValueError(f'Invalid original size: {path}')
    if {r['appId'] for r in ledger['retired']} != completed:
        raise ValueError('Retirement ledger does not cover all completed applications')


def classify(rel):
    parts = PurePosixPath(rel).parts
    if 'tests' in parts or 'fixtures' in parts or parts[0] == 'tests':
        return 'test-or-fixture'
    if PurePosixPath(rel).suffix == '.md' or parts[0] in ('docs', 'pretty_docs'):
        return 'documentation'
    if parts[0] in ('tools', 'scripts'):
        return 'tooling'
    if parts[0] in ('main_computer', 'mcel_apps'):
        return 'production-tree'
    return 'other'


def reference_patterns(rows):
    """Exact repo paths, conventional web-relative paths, Python module names.
    Do not match generic basenames (application.js, worker.js, etc.).
    """
    alternatives = {}
    for row in rows:
        rel = row['path']
        variants = {rel}
        if rel.startswith(WEB_PREFIX):
            variants.add(rel.removeprefix(WEB_PREFIX))
            variants.add(rel.removeprefix(WEB_PREFIX + 'applications/'))
        if rel.startswith('main_computer/') and rel.endswith('.py'):
            variants.add(rel[:-3].replace('/', '.'))
        for variant in variants:
            if '/' in variant or '.' in variant and variant.startswith('main_computer.'):
                alternatives.setdefault(variant, set()).add(rel)
        for variant in SLH_RETIRED_SYMBOLS.get(rel, ()):
            alternatives.setdefault(variant, set()).add(rel)
    expr = '|'.join(re.escape(k) for k in sorted(alternatives, key=len, reverse=True))
    if not expr:
        return None, alternatives
    return re.compile(r'(?<![\w./-])(?:' + expr + r')(?![\w./-])'), alternatives


def walk_sources(root, *, progress=None):
    """Enumerate selected source trees without traversing symlinks/junctions."""
    errors = []
    files = []
    def onerror(exc):
        errors.append(str(exc))
    visited_dirs = 0
    last_notice = time.monotonic()
    for name in ('main_computer', 'mcel_apps', 'tools', 'tests', 'scripts', 'docs', 'pretty_docs'):
        base = root / name
        if progress:
            progress(f'enumerating {name} (source files so far={len(files)})')
        try:
            info = base.lstat()
        except FileNotFoundError:
            continue
        if is_link(info) or not stat.S_ISDIR(info.st_mode):
            errors.append(f'Unsafe source root: {name}')
            continue
        for current, dirs, names in os.walk(base, topdown=True, followlinks=False, onerror=onerror):
            current = Path(current)
            visited_dirs += 1
            if progress and time.monotonic() - last_notice >= 5:
                progress(f'enumerating directories={visited_dirs} files={len(files)} current={current.relative_to(root)}')
                last_notice = time.monotonic()
            for d in list(dirs):
                rel_dir = (current / d).relative_to(root).as_posix()
                if rel_dir in GENERATED_SOURCE_EXCLUSIONS:
                    dirs.remove(d)
                    if progress:
                        progress(f'excluding generated patch history: {rel_dir}')
                    continue
                if d in SKIP or d.startswith('.'):
                    dirs.remove(d)
                    continue
                try:
                    if is_link((current / d).lstat()):
                        dirs.remove(d)
                        errors.append(f'Skipped linked directory: {(current / d).relative_to(root)}')
                except OSError as exc:
                    dirs.remove(d); errors.append(str(exc))
            for name in names:
                path = current / name
                if path.suffix.lower() not in TEXT_SUFFIXES:
                    continue
                try:
                    info = path.lstat()
                    if is_link(info) or not stat.S_ISREG(info.st_mode):
                        errors.append(f'Skipped nonregular file: {path.relative_to(root)}')
                    else:
                        files.append(path)
                except OSError as exc:
                    errors.append(str(exc))
    return sorted(files), errors


def scan(root, rows, completed, *, progress=None):
    pattern, alternatives = reference_patterns(rows)
    files, errors = walk_sources(root, progress=progress)
    # Every match must contain one of these literal prefixes. Avoid expensive
    # regex matching on unrelated lines (notably bundled JS and large fixtures).
    prefixes = tuple(sorted({v.split('/', 1)[0] if '/' in v else v.split('.', 1)[0] for v in alternatives}))
    if progress:
        progress(f'source scan BEGIN files={len(files)}')
    last_notice = time.monotonic()
    references, candidates, includes = [], [], []
    retired = {r['path'] for r in rows}
    # Package-relative retired paths are scoped to their own app, not globally.
    relative_patterns = {}
    for app in ('slh', 'email'):
        prefix = f'mcel_apps/{app}/'
        mapping = {p.removeprefix(prefix): p for p in retired if p.startswith(prefix)}
        if mapping:
            expr = re.compile(r'(?<![\w./-])(?:\./)?(' + '|'.join(re.escape(p) for p in sorted(mapping, key=len, reverse=True)) + r')(?![\w./-])')
            relative_patterns[prefix] = (mapping, expr)
    for index, path in enumerate(files, 1):
        rel = path.relative_to(root).as_posix()
        if progress and (index == 1 or index % 250 == 0 or time.monotonic() - last_notice >= 5):
            progress(f'scanning {index}/{len(files)} current={rel}')
            last_notice = time.monotonic()
        if rel in retired or rel in {'tools/mcel_application_retirement_ledger.json', 'tools/mcel_application_reconciliation.py', 'tests/test_mcel_application_reconciliation.py'}:
            continue
        scope = classify(rel)
        try:
            source = path.read_text(encoding='utf-8-sig')
        except (OSError, UnicodeError) as exc:
            errors.append(f'{rel}: {exc}'); continue
        if CANDIDATE.search(path.name) and scope in ('production-tree', 'test-or-fixture', 'tooling'):
            slug = rel.lower().replace('_', '-')
            apps = [a for a in completed if any(mark in slug for mark in APP_MARKERS.get(a, (a,)))]
            if apps or scope == 'production-tree':
                candidates.append({'path': rel, 'scope': scope, 'matchedApps': apps})
        for i, line in enumerate(source.splitlines(), 1):
            normalized = line.replace('\\\\', '/').replace('\\', '/')
            hits = set()
            if pattern and any(prefix in normalized for prefix in prefixes):
                for m in pattern.finditer(normalized):
                    hits.update(alternatives[m.group()])
            for prefix, (mapping, expr) in relative_patterns.items():
                if rel.startswith(prefix):
                    hits.update(mapping[m.group(1)] for m in expr.finditer(normalized))
            include_targets = set()
            if path.suffix == '.html' and scope == 'production-tree':
                for m in INCLUDE.finditer(normalized):
                    target = m[1].lstrip('/')
                    if target.startswith('applications/'):
                        full = WEB_PREFIX + target
                        if full in retired:
                            include_targets.add(full)
                        if rel == SHELL:
                            includes.append({'path': full, 'line': i})
            for target in sorted(hits | include_targets):
                module = target[:-3].replace('/', '.') if target.endswith('.py') else None
                direct_import = bool(module and re.search(r'\b(?:from|import)\s+' + re.escape(module) + r'\b', normalized))
                kind = 'direct-include' if target in include_targets else 'direct-import' if direct_import else 'literal-reference'
                references.append({'source': rel, 'line': i, 'target': target, 'scope': scope, 'kind': kind})
    if progress:
        progress(f'source scan END files={len(files)} references={len(references)} errors={len(errors)}')
    candidate_paths = {c['path'] for c in candidates}
    return {'scannedFileCount': len(files), 'generatedSourceExclusions': sorted(GENERATED_SOURCE_EXCLUSIONS), 'scanErrors': errors, 'references': references,
            'candidateNameInventory': candidates, 'desktopIncludes': includes,
            'desktopCandidateIncludes': [i for i in includes if i['path'] in candidate_paths]}


def reconcile(root, ledger, *, node=None, authority_loader=None, progress=None):
    validate_ledger(ledger)
    completed = ledger['completed']
    rows = ledger['retired']
    deletion = []
    if progress:
        progress(f'retirement ledger BEGIN paths={len(rows)}')
    for row in rows:
        state = path_state(root, row['path'])
        if state['state'] == 'PRESENT':
            state['matchesOriginal'] = state['sha256'] in row['originalSha256']
        deletion.append({**row, **state})
    if progress:
        progress(f'retirement ledger END {dict(Counter(r["state"] for r in deletion))}')
    evidence = scan(root, rows, completed, progress=progress)
    if authority_loader is None:
        from main_computer.mcel_application_authority import audit
        authority_loader = audit
    if progress:
        progress('MCA01 authority BEGIN (package catalog and Node truth gate)')
    authority = authority_loader(root, node=node)
    if progress:
        progress('MCA01 authority END')
    by_app = {a['appId']: a for a in authority['applications']}
    findings = authority['findings']
    app_results = []
    for app in completed:
        record = by_app.get(app, {})
        route = record.get('routeEvidence') or {}
        surface = record.get('surface') or {}
        package = record.get('package') or {}
        errors = [f for f in findings if f['appId'] == app and f['severity'] == 'error']
        warnings = [f for f in findings if f['appId'] == app and f['severity'] == 'warning']
        remaining = [r['path'] for r in deletion if r['appId'] == app and r['state'] != 'ABSENT']
        ok = bool(record and record.get('declaredMount') == 'semantic' and route.get('active') is True and route.get('rendererResolved') is True and package.get('valid') is True and surface.get('conformanceRequired') is True and record.get('requirementsRegistered') is True and (record.get('acceptanceBindings') or package.get('acceptanceBindings')) and not errors and not remaining)
        app_results.append({'appId': app, 'status': 'PASS' if ok else 'FAIL', 'remainingPaths': remaining, 'authorityErrors': errors, 'authorityWarnings': warnings, 'authority': record})
    direct = [r for r in evidence['references'] if r['scope'] == 'production-tree' and r['kind'] != 'literal-reference']
    reviews = [r for r in evidence['references'] if r['scope'] == 'production-tree' and r['kind'] == 'literal-reference']
    repository_errors = [f for f in findings if f['severity'] == 'error' and f['appId'] not in completed and f['appId'] not in ledger['deferred']]
    status = 'FAIL' if direct or repository_errors or any(a['status'] != 'PASS' for a in app_results) else 'REVIEW_REQUIRED' if reviews or evidence['scanErrors'] or evidence['desktopCandidateIncludes'] or any(a['authorityWarnings'] for a in app_results) else 'PASS'
    return {'schema': 'mcel.application-reconciliation.v1', 'status': status, 'scope': 'completed-application-static-reconciliation', 'completed': completed, 'deferred': ledger['deferred'], 'deletionCount': len(deletion), 'deletionStates': dict(Counter(r['state'] for r in deletion)), 'originalBytesKnownCount': sum(r['originalBytes'] is not None for r in deletion), 'grossKnownAbsentBytes': sum(r['originalBytes'] or 0 for r in deletion if r['state'] == 'ABSENT'), 'deletions': deletion, 'applications': app_results, 'authority': authority, 'nonDeferredExternalErrors': repository_errors, 'directProductionReferences': direct, 'productionReferencesForReview': reviews, **evidence, 'limits': ['Static analysis only: no live mounts, runtime or acceptance certification.', 'Literal path, conventional web-relative path, and Python module matching; dynamic/assembled paths and generic basenames are not resolved.', 'Candidate filename matches are inventory leads, not proof of reachability or obsolescence.', 'Gross absent bytes are original checksum-matched retired paths, not net repository savings; relocated test specimens and replacements are not subtracted.', 'Deferred application and unrelated warning findings remain visible; the global authority status is independent of the completed-app result.']}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--node', help='Explicit Node executable for existing MCA01 auditor')
    args = parser.parse_args(argv)
    root = ROOT
    run = root / 'runtime/reports/mcel_application_reconciliation' / f'{datetime.now(timezone.utc):%Y%m%dT%H%M%S}_{time.time_ns()}'
    run.mkdir(parents=True, exist_ok=False)
    try:
        def progress(message):
            print(f'MCA14 {message}', flush=True)
        progress(f'BEGIN root={root}')
        progress(f'report directory={run}')
        ledger = json.loads(LEDGER.read_text(encoding='utf-8'))
        result = reconcile(root, ledger, node=args.node, progress=progress)
        print(f'MCA14 retired paths {result["deletionStates"]} / {result["deletionCount"]}')
        for app in result['applications']:
            print(f'MCA14 {app["appId"]} {app["status"]} remaining={len(app["remainingPaths"])} errors={len(app["authorityErrors"])} warnings={len(app["authorityWarnings"])}')
        print(f'MCA14 gross confirmed retired bytes={result["grossKnownAbsentBytes"]} (not net savings)')
        print(f'MCA14 references direct={len(result["directProductionReferences"])} review={len(result["productionReferencesForReview"])} scanErrors={len(result["scanErrors"])}')
        for row in result['directProductionReferences'] + result['productionReferencesForReview']:
            print(f'MCA14 {row["kind"]} {row["source"]}:{row["line"]} -> {row["target"]}')
        for item in result['desktopCandidateIncludes']:
            print(f'MCA14 desktop candidate/shadow include {item["path"]}:{item["line"]}')
        print(f'MCA14 MCA01 global {result["authority"]["status"]} {result["authority"]["findingCounts"]}')
        for finding in result['authority']['findings']:
            print(f'MCA14 MCA01 {finding["severity"]} {finding["appId"] or "repository"} {finding["code"]}')
    except Exception as exc:
        result = {'schema': 'mcel.application-reconciliation.v1', 'status': 'BLOCKED', 'blocker': {'type': type(exc).__name__, 'message': str(exc)}}
        print(f'MCA14 BLOCKED {type(exc).__name__}: {exc}')
    destination = run / 'report.json'
    destination.write_text(json.dumps(result, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    print(f'MCA14 {result["status"]} report={destination}')
    return {'PASS': 0, 'FAIL': 1, 'BLOCKED': 2, 'REVIEW_REQUIRED': 3}[result['status']]


if __name__ == '__main__':
    raise SystemExit(main())
