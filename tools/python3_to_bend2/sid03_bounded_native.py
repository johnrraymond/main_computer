"""SLH bounded-memory native experiment: closed source pruning + existing V6 linker.

Do not start or promote the full service. Reuse the existing native bridge,
body/owner verification, Lean manifest audit, and hash-bound object cache.
A successful ELF is a build result, not a proof of live SLH equivalence.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import tempfile
import uuid

from . import b03v6_blocker_smoke as v6
from . import b03v_native_bakeoff as bake
from . import b03v_split_native_smoke as split
from . import sid03_partition_sizing as sizing
from .docker_guest import atomic_json
from .native_scalar import assets

ROOT = split.ROOT
REPORT_DIR = 'runtime/reports/python3_to_bend2_sid03'
CAPACITY = sizing.TARGET_DECLARATIONS
GC_BODY = re.compile(r'SOG\.loop[0-9]+\.gc_body\Z')
GENERATED = re.compile(r'(?:SOG\.(?:f|loop)\d+|SOF\.f[0-9a-f]{20}|SOG\.loop[0-9]+\.gc_body)\Z')
MAX_GENERATED = 8000  # includes entry, foreign bridges, dispatch and runtime
DEFAULT_BUDGET_GIB = 12
def _label(service, suffix):
    return service.upper() + suffix
BUILT_SUFFIX = '_PARTITIONED_ELF_BUILT_NOT_CERTIFIED'
PLANNED_SUFFIX = '_PARTITION_PLAN_VERIFIED_NOT_NATIVE_CERTIFIED'
PROBED_SUFFIX = '_COMPONENT_BUILT_NOT_LINKED_NOT_CERTIFIED'


def sha(code):
    return hashlib.sha256(code.encode('utf8')).hexdigest()


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def closed_candidate(source, companions):
    """Only delete generated definitions unreachable from ALL runtime roots.

    The existing conservative graph retains even references in quoted strings
    and comments. Refuse an opaque generated-symbol reference in foreign code.
    Independently reconcile the candidate against the original graph and exact
    retained declaration text; never edit surviving bodies or GC annotations.
    """
    candidate, stats = bake.prune(source, companions, GENERATED)
    prefix, original = bake.parse(source)
    new_prefix, retained = bake.parse(candidate)
    graph = bake.graph(original)
    roots = {n for n in original if not GENERATED.fullmatch(n)}
    reachable = bake.closure(graph, roots)
    removed = set(original) - set(retained)
    require(prefix == new_prefix and set(retained) == reachable,
            'pruned candidate is not the exact closed root inventory')
    require(set(stats['removed_names']) == removed and len(removed) == stats['removed_declarations'],
            'pruned candidate receipt mismatch')
    require(all(original[n] == text for n, text in retained.items()),
            'surviving declaration body changed')
    require(list(retained) == [n for n in original if n in reachable],
            'surviving declaration order changed')
    require(not any(graph[n] & removed for n in reachable), 'dangling dependency')
    require(assets(candidate) == companions, 'native companion inventory changed after pruning')
    return candidate, {**stats, 'original_declarations': len(original),
                       'retained_declarations': len(retained),
                       'original_bytes': len(source.encode('utf8')),
                       'retained_bytes': len(candidate.encode('utf8')),
                       'retained_sha256': sha(candidate),
                       'removed_gc_bodies': sum(bool(GC_BODY.fullmatch(n)) for n in removed),
                       'scope': 'CLOSED_GENERATED_SYMBOL_REACHABILITY_ONLY_NOT_SEMANTIC_PROOF'}


def plan_metrics(manifest):
    parts = manifest['parts']
    require(bool(parts), 'empty partition manifest')
    require(all(0 < p['generated_declarations'] <= MAX_GENERATED for p in parts),
            'generated partition exceeds SID03 declaration ceiling')
    largest = max(parts, key=lambda p: p['generated_declarations'])
    return {'parts': len(parts), 'functions': manifest['functions'],
            'original_declarations': manifest['original_declarations'],
            'largest_part': largest['id'], 'max_generated_declarations': largest['generated_declarations'],
            'entry_declarations': parts[0]['generated_declarations'],
            'sum_generated_declarations': sum(p['generated_declarations'] for p in parts),
            'unsafe_annotations_added': sum(len(p['unsafe_annotations_added']) for p in parts),
            'capacity': CAPACITY, 'hard_generated_ceiling': MAX_GENERATED}


def gc_probe(folder, bend, cc, env, budget, cache, *, emitter_factory=None):
    """Use the established computational-GC oracle with a forced remote call.

    Run only the disposable fixture; require observed collections and a
    completed mailbox route to the actual gc_churn symbol.
    """
    from . import service_computational_gc_gate as gc
    from .service_partition_affinity_bakeoff import trial
    code, expected, source_hash = gc.prepare(ROOT)
    target = v6.link.name(gc.SOURCE.removesuffix('.py').replace('/', '.'), 'gc_churn')
    require(target in bake.parse(code)[1], 'GC probe boundary absent')
    manifest = sizing.plan_files(folder, code, {target: 1})
    build = v6.build_all(folder, manifest, bend, cc, env, budget, cache,
                         **({"native_emitter": emitter_factory(manifest)} if emitter_factory else {}))
    require(build['status'] == 'COMPLETE_ELF_BUILT_NOT_CERTIFIED', 'GC fixture build: ' + build['status'])
    result = trial(folder/'linked.bin', manifest, expected, folder/'gc-trial',
                   dict(env, PY3_SERVICE_GC_TRACE='1'), budget)
    traces = [line for line in (folder/'gc-trial/EXECUTE.stderr.log').read_text().splitlines()
              if line.startswith(('SEH_ACTIVE_GC ', 'SEH_IDLE_GC '))]
    require(result['status'] == 'PASS' and len(traces) > 1 and result['target_calls'].get(target, 0) > 0,
            'GC fixture did not exercise collection and the forced cross-part call')
    v6.verify_plan(folder, code, manifest)
    return {'status': 'PASS', 'gc_collections': len(traces), 'target_calls': result['target_calls'][target],
            'source_sha256': source_hash, 'trace': str(folder/'gc-trial/bridge-trace.jsonl'),
            'scope': 'DISPOSABLE_CROSS_PART_GC_DIFFERENTIAL_NOT_WHOLE_SERVICE_REFINEMENT'}


def probe_target(manifest, part_id, cache):
    """If resuming a failed run, compare the actual component recipe, not its ordinal alone."""
    require(type(part_id) is int and 0 <= part_id < len(manifest['parts']), 'component probe part out of range')
    selected = manifest['parts'][part_id]
    require(selected['id'] == part_id, 'component ID mismatch')
    result = {'id': part_id, 'source_sha256': selected['source_sha256'],
              'asset_sha256': selected['asset_sha256'], 'generated_declarations': selected['generated_declarations'],
              'owned': selected['owned'], 'prior_recipe': 'NOT_REQUESTED'}
    if cache is not None:
        prior = json.loads((cache/'report.json').read_text(encoding='utf8'))
        path = cache/'full/manifest.json'
        require(path.is_file() and split.digest(path) == prior.get('partition_manifest_sha256'),
                'retained probe manifest missing or changed')
        old = json.loads(path.read_text(encoding='utf8'))
        require(old['source_sha256'] == manifest['source_sha256'] and
                part_id < len(old['parts']) and old['parts'][part_id] == selected,
                'probe component differs from retained recipe; omit --resume for a new target')
        d = cache/'full'/f'part{part_id:03}'
        for name, digest in {'program.bend': selected['source_sha256'], **selected['asset_sha256']}.items():
            require((d/name).is_file() and split.digest(d/name) == digest, 'prior probe input drift: '+name)
        result['prior_recipe'] = 'EXACT_MATCH'
    return result


def native_preconditions(folder, manifest, source, bend, cc, env, budget, cache, stage, *, scratch=None, probe_only=False, weak_values=False):
    # Preserve the prior native bridge gates. The Stable Hub-specific live
    # Temporal exclusion guard cannot be used on SLH (it would start SLH).
    stage('FLOW_CODEC', lambda: v6.run_flow_codec(folder/'flow_codec', bend, cc, env, budget))
    stage('SCHEDULER', lambda: v6.run_probe(folder/'scheduler', v6.async_source, bend, cc, env, budget, cache))
    stage('CONCURRENT_MAILBOX', lambda: v6.run_probe(folder/'concurrent', v6.concurrent_source, bend, cc, env, budget, cache, min_pending=2))
    from .sid03_compact_emitter import Scope
    require(scratch is not None, 'compact emitter scratch required')
    scope = Scope(scratch, folder/'compact', env, budget, weak_values=weak_values)
    stage('COMPACT_EMITTER_CONTROLS', lambda: scope.qualify(folder))
    if probe_only:
        return scope
    stage('NESTED_FINANCIAL', lambda: v6.run_probe(folder/'financial', v6.financial_source, bend, cc, env, budget, cache, min_pending=6, emitter_factory=scope.bind, planner=sizing.plan_files))
    stage('FDB_CALLBACK', lambda: v6.run_fdb(folder/'fdb', bend, cc, env, budget, cache, emitter_factory=scope.bind, planner=sizing.plan_files))
    stage('CROSS_PART_GC', lambda: gc_probe(folder/'gc', bend, cc, env, budget, cache, emitter_factory=scope.bind))
    stage('LEAN_PARTITION_MANIFEST', lambda: v6.lean_manifest(folder/'full', source, manifest), 'KERNEL_OK')
    return scope


def run(root, previous, folder, *, source_only=False, budget_gib=DEFAULT_BUDGET_GIB, cache=None, probe_part=None, weak_values=False, service='slh'):
    root, previous, folder = Path(root).resolve(), Path(previous).resolve(), Path(folder).resolve()
    require(4 <= budget_gib <= DEFAULT_BUDGET_GIB, 'SID03 stage memory budget must be between 4 and 12 GiB')
    base = (root/REPORT_DIR).resolve()
    if cache is not None:
        cache = Path(cache).resolve()
        require(cache.is_relative_to(base) and cache != base and (cache/'report.json').is_file(),
                'resume must name a retained SID03 run')
    require(probe_part is None or (type(probe_part) is int and probe_part >= 0 and not source_only),
            'component probe requires a nonnegative part and native execution')
    folder.mkdir(parents=True, exist_ok=False)
    budget = int(budget_gib * 2**30)
    report = {'schema': 'py2bend.sid03-bounded-native.v1', 'status': 'FAILED',
              'service': service, 'previous_run': str(previous), 'source_only': source_only,
              'stage_memory_budget_bytes': budget, 'stages': {}, 'production_promotion': False,
              'whole_service_execution': 'NOT_RUN', 'whole_service_refinement': 'NOT_ESTABLISHED',
              'resume': str(cache) if cache else None, 'probe_part': probe_part, 'weak_memo_values': weak_values}

    def save():
        atomic_json(folder/'report.json', report)

    def stage(name, fn, expected='PASS'):
        report['active_stage'] = name
        report['stages'][name] = {'status': 'RUNNING'}
        save()
        print('SID03', name, 'BEGIN', flush=True)
        try:
            row = fn()
        except Exception as exc:
            row = {'status': 'ERROR', 'diagnostic': f'{type(exc).__name__}: {exc}'}
        report['stages'][name] = row
        save()
        print('SID03', name, row['status'], row.get('diagnostic', ''), flush=True)
        require(row['status'] == expected, name + ': ' + row['status'] + ' ' + str(row.get('diagnostic') or ''))
        return row

    save()
    try:
        receipt_path = previous/'report.json'
        receipt_sha256 = split.digest(receipt_path)
        receipt = json.loads(receipt_path.read_text(encoding='utf8'))
        require(receipt.get('service', 'stable_hub') == service, 'SID03 retained entry service mismatch')
        raw, entry, verify = split.retained(root, previous)
        def check_retained():
            verify()
            require(split.digest(receipt_path) == receipt_sha256 and
                    split.digest(previous/('actual_slh' if service=='slh' else 'actual_hub' if service=='stable_hub' else 'actual_seh')/'program.bend') == entry['bend_sha256'],
                    'retained B03D receipt or program changed')
        source = raw.decode('utf8')
        companions = assets(source)
        report['input_sha256'] = entry['bend_sha256']
        report['input_receipt_sha256'] = receipt_sha256
        report['runtime_sha256'] = {n: hashlib.sha256(b).hexdigest() for n, b in companions.items()}
        print('SID03 PRUNE BEGIN', flush=True)
        candidate, report['pruning'] = closed_candidate(source, companions)
        (folder/'pruned.bend').write_bytes(candidate.encode('utf8'))
        print('SID03 PRUNE', report['pruning']['original_declarations'], '->', report['pruning']['retained_declarations'], flush=True)
        save()
        print('SID03 PARTITION BEGIN', flush=True)
        manifest = sizing.plan_files(folder/'full', candidate)
        report['partition'] = plan_metrics(manifest)
        report['sizing_receipt_sha256'] = split.digest(folder/'full/sid03-sizing.json')
        report['sizing'] = json.loads((folder/'full/sid03-sizing.json').read_text(encoding='utf8'))
        report['partition_manifest_sha256'] = split.digest(folder/'full/manifest.json')
        # sizing.plan_files ran the original V6 verifier before returning.
        report['partition_verification'] = 'PASS'
        check_retained()
        report['source_integrity'] = 'PASS'
        save()
        print('SID03 PARTITION VERIFIED', json.dumps(report['partition']), flush=True)
        if probe_part is not None:
            report['probe_target'] = probe_target(manifest, probe_part, cache)
            save()
            print('SID03 COMPONENT_TARGET', json.dumps(report['probe_target']), flush=True)
        if source_only:
            report['status'] = _label(service, PLANNED_SUFFIX)
            return report
        require(os.environ.get('PY2BEND_EXECUTION_BACKEND') == 'docker-v1', 'native SID03 must run inside certified Docker')
        bend, cc, objcopy = shutil.which('bend'), '/usr/bin/clang-19', shutil.which('objcopy')
        require(bend and objcopy and Path(cc).is_file() and os.environ.get('CC') == cc
                and subprocess.check_output([bend, 'version'], text=True).strip() == 'bend 2.0.40', 'certified toolchain required')
        identity = {n: split.digest(p) for n, p in [('bend', bend), ('cc', cc), ('objcopy', objcopy)]}
        report['toolchain'] = identity
        report['image_id'] = os.environ.get('PY2BEND_IMAGE_ID')
        env = dict(os.environ)
        for key in ('BENDTT', 'B03V8_TRACE_PATH', 'PY3_SERVICE_SOURCE_ROOT', 'B03V6_REFUSE_REPLY', 'LD_LIBRARY_PATH',
                    'PY3_SERVICE_GC_TRACE', 'PY3_SERVICE_FAILURE_TRACE', 'PY3_SERVICE_TRACE'):
            env.pop(key, None)
        env.update(BENDRTS='', BEND_NO_TELEMETRY='1')
        with tempfile.TemporaryDirectory(prefix='sid03-compact-emitter-') as scratch:
            scope = native_preconditions(folder, manifest, candidate, bend, cc, env, budget, cache, stage, scratch=Path(scratch), probe_only=probe_part is not None, weak_values=weak_values)
            emitter = scope.bind(manifest)
            if probe_part is not None:
                emitter.check_plan(manifest)
                selected = manifest['parts'][probe_part]
                # A probe must actually measure this emitter, not reuse a stock object.
                built = stage('COMPONENT_PROBE', lambda: v6.build_object(folder/'full', selected, bend, cc, env, budget, None, native_emitter=emitter))
            else:
                built = stage('FULL_PARTITIONED_BUILD', lambda: v6.build_all(folder/'full', manifest, bend, cc, env, budget, cache, native_emitter=emitter),
                              'COMPLETE_ELF_BUILT_NOT_CERTIFIED')
        v6.verify_plan(folder/'full', candidate, manifest)
        check_retained()
        require(split.digest(folder/'pruned.bend') == report['pruning']['retained_sha256']
                and split.digest(folder/'full/manifest.json') == report['partition_manifest_sha256']
                and split.digest(folder/'full/sid03-sizing.json') == report['sizing_receipt_sha256']
                and assets(candidate) == companions, 'input/manifest/companion drift')
        require(identity == {n: split.digest(p) for n, p in [('bend', bend), ('cc', cc), ('objcopy', objcopy)]},
                'toolchain identity drift')
        if probe_part is not None:
            d = folder/'full'/f'part{probe_part:03}'
            require(split.digest(d/'part.o') == built['object']['sha256'] and
                    split.digest(d/'program.c') == built['c_sha256'], 'component artifact drift')
            report['component'] = built['object']
            report['status'] = _label(service, PROBED_SUFFIX)
        else:
            require(split.digest(folder/'full/linked.bin') == built['linked']['sha256'], 'linked ELF digest drift')
            report['binary'] = built['linked']
            report['status'] = _label(service, BUILT_SUFFIX)
        report['source_integrity_final'] = 'PASS'
    except Exception as exc:
        report['diagnostic'] = f'{type(exc).__name__}: {exc}'
        if report.get('active_stage'):
            report['status'] = report['active_stage'] + '_BLOCKED'
    finally:
        save()
    return report


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--service', choices=('slh','stable_hub','seh'), default='slh')
    p.add_argument('--run', type=Path, required=True, help='repository-relative retained B03D run')
    p.add_argument('--source-only', action='store_true', help='emit and verify the plan without native tools')
    p.add_argument('--budget-gib', type=float, default=DEFAULT_BUDGET_GIB)
    p.add_argument('--resume', type=Path, help='retained SID03 run; reuse only exact verified object recipes')
    p.add_argument('--weak-memo-values', action='store_true', help='experimental weak-value memo tables (opens excluded)')
    p.add_argument('--probe-part', type=int, help='compile only this full SLH component after fresh small controls; no link or service qualification')
    a = p.parse_args(argv)
    if a.probe_part is not None and (a.probe_part < 0 or a.source_only):
        p.error('--probe-part requires native execution and a nonnegative part ID')
    if not 4 <= a.budget_gib <= DEFAULT_BUDGET_GIB:
        p.error('--budget-gib must be between 4 and 12')
    if not a.source_only:
        from .docker_toolchain import route_campaign
        routed = route_campaign('sid03_bounded_native', argv)
        if routed is not None:
            return routed
    folder = ROOT/REPORT_DIR/('run-' + uuid.uuid4().hex[:16])
    report = run(ROOT, a.run, folder, source_only=a.source_only, budget_gib=a.budget_gib, cache=a.resume, probe_part=a.probe_part, weak_values=a.weak_memo_values, service=a.service)
    print('SID03', report['status'], report.get('diagnostic', ''), flush=True)
    print('REPORT', folder/'report.json', flush=True)
    return 0 if report['status'].endswith((BUILT_SUFFIX, PLANNED_SUFFIX, PROBED_SUFFIX)) else 2


if __name__ == '__main__':
    raise SystemExit(main())
