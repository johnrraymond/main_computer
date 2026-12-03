"""Outbound HTTP ABI witness using the actual Hub URL helper and local TLS peers."""
import ast
import io
import json
from pathlib import Path
import subprocess
import tarfile
from . import native_execution as native
from .b03_native_bindings import build, sha
from .service_objects import Compiler

FIX=Path('tests/fixtures/python3_to_bend2')
HUB=Path('main_computer/stable_hub.py')
SCRIPT=r'''set -eu
shift
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
cd "$work"
tar -xf -
test "$(sha256sum program.bin | cut -d ' ' -f 1)" = "$1"
test "$(sha256sum client.py | cut -d ' ' -f 1)" = "$2"
test "$(sha256sum peer.py | cut -d ' ' -f 1)" = "$3"
chmod 700 program.bin
python3 peer.py client.py ./program.bin
'''


def client_source(root):
    raw=(root/HUB).read_bytes();source=raw.decode('utf-8-sig');tree=ast.parse(source)
    helper=ast.get_source_segment(source,next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='_url_host_port'))
    # Only the helper's referenced exception type is supplied by the harness.
    # No network/ledger production implementation is replaced by this witness.
    fixture=(root/FIX/'url_client.py').read_text(encoding='utf8')
    prefix='from __future__ import annotations\nclass StableHubTopologyError(ValueError):\n    pass\n'+helper+'\n\n'
    return (prefix+fixture).encode(),sha(raw),sha(helper.encode())


def url_gate(root,folder,args):
    root=Path(root);folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
    source,hub_sha,helper_sha=client_source(root);peer=(root/FIX/'url_client_peer.py').read_bytes()
    row={'scope':'DIRECT_URLOPEN_HTTP_TLS_AND_SOURCE_LINKED_URL_HELPER_NOT_PRIVATE_OPENER_OR_HUB_PARITY','status':'OUTBOUND_URL_ABI_EMITTED_NOT_VERIFIED','source_sha256':sha(source),'hub_sha256':hub_sha,'hub_helper_sha256':helper_sha,'peer_sha256':sha(peer),'production_promotion':False}
    (folder/'client.py').write_bytes(source);(folder/'peer.py').write_bytes(peer)
    code=Compiler(source.decode(),'client.py').compile(service_entry=True)
    binary=build(code,folder,args,row)
    if binary is not None:
        data=io.BytesIO()
        with tarfile.open(fileobj=data,mode='w') as archive:
            for name,contents in [('program.bin',binary),('client.py',source),('peer.py',peer)]:
                item=tarfile.TarInfo(name);item.size=len(contents);item.mode=0o600;archive.addfile(item,io.BytesIO(contents))
        arguments=(args.bend,sha(binary),sha(source),sha(peer))
        if args.wsl:proc=native._wsl(SCRIPT,*arguments,source=data.getvalue(),timeout=args.timeout)
        else:
            raw=subprocess.run(['sh','-c',SCRIPT,'b03-url',*arguments],input=data.getvalue(),capture_output=True,timeout=args.timeout)
            proc=subprocess.CompletedProcess(raw.args,raw.returncode,native._decode(raw.stdout),native._decode(raw.stderr))
        row.update(exit=proc.returncode,stdout=proc.stdout,stderr=proc.stderr)
        try:result=json.loads(proc.stdout)
        except ValueError:result={}
        row.update(status='OUTBOUND_URL_ABI_NATIVE_DIFFERENTIAL_PASS' if proc.returncode==0 and result=={'candidate':True,'reference':True} else 'OUTBOUND_URL_ABI_NATIVE_DIFFERENTIAL_FAILED',result=result)
    if client_source(root)!=(source,hub_sha,helper_sha) or (root/FIX/'url_client_peer.py').read_bytes()!=peer:row['status']='INPUT_CHANGED'
    return row
