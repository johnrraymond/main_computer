"""Read-only SC16C evidence export. Standard library only; no inference or training."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import zipfile

ROOT = Path(__file__).resolve().parents[2]
FAMILIES = ('nanojev_ai15', 'nanojev_ai16')
ROOT_FILES = {'plan.json', 'report.json', 'donors.json', 'legacy.json'}
DERIVED = re.compile(r'^[\w-]+-(?:survey-scores|confirmation-scores|survey-atlas|confirmation-atlas|prefunk-model|sealed-addresses|holdout-atlas|holdout-choices)\.json$')
DEFAULT_MAX_MIB = 64
SHARD_DIRS = {'predictions', 'features', 'matrix', 'backend-admission'}
GAMER_FILES = ('handoff_manifest.json', 'handoff.json', 'lora/report.json', 'to_numerical/report.json', 'run_config.json')


def signature(p):
    s = p.stat()
    return (s.st_size, s.st_mtime_ns)


def regular(p, root):
    # Do not follow junctions, symlinks or paths outside the repository.
    try:
        rel = p.relative_to(root)
        for q in (p, *p.parents):
            if q == root:
                break
            if q.is_symlink() or getattr(q, 'is_junction', lambda: False)():
                return False
        return p.is_file() and p.resolve().is_relative_to(root)
    except (OSError, ValueError):
        return False


def collect(root, *, raw=False, selected_runs=()):
    reports = root / 'runtime' / 'reports'
    files, runs, warnings = set(), [], []
    gamer = set()
    requested = set(selected_runs)
    seen = set()
    for family in FAMILIES:
        folder = reports / family
        if not folder.is_dir():
            warnings.append(f'MISSING_DIRECTORY: {folder.relative_to(root).as_posix()}')
            continue
        for run in sorted(folder.iterdir()):
            if not run.is_dir() or run.is_symlink() or getattr(run, 'is_junction', lambda: False)():
                continue
            run_key = f'{family}/{run.name}'
            if requested and run_key not in requested:
                continue
            seen.add(run_key)
            selected = []
            candidates = list(run.glob('*.json'))
            if raw:
                for folder_name in sorted(SHARD_DIRS):
                    folder_path = run/folder_name
                    if folder_path.is_dir() and not folder_path.is_symlink() and not getattr(folder_path, 'is_junction', lambda: False)():
                        candidates.extend(folder_path.rglob('*.json'))
            for p in candidates:
                rel = p.relative_to(run)
                if not regular(p, root):
                    continue
                if ((len(rel.parts) == 1 and (p.name in ROOT_FILES or DERIVED.fullmatch(p.name)))
                        or (raw and len(rel.parts) > 1 and rel.parts[0] in SHARD_DIRS)):
                    selected.append(p)
            if not selected:
                continue
            files.update(selected)
            meta = {'family': family, 'run': run.name, 'files': len(selected), 'status': 'UNKNOWN',
                    'missing_core': sorted(name for name in (('plan.json','report.json','donors.json') if family == FAMILIES[0] else ('plan.json','report.json','legacy.json')) if run/name not in selected),
                    'heads': {}, 'shards': {k: sum(p.relative_to(run).parts[0] == k for p in selected) for k in sorted(SHARD_DIRS)}}
            for name in ('report.json', 'plan.json'):
                p = run/name
                if p not in selected:
                    continue
                try:
                    obj = json.loads(p.read_bytes())
                    if name == 'report.json':
                        meta['status'] = obj.get('status','UNKNOWN')
                        meta['heads'] = {k: v.get('status','UNKNOWN') for k,v in (obj.get('heads') or obj.get('head_admission') or {}).items() if isinstance(v,dict)}
                    for key in ('head_identities','source_identities'):
                        wide = (obj.get(key) or {}).get('wide', {})
                        if isinstance(wide,dict) and wide.get('run'):
                            g = Path(wide['run'])
                            if not g.is_absolute():
                                g = root/g
                            g = g.resolve()
                            if g.is_relative_to(reports/'gamer-v1'):
                                gamer.add(g)
                            else:
                                warnings.append(f'LINKED_GAMER_OUTSIDE_REPORTS: {wide["run"]}')
                except (ValueError, OSError, TypeError, AttributeError) as exc:
                    warnings.append(f'UNREADABLE_METADATA: {p.relative_to(root)}: {exc}')
            runs.append(meta)
    if requested - seen:
        raise ValueError('UNKNOWN_RUN: ' + ', '.join(sorted(requested-seen)))
    for g in sorted(gamer):
        for name in GAMER_FILES:
            p = g/name
            if regular(p, root):
                files.add(p)
            elif name in GAMER_FILES[:4]:
                warnings.append(f'MISSING_LINKED_GAMER_RECEIPT: {p.relative_to(root)}')
    return sorted(files), runs, sorted(set(warnings))


def inventory(root, *, raw=False, selected_runs=()):
    root = root.resolve()
    files, runs, warnings = collect(root, raw=raw, selected_runs=selected_runs)
    sizes = {p: p.stat().st_size for p in files}
    for r in runs:
        prefix = root/'runtime'/'reports'/r['family']/r['run']
        r['bytes'] = sum(n for p,n in sizes.items() if p.is_relative_to(prefix))
    return {'status':'PREFLIGHT', 'scope':'raw shards included' if raw else 'summary only; raw shards excluded',
            'files':len(files), 'bytes':sum(sizes.values()), 'runs':runs, 'warnings':warnings,
            'largest':[{'path':p.relative_to(root).as_posix(),'bytes':n} for p,n in sorted(sizes.items(),key=lambda x:(-x[1],str(x[0])))[:10]]}


def export(root, output, *, raw=False, selected_runs=(), max_mib=DEFAULT_MAX_MIB):
    root, output = root.resolve(), output.expanduser().resolve()
    if output.suffix.lower() != '.zip':
        raise ValueError('OUTPUT_MUST_BE_ZIP')
    reports = root/'runtime'/'reports'
    if output.is_relative_to(reports):
        raise ValueError('OUTPUT_MUST_BE_OUTSIDE_REPORT_TREE')
    files, runs, warnings = collect(root, raw=raw, selected_runs=selected_runs)
    if not files:
        raise ValueError('NO_AI15_AI16_EVIDENCE_FOUND')
    before = {p: signature(p) for p in files}
    if not isinstance(max_mib, int) or max_mib < 1:
        raise ValueError('MAX_MIB_MUST_BE_POSITIVE')
    limit = max_mib * 1024**2
    total = sum(v[0] for v in before.values())
    if total > limit:
        raise ValueError(f'EXPORT_TOO_LARGE: {total} bytes > {limit} bytes; narrow --run selection')
    output.parent.mkdir(parents=True, exist_ok=True)
    # Exclusive creation: never overwrite any existing archive.
    created = False
    try:
        with output.open('xb') as target:
            created = True
            with zipfile.ZipFile(target,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=6,allowZip64=True) as z:
                entries = []
                for p in files:
                    if signature(p) != before[p]:
                        raise RuntimeError(f'SOURCE_CHANGED: {p}')
                    data = p.read_bytes()
                    if len(data) != before[p][0] or signature(p) != before[p]:
                        raise RuntimeError(f'SOURCE_CHANGED: {p}')
                    rel = p.relative_to(root).as_posix()
                    z.writestr(rel,data)
                    entries.append({'path':rel,'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest()})
                after, _, _ = collect(root, raw=raw, selected_runs=selected_runs)
                if after != files or any(signature(p) != before[p] for p in files):
                    raise RuntimeError('EVIDENCE_CHANGED_DURING_EXPORT: stop active AI15/AI16 writers and retry')
                manifest = {'schema':'nanojev.sc16c.evidence-export.v1','created_utc':datetime.now(timezone.utc).isoformat(),
                            'scope':'AI15/AI16 summary evidence; linked Gamer Wide receipts; raw shards '+('included' if raw else 'excluded'),
                            'source_bytes':total,'max_bytes':limit,
                            'runs':runs,'warnings':warnings,'files':entries}
                manifest_bytes = json.dumps(manifest,indent=2,sort_keys=True).encode()
                if total + len(manifest_bytes) > limit:
                    raise ValueError('EXPORT_TOO_LARGE_WITH_MANIFEST')
                z.writestr('SC16C_EXPORT_MANIFEST.json',manifest_bytes)
        if output.stat().st_size > limit:
            raise ValueError('ARCHIVE_TOO_LARGE')
        with zipfile.ZipFile(output) as z:
            if z.testzip() is not None:
                raise RuntimeError('ZIP_CRC_FAILURE')
        return manifest
    except BaseException:
        if created:
            output.unlink(missing_ok=True)
        raise


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--repo-root',type=Path,default=ROOT)
    p.add_argument('--output',type=Path,default=Path.home()/'Downloads'/('SC16C-faculty-evidence-'+datetime.now().strftime('%Y%m%d-%H%M%S')+'.zip'))
    p.add_argument('--write',action='store_true',help='Create archive; default is size inventory only.')
    p.add_argument('--raw',action='store_true',help='Include raw prediction, feature, matrix and admission shards; requires explicit --run.')
    p.add_argument('--run',action='append',default=[],help='Exact family/run ID from preflight; repeat to select more than one.')
    p.add_argument('--max-mib',type=int,default=DEFAULT_MAX_MIB,help='Hard limit on total uncompressed evidence and ZIP size (default 64 MiB).')
    a = p.parse_args(argv)
    if a.max_mib < 1:
        p.error('--max-mib must be positive')
    if a.raw and not a.run:
        p.error('--raw requires at least one explicit --run')
    info = inventory(a.repo_root, raw=a.raw, selected_runs=a.run)
    info['max_bytes'] = a.max_mib*1024**2
    info['within_limit'] = info['bytes'] <= info['max_bytes']
    print('SC16C PREFLIGHT',json.dumps(info),flush=True)
    if not a.write:
        return 0
    m = export(a.repo_root,a.output,raw=a.raw,selected_runs=a.run,max_mib=a.max_mib)
    for r in m['runs']:
        print('SC16C RUN',r['family'],r['run'],r['status'],r['files'],r['heads'],flush=True)
    for w in m['warnings']:
        print('SC16C WARNING',w,flush=True)
    print('SC16C EXPORT',json.dumps({'status':'EXPORTED','archive':str(a.output.resolve()),'files':len(m['files']),'bytes':a.output.stat().st_size,'runs':len(m['runs']),'warnings':len(m['warnings'])}),flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
