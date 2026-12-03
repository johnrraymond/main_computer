"""Disposable native HTTP handler differential gate, not Stable Hub parity."""
import io
import json
from pathlib import Path
import subprocess
import tarfile
from . import native_execution as native
from .b03_native_bindings import build,sha
from .service_objects import Compiler

FIXTURES=Path('tests/fixtures/python3_to_bend2')
SCRIPT=r'''set -eu
shift
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
cd "$work"
tar -xf -
test "$(sha256sum program.bin | cut -d ' ' -f 1)" = "$1"
test "$(sha256sum handler.py | cut -d ' ' -f 1)" = "$2"
test "$(sha256sum peer.py | cut -d ' ' -f 1)" = "$3"
chmod 700 program.bin
python3 peer.py handler.py program.bin
'''


def http_gate(root,folder,args):
    root=Path(root);folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
    source=(root/FIXTURES/'http_handler.py').read_bytes();peer=(root/FIXTURES/'http_handler_peer.py').read_bytes()
    row={'scope':'DIRECT_STDLIB_HANDLER_LOOPBACK_DIFFERENTIAL_NOT_CUSTOM_HUB_LIFECYCLE','status':'HTTP_HANDLER_ABI_EMITTED_NOT_VERIFIED','source_sha256':sha(source),'peer_sha256':sha(peer),'production_promotion':False}
    (folder/'handler.py').write_bytes(source);(folder/'peer.py').write_bytes(peer)
    code=Compiler(source.decode('utf8'),'handler.py').compile(service_entry=True)
    binary=build(code,folder,args,row)
    if binary is not None:
        data=io.BytesIO()
        with tarfile.open(fileobj=data,mode='w') as archive:
            for name,contents in [('program.bin',binary),('handler.py',source),('peer.py',peer)]:
                item=tarfile.TarInfo(name);item.size=len(contents);item.mode=0o600;archive.addfile(item,io.BytesIO(contents))
        arguments=(args.bend,sha(binary),sha(source),sha(peer))
        if args.wsl:proc=native._wsl(SCRIPT,*arguments,source=data.getvalue(),timeout=args.timeout)
        else:
            raw=subprocess.run(['sh','-c',SCRIPT,'b03-http',*arguments],input=data.getvalue(),capture_output=True,timeout=args.timeout)
            proc=subprocess.CompletedProcess(raw.args,raw.returncode,native._decode(raw.stdout),native._decode(raw.stderr))
        row.update(exit=proc.returncode,stdout=proc.stdout,stderr=proc.stderr)
        try:result=json.loads(proc.stdout)
        except ValueError:result={}
        expected={'get':True,'binary_post':True,'max_body_bytes':2097152,'keepalive':True,'expect_continue':True,'concurrent_requests':8,'upgrade_buffered_frame':True,'continuity':True}
        matched=proc.returncode==0 and result.get('matched') is True and result.get('candidate')==result.get('reference')==expected
        row.update(status='HTTP_HANDLER_ABI_NATIVE_DIFFERENTIAL_PASS' if matched else 'HTTP_HANDLER_ABI_NATIVE_DIFFERENTIAL_FAILED',result=result)
    if (root/FIXTURES/'http_handler.py').read_bytes()!=source or (root/FIXTURES/'http_handler_peer.py').read_bytes()!=peer:row['status']='INPUT_CHANGED'
    return row
