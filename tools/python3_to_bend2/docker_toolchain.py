"""Canonical Py2Bend Docker backend: build once, run entire Linux campaigns.

Docker Engine is the only host execution dependency. No wsl.exe, host compiler,
Docker socket in the container, Python interpreter fallback or production service
startup. Missing or uncertified images are built and certified before verification.
"""
from __future__ import annotations
import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from .docker_guest import atomic_json, append

ROOT=Path(__file__).resolve().parents[2]
IMAGE='main-computer/py2bend:2.0.40-lean4.34.0'
SCHEMA='docker-v1'
# Finite checker stack budget, independent of the container RAM/swap cap.
CHECKER_OS_STACK_BYTES=64*1024*1024
CHECKER_JSC_STACK_BYTES=32*1024*1024
CHECKER_JSC_ENV='BUN_JSC_maxPerThreadStackUsage'
TARGETS={
    'seh':('proof_current_seh',()),
    'stable-hub':('b03_acceptance',('--proof-only','--without-temporal')),
    'compile':('b03d_compile',('--native','--without-temporal')),
    'diagnostic':('b03_native_diagnostic',()),
    'smoke':('@smoke',()),
}
# This namespace is for compiler/proof processes. Docker deployment orchestration
# stays outside the toolchain: never mount docker.sock or delegate host authority.
BLOCKED={'docker_toolchain','docker_guest','toolchain_install','production_build',
         'service_verification','service_compile','cbmc_container','service_ledger_cbmc',
         'consolidation','service_ledger_execution','service_ledger_repair','service_ledger_composition',
         'service_ledger_decomposition','coolify','__main__','__init__'}
PATH_ARGS={'--bakeoff','--resume','--run','--root','--project-root','--bundle','--source','--entry',
           '--output','-o','--transition-spec','--file','--report-dir'}

class DockerError(RuntimeError): pass


