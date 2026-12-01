"""Compile an arbitrary supported Python entry point to a retained native ELF.

No program execution, no fallback interpreter, no inferred proof or release
promotion. The build manifest binds source inputs, emitted Bend and the exact
native output. Use the separate proof gate for mathematical obligations.
"""
from __future__ import annotations
import argparse
from contextlib import ExitStack
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import uuid
import io
import tarfile
from .native_scalar import assets as native_assets

from . import translate, native_execution as native
from .project import ProjectLinker
from .deployment import select, stage_seh, audit_namespace
from .proof_gate import version_ready
from .syntax import TranslationError

ROOT=Path(__file__).resolve().parents[2]


def digest(data):return hashlib.sha256(data).hexdigest()


SCRIPT='set -eu\n'+native._RESOLVE+r'''
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
cd "$work"
cat > program.bend
compiler_path=$(command -v "$compiler")
before=$(sha256sum "$compiler_path" | cut -d ' ' -f 1)
"$compiler" "$work/program.bend" -o "$work/program" >&2
test -x "$work/program"
test "$(od -An -tx1 -N4 "$work/program" | tr -d ' \n')" = 7f454c46
test "$before" = "$(sha256sum "$compiler_path" | cut -d ' ' -f 1)"
printf 'BUILD_COMPILER_SHA256=%s\n' "$before"
printf 'BUILD_BINARY_SHA256=%s\n' "$(sha256sum "$work/program" | cut -d ' ' -f 1)"
printf 'BUILD_BINARY_BASE64='
base64 -w0 "$work/program"
printf '\n'
'''


def compile_native(code,bend,wsl,timeout):
    data=code.encode('utf-8');script=SCRIPT
    companions=native_assets(code)
    if companions:
        # Only fixed compiler-owned filenames; no user-supplied archive paths.
        payload=io.BytesIO()
        with tarfile.open(fileobj=payload,mode='w') as archive:
            for name,contents in sorted({'program.bend':data,**companions}.items()):
                item=tarfile.TarInfo(name);item.size=len(contents);item.mode=0o600
                archive.addfile(item,io.BytesIO(contents))
        data=payload.getvalue();script=SCRIPT.replace('cat > program.bend','tar -xf -\ntest -f program.bend\ntest -f native_scalar_effects.c\ntest -f native_scalar_effects.js',1)
    if wsl:return native._wsl(script,bend,source=data,timeout=timeout)
    raw=subprocess.run(['sh','-c',script,'py-bend-build',bend],input=data,capture_output=True,check=False,timeout=timeout)
    return subprocess.CompletedProcess(raw.args,raw.returncode,native._decode(raw.stdout),native._decode(raw.stderr))


def unpack_native(result):
    if result.returncode:raise TranslationError(f'native compiler exit={result.returncode}\n{result.stderr[-16000:]}\n{result.stdout[-4000:]}')
    def field(name,pattern):
        values=re.findall(r'(?m)^BUILD_'+name+'=('+pattern+r')\r?$',result.stdout)
        if len(values)!=1:raise TranslationError('missing or ambiguous build artifact '+name)
        return values[0]
    compiler=field('COMPILER_SHA256',r'[a-f0-9]{64}')
    binary_hash=field('BINARY_SHA256',r'[a-f0-9]{64}')
    binary=base64.b64decode(field('BINARY_BASE64',r'[A-Za-z0-9+/=]+'),validate=True)
    if not binary.startswith(b'\x7fELF') or digest(binary)!=binary_hash:raise TranslationError('native artifact integrity mismatch')
    return binary,compiler,binary_hash


