"""Static project capability census. No application imports or execution.

Conservative syntactic inventory, not a proof-coverage or translation verdict.
Imported submodules and package initializers are included when present under
an explicit project root; dynamic dependencies and external contracts remain
outside this census. Reports retain source locations and exact source hashes.
"""
from __future__ import annotations

import argparse
import ast
from collections import Counter, deque
from hashlib import sha256
import json
from pathlib import Path
import uuid


KINDS = {
    ast.FunctionDef:'function',ast.AsyncFunctionDef:'async_function',ast.ClassDef:'class',
    ast.Assign:'assignment',ast.AnnAssign:'annotated_assignment',ast.AugAssign:'augmented_assignment',
    ast.Delete:'deletion',ast.Attribute:'attribute_access',ast.Subscript:'subscript',
    ast.List:'list_literal',ast.Dict:'dict_literal',ast.Set:'set_literal',ast.Tuple:'tuple_literal',
    ast.ListComp:'list_comprehension',ast.DictComp:'dict_comprehension',ast.SetComp:'set_comprehension',
    ast.GeneratorExp:'generator_expression',ast.If:'branch',ast.IfExp:'conditional_expression',
    ast.Match:'pattern_match',ast.For:'for_loop',ast.AsyncFor:'async_for',ast.While:'while_loop',
    ast.Break:'break',ast.Continue:'continue',ast.Try:'try',ast.TryStar:'exception_group',
    ast.ExceptHandler:'exception_handler',ast.Raise:'raise',ast.With:'context_manager',
    ast.AsyncWith:'async_context_manager',ast.Await:'await',ast.Yield:'yield',ast.YieldFrom:'yield_from',
    ast.Call:'call',ast.Lambda:'lambda',ast.Import:'import',ast.ImportFrom:'import_from',
    ast.Global:'global',ast.Nonlocal:'nonlocal',ast.NamedExpr:'assignment_expression',
}


