"""Retain exact native probe artifact and bind its evidence to checked source.

This provides build/evidence integrity, not a verified Bend machine-code
compiler or a signed attestation. The retained artifact is a proof acceptance
executable, never a deployable service merely because its checks pass.
"""
from __future__ import annotations
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import shutil
import tempfile

from . import native_execution as native
from .proof_system import ProofError


def sha(data): return hashlib.sha256(data).hexdigest()


# Output is separated into raw program stdout and a tagged artifact on stderr.
# WSL executes the exact hashed binary and returns the bytes of that same file.
_RETAIN='set -eu\n'+native._RESOLVE+r'''
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
cat > "$work/probe.bend"
cd "$work"
compiler_path=$(command -v "$compiler")
compiler_before=$(sha256sum "$compiler_path" | cut -d ' ' -f 1)
"$compiler" "$work/probe.bend" -o "$work/probe" >&2
test -x "$work/probe"
before=$(sha256sum "$work/probe" | cut -d ' ' -f 1)
"$work/probe"
after=$(sha256sum "$work/probe" | cut -d ' ' -f 1)
test "$before" = "$after"
test "$compiler_before" = "$(sha256sum "$compiler_path" | cut -d ' ' -f 1)"
printf 'PROOF_COMPILER_SHA256=%s\n' "$compiler_before" >&2
printf 'PROOF_EXECUTABLE_SHA256=%s\n' "$after" >&2
printf 'PROOF_EXECUTABLE_BASE64=' >&2
base64 -w0 "$work/probe" >&2
printf '\n' >&2
'''


def run_retained(path, bend, wsl, timeout):
    target=Path(path).parent/'proof-probe.bin'
    if target.exists(): raise ProofError('retained artifact already exists')
    if wsl:
        r=native._wsl(_RETAIN,bend,source=Path(path).read_bytes(),timeout=timeout)
        matches=re.findall(r'(?m)^PROOF_EXECUTABLE_BASE64=([A-Za-z0-9+/=]+)\r?$',r.stderr)
        hashes=re.findall(r'(?m)^PROOF_EXECUTABLE_SHA256=([a-f0-9]{64})\r?$',r.stderr)
        clean=re.sub(r'(?m)^PROOF_EXECUTABLE_BASE64=[^\r\n]*\r?\n?','',r.stderr)
        result=subprocess.CompletedProcess(r.args,r.returncode,r.stdout,clean)
        if r.returncode or len(matches)!=1 or len(hashes)!=1: return result,None
        try: data=base64.b64decode(matches[0],validate=True)
        except ValueError as exc: raise ProofError('invalid native artifact encoding') from exc
        if not data or sha(data)!=hashes[0]: raise ProofError('native artifact transfer hash mismatch')
        target.write_bytes(data); return result,hashes[0]
    with tempfile.TemporaryDirectory(prefix='bend-proof-retained-') as tmp:
        src=Path(tmp)/'probe.bend'; src.write_bytes(Path(path).read_bytes()); exe=Path(tmp)/'probe'
        compiler=shutil.which(bend)
        if not compiler: raise ProofError('native compiler missing')
        compiler_hash=sha(Path(compiler).read_bytes())
        build=subprocess.run([bend,str(src),'-o',str(exe)],capture_output=True,text=True,timeout=timeout,check=False)
        if build.returncode or not exe.is_file(): return build,None
        before=exe.read_bytes(); result=subprocess.run([str(exe)],capture_output=True,text=True,timeout=timeout,check=False)
        after=exe.read_bytes()
        if before!=after: raise ProofError('native executable changed during execution')
        if sha(Path(compiler).read_bytes())!=compiler_hash: raise ProofError('native compiler changed during execution')
        if result.returncode: return result,None
        target.write_bytes(after)
        if os.name!='nt': target.chmod(0o700)
        result=subprocess.CompletedProcess(result.args,result.returncode,result.stdout,result.stderr+'\nPROOF_COMPILER_SHA256='+compiler_hash+'\n')
        return result,sha(after)


