"""MCA14B: read-only static transition dependency audit. No target code executes."""
from __future__ import annotations

import argparse
import ast
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import time

from tools.mcel_application_reconciliation import (
    ROOT, LEDGER, SHELL, classify, path_state, safe_relative, scan, validate_ledger, walk_sources,
)

REVIEW = Path(__file__).with_name('mcel_transition_review.json')
SELF = {'tools/mcel_transition_audit.py', 'tools/mcel_transition_review.json',
        'tests/test_mcel_transition_audit.py', 'tools/mcel_application_reconciliation.py',
        'tools/mcel_application_retirement_ledger.json', 'tests/test_mcel_application_reconciliation.py'}
ACTIONS = {'RETAIN', 'EXTRACT', 'RELOCATE', 'DELETE', 'UNRESOLVED'}


def digest(source):
    return hashlib.sha256(source.encode('utf-8')).hexdigest()


def read_source(root, rel):
    safe_relative(rel)
    state = path_state(root, rel)
    if state['state'] != 'PRESENT':
        raise ValueError(f'{rel}: {state["state"]}')
    return (root / rel).read_text(encoding='utf-8-sig')


def tokens_for(rel, symbols=()):
    p = Path(rel)
    tokens = {rel, p.name, *symbols}
    if p.suffix == '.py':
        tokens.update((p.stem, rel[:-3].replace('/', '.')))
    if rel.startswith('main_computer/web/'):
        tokens.add(rel.removeprefix('main_computer/web/'))
    return tokens


def source_facts(rel, source):
    """Observable declarations and imports, not a complete call graph."""
    if rel.endswith('.py'):
        tree = ast.parse(source, filename=rel)
        declarations = [{'name': n.name, 'line': n.lineno, 'kind': type(n).__name__}
                        for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]
        imports = [{'line': n.lineno, 'module': n.module or '', 'names': [a.name for a in n.names], 'relativeLevel': n.level}
                   if isinstance(n, ast.ImportFrom) else {'line': n.lineno, 'module': '', 'names': [a.name for a in n.names]}
                   for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom))]
        return {'declarations': declarations, 'imports': sorted(imports, key=lambda x: x['line']),
                'topLevelStatementKinds': dict(Counter(type(n).__name__ for n in tree.body))}
    if rel.endswith(('.js', '.mjs', '.cjs')):
        return {'globalAssignments': sorted(set(re.findall(r'\b(?:window|global|globalThis)\.([\w$]+)\s*=(?!=)', source))),
                'functionDeclarations': sorted(set(re.findall(r'\bfunction\s+([\w$]+)\s*\(', source))),
                'initializationMarkers': {s: source.count(s) for s in ('addEventListener(', 'register(', 'setInterval(', 'setTimeout(', 'MutationObserver(', 'fetch(')},
                'note': 'Lexical markers only; not proof of execution.'}
    return {}


