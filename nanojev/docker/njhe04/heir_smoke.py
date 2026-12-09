"""Drive real HEIR pipelines; distinct export, compilation, and FHE execution gates."""
import argparse
import importlib.metadata
import json
try:
    import resource
except ImportError:
    resource = None
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent


def run_stage(root, report, stage, argv, seconds, stdout=None):
    record = {'stage': stage, 'argv': [str(a) for a in argv], 'status': 'RUNNING'}
    report['stages'].append(record)
    save(root, report)
    print('NJHE04 HEIR', stage, flush=True)
    start = time.monotonic()
    try:
        with (root/(stage+'.stderr.log')).open('w') as err, (stdout or root/(stage+'.stdout.log')).open('w') as out:
            cp = subprocess.run([str(a) for a in argv], cwd=root, stdout=out, stderr=err, timeout=seconds)
        record['exit_code'] = cp.returncode
        record['status'] = 'PASS' if cp.returncode == 0 else 'FAIL'
    except subprocess.TimeoutExpired:
        record['status'] = 'TIME_LIMIT'
    except OSError as e:
        record['status'] = 'LAUNCH_FAIL'; record['error'] = str(e)
    if record['status'] != 'PASS':
        for stream in ('stderr','stdout'):
            # Do not copy large compiler IR into report JSON. Go's test errors
            # are written to stdout; capture both streams for execution stages.
            log_path = root/(stage+'.'+stream+'.log')
            if log_path.is_file():
                with log_path.open('rb') as f:
                    f.seek(max(0,log_path.stat().st_size-4096))
                    record[stream+'_tail'] = f.read().decode('utf-8',errors='replace')
    record['seconds'] = time.monotonic()-start
    if resource is not None:
        record['child_peak_rss_kib_high_water'] = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    peak = Path('/sys/fs/cgroup/memory.peak')
    if peak.is_file():
        try: record['container_memory_peak_bytes_high_water'] = int(peak.read_text().strip())
        except (ValueError,OSError): pass
    save(root, report)
    print('NJHE04 HEIR', stage, record['status'], flush=True)
    return record['status'] == 'PASS'


def save(root, report):
    p=root/'report.json'; tmp=p.with_suffix('.tmp'); tmp.write_text(json.dumps(report, indent=2)); tmp.replace(p)


def go_names(lines):
    # Stream generated code: a full model may have enormous constant tensors.
    pkg = None; names = set(); matches = []
    for line in lines:
        m = re.match(r'^package\s+(\w+)\s*$', line)
        if m: pkg = m.group(1)
        m = re.match(r'^func\s+(\w+)\s*\(', line)
        if m:
            name = m.group(1); names.add(name)
            if name.endswith('__encrypt__arg0'): matches.append(name[:-len('__encrypt__arg0')])
    if not pkg or len(matches)!=1:
        raise ValueError('generated Lattigo package or entrypoint not recognized')
    entry=matches[0]
    if not {entry, entry+'__configure', entry+'__decrypt__result0'} <= names:
        raise ValueError('generated Lattigo interface is incomplete')
    return pkg,entry


