"""Retry a retained B03D native build with explicit shell stages and resource evidence.

No Python source retranslation, no execution of the resulting ELF, no promotion.
"""
from __future__ import annotations
import argparse
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import time
import uuid

from . import build, native_execution as native
from .proof_gate import version_ready

ROOT = Path(__file__).resolve().parents[2]

# Keep the compiler invocation, integrity checks and output protocol of build.SCRIPT.
# Only add observations and an independent Linux-side wall-clock deadline.
MONITOR = r'''
mark() { printf 'B03_NATIVE %s\n' "$*" >&2; }
sample() {
    mark "RESOURCE_SAMPLE epoch=$(date +%s)"
    grep -E '^(MemTotal|MemAvailable|SwapTotal|SwapFree):' /proc/meminfo >&2 || :
    if [ -r /proc/pressure/memory ]; then cat /proc/pressure/memory >&2 || :; fi
    for f in memory.current memory.max memory.events; do
        if [ -r "/sys/fs/cgroup/$f" ]; then
            printf 'cgroup %s: ' "$f" >&2
            cat "/sys/fs/cgroup/$f" >&2 || :
        fi
    done
    ps -eo pid,ppid,etime,time,pcpu,rss,comm --sort=-rss 2>/dev/null | head -n 12 >&2 || :
}
mark SHELL_READY
sample
'''


def prepare(code, deadline):
    if deadline < 1:
        raise ValueError('positive deadline required')
    script = build.SCRIPT
    data = code.encode('utf-8')
    companions = build.native_assets(code)
    if companions:
        payload = io.BytesIO()
        with tarfile.open(fileobj=payload, mode='w') as archive:
            for name, contents in sorted({'program.bend':data, **companions}.items()):
                item = tarfile.TarInfo(name); item.size = len(contents); item.mode = 0o600
                archive.addfile(item, io.BytesIO(contents))
        data = payload.getvalue()
        staging = 'tar -xf -\ntest -f program.bend\ntest -f native_scalar_effects.c\ntest -f native_scalar_effects.js'
    else:
        staging = 'cat > program.bend'
    script = script.replace('work=$(mktemp -d)', MONITOR+'\nmark STAGING_BEGIN\nwork=$(mktemp -d)', 1)
    script = script.replace('trap \'rm -rf -- "$work"\' EXIT', '''monitor_pid=
cleanup() {
    rc=$?
    trap - EXIT
    if [ -n "$monitor_pid" ]; then kill "$monitor_pid" 2>/dev/null || :; wait "$monitor_pid" 2>/dev/null || :; fi
    mark "SHELL_EXIT rc=$rc"
    rm -rf -- "$work"
    exit "$rc"
}
trap cleanup EXIT''', 1)
    script = script.replace('cat > program.bend', staging+'\nmark STAGING_END', 1)
    original = '"$compiler" "$work/program.bend" -o "$work/program" >&2'
    command = r'''
mark "COMPILER_BEGIN path=$compiler_path sha256=$before"
# No compiler flags changed. GNU time is optional; timeout is required so a
# Windows launcher timeout does not leave an unbounded Linux build running.
if ! command -v timeout >/dev/null 2>&1; then mark TIMEOUT_UTILITY_MISSING; exit 69; fi
( while :; do sleep 10; sample; done ) &
monitor_pid=$!
if [ -x /usr/bin/time ] && /usr/bin/time --version >/dev/null 2>&1; then
    if timeout -k 10s DEADLINE /usr/bin/time -v "$compiler" "$work/program.bend" -o "$work/program" >&2; then rc=0; else rc=$?; fi
else
    if timeout -k 10s DEADLINE "$compiler" "$work/program.bend" -o "$work/program" >&2; then rc=0; else rc=$?; fi
fi
kill "$monitor_pid" 2>/dev/null || :
wait "$monitor_pid" 2>/dev/null || :
monitor_pid=
mark "COMPILER_END rc=$rc"
sample
if [ "$rc" -ne 0 ]; then exit "$rc"; fi
mark ARTIFACT_CHECK_BEGIN
'''.replace('DEADLINE', str(deadline)+'s')
    assert script.count(original) == 1, 'native build command changed'
    script = script.replace(original, command, 1)
    script = script.replace('test -x "$work/program"', 'mark CHECK_EXECUTABLE\ntest -x "$work/program"', 1)
    script = script.replace('test "$(od -An', 'mark CHECK_ELF_MAGIC\ntest "$(od -An', 1)
    script = script.replace('test "$before" =', 'mark CHECK_COMPILER_HASH\ntest "$before" =', 1)
    script = script.replace('printf \'BUILD_COMPILER_SHA256=', 'mark ARTIFACT_CHECK_END\nprintf \'BUILD_COMPILER_SHA256=', 1)
    script = script.replace('printf \'\\n\'\n', 'printf \'\\n\'\nmark ARTIFACT_TRANSFER_END\n', 1)
    return script, data, {n:hashlib.sha256(v).hexdigest() for n,v in companions.items()}


