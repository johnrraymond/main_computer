"""Scoped linked module lifecycle/record/exception differential gate."""
import json
from pathlib import Path
import subprocess
import sys
from . import native_execution as native
from .b03_native_bindings import build, sha
from .compiler_semantics_gate import RUN_ELF
from .service_objects import Compiler
from .service_objects_gate import ORACLE

FIX=Path('tests/fixtures/python3_to_bend2/module_lifecycle')
FILES=('entry.py','pkg/__init__.py','pkg/child.py','left.py','right.py')
CASES=[('probe',[]),('records',[]),('errors',[429]),('base_error',[]),('socket_constants',[])]


def module_gate(root,folder,args):
    root=Path(root);folder=Path(folder).resolve();folder.mkdir(parents=True,exist_ok=True)
    inputs={name:(root/FIX/name).read_bytes() for name in FILES}
    project=folder/'project'
    for name,raw in inputs.items():
        p=project/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(raw)
    entry=project/'entry.py';manifest=folder/'cases.json'
    manifest.write_text(json.dumps({'probes':'','cases':CASES}),encoding='utf8')
    reference=ORACLE.replace('ns=runpy.run_path','sys.path.insert(0,str(path.parent))\nns=runpy.run_path',1)
    proc=subprocess.run([sys.executable,'-I','-c',reference,str(entry),str(manifest)],cwd=folder,capture_output=True,text=True,timeout=min(args.timeout,60))
    expected=proc.stdout.splitlines()
    if proc.returncode or proc.stderr or len(expected)!=len(CASES) or any(not x.startswith('OK:') for x in expected):raise RuntimeError('module lifecycle reference failed: '+proc.stderr+proc.stdout)
    c=Compiler(entry.read_text(encoding='utf8'),'entry.py',project_root=project)
    code=c.compile(cases=CASES)
    row={'scope':'PARTIAL_MODULE_IMPORTS_AND_RECORD_EXCEPTION_SUBSET_NOT_WHOLE_HUB','status':'MODULE_LIFECYCLE_ABI_EMITTED_NOT_VERIFIED','source_sha256':{name:sha(raw) for name,raw in inputs.items()},'partial_imports':c.partial_imports,'parent_before_child_guard':sorted(c.early_parents),'cases':len(CASES),'oracle':expected,'native_matches':0,'production_promotion':False}
    binary=build(code,folder,args,row)
    if binary is not None:
        if args.wsl:proc=native._wsl(RUN_ELF,args.bend,sha(binary),source=binary,timeout=args.timeout)
        else:
            elf=folder/'program.bin';elf.chmod(0o700);proc=subprocess.run([str(elf)],cwd=folder,capture_output=True,text=True,timeout=args.timeout)
        actual=proc.stdout.splitlines();row.update(exit=proc.returncode,actual=actual,stderr=proc.stderr,native_matches=sum(a==b for a,b in zip(expected,actual)))
        row['status']='MODULE_LIFECYCLE_ABI_NATIVE_DIFFERENTIAL_PASS' if proc.returncode==0 and not proc.stderr and len(actual)==len(expected)==row['native_matches'] else 'MODULE_LIFECYCLE_ABI_NATIVE_DIFFERENTIAL_FAILED'
    if any((root/FIX/name).read_bytes()!=raw for name,raw in inputs.items()):row['status']='INPUT_CHANGED'
    return row