def main(root, target, tokens, seconds, backend):
    root.mkdir(parents=True, exist_ok=True)
    report={'schema':'nanojev.he04.heir.v1','target':target,'backend':backend,'status':'RUNNING','stages':[], 'production_modified':False,'encrypted_full_backbone_pass':False,'versions':{n:importlib.metadata.version(n) for n in ('heir_py','torch','torch-mlir','transformers')}}
    save(root, report)
    def fail(status):
        report['status']=status; save(root,report); return 1
    if target=='qwen' and shutil.disk_usage(root).free < 12*1024**3:
        return fail('BLOCKED_DISK_RESERVE_12GIB')
    if not run_stage(root,report,'torch_export',[sys.executable,HERE/'export_torch.py',root,target,'--tokens',tokens],seconds):
        return fail('FRONTIER_TORCH_EXPORT')
    report['model']=json.loads((root/'target.json').read_text()); save(root,report)
    # Apply upstream CKKS lowering directly to the ordinary Torch model, not a custom lowering.
    if not run_stage(root,report,'ckks_lowering',['heir-opt','--annotate-module=backend='+backend+' scheme=ckks','--torch-linalg-to-ckks','--mlir-print-op-on-diagnostic=false',root/'torch.mlir'],seconds,root/'ckks.mlir'):
        return fail('FRONTIER_HEIR_CKKS_LOWERING')
    if target=='layout':
        report['status']='PASS_LAYOUT_CKKS_LOWERING_ONLY'; report['scope']='synthetic headwise layout coverage only; no encrypted execution'; save(root,report); return 0
    if not run_stage(root,report,'backend_lowering',['heir-opt','--scheme-to-'+backend+'=entry-function=forward',root/'ckks.mlir'],seconds,root/'backend.mlir'):
        return fail('FRONTIER_HEIR_BACKEND_LOWERING')
    if backend=='openfhe':
        for name,flag in [('generated.h','--emit-openfhe-pke-header'),('generated.cpp','--emit-openfhe-pke')]:
            if not run_stage(root,report,name.replace('.','_'),['heir-translate',flag,'--openfhe-include-type=install-relative',root/'backend.mlir'],seconds,root/name): return fail('FRONTIER_HEIR_CODEGEN')
        # Generated code isn't an execution pass. This arm is only a compilation diagnostic.
        return fail('COMPILED_NOT_EXECUTED_OPENFHE')
    if not run_stage(root,report,'go_codegen',['heir-translate','--emit-lattigo',root/'backend.mlir'],seconds,root/'generated.go'):
        return fail('FRONTIER_HEIR_CODEGEN')
    try:
        with (root/'generated.go').open() as generated:
            pkg,entry=go_names(generated)
        (root/'generated_test.go').write_text((HERE/'runner.go.template').read_text().replace('PACKAGE_NAME',pkg).replace('ENTRY',entry))
        shutil.copyfile(HERE/'go.mod.template',root/'go.mod')
    except (ValueError,OSError) as e:
        report['error']=str(e); return fail('BLOCKED_GENERATED_ABI')
    # Dependencies are from public Go proxy; no user documents or prompts are involved.
    if not run_stage(root,report,'go_dependencies',['go','mod','tidy'],seconds): return fail('BLOCKED_GO_DEPENDENCIES')
    if not run_stage(root,report,'go_build',['go','test','-c','-o','encrypted.test'],seconds): return fail('FRONTIER_GO_BUILD_OR_ABI')
    if not run_stage(root,report,'encrypted_execution',['./encrypted.test','-test.v','-test.run=^TestEncrypted$','-test.timeout=0'],seconds): return fail('FRONTIER_ENCRYPTED_EXECUTION_OR_ACCURACY')
    log=(root/'encrypted_execution.stdout.log').read_text(); report['encrypted_cases']=[line for line in log.splitlines() if line.startswith('NJHE04 ENCRYPTED CASE ')]
    if len(report['encrypted_cases'])!=2: return fail('FAIL_MISSING_NUMERICAL_EVIDENCE')
    report['status']='PASS_FULL_ENCRYPTED_BACKBONE_REFERENCE' if target=='qwen' else ('PASS_ENCRYPTED_OPERATION' if target.startswith('op_') else 'PASS_ENCRYPTED_TORCH_CONTROL')
    report['encrypted_full_backbone_pass']=target=='qwen'
    report['scope']='generated Lattigo same-process reference; not remote isolation, security audit, or saturation certification'
    save(root,report); return 0

if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('root',type=Path); p.add_argument('target',choices=['control','layout','qwen', *__import__('operation_probes').PROBES]); p.add_argument('--tokens',type=int,default=4,choices=range(2,9)); p.add_argument('--seconds',type=int,default=1800); p.add_argument('--backend',choices=['lattigo','openfhe'],default='lattigo'); a=p.parse_args(); sys.exit(main(a.root.resolve(),a.target,a.tokens,a.seconds,a.backend))
