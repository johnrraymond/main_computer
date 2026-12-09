"""Differential gate for the complete financial model module in isolation.

The original financial and credit modules are copied byte-for-byte into an
implicit namespace. The production package initializer is NOT certified here.
"""
import json
from pathlib import Path
import subprocess
import sys
from . import native_execution as native
from .b03_native_bindings import build, sha
from .compiler_semantics_gate import RUN_ELF
from .service_objects import Compiler
from .service_objects_gate import ORACLE

FILES=('main_computer/hub_credit_models.py','main_computer/credit_units.py')
PROBE='''from main_computer.hub_credit_models import ChainEventRef, HubCreditAccount, HubCreditHold
from dataclasses import replace

def event():
    a=ChainEventRef(1,"0xAB","0xCD",-2)
    b=replace(a,contract_address="0xEF")
    return (a.as_dict(),b.as_dict())

def account(amount):
    a=HubCreditAccount(" Account A ",owner_address="0xABC",available_credit_wei=amount,created_at="fixed",updated_at="fixed",metadata={"nested":[1]})
    b=replace(a,available_credit_wei="1000000000000000001")
    return (a.as_dict(),b.as_dict())

def hold(status):
    a=HubCreditHold("hold1"," A "," req ",1,status=status,created_at="fixed")
    return a.as_dict()
'''
CASES=[('event',[]),('account',['1234567890123456789012345']),('account',['0']),('hold',['held']),('hold',['invalid'])]


def records_gate(root,folder,args):
    root,folder=Path(root),Path(folder).resolve();folder.mkdir(parents=True,exist_ok=True)
    raw={rel:(root/rel).read_bytes() for rel in FILES}
    project=folder/'project'
    for rel,data in raw.items():
        p=project/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data)
    entry=project/'entry.py';entry.write_text(PROBE,encoding='utf8')
    manifest=folder/'cases.json';manifest.write_text(json.dumps({'probes':'','cases':CASES}),encoding='utf8')
    reference=ORACLE.replace('ns=runpy.run_path','sys.path.insert(0,str(path.parent))\nns=runpy.run_path',1)
    proc=subprocess.run([sys.executable,'-I','-c',reference,str(entry),str(manifest)],cwd=folder,capture_output=True,text=True,timeout=min(args.timeout,60))
    expected=proc.stdout.splitlines()
    if proc.returncode or proc.stderr or len(expected)!=len(CASES) or not all(x.startswith('OK:') for x in expected[:-1]) or expected[-1]!='ERR:ValueError:Unsupported credit hold status: invalid':raise RuntimeError('financial reference failed: '+proc.stderr+proc.stdout)
    code=Compiler(PROBE,'entry.py',project_root=project).compile(cases=CASES)
    row={'scope':'COMPLETE_FINANCIAL_MODEL_MODULE_ISOLATED_NAMESPACE_NOT_PRODUCTION_PACKAGE','status':'FINANCIAL_RECORDS_EMITTED_NOT_VERIFIED','source_sha256':{rel:sha(data) for rel,data in raw.items()},'cases':len(CASES),'oracle':expected,'native_matches':0,'production_promotion':False}
    binary=build(code,folder,args,row)
    if binary is not None:
        if args.wsl:proc=native._wsl(RUN_ELF,args.bend,sha(binary),source=binary,timeout=args.timeout)
        else:
            elf=folder/'program.bin';elf.chmod(0o700);proc=subprocess.run([str(elf)],cwd=folder,capture_output=True,text=True,timeout=args.timeout)
        actual=proc.stdout.splitlines();row.update(exit=proc.returncode,actual=actual,stderr=proc.stderr,native_matches=sum(a==b for a,b in zip(expected,actual)))
        row['status']='FINANCIAL_RECORDS_NATIVE_DIFFERENTIAL_PASS' if proc.returncode==0 and not proc.stderr and len(actual)==len(expected)==row['native_matches'] else 'FINANCIAL_RECORDS_NATIVE_DIFFERENTIAL_FAILED'
    if any((root/rel).read_bytes()!=data for rel,data in raw.items()):row['status']='INPUT_CHANGED'
    return row