def _stream(cmd, data, folder, timeout):
    """Retain raw logs, stream stderr and avoid buffering ELF base64 in the terminal."""
    stdout_path = folder/'compiler.stdout.raw'
    stderr_path = folder/'compiler.stderr.raw'
    with tempfile.TemporaryFile() as payload, stdout_path.open('wb') as out, stderr_path.open('wb') as err:
        payload.write(data); payload.seek(0)
        proc = subprocess.Popen(cmd, stdin=payload, stdout=out, stderr=err)
        start = time.monotonic(); offset = 0; pending = b''; timed_out = False
        def emit(final=False):
            nonlocal offset, pending
            with stderr_path.open('rb') as reader:
                reader.seek(offset); part = reader.read(); offset += len(part)
            pending += part
            lines = pending.split(b'\n'); pending = lines.pop()
            for line in lines:
                print(native._decode(line).rstrip('\r')[:4000], flush=True)
            if final and pending:
                print(native._decode(pending)[:4000], flush=True); pending = b''
        try:
            while proc.poll() is None:
                emit()
                if time.monotonic()-start > timeout:
                    timed_out = True; proc.kill(); break
                time.sleep(.5)
        finally:
            if proc.poll() is None: proc.kill()
            proc.wait()
            emit(final=True)
    result = subprocess.CompletedProcess(cmd, proc.returncode, native._decode(stdout_path.read_bytes()), native._decode(stderr_path.read_bytes()))
    return result, timed_out


def run(root, previous, folder, *, bend='bend', wsl=False, timeout=600):
    folder.mkdir(parents=True, exist_ok=False)
    report = {'schema':'py3-bend2.b03-native-diagnostic.v1', 'status':'FAILED', 'production_promotion':False, 'previous_report':str(previous)}
    try:
        old = json.loads((previous/'report.json').read_text(encoding='utf-8'))
        entry = old['actual_entry']
        service = old.get('service', 'stable_hub')
        if service not in ('stable_hub', 'slh'):
            raise ValueError('Unsupported retained service')
        if service == 'slh' and (old.get('entry') != 'main_computer/slh/organization_service.py'
                                 or old.get('source_integrity') != 'PASS'):
            raise ValueError('Retained SLH entry or source integrity not established')
        report['service']=service
        raw = (previous/('actual_slh' if service == 'slh' else 'actual_hub')/'program.bend').read_bytes()
        sha = hashlib.sha256(raw).hexdigest()
        if sha != entry['bend_sha256']: raise ValueError('retained Bend source hash mismatch')
        for name, expected in entry['source_sha256'].items():
            if hashlib.sha256((root/name).read_bytes()).hexdigest() != expected:
                raise ValueError('source changed since retained translation: '+name)
        report['bend_sha256'] = sha
        report['source_integrity'] = 'PASS'
        script, payload, assets = prepare(raw.decode('utf-8'), timeout)
        report['current_runtime_sha256'] = assets
        report['runtime_note'] = 'Runtime companions regenerated from current installed compiler; prior B03D report did not fingerprint them.'
        (folder/'native-build.sh').write_text(script, encoding='utf-8')
        print('B03_NATIVE RETAINED_SOURCE_VERIFIED', sha, flush=True)
        pre = native.preflight(bend, wsl=wsl); report['preflight'] = pre.detail
        if not version_ready(pre, wsl=wsl): raise RuntimeError('native preflight rejected: '+pre.detail)
        if wsl: raise RuntimeError('DIRECT_WSL_RETIRED: use docker run diagnostic')
        cmd = ['sh','-c',script,'python3-to-bend2',bend]
        result, timed_out = _stream(cmd, payload, folder, timeout+45)
        report.update(exit_code=result.returncode, host_timeout=timed_out, compiler_stderr_tail=result.stderr[-16000:])
        if timed_out: raise RuntimeError('host launcher timed out; Linux cleanup cannot be confirmed')
        binary, compiler_hash, digest = build.unpack_native(result)
        (folder/'program.bin').write_bytes(binary)
        report.update(status='NATIVE_BUILT_NOT_CERTIFIED',binary_sha256=digest,compiler_sha256=compiler_hash)
    except Exception as exc:
        report['diagnostic'] = f'{type(exc).__name__}: {exc}'
    finally:
        (folder/'report.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    return report


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run', type=Path, required=True, help='Existing B03D report directory')
    p.add_argument('--wsl',action='store_true'); p.add_argument('--bend',default='bend'); p.add_argument('--timeout',type=int,default=600)
    p.add_argument('--project-root',type=Path,default=ROOT)
    a=p.parse_args(argv)
    if a.wsl:p.error('DIRECT_WSL_RETIRED: omit --wsl to use Docker')
    from .docker_toolchain import route_campaign
    routed=route_campaign('b03_native_diagnostic',argv)
    if routed is not None:return routed
    root=a.project_root.resolve(); previous=a.run.resolve()
    folder=root/'runtime/reports/python3_to_bend2_b03_native_diagnostic'/f'{time.time_ns()}-{uuid.uuid4().hex[:8]}'
    report=run(root,previous,folder,bend=a.bend,wsl=a.wsl,timeout=a.timeout)
    print('B03_NATIVE',report['status'],report.get('diagnostic',''),flush=True)
    print('REPORT',folder/'report.json',flush=True)
    return 0 if report['status']=='NATIVE_BUILT_NOT_CERTIFIED' else 2

if __name__=='__main__': raise SystemExit(main())