def audit(root, ledger, review, *, progress=None):
    root = Path(root).resolve()
    validate_ledger(ledger)
    if review['schema'] != 'mcel.transition-review.v1':
        raise ValueError('Unrecognized review schema')
    reviewed = {}
    for row in review['files']:
        rel = str(safe_relative(row['path']))
        if rel in reviewed or row['recommendation'] not in ACTIONS:
            raise ValueError(f'Invalid review row: {rel}')
        reviewed[rel] = row
    baseline = scan(root, ledger['retired'], ledger['completed'], progress=progress)
    inventory = {c['path'] for c in baseline['candidateNameInventory'] if c['scope'] == 'production-tree'}
    targets = sorted(inventory | set(reviewed))
    alternatives = defaultdict(set)
    for rel in targets:
        for token in tokens_for(rel, reviewed.get(rel, {}).get('symbols', ())):
            alternatives[token].add(rel)
    pattern = re.compile(r'(?<![\w$-])(?:' + '|'.join(re.escape(t) for t in sorted(alternatives, key=lambda s: (-len(s), s))) + r')(?![\w$-])') if alternatives else None
    files, errors = walk_sources(root, progress=progress)
    inbound = defaultdict(list)
    sources = {}
    includes = defaultdict(list)
    for row in baseline['desktopIncludes']:
        includes[row['path']].append(row['line'])
    if progress:
        progress(f'dependency scan BEGIN files={len(files)} suspects={len(targets)}')
    for index, path in enumerate(files, 1):
        rel = path.relative_to(root).as_posix()
        if progress and (index == 1 or index % 250 == 0):
            progress(f'dependency scan {index}/{len(files)} {rel}')
        if rel in SELF:
            continue
        try:
            source = path.read_text(encoding='utf-8-sig')
        except (OSError, UnicodeError) as exc:
            errors.append(f'{rel}: {exc}')
            continue
        if rel in targets:
            sources[rel] = source
        if pattern is None:
            continue
        normalized = source.replace('\\\\', '/').replace('\\', '/')
        if not any(token in normalized for token in alternatives):
            continue
        for number, line in enumerate(normalized.splitlines(), 1):
            hits = defaultdict(set)
            for match in pattern.finditer(line):
                for target in alternatives[match[0]]:
                    if target != rel:
                        hits[target].add(match[0])
            for target, matched in hits.items():
                inbound[target].append({'source': rel, 'line': number, 'scope': classify(rel),
                                        'tokens': sorted(matched), 'excerpt': line.strip()[:300]})
    errors = sorted(set(errors + baseline['scanErrors']))
    results = []
    for rel in targets:
        row = reviewed.get(rel)
        source = sources.get(rel)
        facts = {}
        drift = []
        if source is None:
            drift.append('source not observed')
        else:
            try:
                facts = source_facts(rel, source)
            except SyntaxError as exc:
                drift.append(f'parse error: {exc}')
        if row is None:
            drift.append('not previously reviewed')
        elif source is not None and digest(source) != row['reviewedSha256']:
            drift.append('source changed since review')
        if row:
            for anchor in row['anchors']:
                try:
                    content = read_source(root, anchor['path'])
                    if digest(content) != anchor['sha256'] or anchor['token'] not in content:
                        drift.append(f'anchor changed: {anchor["path"]}')
                except (OSError, UnicodeError, ValueError) as exc:
                    drift.append(f'anchor unavailable: {exc}')
        refs = inbound[rel]
        consumers = sorted({r['source'] for r in refs if r['scope'] == 'production-tree'})
        trial = bool(row and row['detachTrialCandidate'])
        if trial and set(consumers) - {SHELL}:
            drift.append('additional production reference; investigate before detachment')
        if trial and not includes[rel]:
            drift.append('desktop inclusion not observed; inspect current state')
        if errors:
            drift.append('scan incomplete')
        disposition = row['recommendation'] if row and not drift else 'UNRESOLVED'
        results.append({'path': rel, 'present': source is not None,
                        'sha256NormalizedText': digest(source) if source is not None else None,
                        'disposition': disposition, 'reviewRecommendation': row['recommendation'] if row else None,
                        'reason': row['reason'] if row else 'New suspect requires manual source review.',
                        'reviewDrift': drift, 'sourceFacts': facts, 'incomingReferences': refs,
                        'productionConsumers': consumers, 'referenceCountsByScope': dict(Counter(r['scope'] for r in refs)),
                        'desktopIncludeLines': includes[rel], 'detachTrialCandidate': trial and not drift,
                        'runtimeObservation': 'NOT_RUN', 'deletionAuthorized': False})
    reference_rows = []
    cache = {}
    for item in baseline['references']:
        if item['source'] in SELF or item['scope'] not in ('production-tree', 'tooling'):
            continue
        reviewed_ref = review.get('referenceReviews', {}).get(item['source'])
        classification = 'REVIEW_REQUIRED'
        reason = 'Check whether this is executable, historical or synthetic.'
        if reviewed_ref:
            try:
                if item['source'] not in cache:
                    cache[item['source']] = digest(read_source(root, item['source']))
                if cache[item['source']] == reviewed_ref['sha256']:
                    classification, reason = reviewed_ref['recommendation'], reviewed_ref['reason']
            except (OSError, UnicodeError, ValueError):
                pass
        reference_rows.append({**item, 'recommendation': classification, 'reason': reason})
    return {'schema': 'mcel.transition-dependency-audit.v1', 'status': 'BLOCKED' if errors else 'REVIEW_REQUIRED',
            'scope': 'Static source review and lexical dependency inventory only', 'reviewBaseline': review['baseline'],
            'sourceFilesScanned': len(files), 'scanErrors': errors, 'suspects': results,
            'dispositionCounts': dict(Counter(r['disposition'] for r in results)),
            'desktopCandidateIncludes': baseline['desktopCandidateIncludes'],
            'retiredReferencesForReview': reference_rows,
            'detachTrialCandidates': [r['path'] for r in results if r['detachTrialCandidate']],
            'deletionAuthorized': [], 'runtimeObservation': 'NOT_RUN',
            'limits': ['A lexical reference may be a comment, example or executable use; no reference does not prove redundancy.',
                       'Dynamic imports, generated source, event registration and transitive runtime behavior are not proven.',
                       'Reviewed recommendations are provisional, never deletion authorization.',
                       'MCA14C must verify browser behavior on the actual current repository before physical deletion.',
                       'No target code, browser, subprocess, network, deployment or financial operation executed.']}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args(argv)
    run = ROOT / 'runtime/reports/mcel_transition_audit' / f'{datetime.now(timezone.utc):%Y%m%dT%H%M%S}_{time.time_ns()}'
    run.mkdir(parents=True, exist_ok=False)
    def progress(msg):
        print(f'MCA14B {msg}', flush=True)
    progress(f'BEGIN root={ROOT} report={run}')
    try:
        result = audit(ROOT, json.loads(LEDGER.read_text(encoding='utf-8-sig')),
                       json.loads(REVIEW.read_text(encoding='utf-8-sig')), progress=progress)
        for item in result['suspects']:
            progress(f'{item["disposition"]} {item["path"]} productionConsumers={len(item["productionConsumers"])} drift={len(item["reviewDrift"])}')
        progress(f'dispositions={result["dispositionCounts"]}')
        progress(f'detachment trials={result["detachTrialCandidates"]}')
    except Exception as exc:
        result = {'schema': 'mcel.transition-dependency-audit.v1', 'status': 'BLOCKED',
                  'blocker': {'type': type(exc).__name__, 'message': str(exc)}, 'deletionAuthorized': []}
        progress(f'BLOCKED {type(exc).__name__}: {exc}')
    path = run / 'report.json'
    path.write_text(json.dumps(result, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    progress(f'{result["status"]} report={path}')
    return 2 if result['status'] == 'BLOCKED' else 3


if __name__ == '__main__':
    raise SystemExit(main())
