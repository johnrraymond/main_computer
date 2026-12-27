"""Isolate Bend-to-C from Clang on a retained full Stable Hub or SLH translation.
No production startup, source retranslation, proof claim, or release promotion.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import uuid

from .docker_guest import atomic_json, read
from .docker_toolchain import route_campaign
from .native_scalar import assets

ROOT = Path(__file__).resolve().parents[2]


def digest(path):
    with Path(path).open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def retained(root, previous):
    root = Path(root).resolve()
    previous = Path(previous).resolve()
    if not previous.is_relative_to(root/'runtime/reports/python3_to_bend2_b03d'):
        raise ValueError('Use a retained B03D run directory under runtime/reports')
    old = json.loads((previous/'report.json').read_text(encoding='utf-8'))
    entry = old['actual_entry']
    service = old.get('service', 'stable_hub')
    if (old.get('schema') != 'py3-bend2.b03d-compile.v1' or old.get('source_integrity') != 'PASS'
        or entry.get('entry_abi') != 'service-none-return-v1' or not entry.get('source_sha256')):
        raise ValueError('Not a source-integrity-checked service translation')
    if service == 'stable_hub' and entry.get('profile') == 'STABLE_HUB_WITHOUT_TEMPORAL':
        artifact = 'actual_hub'
    elif (service == 'slh' and old.get('entry') == 'main_computer/slh/organization_service.py'
          and entry.get('profile') is None and old['entry'] in entry['source_sha256']):
        artifact = 'actual_slh'
    elif (service == 'seh' and old.get('entry') == 'main_computer/seh/relay.py'
          and entry.get('profile') is None and old['entry'] in entry['source_sha256']):
        artifact = 'actual_seh'
    else:
        raise ValueError('Unsupported retained service entry or profile')
    def verify():
        for rel, expected in entry['source_sha256'].items():
            path = (root/rel).resolve()
            if not path.is_relative_to(root) or digest(path) != expected:
                raise ValueError('Production source drift: '+rel)
    verify()
    raw = (previous/artifact/'program.bend').read_bytes()
    if hashlib.sha256(raw).hexdigest() != entry['bend_sha256']:
        raise ValueError('Retained Bend source hash mismatch')
    return raw, entry, verify


def counters():
    cg = Path('/sys/fs/cgroup')
    return {k: read(cg/k) for k in ('memory.current','memory.peak','memory.events',
        'memory.swap.current','memory.swap.peak','memory.swap.events','cpu.stat')}


def oom_count(row):
    return int(dict(line.split() for line in (row.get('memory.events') or '').splitlines()).get('oom_kill',0))


def stage(folder, report, label, cmd, *, cwd, env):
    """Each process must exit before the next stage starts. Logs stay on disk."""
    before = counters()
    row = {'status':'RUNNING','command':[str(x) for x in cmd], 'before':before, 'started_epoch':time.time()}
    report['stages'][label] = row
    report['active_stage'] = label
    atomic_json(folder/'report.json', report)
    print('B03V_SPLIT', label, 'BEGIN', flush=True)
    start = time.monotonic()
    with (folder/(label+'.stdout.log')).open('wb') as out, (folder/(label+'.stderr.log')).open('wb') as err:
        proc = subprocess.Popen(row['command'],cwd=cwd,env=env,stdout=out,stderr=err)
        # wait4 provides separate per-command accounting (largest RSS of a process,
        # not aggregate container memory). Docker guest monitor records the latter.
        try:
            _, status, usage = os.wait4(proc.pid, 0)
            proc.returncode = os.waitstatus_to_exitcode(status)
        except BaseException:
            proc.kill(); proc.wait(); raise
    after = counters()
    oom = oom_count(after) > oom_count(before)
    row.update(status='OOM' if oom else ('PASS' if proc.returncode==0 else 'FAILED'),
        exit_code=proc.returncode, elapsed_seconds=round(time.monotonic()-start,3),
        max_rss_kib=usage.ru_maxrss, cpu_seconds=usage.ru_utime+usage.ru_stime, after=after)
    atomic_json(folder/'report.json', report)
    print('B03V_SPLIT',label,row['status'], 'exit='+str(proc.returncode),
          'max_rss_kib='+str(usage.ru_maxrss), 'seconds='+str(row['elapsed_seconds']),flush=True)
    if row['status']!='PASS':
        with (folder/(label+'.stderr.log')).open('rb') as f:
            f.seek(max(0,os.fstat(f.fileno()).st_size-4000)); print(f.read().decode('utf-8','replace'),flush=True)
    return row


def require(row, name):
    if row['status']!='PASS': raise RuntimeError(name+' '+row['status'])


def stage_assets(code, dest):
    dest.mkdir(parents=True,exist_ok=False)
    (dest/'program.bend').write_bytes(code)
    companions = assets(code.decode('utf-8'))
    for name, data in companions.items(): (dest/name).write_bytes(data)
    return {name: hashlib.sha256(data).hexdigest() for name,data in companions.items()}


def c_command(cc, source, output, optimization='0'):
    # Bend v2.0.40 CLI Linux CPU flags, changing only optimization. Detect the
    # same optional Linux GUI libraries without loading a giant C file in Python.
    needles = [b'#include <X11/', b'#include <alsa/']
    found = set(); tail = b''
    with Path(source).open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024), b''):
            buf = tail+chunk
            found.update(n for n in needles if n in buf)
            tail = buf[-64:]
    libs = (['-lX11','-ldl'] if needles[0] in found else [])+(['-lasound'] if needles[1] in found else [])
    return [cc,'-std=c11','-O'+optimization,str(source),'-lpthread','-lm',*libs,'-o',str(output)]


def elf_record(path):
    with path.open('rb') as f:
        if f.read(4)!=b'\x7fELF': raise ValueError('No ELF artifact: '+str(path))
    if path.stat().st_size<=4: raise ValueError('Truncated ELF')
    return {'file':str(path),'bytes':path.stat().st_size,'sha256':digest(path)}


def run(root, previous, folder, *, full_check=False):
    folder.mkdir(parents=True,exist_ok=False)
    report={'schema':'py2bend.b03v-split-native-smoke.v1','status':'FAILED','stages':{},
            'previous_run':str(previous),'image_id':os.environ.get('PY2BEND_IMAGE_ID'),
            'production_promotion':False,'whole_service_execution':'NOT_RUN','semantic_preservation':'NOT_ESTABLISHED'}
    env=dict(os.environ); env.pop('BENDTT',None); env.pop('PY3_SERVICE_SOURCE_ROOT',None); env['BENDRTS']=''
    try:
        raw,entry,verify=retained(root,previous)
        report.update(service='stable_hub' if entry.get('profile') == 'STABLE_HUB_WITHOUT_TEMPORAL' else 'slh',
                      bend_sha256=entry['bend_sha256'],bend_bytes=len(raw),source_integrity='PASS',
                      runtime_note='Runtime companions regenerated from installed compiler; historical B03D did not pin companions.')
        cc='/usr/bin/clang-19'; bend=shutil.which('bend')
        if not bend or subprocess.check_output([bend,'version'],text=True).strip()!='bend 2.0.40': raise ValueError('Bend version mismatch')
        if not Path(cc).is_file() or not os.environ.get('CC')==cc: raise ValueError('Certified clang-19 configuration required')
        report['toolchain']={'bend_sha256':digest(bend),'cc_sha256':digest(cc),'cc_version':subprocess.check_output([cc,'--version'],text=True).splitlines()[0]}
        report['runtime_sha256']=stage_assets(raw,folder/'full')
        # Small production compiler witness: baseline native versus split -O0
        # versus Python. Execute only this disposable, deterministic probe.
        from .service_objects import Compiler
        from .service_objects_gate import oracle
        from .b03v_sharing_acceptance import EXTRA
        cases=[('effect_order',[4]),('effects_on_error',[True]),('effects_on_error',[False])]
        probe=folder/'probe'; code=Compiler(EXTRA,'split-probe.py').compile(cases=cases)
        stage_assets(code.encode(),probe)
        (probe/'probe.py').write_text(EXTRA,encoding='utf-8')
        expected=oracle(probe/'probe.py','',cases,probe,60)
        require(stage(folder,report,'PURE_CHECK',[bend,'/opt/py2bend/fixtures/positive.bend','--check-only'],cwd=probe,env=env),'PURE_CHECK')
        require(stage(folder,report,'PROBE_BASELINE',[bend,'program.bend','-o','baseline'],cwd=probe,env=env),'PROBE_BASELINE')
        require(stage(folder,report,'PROBE_C_EMIT',[bend,'program.bend','-o','program.c'],cwd=probe,env=env),'PROBE_C_EMIT')
        require(stage(folder,report,'PROBE_CLANG_O0',c_command(cc,probe/'program.c',probe/'split'),cwd=probe,env=env),'PROBE_CLANG_O0')
        for tag in ('baseline','split'):
            elf=probe/tag; elf_record(elf); elf.chmod(0o700)
            with tempfile.TemporaryDirectory(prefix='b03v-split-probe-') as td:
                p=subprocess.run([str(elf)],cwd=td,env=env,capture_output=True,text=True,timeout=60)
            if p.returncode or p.stderr or p.stdout.splitlines()!=expected: raise ValueError('Probe differential failed: '+tag)
        report['probe_differential']='PASS';print('B03V_SPLIT PROBE_DIFFERENTIAL_PASS',flush=True)
        full=folder/'full'
        # check-only includes a proof-promise audit in this Bend version. The
        # full service intentionally uses foreign effects, so this is optional
        # diagnostic evidence, not a prerequisite for compiling an FFI service.
        if full_check:
            check=stage(folder,report,'FULL_CHECK_ONLY',[bend,'program.bend','--check-only'],cwd=full,env=env)
            if check['status']!='PASS':
                log=folder/'FULL_CHECK_ONLY.stderr.log'
                with log.open('rb') as f: head=f.read(8192)
                if check['status']!='OOM' and check['exit_code']==1 and any(x in head for x in (b'rely on unsafe or foreign code:', b'relies on unsafe or foreign code:')):
                    check['status']='FOREIGN_EFFECTS_NOT_PROOF_CERTIFIED';atomic_json(folder/'report.json',report)
                    print('B03V_SPLIT FULL_CHECK_ONLY FOREIGN_EFFECTS_NOT_PROOF_CERTIFIED',flush=True)
                else: require(check,'FULL_CHECK_ONLY')
        else: report['full_check_only']='NOT_RUN: foreign-effect promise audit is not a typecheck-only operation; use --full-check for separate diagnostic'
        require(stage(folder,report,'FULL_BEND_TO_C',[bend,'program.bend','-o','program.c'],cwd=full,env=env),'FULL_BEND_TO_C')
        c=full/'program.c'
        if not c.is_file() or not c.stat().st_size: raise ValueError('Bend returned without C artifact')
        report['generated_c']={'bytes':c.stat().st_size,'sha256':digest(c),'file':str(c)}
        atomic_json(folder/'report.json',report)
        print('B03V_SPLIT C_EMITTED',c.stat().st_size,flush=True)
        require(stage(folder,report,'FULL_CLANG_O0',c_command(cc,c,full/'program.bin'),cwd=full,env=env),'FULL_CLANG_O0')
        report['binary']=elf_record(full/'program.bin')
        verify()
        if digest(full/'program.bend')!=entry['bend_sha256'] or digest(c)!=report['generated_c']['sha256'] or any(digest(full/name)!=h for name,h in report['runtime_sha256'].items()): raise ValueError('Staged input changed during build')
        if digest(bend)!=report['toolchain']['bend_sha256'] or digest(cc)!=report['toolchain']['cc_sha256']: raise ValueError('Compiler identity changed during build')
        report['source_integrity_final']='PASS'
        report['status']='SPLIT_NATIVE_ELF_BUILT_NOT_CERTIFIED'
    except Exception as exc:
        report['diagnostic']=f'{type(exc).__name__}: {exc}'
        active=report.get('active_stage')
        if active and report['stages'][active]['status'] in ('OOM','FAILED'): report['status']=active+'_'+report['stages'][active]['status']
    finally:
        atomic_json(folder/'report.json',report)
    return report


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run',required=True,type=Path,help='Retained B03D run, repository-relative')
    p.add_argument('--full-check',action='store_true',help='Also run the full Bend check-only promise audit before C emission')
    a=p.parse_args(argv)
    routed=route_campaign('b03v_split_native_smoke',argv)
    if routed is not None:return routed
    folder=ROOT/'runtime/reports/python3_to_bend2_b03v_split'/uuid.uuid4().hex[:16]
    r=run(ROOT,a.run.resolve(),folder,full_check=a.full_check)
    print('B03V_SPLIT',r['status'],r.get('diagnostic',''),flush=True);print('REPORT',folder/'report.json',flush=True)
    return 0 if r['status']=='SPLIT_NATIVE_ELF_BUILT_NOT_CERTIFIED' else 2

if __name__=='__main__': raise SystemExit(main())
