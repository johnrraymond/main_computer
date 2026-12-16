"""Compile the real Stable Hub with the general backend, and retain a blocker census.

No source substitution, Python service execution, production connectivity or deployment.
The static census is conservative: it does not prove reachability or unsupportedness
of every construct, and fail-fast compiler diagnostics are not exhaustive.
"""
from __future__ import annotations

import argparse
import ast
from collections import Counter
from contextlib import ExitStack
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time
import tokenize
import uuid

from . import translate, TranslationError
from . import build as native_build
from . import native_execution as native
from .coolify import HUB_CONTRACT, SEH_CONTRACT, discover, module_index
from .deployment import SEH_ENTRY, stage_seh
from .project import HOST, PASSTHROUGH, docstring, literal, main_guard, ProjectLinker
from .proof_gate import version_ready

ROOT = Path(__file__).resolve().parents[2]
ENTRY = 'main_computer/stable_hub.py'
SCHEMA = 'py3-bend2.stable-hub-compilation.v1'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def fingerprint(root, paths):
    result = {}
    for rel in sorted(set(paths)):
        path = root / rel
        if not path.resolve().is_relative_to(root):
            raise ValueError('source outside project: ' + rel)
        result[rel] = sha(path.read_bytes()) if path.is_file() else None
    return result


def read_source(path):
    with tokenize.open(path) as stream:
        return stream.read()


def diagnostic(exc, root):
    if isinstance(exc, TranslationError):
        source = Path(exc.source)
        if source.is_absolute() and source.is_relative_to(root):
            source = source.relative_to(root)
        return {'type': type(exc).__name__, 'source': source.as_posix(),
                'line': exc.line, 'column': exc.column, 'message': exc.message}
    return {'type': type(exc).__name__, 'message': str(exc)}


def import_target(node, package):
    if isinstance(node, ast.Import):
        return [(a.name, None, a.asname) for a in node.names]
    if node.level:
        parts = package.split('.') if package else []
        if node.level > len(parts):
            base = '<invalid-relative-import>'
        else:
            base = '.'.join(parts[:len(parts)-node.level+1] + ([node.module] if node.module else []))
    else:
        base = node.module or ''
    return [(base, a.name, a.asname) for a in node.names]


def baseline_literal(node):
    # Preserve the original census definition across compiler feature upgrades.
    if isinstance(node,ast.Constant):return type(node.value) in (str,int,bool,type(None))
    if isinstance(node,ast.UnaryOp):return isinstance(node.op,(ast.UAdd,ast.USub)) and isinstance(node.operand,ast.Constant) and type(node.operand.value) is int
    if isinstance(node,ast.BinOp) and isinstance(node.op,(ast.Add,ast.Sub,ast.Mult)):
        return baseline_literal(node.left) and baseline_literal(node.right) and literal(node) is not None and type(literal(node).value) is int
    return False