def build(entry,folder,*,project_root=None,bend='bend',wsl=False,timeout=600,show_return=False,gc_threshold=8,deployment="auto",source_only=False):
    entry=Path(entry).resolve();folder=Path(folder);folder.mkdir(parents=True,exist_ok=False)
    report={'schema':'py3-bend2.native-build.v1','entry':str(entry),'status':'INCOMPLETE','semantic_preservation':'NOT_PROVED','kernel':'NOT_RUN','native_execution':'NOT_RUN','production_promotion':False}
    stack=ExitStack()
    try:
        if project_root is not None:
            root=Path(project_root).resolve()
            mode=select(root,entry,deployment)
            report['project_root']=str(root)
            if mode=='seh':
                staged,manifest,original_check=stack.enter_context(stage_seh(root))
                report['deployment']=manifest
                report['source_files']=manifest['namespace_sha256']
                report['dependency_audit']=audit_namespace(staged,staged/entry.relative_to(root))
                linker=ProjectLinker(staged,staged/entry.relative_to(root))
                def check():
                    linker.check_unchanged();original_check()
            else:
                linker=ProjectLinker(root,entry)
                check=linker.check_unchanged
            try:
                source=linker.flatten()
            except TranslationError as exc:
                if mode=='seh':
                    # Stable source-relative diagnostics instead of a deleted temp path.
                    origin=Path(exc.source)
                    location='deployment:'+origin.relative_to(staged).as_posix() if origin.is_absolute() and origin.is_relative_to(staged) else exc.source
                    report['linker_error']={'source':location,'line':exc.line,'column':exc.column,'message':exc.message}
                    err=report['linker_error']
                    report.update(status='FAILED',error=f"{err['source']}:{err['line']}:{err['column']}: {err['message']}")
                    return report
                raise
            report['linked_source_files']=linker.fingerprints()
            if mode is None:report['source_files']=linker.fingerprints()
        else:
            if deployment=='seh':raise TranslationError('SEH deployment requires --project-root',source=str(entry))
            raw=entry.read_bytes();source=raw.decode('utf-8');source_hash=digest(raw)
            report['source_files']={entry.name:source_hash}
            def check():
                if digest(entry.read_bytes())!=source_hash:raise TranslationError('source changed during build',source=str(entry))
        (folder/'linked.py').write_bytes(source.encode('utf-8'))
        code=translate(source,str(entry),show_return=show_return,gc_threshold=gc_threshold)
        (folder/'program.bend').write_bytes(code.encode('utf-8'))
        report['linked_source_sha256']=digest(source.encode('utf-8'));report['bend_source_sha256']=digest(code.encode('utf-8'))
        companions=native_assets(code)
        if companions:
            for name,contents in companions.items():(folder/name).write_bytes(contents)
            report['native_runtime_sha256']={name:digest(contents) for name,contents in companions.items()}
            report['runtime_contract']='NATIVE_SCALAR_ASCII_BOUNDED_NO_EXCEPTION_UNWINDING'
            report['runtime_dependencies']=['Linux getrandom/clock_gettime', 'OpenSSL libcrypto.so.3 for SHA-256']
        check()
        if source_only:
            report['status']='EMITTED_NATIVE_NOT_REQUESTED'
            return report
        pre=native.preflight(bend,wsl=wsl);report['toolchain']=pre.detail
        if not version_ready(pre,wsl=wsl):report.update(status='NATIVE_UNAVAILABLE',error=pre.detail);return report
        result=compile_native(code,bend,wsl,timeout)
        report['compiler_exit']=result.returncode;report['compiler_stderr']=result.stderr[-16000:]
        data,compiler,h=unpack_native(result)
        check()
        if digest((folder/'program.bend').read_bytes())!=report['bend_source_sha256']:raise TranslationError('emitted source changed during build')
        if companions and (native_assets(code)!=companions or any(digest((folder/name).read_bytes())!=h for name,h in report['native_runtime_sha256'].items())):raise TranslationError('native runtime changed during build')
        target=folder/'program.bin';target.write_bytes(data)
        if os.name!='nt':target.chmod(0o700)
        report.update(status='NATIVE_BUILT',binary_file=target.name,binary_sha256=h,compiler_sha256=compiler)
    except (TranslationError,SyntaxError,OSError,UnicodeError,ValueError,subprocess.TimeoutExpired) as exc:
        report.update(status='FAILED',error=str(exc))
    finally:
        try:stack.close()
        except (TranslationError,OSError) as exc:
            report.update(status='FAILED',error=str(exc))
            (folder/'program.bin').unlink(missing_ok=True)
            report.pop('binary_file',None)
        (folder/'report.json').write_text(json.dumps(report,sort_keys=True,indent=2)+'\n',encoding='utf-8')
    return report


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('entry',type=Path);p.add_argument('--project-root',type=Path)
    p.add_argument('--backend',choices=('general','seh-policy'),default='general',help='seh-policy explicitly selects the source-pinned SEH native candidate, not general translation')
    p.add_argument('--docker',default='docker');p.add_argument('--toolchain-image')
    p.add_argument('--deployment',choices=('auto','repository','seh'),default='auto',help='auto selects the reviewed SEH deployment namespace for its service entry')
    p.add_argument('--wsl',action='store_true');p.add_argument('--bend',default='bend')
    p.add_argument('--show-return',action='store_true');p.add_argument('--gc-threshold',type=int,default=8)
    p.add_argument('--timeout',type=int,default=600)
    a=p.parse_args(argv)
    if a.timeout<1 or a.gc_threshold<1:p.error('positive timeout and GC threshold required')
    folder=ROOT/'runtime'/'reports'/'python3_to_bend2_native_build'/uuid.uuid4().hex[:16]
    if a.backend=='seh-policy':
        from .runnable_seh import build_runnable
        result=build_runnable(a.entry,folder,root=a.project_root,args=a)
    else:
        result=build(a.entry,folder,project_root=a.project_root,bend=a.bend,wsl=a.wsl,timeout=a.timeout,show_return=a.show_return,gc_threshold=a.gc_threshold,deployment=a.deployment)
    print('PY_BEND_BUILD '+result['status'])
    if result.get('deployment'):print('PY_BEND_DEPLOYMENT',result['deployment']['service'],len(result['deployment']['namespace_sha256']),'FILES')
    if result.get('dependency_audit'):
        print('PY_BEND_UNBOUND_MODULES',', '.join(result['dependency_audit']['unbound_modules']) or 'none found')
    if result.get('error'):print(result['error'])
    if result.get('binary_file'):print('BINARY '+str(folder/result['binary_file']))
    if a.backend=='seh-policy':
        print('PY_BEND_BACKEND SOURCE_PINNED_SPECIALIZED_LOWERING')
        print('SEH_FORMAL_PROOF_GATE NOT_VERIFIED')
    if result.get('image'):
        print('IMAGE '+result['image'])
        print('IMAGE_ID '+result['image_id'])
        # Exact local, unbound launch command; no host ports or production secrets.
        name='seh-local-'+result['image'].rsplit(':',1)[1]
        print('RUN '+f'docker run --rm -d --name {name} --network none --read-only --cap-drop ALL --security-opt no-new-privileges --pids-limit 256 --memory 1g --memory-swap 1g --cpus 2 --tmpfs /tmp:rw,exec,nosuid,nodev,size=256m --pull=never -e SEH_PORT=8080 {result["image_id"]}')
        print('HEALTH '+f'docker exec {name} wget -q -O - http://127.0.0.1:8080/healthz')
        print('STOP '+f'docker stop {name}')
    print('REPORT '+str(folder/'report.json'))
    return 0 if result['status'] in ('NATIVE_BUILT','NATIVE_SEH_CANDIDATE_VERIFIED') else 2