def census(root, entry, *, max_modules=256):
    root=Path(root).resolve(); entry=Path(entry)
    entry=(root/entry).resolve() if not entry.is_absolute() else entry.resolve()
    if not entry.is_relative_to(root) or entry.suffix!='.py' or not entry.is_file():
        raise ValueError('entry must be an existing Python file inside project root')
    if not 1<=max_modules<=4096: raise ValueError('max_modules must be 1..4096')
    def rel(p): return p.relative_to(root).as_posix()
    def resolve(name):
        parts=name.split('.')
        if not name or not all(x.isidentifier() for x in parts): return None
        base=root.joinpath(*parts)
        for p in (base.with_suffix('.py'),base/'__init__.py'):
            p=p.resolve()
            if p.is_relative_to(root) and p.is_file(): return p
        return None
    queue=deque([entry]); scheduled={entry}; modules=[]; external=set(); uncertain=[]; failures=[]; counts=Counter()
    def schedule(p):
        if p not in scheduled:
            scheduled.add(p); queue.append(p)
        # Include package initializers without executing them.
        parent=p.parent
        while parent!=root:
            init=(parent/'__init__.py').resolve()
            if init.is_relative_to(root) and init.is_file() and init not in scheduled:
                scheduled.add(init); queue.append(init)
            parent=parent.parent
    schedule(entry)
    while queue and len(modules)+len(failures)<max_modules:
        p=queue.popleft(); path=rel(p)
        try:
            data=p.read_bytes(); tree=ast.parse(data,filename=path)
        except (OSError,SyntaxError,ValueError) as exc:
            failures.append({'path':path,'error':str(exc)}); continue
        package=list(p.relative_to(root).parts[:-1]); deps=set(); imports=[]; dynamic=[]; sites={}; local_counts=Counter()
        for n in ast.walk(tree):
            kind=KINDS.get(type(n))
            if kind:
                local_counts[kind]+=1
                if kind!='call' and kind!='attribute_access':
                    sites.setdefault(kind,[]).append(n.lineno)
            if isinstance(n,(ast.Import,ast.ImportFrom)):
                if isinstance(n,ast.Import):
                    requested=[a.name for a in n.names]; probes=[]
                else:
                    base=n.module or ''
                    if n.level:
                        if n.level>len(package):
                            uncertain.append({'path':path,'line':n.lineno,'reason':'relative import beyond package'}); continue
                        base='.'.join(package[:len(package)-n.level+1]+([base] if base else []))
                    requested=[base]; probes=[base+'.'+a.name for a in n.names if a.name!='*' and base]
                    if any(a.name=='*' for a in n.names): uncertain.append({'path':path,'line':n.lineno,'reason':'wildcard import'})
                for name in requested:
                    found=resolve(name)
                    if found:
                        deps.add(rel(found)); schedule(found); imports.append({'line':n.lineno,'module':name,'resolution':'LOCAL_FILE'})
                    else:
                        external.add(name); imports.append({'line':n.lineno,'module':name,'resolution':'NO_LOCAL_FILE'})
                for name in probes:
                    found=resolve(name)
                    if found: deps.add(rel(found)); schedule(found)
            if isinstance(n,ast.Call):
                f=n.func
                if isinstance(f,ast.Name) and f.id in ('__import__','eval','exec') or isinstance(f,ast.Attribute) and f.attr in ('import_module','exec_module'):
                    dynamic.append({'line':n.lineno,'expression':ast.unparse(f)})
        counts.update(local_counts)
        modules.append({'path':path,'sha256':sha256(data).hexdigest(),'counts':dict(sorted(local_counts.items())),
                        'sites':{k:sorted(v) for k,v in sorted(sites.items())},'local_dependencies':sorted(deps),
                        'imports':sorted(imports,key=lambda x:(x['line'],x['module'])),'dynamic_candidates':dynamic})
    return {'schema':'py3-bend2.compiler-source-census.v1','entry':rel(entry),'status':'PARTIAL' if queue or failures else 'STATIC_CENSUS_COMPLETE',
            'scope':'STATIC_LOCAL_IMPORT_OVERAPPROXIMATION_NOT_RUNTIME_CLOSURE','proof_status':'NOT_ESTABLISHED',
            'translation_status':'NOT_RUN','modules':sorted(modules,key=lambda x:x['path']),'module_count':len(modules),
            'counts':dict(sorted(counts.items())),'external_imports':sorted(external),'uncertain_imports':uncertain,
            'unvisited':sorted(rel(p) for p in queue),'failures':failures,
            'limitations':['dynamic imports and conditional runtime selection not resolved','external packages and their effect contracts not verified',
                           'syntactic occurrence is not proof coverage','module initializers and imported attributes not semantically linked']}


def main(argv=None):
    p=argparse.ArgumentParser(description='Inventory a Python application and static local dependency requirements without executing it.')
    p.add_argument('--entry',type=Path,required=True); p.add_argument('--root',type=Path,default=Path.cwd()); p.add_argument('--max-modules',type=int,default=256)
    opt=p.parse_args(argv)
    try: report=census(opt.root,opt.entry,max_modules=opt.max_modules)
    except (OSError,ValueError) as exc:
        p.error(str(exc))
    folder=Path('runtime/reports/python3_to_bend2_compiler_audit')/uuid.uuid4().hex[:16]; folder.mkdir(parents=True,exist_ok=False)
    out=folder/'report.json'; out.write_text(json.dumps(report,indent=2,sort_keys=True)+'\n',encoding='utf-8')
    print('PY_BEND_COMPILER_CENSUS',report['status'])
    print('PY_BEND_COMPILER_MODULES',report['module_count'])
    print('PY_BEND_COMPILER_EXTERNAL_IMPORTS',len(report['external_imports']))
    print('PY_BEND_COMPILER_UNVISITED',len(report['unvisited']))
    print('PY_BEND_COMPILER_PARSE_FAILURES',len(report['failures']))
    print('PY_BEND_COMPILER_WHOLE_PROGRAM_PROOF NOT_ESTABLISHED')
    print('REPORT',out)
    return 0 if report['status']=='STATIC_CENSUS_COMPLETE' else 2