def census(root, service):
    """All sites in the reviewed static closure, not just first compiler error."""
    index = module_index(root)
    closure = set(service.modules)
    imports, sites, calls, counts = [], [], [], Counter()
    for rel in sorted(closure):
        tree = ast.parse(read_source(root / rel), filename=rel)
        name = rel[:-3].replace('/', '.').removesuffix('.__init__')
        package = name if rel.endswith('/__init__.py') else name.rpartition('.')[0]
        top = set(tree.body)
        aliases = {}
        for n in ast.walk(tree):
            counts[type(n).__name__] += 1
            scope = 'top_level' if n in top else 'nested'
            def site(kind, **extra):
                sites.append({'path': rel, 'line': n.lineno, 'column': n.col_offset+1,
                              'kind': kind, 'scope': scope, **extra})
            if isinstance(n, (ast.Import, ast.ImportFrom)):
                for target, member, alias in import_target(n, package):
                    local = index.get(target+'.'+member) if member else None
                    local = local or index.get(target)
                    if local:
                        status = ('LOCAL_IN_CLOSURE' if local in closure else
                                  'LOCAL_OUTSIDE_REVIEWED_CLOSURE')
                    elif target.startswith('main_computer') or target.startswith('<') or getattr(n, 'level', 0):
                        status = 'UNRESOLVED_LOCAL_IMPORT'
                    elif target == '__future__':
                        status = 'COMPILER_DIRECTIVE_REVIEW_REQUIRED'
                    elif target in PASSTHROUGH:
                        status = 'PARTIAL_ANNOTATION_BINDING'
                    elif target in HOST or (target in ('collections','queue') and member in ('deque','Queue')):
                        status = 'PARTIAL_HOST_BINDING'
                    else:
                        status = 'NO_GENERAL_LINKER_BINDING'
                    imports.append({'path': rel, 'line': n.lineno, 'scope': scope,
                                    'module': target, 'member': member, 'alias': alias,
                                    'status': status, 'resolved_path': local})
                    # Lexical alias hints only: shadowing and indirect calls are not resolved.
                    if not local and status != 'COMPILER_DIRECTIVE_REVIEW_REQUIRED':
                        key = alias or member or target.split('.')[0]
                        aliases.setdefault(key, set()).add(target + ('.'+member if member else ''))
            if n in top and not isinstance(n, (ast.Import, ast.ImportFrom, ast.FunctionDef, ast.ClassDef, ast.Pass)) and not docstring(n):
                if isinstance(n, ast.Assign) and len(n.targets)==1 and isinstance(n.targets[0], ast.Name) and baseline_literal(n.value):
                    pass
                elif main_guard(n) and n is tree.body[-1]:
                    pass
                else:
                    site('MODULE_INITIALIZATION', node=type(n).__name__)
            if isinstance(n, (ast.AsyncFunctionDef, ast.Await, ast.AsyncFor, ast.AsyncWith)):
                site('ASYNC_SUSPENSION', node=type(n).__name__)
            if isinstance(n, (ast.Try, ast.TryStar, ast.Raise)):
                site('EXCEPTION_AND_UNWINDING', node=type(n).__name__)
            if isinstance(n, (ast.With, ast.AsyncWith)):
                site('CONTEXT_MANAGER_AND_FINALIZATION', node=type(n).__name__)
            if isinstance(n, (ast.Global, ast.Nonlocal)):
                site('MUTABLE_SCOPE', node=type(n).__name__)
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.decorator_list:
                site('DECORATOR_EXECUTION', name=n.name)
            if isinstance(n, ast.ClassDef) and (n.bases or n.keywords):
                site('CLASS_INHERITANCE_OR_METACLASS', name=n.name)
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and (n.args.defaults or any(x is not None for x in n.args.kw_defaults) or n.args.vararg or n.args.kwarg or n.args.kwonlyargs or n.args.posonlyargs):
                site('FUNCTION_ARGUMENT_BINDING', name=n.name)
            if isinstance(n, (ast.Yield, ast.YieldFrom)):
                site('GENERATOR_SUSPENSION', node=type(n).__name__)
            if isinstance(n, (ast.ListComp, ast.DictComp, ast.SetComp, ast.GeneratorExp, ast.Lambda, ast.Match, ast.Delete, ast.JoinedStr, ast.Starred)):
                site('LOWERING_REVIEW', node=type(n).__name__)
            if isinstance(n, ast.Call):
                fn = n.func
                if ((isinstance(fn, ast.Name) and fn.id in ('__import__','eval','exec','import_module')) or
                    (isinstance(fn, ast.Attribute) and fn.attr in ('import_module','spec_from_file_location'))):
                    site('DYNAMIC_IMPORT_OR_EXECUTION')
        for n in ast.walk(tree):
            if not isinstance(n, ast.Call):
                continue
            fn = n.func
            parts = []
            while isinstance(fn, ast.Attribute):
                parts.insert(0, fn.attr)
                fn = fn.value
            if isinstance(fn, ast.Name) and fn.id in aliases:
                calls.append({'path': rel, 'line': n.lineno, 'column': n.col_offset+1,
                              'call': '.'.join([fn.id, *parts]), 'candidate_imports': sorted(aliases[fn.id]),
                              'status': 'LEXICAL_FOREIGN_CALL_HINT_NOT_RESOLVED'})
    order = lambda x: (x['path'], x['line'], x.get('column', 0), str(x))
    return {'scope': 'STATIC_SYNTAX_AND_IMPORT_CENSUS_NOT_EXHAUSTIVE_SEMANTIC_BLOCKERS',
            'imports': sorted(imports, key=order), 'sites': sorted(sites, key=order),
            'foreign_call_hints': sorted(calls, key=order),
            'site_counts': dict(sorted(Counter(s['kind'] for s in sites).items())),
            'import_counts': dict(sorted(Counter(s['status'] for s in imports).items())),
            'ast_node_counts': dict(sorted(counts.items()))}