def bind(folder,entry,compiler_version):
    folder=Path(folder); proof=(folder/'PROOF.bend').read_bytes(); execution=(folder/'execution.bend').read_bytes(); binary=folder/'proof-probe.bin'
    if not execution.startswith(proof): raise ProofError('execution source does not contain exact proof prefix')
    if entry['status']!='VERIFIED_SUBSET' or entry['kernel']!='KERNEL_VERIFIED' or entry['native_execution']!='VERIFIED' or not binary.is_file(): raise ProofError('cannot bind unverified probe')
    h=sha(binary.read_bytes())
    if h!=entry['native_executable_sha256'] or entry['actual_output_sha256']!=entry['expected_output_sha256']: raise ProofError('artifact execution evidence mismatch')
    compiler_hashes=re.findall(r'(?m)^PROOF_COMPILER_SHA256=([a-f0-9]{64})\r?$',entry.get('native_result',{}).get('stderr',''))
    if len(compiler_hashes)!=1: raise ProofError('missing or ambiguous compiler command fingerprint')
    record={'compiler_command_sha256':compiler_hashes[0],'schema':'py3-bend2.proof-artifact.v1','scope':'PROOF_ACCEPTANCE_EXECUTABLE_ONLY','compiler_version':compiler_version,
        'files':entry['files'],'proof_sha256':sha(proof),'execution_source_sha256':sha(execution),'binary_file':binary.name,'binary_sha256':h,
        'output_sha256':entry['actual_output_sha256'],'kernel':'KERNEL_VERIFIED','native_execution':'VERIFIED',
        'translator_semantic_preservation':'NOT_PROVED','native_compiler_correctness':'TRUSTED_NOT_PROVED','external_effects':'NOT_CERTIFIED','production_promotion':False}
    raw=(json.dumps(record,sort_keys=True,indent=2)+'\n').encode(); (folder/'artifact.json').write_bytes(raw)
    return {'file':'artifact.json','sha256':sha(raw),'binary_file':binary.name,'binary_sha256':h}


def verify(folder,expected,entry):
    """Verify recorded byte identity; replay kernel and execution separately."""
    folder=Path(folder)
    if expected.get('file')!='artifact.json' or expected.get('binary_file')!='proof-probe.bin': raise ProofError('unexpected artifact paths')
    raw=(folder/'artifact.json').read_bytes()
    if sha(raw)!=expected.get('sha256'): raise ProofError('artifact manifest hash mismatch')
    record=json.loads(raw)
    if record.get('schema')!='py3-bend2.proof-artifact.v1' or record.get('binary_file')!='proof-probe.bin' or record.get('files')!=entry.get('files') or record.get('output_sha256')!=entry.get('actual_output_sha256') or record.get('kernel')!='KERNEL_VERIFIED' or record.get('native_execution')!='VERIFIED' or record.get('production_promotion') is not False: raise ProofError('artifact evidence linkage mismatch')
    compiler_hashes=re.findall(r'(?m)^PROOF_COMPILER_SHA256=([a-f0-9]{64})\r?$',entry.get('native_result',{}).get('stderr',''))
    if len(compiler_hashes)!=1 or compiler_hashes[0]!=record.get('compiler_command_sha256'): raise ProofError('compiler fingerprint mismatch')
    h=sha((folder/'proof-probe.bin').read_bytes())
    if h!=expected.get('binary_sha256') or h!=record.get('binary_sha256') or h!=entry.get('native_executable_sha256'): raise ProofError('retained binary hash mismatch')
    for key,name in [('proof_sha256','PROOF.bend'),('execution_source_sha256','execution.bend')]:
        if sha((folder/name).read_bytes())!=record.get(key): raise ProofError('artifact source hash mismatch '+name)
    return record
