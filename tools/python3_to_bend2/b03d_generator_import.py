"""Native differential acceptance for resumable generators and closed imports."""
from pathlib import Path
import json
import subprocess
import sys
from .b03_native_bindings import build, sha
from .compiler_semantics_gate import RUN_ELF
from .service_objects_gate import ORACLE
from .service_objects import Compiler
from . import native_execution as native

SOURCES={
 'shared.py':"STATE={'seed': 17}\n",
 'lazy_dep.py':"from shared import STATE\nVALUE=STATE.pop('seed')\ndef add(value,step=2):\n    return VALUE+value+step\n",
 'entry.py':'''import importlib
from shared import STATE

def lazy_import(name):
    before=STATE.get('seed')
    first=importlib.import_module('lazy_dep')
    second=importlib.import_module(name)
    cb=first.add
    return (before, STATE.get('seed'), first is second, cb is second.add, first.VALUE, second.add(3), cb(4,step=6))

def local_import():
    from lazy_dep import VALUE, add
    return (VALUE, add(2))

def missing(name):
    try:
        importlib.import_module(name)
    except ImportError:
        return 'refused'
    return 'unexpected'

def sequence(n,seen):
    seen.append('start')
    for x in range(n):
        if x==1: continue
        seen.append(x)
        yield x
    else:
        seen.append('end')

def lazy():
    seen=[]
    g=sequence(4,seen)
    before=list(seen)
    first=next(g)
    mid=list(seen)
    rest=list(g)
    return (before,first,mid,rest,seen,next(g,99),iter(g) is g)

def nested():
    values=[1,2]
    scale=2
    g=(x*y*scale for x in values for y in [1,3] if x+y>2)
    scale=4
    values.append(3)
    return (next(g),tuple(g))

def delegate():
    yield 1
    yield from [2,3]
    yield 4

def delegated():
    left=delegate()
    right=delegate()
    return (next(left),next(left),next(right),sum(left),list(right),next(right,-1))

def short_circuit():
    seen=[]
    def values():
        for x in [0,1,2]:
            seen.append(x)
            yield x
    g=values()
    first=any(g)
    mid=list(seen)
    second=all(g)
    return (first,mid,second,seen,list(g))

def fails():
    yield 5
    raise ValueError('bad generator')

def error_cleanup():
    g=fails()
    first=next(g)
    try:
        next(g)
    except ValueError:
        pass
    try:
        next(g)
    except StopIteration:
        return (first,next(g,99))
    return None

def consumer_loop():
    g=delegate()
    values=[]
    for x in g:
        values.append(x)
        if x==2: break
    return (values,list(g))

def lazy_outer():
    seen=[]
    def source():
        seen.append('outer')
        return [1,2]
    def mapped(x):
        seen.append(x)
        return x+1
    g=(mapped(x) for x in source())
    before=list(seen)
    return (before,next(g),seen,list(g))
'''}
CASES=[('lazy_import',['lazy_dep']),('local_import',[]),('missing',['unlinked']),('lazy',[]),('nested',[]),('delegated',[]),('short_circuit',[]),('error_cleanup',[]),('consumer_loop',[]),('lazy_outer',[])]


def generator_import_gate(root,folder,args):
    folder=Path(folder).resolve();folder.mkdir(parents=True,exist_ok=True)
    project=folder/'project';project.mkdir(exist_ok=True)
    for name,src in SOURCES.items():(project/name).write_text(src,encoding='utf8')
    entry=project/'entry.py';manifest=folder/'cases.json';manifest.write_text(json.dumps({'probes':'','cases':CASES}),encoding='utf8')
    reference=ORACLE.replace('ns=runpy.run_path','sys.path.insert(0,str(path.parent))\nns=runpy.run_path',1)
    proc=subprocess.run([sys.executable,'-I','-c',reference,str(entry),str(manifest)],cwd=folder,capture_output=True,text=True,timeout=min(args.timeout,60))
    expected=proc.stdout.splitlines()
    if proc.returncode or proc.stderr or len(expected)!=len(CASES) or not all(x.startswith('OK:') for x in expected):raise RuntimeError('generator/import reference failed: '+proc.stderr+proc.stdout)
    code=Compiler(SOURCES['entry.py'],'entry.py',project_root=project).compile(cases=CASES)
    row={'scope':'CLOSED_WORLD_RUNTIME_IMPORT_AND_SYNCHRONOUS_ITERATION_NOT_GENERAL_PYTHON_IMPORT_PROTOCOL','status':'GENERATOR_IMPORT_SOURCE_EMITTED_NOT_VERIFIED','source_sha256':{name:sha(src.encode()) for name,src in SOURCES.items()},'cases':len(CASES),'oracle':expected,'native_matches':0,'production_promotion':False}
    binary=build(code,folder,args,row)
    if binary is not None:
        if args.wsl:proc=native._wsl(RUN_ELF,args.bend,sha(binary),source=binary,timeout=args.timeout)
        else:
            elf=folder/'program.bin';elf.chmod(0o700);proc=subprocess.run([str(elf)],cwd=folder,capture_output=True,text=True,timeout=args.timeout)
        actual=proc.stdout.splitlines();row.update(exit=proc.returncode,actual=actual,stderr=proc.stderr,native_matches=sum(a==b for a,b in zip(expected,actual)))
        row['status']='GENERATOR_IMPORT_NATIVE_DIFFERENTIAL_PASS' if proc.returncode==0 and not proc.stderr and len(actual)==len(expected)==row['native_matches'] else 'GENERATOR_IMPORT_NATIVE_DIFFERENTIAL_FAILED'
    return row