def emit(message):
    # Preserve Unicode diagnostics on Windows consoles with legacy code pages.
    encoding = sys.stdout.encoding or 'utf-8'
    print(str(message).encode(encoding, errors='backslashreplace').decode(encoding), flush=True)


def run(root, folder, *, bend='bend', wsl=False, timeout=600, source_only=False, compiler_regressions=False, service_name='stable_hub'):
    if service_name not in ('stable_hub','seh'):raise ValueError('unsupported service target')
    entry = ENTRY if service_name=='stable_hub' else SEH_ENTRY
    contract = HUB_CONTRACT if service_name=='stable_hub' else SEH_CONTRACT
    prefix = 'STABLE_HUB_COMPILE' if service_name=='stable_hub' else 'SEH_COMPILE'
    stack = ExitStack()
    root = Path(root).resolve()
    folder = Path(folder).resolve()
    folder.mkdir(parents=True, exist_ok=False)
    report = {'schema': SCHEMA if service_name=='stable_hub' else 'py3-bend2.seh-compilation.v1', 'entry': entry, 'service': service_name, 'backend': 'general', 'status': 'INCOMPLETE',
              'service_execution': 'NOT_RUN', 'external_connections': 'NOT_ATTEMPTED',
              'semantic_preservation': 'NOT_PROVED', 'production_promotion': False,
              'modules': [], 'whole_service': {'status': 'NOT_RUN'}}
    def save():
        temp = folder / 'report.json.tmp'
        temp.write_text(json.dumps(report, indent=2, sort_keys=True)+'\n', encoding='utf-8')
        temp.replace(folder / 'report.json')
    save()
    try:
        if compiler_regressions:
            from .compiler_semantics_gate import run as run_feature_gate
            report['compiler_regressions']=run_feature_gate(folder/'compiler_regressions',bend=bend,wsl=wsl,timeout=timeout,source_only=source_only)
            from .value_iteration_gate import run as run_iteration_gate
            report['value_iteration_regressions']=run_iteration_gate(folder/'value_iteration_regressions',bend=bend,wsl=wsl,timeout=timeout,source_only=source_only)
            save()
        service = next(s for s in discover(root) if s.name == service_name)
        report['closure'] = {'scope': 'CHECKED_IN_HUB_DEPLOYMENT_STATIC_IMPORT_CLOSURE' if service_name=='stable_hub' else 'CHECKED_IN_SEH_DEPLOYMENT_STATIC_IMPORT_CLOSURE',
                             'modules': list(service.modules), 'required': list(service.required),
                             'missing': list(service.missing), 'external': list(service.external),
                             'dynamic_import_sites': list(service.dynamic_import_sites)}
        paths = set(service.modules) | set(service.required) | {contract}
        compiler_root = root/'tools/python3_to_bend2'
        paths.update(p.relative_to(root).as_posix() for p in compiler_root.iterdir()
                     if p.is_file() and p.suffix in ('.py','.c','.h','.js','.bend'))
        before = fingerprint(root, paths)
        report['input_sha256'] = before
        emit(f'{prefix} CLOSURE {len(service.modules)} MODULES {len(service.missing)} MISSING_INPUTS')
        report['census'] = census(root, service)
        # Inventory real foreign boundaries; do not claim a linkable adapter.
        boundaries={}
        for sdk, obligations in {
            'fdb':['API version and native client lifecycle','tuple encoding and ordered byte ranges','transaction callback retry and conflict semantics','commit, cancellation, and future ownership'],
            'temporalio':['client and worker lifecycle','workflow and activity registration','deterministic replay and workflow identity','async futures, cancellation and exception propagation'],
        }.items():
            def belongs(name):return name==sdk or name.startswith(sdk+'.')
            boundaries[sdk]={'status':'INVENTORIED_NOT_IMPLEMENTED','imports':[x for x in report['census']['imports'] if belongs(x['module'])], 'lexical_calls':[x for x in report['census']['foreign_call_hints'] if any(belongs(a) for a in x['candidate_imports'])], 'required_contracts':obligations}
        report['sdk_boundaries']={k:v for k,v in boundaries.items() if k in service.external}
        emit(prefix+' MISSING '+json.dumps(list(service.missing)))
        emit(prefix+' EXTERNAL '+json.dumps(list(service.external)))
        emit(prefix+' SITE_COUNTS '+json.dumps(report['census']['site_counts'],sort_keys=True))
        save()
        # Always attempt the actual service, even when a dependency was missing.
        emit(prefix+' WHOLE_SERVICE BEGIN')
        if source_only and service_name=='stable_hub':
            try:
                linker = ProjectLinker(root, root/entry)
                source = linker.flatten()
                code = translate(source, entry)
                linker.check_unchanged()
                (folder/'whole_service.bend').write_bytes(code.encode('utf-8'))
                report['whole_service'] = {'status': 'EMITTED_NATIVE_NOT_REQUESTED', 'bend_sha256': sha(code.encode('utf-8'))}
            except Exception as exc:
                report['whole_service'] = {'status': 'REJECTED', 'diagnostic': diagnostic(exc, root)}
        else:
            try:
                report['whole_service'] = native_build.build(root/entry, folder/'whole_service', project_root=root,
                    bend=bend, wsl=wsl, timeout=timeout, deployment='repository' if service_name=='stable_hub' else 'seh', source_only=source_only)
            except Exception as exc:
                report['whole_service']={'status':'ERROR','diagnostic':diagnostic(exc,root)}
        link_root=root
        if service_name=='seh':
            try:
                link_root, manifest, _=stack.enter_context(stage_seh(root))
                report['deployment_namespace']=manifest
            except Exception as exc:
                link_root=None
                report['deployment_namespace_error']=diagnostic(exc,root)
        emit(prefix+' WHOLE_SERVICE '+report['whole_service']['status'])
        failure = report['whole_service'].get('diagnostic') or report['whole_service'].get('error')
        if failure:
            emit(prefix+' WHOLE_SERVICE_DETAIL '+json.dumps(failure,ensure_ascii=True))
        save()
        readiness = None if source_only else native.preflight(bend, wsl=wsl)
        report['toolchain'] = {'status': 'NOT_REQUESTED'} if readiness is None else {
            'status': 'READY' if version_ready(readiness,wsl=wsl) else 'UNAVAILABLE_OR_VERSION_MISMATCH', 'detail': readiness.detail}
        for i, rel in enumerate(service.modules):
            row = {'path': rel, 'sha256': before[rel], 'link': {'status':'NOT_RUN'},
                   'emission': {'status':'NOT_RUN'}, 'native': {'status':'NOT_RUN'}}
            report['modules'].append(row)
            emit(f'{prefix} MODULE {i+1}/{len(service.modules)} {rel} BEGIN')
            if not rel.endswith('/__init__.py') and rel.startswith('main_computer/'):
                try:
                    if link_root is None:raise TranslationError('deployment namespace unavailable',source=rel)
                    linker = ProjectLinker(link_root, link_root/rel)
                    linker.load(linker.entry_name)
                    linker.check_unchanged()
                    row['link'] = {'status':'DECLARATIONS_LOADED_NOT_FULLY_LINKED'}
                except Exception as exc:
                    row['link'] = {'status':'REJECTED' if isinstance(exc, TranslationError) else 'ERROR', 'diagnostic':diagnostic(exc,link_root or root)}
            else:
                row['link'] = {'status':'NOT_APPLICABLE_PACKAGE_OR_LAUNCHER'}
            sub = folder/'modules'/f'{i+1:03d}'
            try:
                code = translate(read_source(root/rel), rel)
                sub.mkdir(parents=True)
                (sub/'program.bend').write_bytes(code.encode('utf-8'))
                row['emission'] = {'status':'EMITTED', 'bend_sha256':sha(code.encode('utf-8')), 'artifact':(sub/'program.bend').relative_to(folder).as_posix()}
            except Exception as exc:
                row['emission'] = {'status':'REJECTED' if isinstance(exc, TranslationError) else 'ERROR', 'diagnostic':diagnostic(exc,root)}
                row['native'] = {'status':'BLOCKED_BY_EMISSION'}
                # Library modules do not have a script entry point. Try the
                # same general immutable-value compiler on the entire source,
                # not on a selected subset or a replacement implementation.
                # Never mask a rejected executable entry point with a stub.
                tree=ast.parse(read_source(root/rel),filename=rel)
                if isinstance(exc,TranslationError) and not any(isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and n.name=='main' for n in tree.body):
                    from .value_module_gate import run as value_gate
                    try:
                        value=value_gate(root/rel,rel,sub,bend=bend,wsl=wsl,timeout=timeout,source_only=source_only,ready=readiness is not None and version_ready(readiness,wsl=wsl))
                    except TranslationError as lib_exc:
                        row['library_diagnostic']=diagnostic(lib_exc,root)
                    except Exception as lib_exc:
                        row['library_diagnostic']=diagnostic(lib_exc,root)
                        row['emission']['status']='ERROR'
                    else:
                        row['typed_emission_diagnostic']=row['emission']['diagnostic']
                        row['emission']={'status':'EMITTED','backend':value['backend'],'scope':value['scope'],'bend_sha256':value['bend_sha256'],'artifact':(sub/'program.bend').relative_to(folder).as_posix()}
                        row['library_gate']=value
                        row['native']={'status':value['status'] if value['status']!='EMITTED' else ('NOT_REQUESTED' if source_only else 'BLOCKED_BY_TOOLCHAIN')}
                        if value.get('binary_sha256'):row['native']['binary_sha256']=value['binary_sha256']
                        if value.get('error'):row['native']['diagnostic']={'message':value['error']}
                        emit(prefix+' LIBRARY_GATE '+rel+' '+row['native']['status']+' '+str(value['native_matches'])+'/'+str(value['cases']))
            else:
                if readiness is None:
                    row['native'] = {'status':'NOT_REQUESTED'}
                elif not version_ready(readiness,wsl=wsl):
                    row['native'] = {'status':'BLOCKED_BY_TOOLCHAIN'}
                else:
                    try:
                        result = native_build.compile_native(code,bend,wsl,timeout)
                        (sub/'compiler.stderr.txt').write_text(result.stderr,encoding='utf-8')
                        data, compiler, binary_hash = native_build.unpack_native(result)
                        (sub/'program.bin').write_bytes(data)
                        row['native'] = {'status':'STANDALONE_NATIVE_BUILT', 'binary_sha256':binary_hash,
                                         'compiler_sha256':compiler, 'artifact':(sub/'program.bin').relative_to(folder).as_posix()}
                    except Exception as exc:
                        row['native'] = {'status':'TIMEOUT' if isinstance(exc,subprocess.TimeoutExpired) else 'REJECTED', 'diagnostic':diagnostic(exc,root)}
            # The integrated object/effect backend has source-bound coverage
            # for the complete configuration library. Keep the prior native
            # paths as the authority for previously verified modules.
            from .service_objects_gate import CONFIG, run_module as object_gate
            if rel==CONFIG and row['emission']['status']=='REJECTED':
                try:
                    value=object_gate(root/rel,rel,sub/'objects',bend=bend,wsl=wsl,timeout=timeout,source_only=source_only,ready=readiness is not None and version_ready(readiness,wsl=wsl))
                    if value.get('bend_sha256') and value.get('scope')=='ALL_SOURCE_FUNCTIONS_AND_INITIALIZATION':
                        row['typed_emission_diagnostic']=row['emission']['diagnostic']
                        row['emission']={'status':'EMITTED','backend':value['backend'],'scope':value['scope'],'bend_sha256':value['bend_sha256'],'artifact':(sub/'objects/program.bend').relative_to(folder).as_posix()}
                        row['library_gate']=value
                        row['native']={'status':value['status'] if value['status']!='EMITTED' else ('NOT_REQUESTED' if source_only else 'BLOCKED_BY_TOOLCHAIN')}
                        if value.get('binary_sha256'):row['native']['binary_sha256']=value['binary_sha256']
                        if value.get('error'):row['native']['diagnostic']={'message':value['error']}
                    else:row['object_runtime_diagnostic']=value.get('error',value['status'])
                except Exception as obj_exc:row['object_runtime_diagnostic']=diagnostic(obj_exc,root)
            emit(prefix+' MODULE '+rel+' '+row['emission']['status']+' / '+row['native']['status'])
            if row['emission'].get('diagnostic'):
                emit(prefix+' EMISSION_DETAIL '+json.dumps(row['emission']['diagnostic'],ensure_ascii=True))
            if row.get('library_diagnostic'):
                emit(prefix+' LIBRARY_DETAIL '+json.dumps(row['library_diagnostic'],ensure_ascii=True))
            if row['native'].get('diagnostic'):
                emit(prefix+' NATIVE_DETAIL '+json.dumps(row['native']['diagnostic'],ensure_ascii=True))
            save()
        report['summary'] = {key:dict(sorted(Counter(row[key]['status'] for row in report['modules']).items()))
                             for key in ('link','emission','native')}
        report['summary']['emission_diagnostics'] = dict(Counter(row['emission']['diagnostic']['message'] for row in report['modules'] if row['emission']['status']=='REJECTED').most_common())
        if fingerprint(root,paths) != before:
            report['status'] = 'INPUT_CHANGED'
        elif any(row[key]['status']=='ERROR' for row in report['modules'] for key in ('link','emission','native')):
            report['status'] = 'INCOMPLETE'
        elif service.missing:
            report['status'] = 'BLOCKED_MISSING_DEPLOYMENT_INPUTS'
        elif report['whole_service']['status']=='NATIVE_BUILT':
            report['status'] = 'NATIVE_SERVICE_ENTRY_BUILT_NOT_EXECUTED'
        else:
            report['status'] = 'COMPILATION_BLOCKERS_RECORDED'
    except Exception as exc:
        report['error'] = diagnostic(exc,root)
        report['status'] = 'INCOMPLETE'
    finally:
        try:stack.close()
        except Exception as exc:
            report['status']='INPUT_CHANGED'
            report['integrity_error']=diagnostic(exc,root)
        save()
        emit(prefix+' '+report['status'])
        emit(prefix+' SUMMARY '+json.dumps(report.get('summary',{}),sort_keys=True))
        if report.get('error'):
            emit(prefix+' ERROR '+json.dumps(report['error']))
        emit('REPORT '+str(folder/'report.json'))
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project-root', type=Path, default=ROOT)
    parser.add_argument('--wsl', action='store_true')
    parser.add_argument('--bend', default='bend')
    parser.add_argument('--timeout', type=int, default=600, help='native compile timeout per attempt, seconds')
    parser.add_argument('--compiler-regressions', action='store_true', help='run SHC01-05 feature gate before service census; retain all results')
    parser.add_argument('--source-only', action='store_true', help='diagnostic source pass without native compiler')
    args = parser.parse_args(argv)
    if args.timeout < 1:
        parser.error('--timeout must be positive')
    root = args.project_root.resolve()
    folder = root/'runtime/reports/python3_to_bend2_stable_hub_compile'/f'{time.time_ns()}-{uuid.uuid4().hex[:8]}'
    report = run(root,folder,bend=args.bend,wsl=args.wsl,timeout=args.timeout,source_only=args.source_only,compiler_regressions=args.compiler_regressions)
    return 0 if report['status']=='NATIVE_SERVICE_ENTRY_BUILT_NOT_EXECUTED' and (not args.compiler_regressions or (report.get('compiler_regressions',{}).get('status')=='NATIVE_DIFFERENTIAL_PASS' and report.get('value_iteration_regressions',{}).get('status')=='LIBRARY_NATIVE_DIFFERENTIAL_PASS')) else 2


if __name__ == '__main__':
    raise SystemExit(main())
