"""Scoped linked HTTP lifecycle differential, not production Hub acceptance."""
import io
import json
from pathlib import Path
import subprocess
import tarfile
from . import native_execution as native
from .b03_native_bindings import build,sha
from .service_objects import Compiler

FIXTURES=Path('tests/fixtures/python3_to_bend2')
NAMES=('http_linked_handler.py','http_linked_server.py','http_linked_peer.py')
EXPECTED={'virtual_dispatch':True,'persistent_connection':True,'admission_refusal':True,'release_and_readmission':True}
SCRIPT=r'''set -eu
shift
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
cd "$work"
tar -xf -
for f in program.bin http_linked_handler.py http_linked_server.py http_linked_peer.py; do
  test "$(sha256sum "$f" | cut -d ' ' -f 1)" = "$1"
  shift
done
chmod 700 program.bin
python3 http_linked_peer.py http_linked_handler.py program.bin
'''


def linked_http_gate(root,folder,args):
    root=Path(root);folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
    fix=root/FIXTURES;inputs={name:(fix/name).read_bytes() for name in NAMES}
    row={'scope':'CROSS_MODULE_HTTP_LIFECYCLE_SYNC_ADMISSION_NOT_PRODUCTION_HUB','status':'HTTP_LINKED_LIFECYCLE_EMITTED_NOT_VERIFIED','source_sha256':{name:sha(raw) for name,raw in inputs.items()},'production_promotion':False}
    for name,raw in inputs.items():(folder/name).write_bytes(raw)
    code=Compiler(inputs[NAMES[0]].decode('utf8'),NAMES[0],project_root=fix).compile(service_entry=True)
    binary=build(code,folder,args,row)
    if binary is not None:
        contents={'program.bin':binary,**inputs};data=io.BytesIO()
        with tarfile.open(fileobj=data,mode='w') as archive:
            for name,raw in contents.items():
                item=tarfile.TarInfo(name);item.size=len(raw);item.mode=0o600;archive.addfile(item,io.BytesIO(raw))
        arguments=(args.bend,*(sha(raw) for raw in contents.values()))
        if args.wsl:proc=native._wsl(SCRIPT,*arguments,source=data.getvalue(),timeout=args.timeout)
        else:
            raw=subprocess.run(['sh','-c',SCRIPT,'b03-http-linked',*arguments],input=data.getvalue(),capture_output=True,timeout=args.timeout)
            proc=subprocess.CompletedProcess(raw.args,raw.returncode,native._decode(raw.stdout),native._decode(raw.stderr))
        row.update(exit=proc.returncode,stdout=proc.stdout,stderr=proc.stderr)
        try:result=json.loads(proc.stdout)
        except ValueError:result={}
        matched=proc.returncode==0 and result.get('matched') is True and result.get('candidate')==result.get('reference')==EXPECTED
        row.update(status='HTTP_LINKED_LIFECYCLE_NATIVE_DIFFERENTIAL_PASS' if matched else 'HTTP_LINKED_LIFECYCLE_NATIVE_DIFFERENTIAL_FAILED',result=result)
    if any((fix/name).read_bytes()!=raw for name,raw in inputs.items()):row['status']='INPUT_CHANGED'
    return row