@contextmanager
def provision_lock(root, image):
    """Serialize build/certification of a tag across host processes.

    OS releases the advisory lock if the builder exits or crashes. The file is
    never deleted: unlinking would allow another process to lock a new inode.
    """
    path=pin_path(root,image).with_suffix('.lock')
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('a+b') as f:
        f.seek(0,os.SEEK_END)
        if f.tell()==0:
            f.write(b'0');f.flush()
        waiting=False; deadline=time.monotonic()+3600
        while True:
            f.seek(0)
            try:
                if os.name=='nt':
                    import msvcrt
                    msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
                else:
                    import fcntl
                    fcntl.flock(f.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
                break
            except OSError as exc:
                if time.monotonic()>=deadline:raise DockerError('Timed out waiting for toolchain provisioning lock') from exc
                if not waiting:
                    print('PY2BEND_DOCKER WAITING_FOR_PROVISION_LOCK',flush=True);waiting=True
                time.sleep(1)
        try:yield
        finally:
            f.seek(0)
            if os.name=='nt':msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
            else:fcntl.flock(f.fileno(),fcntl.LOCK_UN)


def engine_ready(docker):
    try: kind=checked(docker,'info','--format','{{.OSType}}',timeout=30)
    except (DockerError,OSError,subprocess.SubprocessError) as exc:
        raise DockerError('Docker Engine unavailable; start the Linux Docker engine and retry. No host/WSL fallback: '+str(exc)) from exc
    if kind!='linux':raise DockerError('Py2Bend requires Docker Engine in Linux-container mode; found '+repr(kind))



def sha(data): return hashlib.sha256(data).hexdigest()


def make_context(root, folder):
    """Only explicit toolchain inputs are ever sent to Docker build."""
    from . import proof_gate, translate
    from .toolchain_install import _INSTALL
    from .seh_docker import dependency_probe
    root=Path(root); folder=Path(folder); folder.mkdir(parents=True,exist_ok=True)
    for name in ('Dockerfile','requirements-toolchain.txt','smoke.sh'):
        shutil.copyfile(root/'deploy/py2bend'/name,folder/name)
    (folder/'install-bend-lean.sh').write_bytes(_INSTALL.encode())
    fixture=folder/'fixtures';fixture.mkdir()
    source=proof_gate.EXAMPLE.read_text(encoding='utf-8')
    controls=proof_gate.controls(source)
    _,samples,laws,files=proof_gate.bundle_content(source)
    _,_,negative_laws,negative=proof_gate.bundle_content(controls[1][1])
    if not all(l['nonvacuity_observed'] and not l['counterexamples'] for l in laws) or not any(l['counterexamples'] for l in negative_laws):
        raise DockerError('Toolchain smoke fixture evidence invalid')
    decoder=dependency_probe(root)
    if not decoder: raise DockerError('Native decoder dependency fixture unavailable')
    numeric=translate('def main() -> float:\n    return 1.25 + 2.5\n','docker-numeric',show_return=True)
    inputs={'positive.bend':files['PROOF.bend'],'negative.bend':negative['PROOF.bend'],
            'execution.bend':files['execution.bend'],'expected.txt':'\n'.join(str(v) for _,_,v,_ in samples)+'\n',
            'decoder.bend':decoder,'numeric.bend':numeric,
            'kernel.lean':'import Lean\ntheorem smoke (n : Nat) : n + 0 = n := by omega\n#print axioms smoke\n'}
    for name,content in inputs.items(): (fixture/name).write_bytes(content.encode())
    return {p.relative_to(folder).as_posix():sha(p.read_bytes()) for p in sorted(folder.rglob('*')) if p.is_file()}


def checked(docker,*args,timeout=30):
    cmd=[docker,*args]
    p=subprocess.run(cmd,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=timeout,check=False)
    if p.returncode:raise DockerError(f'Docker {args[0]} exit {p.returncode}: {p.stderr[-4000:]} {p.stdout[-1000:]}')
    return p.stdout.strip()


def stream(cmd,log):
    """Attach without a TTY, retain output and preserve the child exit status."""
    with Path(log).open('ab',buffering=0) as f:
        p=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
        try:
            assert p.stdout is not None
            for line in iter(p.stdout.readline,b''):
                f.write(line); print(line.decode('utf-8',errors='replace').rstrip('\r\n'),flush=True)
            return p.wait()
        except BaseException:
            if p.poll() is None: p.terminate()
            try: p.wait(timeout=5)
            except subprocess.TimeoutExpired: p.kill(); p.wait()
            raise
        finally:
            if p.stdout is not None:p.stdout.close()


def image_id(docker, image):
    raw=checked(docker,'image','inspect',image)
    x=json.loads(raw)
    if len(x)!=1:raise DockerError('Ambiguous toolchain image')
    row=x[0]; labels=row.get('Config',{}).get('Labels') or {}
    if (labels.get('org.main-computer.py2bend.backend')!=SCHEMA or
        labels.get('org.main-computer.py2bend.bend')!='2.0.40' or
        labels.get('org.main-computer.py2bend.lean')!='4.34.0' or
        labels.get('org.main-computer.py2bend.native-cc')!='clang-19' or row.get('Os')!='linux' or
        not re.fullmatch(r'sha256:[0-9a-f]{64}',row.get('Id',''))):
        raise DockerError('Image is not the enrolled Linux Py2Bend toolchain')
    return row['Id']


def pin_path(root, image):
    return Path(root)/'runtime/reports/py2bend_docker'/('image-pin-'+sha(image.encode())[:24]+'.json')


def certified_image(root, docker, image):
    actual=image_id(docker,image)
    try:
        pin=json.loads(pin_path(root,image).read_text(encoding='utf-8'))
        name=pin['receipt']
        if not re.fullmatch(r'build-[0-9a-f]{16}',name):raise ValueError('invalid receipt name')
        receipt=pin_path(root,image).parent/name/'report.json'
        if receipt.is_symlink() or not receipt.resolve().is_relative_to(pin_path(root,image).parent.resolve()) or not receipt.is_file():
            raise ValueError('unsafe or missing receipt')
        raw=receipt.read_bytes(); record=json.loads(raw)
        smoke=receipt.parent/'offline-smoke.log'
        if (pin.get('schema')!='py2bend.docker.pin.v1' or pin.get('image')!=image or
                pin.get('image_id')!=actual or sha(raw)!=pin.get('receipt_sha256') or
                record.get('status')!='PY2BEND_DOCKER_TOOLCHAIN_READY' or record.get('image_id')!=actual or
                record.get('image')!=image or sha(smoke.read_bytes())!=record.get('offline_smoke_sha256') or
                'PY2BEND_DOCKER_TOOLCHAIN_SMOKE_PASS' not in smoke.read_text(encoding='utf-8',errors='replace').splitlines()):
            raise ValueError('image/receipt mismatch')
    except (OSError,ValueError,KeyError,TypeError) as exc:
        raise DockerError('No matching certified Docker image receipt: '+str(exc)) from exc
    return actual


def resource_args(memory,cpus,pids,*,compile_swap=False):
    if not re.fullmatch(r'[1-9][0-9]*[mMgG]',memory):raise DockerError('Memory must be an integer M or G limit')
    if not 0.25<=cpus<=64 or not 64<=pids<=8192:raise DockerError('CPU or PID limit outside supported bounds')
    # Full native compilation and retained-source diagnostics get 8 GiB swap.
    # Docker memory-swap is RAM + swap, not additional swap.
    total = memory
    if compile_swap:
        amount = int(memory[:-1])
        total = f'{amount + 8}g' if memory[-1].lower() == 'g' else f'{amount + 8192}m'
    return ['--network','none','--cap-drop','ALL','--security-opt','no-new-privileges',
            '--init','--memory',memory,'--memory-swap',total,'--cpus',str(cpus),'--pids-limit',str(pids)]


def run_folder(root,kind):
    folder=Path(root).resolve()/'runtime/reports/py2bend_docker'/f'{kind}-{uuid.uuid4().hex[:16]}'
    folder.mkdir(parents=True,exist_ok=False);return folder


def _build(root,args):
    folder=run_folder(root,'build'); report={'schema':'py2bend.docker.build.v1','status':'FAILED','production_promotion':False}
    try:
        with tempfile.TemporaryDirectory(prefix='py2bend-context-') as tmp:
            context=Path(tmp)/'context'; report['context_sha256']=make_context(root,context)
            iid=Path(tmp)/'image-id'
            cmd=[args.docker,'build','--progress','plain','--iidfile',str(iid),str(context)]
            print('PY2BEND_DOCKER BUILD_BEGIN',flush=True)
            if stream(cmd,folder/'build.log')!=0:raise DockerError('Image build failed; previous tag untouched')
            candidate=image_id(args.docker,iid.read_text().strip()); report['image_id']=candidate
            print('PY2BEND_DOCKER OFFLINE_SMOKE_BEGIN',candidate,flush=True)
            # Independent runtime smoke: no online downloads, no repository or socket mounts.
            cmd=[args.docker,'run','--rm','--pull=never',*resource_args(args.memory or '8g',args.cpus,args.pids),candidate]
            log=folder/'offline-smoke.log'
            if stream(cmd,log)!=0 or 'PY2BEND_DOCKER_TOOLCHAIN_SMOKE_PASS' not in log.read_text(encoding='utf-8',errors='replace').splitlines():
                raise DockerError('Offline toolchain smoke failed; previous tag untouched')
            checked(args.docker,'image','tag',candidate,args.image)
            if image_id(args.docker,args.image)!=candidate:raise DockerError('Published image ID changed')
            report.update(status='PY2BEND_DOCKER_TOOLCHAIN_READY',image=args.image,offline_smoke_sha256=sha(log.read_bytes()))
    except Exception as exc: report['error']=str(exc)
    finally: atomic_json(folder/'report.json',report)
    if report['status']=='PY2BEND_DOCKER_TOOLCHAIN_READY':
        try:
            atomic_json(pin_path(root,args.image),{'schema':'py2bend.docker.pin.v1','image':args.image,
                        'image_id':report['image_id'],'receipt':folder.name,
                        'receipt_sha256':sha((folder/'report.json').read_bytes())})
        except OSError as exc:
            report.update(status='FAILED',error='Could not publish image receipt: '+str(exc))
            atomic_json(folder/'report.json',report)
    print('PY2BEND_DOCKER',report['status'],report.get('error',''),flush=True);print('REPORT',folder/'report.json',flush=True)
    return 0 if report['status']=='PY2BEND_DOCKER_TOOLCHAIN_READY' else 2


def build(root,args):
    """Explicit rebuild, serialized against automatic provisioning."""
    engine_ready(args.docker)
    with provision_lock(root,args.image):
        return _build(root,args)


def ensure_image(root,args):
    """Obtain a certified image or build it before launching any campaign."""
    engine_ready(args.docker)
    with provision_lock(root,args.image):
        # Recheck under the lock: a concurrent campaign may have built it.
        try:
            image=certified_image(root,args.docker,args.image)
        except (DockerError,ValueError,KeyError,TypeError) as exc:
            print('PY2BEND_DOCKER AUTO_PROVISION_BEGIN',str(exc),flush=True)
            # Do not accept a pre-existing untrusted tag by merely writing a pin.
            # Use the reviewed build context and offline smoke, with Docker's layer cache.
            if _build(root,args)!=0:
                raise DockerError('Automatic toolchain build/certification failed; campaign not launched')
            image=certified_image(root,args.docker,args.image)
            print('PY2BEND_DOCKER AUTO_PROVISION_READY',image,flush=True)
            return image,'BUILT_AND_CERTIFIED'
        print('PY2BEND_DOCKER CERTIFIED_IMAGE_REUSED',image,flush=True)
        return image,'REUSED_CERTIFIED_IMAGE'


def route_campaign(module,argv=None):
    """Direct live CLI entry points delegate once to the same Docker authority.

    Return None inside the Linux guest, letting the original proof logic run.
    Source-only and help handling remain with the calling CLI.
    """
    if sys.platform=='linux' and os.environ.get('PY2BEND_EXECUTION_BACKEND')==SCHEMA:
        return None
    tail=list(sys.argv[1:] if argv is None else argv)
    return main(['run','module',module,*tail])


def safe_path(value):
    v=value.replace('\\','/')
    if re.match(r'^[a-zA-Z]:',v) or v.startswith('/') or '..' in Path(v).parts:
        raise DockerError('Use repository-relative paths for container arguments: '+value)
    return v


def selection(root,target,tail):
    tail=list(tail)
    if tail and tail[0]=='--':tail.pop(0)
    if target=='module':
        if not tail:raise DockerError('module requires a Py2Bend module name')
        module=tail.pop(0);fixed=()
        if (not re.fullmatch(r'[a-zA-Z][a-zA-Z0-9_]*',module) or module in BLOCKED or module.endswith('_docker') or
            not (Path(root)/'tools/python3_to_bend2'/f'{module}.py').is_file()):
            raise DockerError('Module is not a container-local compiler/proof command: '+module)
    else: module,fixed=TARGETS[target]
    out=[]; previous=None
    for item in tail:
        key,sep,value=item.partition('=')
        if key in {'--wsl','--bend','--lean','--bootstrap-bend'}:
            raise DockerError('Toolchain overrides and WSL execution are not allowed in Docker: '+key)
        if previous in PATH_ARGS: item=safe_path(item)
        elif sep and key in PATH_ARGS: item=key+'='+safe_path(value)
        out.append(item); previous=key if not sep else None
    if target=='smoke' and out:raise DockerError('smoke takes no campaign arguments')
    return module,[*fixed,*out]


def container_args(root,folder,image,module,tail,args):
    root=Path(root).resolve(); reports=root/'runtime/reports'
    for path in (root,reports):
        if ',' in str(path):raise DockerError('Docker bind paths containing commas are not supported')
    if reports.is_symlink() or not reports.resolve().is_relative_to(root):raise DockerError('Report directory escapes repository')
    native_campaign=(args.target in ('compile','diagnostic') or module in ('b03d_compile','b03_native_diagnostic','b03v_split_native_smoke','b03v_native_bakeoff','b03v_link_acceptance','b03v6_blocker_smoke') or
                     (module=='b03_acceptance' and '--proof-only' not in tail))
    memory=args.memory or ('16g' if module=='sid03_bounded_native' else '20g' if native_campaign else '8g')
    inside='/workspace/'+folder.relative_to(root).as_posix()
    # Only actual native builds and retained-source native retries need the larger
    # checker stack. Do not modify the certified image or disable verification.
    stack_campaign=(module=='b03d_compile' and '--native' in tail) or module in ('b03_native_diagnostic','b03v_split_native_smoke','sid03_bounded_native')
    stack_args=(['--ulimit',f'stack={CHECKER_OS_STACK_BYTES}:{CHECKER_OS_STACK_BYTES}',
                 '--env',f'{CHECKER_JSC_ENV}={CHECKER_JSC_STACK_BYTES}'] if stack_campaign else [])
    # Entire source is read-only; the only writable host mount is reports.
    return ['create','--name','py2bend-'+folder.name.rsplit('-',1)[-1],'--pull=never',
            *resource_args(memory,args.cpus,args.pids,
                           compile_swap=(module=='b03d_compile' and '--native' in tail) or module in ('b03_native_diagnostic','b03v_split_native_smoke','b03v_native_bakeoff','b03v_link_acceptance','b03v6_blocker_smoke')),
            *stack_args,
            '--mount',f'type=bind,source={root},target=/workspace,readonly',
            '--mount',f'type=bind,source={reports},target=/workspace/runtime/reports',
            '--workdir','/workspace','--env','PY2BEND_EXECUTION_BACKEND=docker-v1',
            '--env','PY2BEND_IMAGE_ID='+image,image,'python','-u','-m','tools.python3_to_bend2.docker_guest',inside,module,*tail]


def host_monitor(folder,stop):
    from .proof_watchdog import host_snapshot
    while not stop.is_set():
        try:
            row=host_snapshot(); append(folder/'host-resource.jsonl',{'epoch':time.time(),'kind':'host_sample','sample':row})
            print('PY2BEND_DOCKER HOST available_GiB=%.2f'%(row['physical_available_bytes']/2**30),flush=True)
        except Exception as exc: append(folder/'host-resource.jsonl',{'epoch':time.time(),'kind':'error','detail':str(exc)})
        stop.wait(5)


def run(root,args):
    module,tail=selection(root,args.target,args.arguments)
    folder=run_folder(root,'run'); report={'schema':'py2bend.docker.run.v1','status':'FAILED','target':args.target,
        'module':module,'arguments':tail,'production_promotion':False,'execution_backend':SCHEMA}
    cid=None;stop=threading.Event(); worker=None; cancelled=False
    try:
        image,provisioning=ensure_image(root,args); report.update(image_id=image,toolchain_provisioning=provisioning)
        cmd=container_args(root,folder,image,module,tail,args)
        report['resource_limits'] = {key: cmd[cmd.index(key)+1]
                                     for key in ('--memory','--memory-swap','--cpus','--pids-limit')}
        if '--ulimit' in cmd:
            report['resource_limits']['--ulimit']=cmd[cmd.index('--ulimit')+1]
            report['checker_stack']={'os_bytes':CHECKER_OS_STACK_BYTES,
                                     'jsc_bytes':CHECKER_JSC_STACK_BYTES}
        print('PY2BEND_DOCKER LIMITS',json.dumps(report['resource_limits'],sort_keys=True),flush=True)
        cid=checked(args.docker,*cmd,timeout=60)
        if not re.fullmatch(r'[0-9a-f]{64}',cid):raise DockerError('Invalid container ID')
        report.update(container_id=cid,container_name=cmd[2],status='CREATED');atomic_json(folder/'report.json',report)
        worker=threading.Thread(target=host_monitor,args=(folder,stop),daemon=True);worker.start()
        print('PY2BEND_DOCKER START',cid,flush=True)
        report['attach_exit']=stream([args.docker,'start','-a',cid],folder/'console.log')
    except KeyboardInterrupt:
        cancelled=True; report['error']='Cancelled by operator'
    except Exception as exc:report['error']=str(exc)
    finally:
        stop.set()
        if worker:worker.join(timeout=8)
        if cid and re.fullmatch(r'[0-9a-f]{64}',cid):
            try:
                if cancelled:checked(args.docker,'stop','--time','10',cid,timeout=30)
                state=json.loads(checked(args.docker,'inspect','--format','{{json .State}}',cid))
                report['container_state']=state
                if state.get('Running'):
                    # An attach failure is not proof failure; leave only this named
                    # container intact so diagnostics and checkpoints survive.
                    report['status']='ATTACH_LOST_CONTAINER_RUNNING'
                else:
                    guest=folder/'guest.json'
                    if guest.is_file():report['guest']=json.loads(guest.read_text(encoding='utf-8'))
                    # Both Docker's exit state and the guest's durable result must agree.
                    if (not cancelled and state.get('Status')=='exited' and state.get('ExitCode')==0 and not state.get('OOMKilled')
                        and report.get('guest',{}).get('status')=='COMMAND_EXITED' and report['guest'].get('exit_code')==0):
                        report['status']='COMMAND_PASS'
                    else:report['status']='CONTAINER_OOM' if state.get('OOMKilled') else 'COMMAND_INCOMPLETE_OR_FAILED'
                    checked(args.docker,'rm',cid,timeout=30);report['container_removed']=True
            except Exception as exc:
                report['inspection_or_cleanup_error']=str(exc);report['status']='INFRASTRUCTURE_UNRESOLVED'
        atomic_json(folder/'report.json',report)
    print('PY2BEND_DOCKER',report['status'],report.get('error',''),flush=True);print('REPORT',folder/'report.json',flush=True)
    return 0 if report['status']=='COMMAND_PASS' else 2


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--docker',default='docker');p.add_argument('--image',default=IMAGE)
    p.add_argument('--memory',help='Container RAM limit, e.g. 8g or 20g; full native builds and retained-source diagnostics allow 8g additional swap')
    p.add_argument('--cpus',type=float,default=4);p.add_argument('--pids',type=int,default=1024)
    sub=p.add_subparsers(dest='action',required=True);sub.add_parser('build',help='Build and certify an offline toolchain image')
    r=sub.add_parser('run',help='Automatically provision the certified image and run a complete campaign')
    r.add_argument('target',choices=[*TARGETS,'module']);r.add_argument('arguments',nargs=argparse.REMAINDER)
    a=p.parse_args(argv)
    try:return build(ROOT,a) if a.action=='build' else run(ROOT,a)
    except (DockerError,OSError,subprocess.SubprocessError,ValueError) as exc:
        print('PY2BEND_DOCKER REFUSED',str(exc),file=sys.stderr,flush=True);return 2


if __name__=='__main__':raise SystemExit(main())
