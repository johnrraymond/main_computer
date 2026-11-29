"""Actual production-source integration acceptance, isolated and fail-closed.

No production credentials, publication or deployment. Service-level proof is
not inferred from a native export, a retained binary or a passing wire suite.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import importlib
import json
from pathlib import Path
import re
import subprocess
import tempfile
import uuid

from . import native_execution as native
from .proof_gate import version_ready, verdict, _run_verdict, outcome
from .production_integer import EXPORTS, MAX_INT, compile_exports, evaluate
from .production_policy import compile_candidate, check_context
from .proof_system import ProofError

ROOT = Path(__file__).resolve().parents[2]

def sha(data):
    return hashlib.sha256(data).hexdigest()


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True)+'\n', encoding='utf-8')


def vectors(name, arity):
    values = [-MAX_INT, -(2**256), -1, 0, 1, 2, 17, 10**18-1, 10**18, 10**18+1, 2**64, 2**256, MAX_INT]
    if arity == 1:
        return [(x,) for x in values]
    if name == 'truncate_worker_payout_for_precision':
        return [(x,p) for x in (-1,0,1,10**18-1,10**18+123456789,2**256,MAX_INT) for p in (-1,0,1,3,6,18,19,MAX_INT)]
    return [(x,y) for x,y in zip(values,reversed(values))]+[(x,y) for x in (-1,0,1,2**256,MAX_INT) for y in (-1,0,1,10**18,MAX_INT)]


def collect_oracle(root, compiled):
    """Real source functions, not alternate hand-written reference arithmetic."""
    rows=[]
    for name,(arity,expr) in compiled.items():
        module,symbol,params=EXPORTS[name]
        imported=importlib.import_module(module)
        if Path(imported.__file__).resolve() != (root/(module.replace('.','/')+'.py')).resolve():
            raise ProofError('reference imported from outside translated tree: '+module)
        function=getattr(imported,symbol)
        for args in dict.fromkeys(vectors(name,arity)):
            if any(type(x) is not int or abs(x)>MAX_INT for x in args):raise ProofError('oracle vector outside ABI')
            expected=function(**dict(zip(params,args)))
            observed=evaluate(expr,dict(zip(('a','b'),args)))
            if type(expected)!=type(observed) or expected!=observed:
                raise ProofError(f'original source/IR mismatch {name} {args}: {expected!r} != {observed!r}')
            rows.append({'export':name,'args':list(args),'expected':expected})
    return rows


# Send source and runtime inputs as separate records on stdin. All shell text
# is fixed. Test inputs are never interpolated into source or shell commands.
SEPARATOR='---PY_BEND_RUNTIME_VECTORS_128_V1---'
SCRIPT='set -eu\n'+native._RESOLVE+r'''
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
cd "$work"
awk 'BEGIN { f="service.bend" } /^---PY_BEND_RUNTIME_VECTORS_128_V1---$/ { f="vectors"; next } { print > f }'
test -s service.bend && test -s vectors
compiler_path=$(command -v "$compiler")
compiler_hash=$(sha256sum "$compiler_path" | cut -d ' ' -f 1)
"$compiler" "$work/service.bend" -o "$work/service" >&2
test -x "$work/service"
test "$(od -An -tx1 -N4 "$work/service" | tr -d ' \n')" = 7f454c46
before=$(sha256sum "$work/service" | cut -d ' ' -f 1)
while IFS=' ' read -r op a b; do
  PY_BEND_EXPORT="$op" PY_BEND_A="$a" PY_BEND_B="$b" "$work/service"
done < vectors
# Rejections must be from the compiled program, not a failed compiler.
for op in invalid_export positive_credit_wei; do
  a=1
  if [ "$op" = positive_credit_wei ]; then a=malformed; fi
  if PY_BEND_EXPORT="$op" PY_BEND_A="$a" PY_BEND_B=0 "$work/service" > rejected.out 2> rejected.err; then
    echo 'INVALID_INPUT_ACCEPTED' >&2; exit 75
  else rc=$?; fi
  test "$rc" = 1
  if [ "$op" = invalid_export ]; then pattern='unknown integer export'; else pattern='invalid integer input'; fi
  grep -F "$pattern" rejected.err rejected.out >/dev/null
  printf 'PRODUCTION_REFUSAL=%s\n' "$op" >&2
done
test "$before" = "$(sha256sum "$work/service" | cut -d ' ' -f 1)"
test "$compiler_hash" = "$(sha256sum "$compiler_path" | cut -d ' ' -f 1)"
printf 'PRODUCTION_COMPILER_SHA256=%s\nPRODUCTION_BINARY_SHA256=%s\n' "$compiler_hash" "$before" >&2
printf 'PRODUCTION_BINARY_BASE64=' >&2
base64 -w0 "$work/service" >&2
printf '\n' >&2
'''


def payload(code, rows):
    if SEPARATOR in code:raise ProofError('source contains reserved framing marker')
    lines=[]
    for row in rows:
        name=row['export']; args=row['args']
        if name not in EXPORTS or len(args)!=len(EXPORTS[name][2]) or any(type(x) is not int or abs(x)>MAX_INT for x in args):
            raise ProofError('invalid runtime vector')
        a,b=(args+[0])[:2]
        lines.append(f'{name} {a} {b}')
    return (code.rstrip('\n')+'\n'+SEPARATOR+'\n'+'\n'.join(lines)+'\n').encode()


def accept_native(result, rows, folder):
    clean=re.sub(r'(?m)^PRODUCTION_BINARY_BASE64=[^\r\n]*\r?\n?', '', result.stderr)
    evidence={'exit':result.returncode,'stderr':clean[-16000:],'status':'NATIVE_FAILED'}
    if result.returncode:return evidence
    def tag(name, regex):
        hits=re.findall(r'(?m)^'+name+'=('+regex+r')\r?$',result.stderr)
        if len(hits)!=1:raise ProofError('missing or ambiguous native tag '+name)
        return hits[0]
    binary=base64.b64decode(tag('PRODUCTION_BINARY_BASE64',r'[A-Za-z0-9+/=]+'),validate=True)
    digest=tag('PRODUCTION_BINARY_SHA256',r'[a-f0-9]{64}')
    compiler=tag('PRODUCTION_COMPILER_SHA256',r'[a-f0-9]{64}')
    if not binary.startswith(b'\x7fELF') or sha(binary)!=digest:raise ProofError('retained native binary integrity failure')
    refusals=re.findall(r'(?m)^PRODUCTION_REFUSAL=([a-z_]+)\r?$',result.stderr)
    if refusals!=['invalid_export','positive_credit_wei']:raise ProofError('missing native input refusal evidence')
    lines=result.stdout.splitlines()
    if len(lines)!=len(rows):raise ProofError('native output count mismatch')
    expected=[json.loads(json.dumps(r['expected'])) for r in rows]
    actual=[json.loads(line) for line in lines]
    for i,(a,b) in enumerate(zip(actual,expected)):
        if json.dumps(a,separators=(',',':'))!=json.dumps(b,separators=(',',':')):raise ProofError(f'native result mismatch at {i}: {a!r} != {b!r}')
    target=folder/'hub-integer-native.bin';target.write_bytes(binary)
    evidence.update(status='VERIFIED_NATIVE_EXPORT_SUBSET',binary_file=target.name,binary_sha256=digest,compiler_sha256=compiler,
                    native_cases=len(rows),refusals=refusals,output_sha256=sha(result.stdout.encode()))
    return evidence


def hub_run(root, folder, args):
    folder.mkdir()
    report={'status':'INCOMPLETE','whole_service_proof':'NOT_ESTABLISHED','native_service_emitted':False}
    try:
        code,compiled,meta=compile_exports(root)
        (folder/'service.bend').write_bytes(code.encode())
        report['translation']=meta
        rows=collect_oracle(root,compiled);report['original_python_comparisons']=len(rows)
        write_json(folder/'oracle.json',rows)
        pre=native.preflight(args.bend,wsl=args.wsl);report['toolchain']=pre.detail
        if not version_ready(pre,wsl=args.wsl):
            report['status']='SOURCE_EMITTED_NATIVE_UNAVAILABLE';return report
        data=payload(code,rows)
        if args.wsl:
            result=native._wsl(SCRIPT,args.bend,source=data,timeout=args.timeout)
        else:
            raw=subprocess.run(['sh','-c',SCRIPT,'production-build',args.bend],input=data,capture_output=True,timeout=args.timeout,check=False)
            result=subprocess.CompletedProcess(raw.args,raw.returncode,native._decode(raw.stdout),native._decode(raw.stderr))
        report['native']=accept_native(result,rows,folder);report['status']=report['native']['status']
        if report['status']=='NATIVE_FAILED':
            report['error']=f"Native export failed (exit {result.returncode}):\n"+report['native']['stderr']
        if sha((folder/'service.bend').read_bytes())!=meta['source_sha256']:raise ProofError('native source drift')
    except Exception as exc:
        report.update(status='FAILED',error=f'{type(exc).__name__}: {exc}')
    finally:
        write_json(folder/'report.json',report)
    return report


def build_live(docker, work, base, sources, report, *, root, folder, args):
    from .seh_replacement_docker import REPLACEMENT_RECIPE
    row={'variant':'proof-linked','status':'BUILD_FAILED'};report['service_builds'].append(row)
    try:
        context=folder/'candidate';record=compile_candidate(root,context)
        report['policy_linkage']=record
        pre=native.preflight(args.bend,wsl=args.wsl)
        if not version_ready(pre,wsl=args.wsl):raise ProofError('pinned local kernel unavailable: '+pre.detail)
        check_context(context,record)
        result=_run_verdict(context/'PROOF.bend',args.bend,args.wsl,args.timeout)
        report['policy_kernel']={'status':verdict(result,wsl=args.wsl),**outcome(result)}
        if report['policy_kernel']['status']!='KERNEL_VERIFIED':raise ProofError('live policy proof rejected or unavailable')
        check_context(context,record)
        (context/'Dockerfile').write_bytes(REPLACEMENT_RECIPE.encode())
        image=docker.build(context,'proof-linked-service',extra=('--build-arg',f'BASE_IMAGE={base}'))
        check_context(context,record)
        name=f'py3-bend2-seh-extract-{docker.token}';docker.containers.append(name)
        docker.call('create','--name',name,'--network','none',image)
        binary=folder/'seh-native.bin'
        docker.call('cp',f'{name}:/usr/local/bin/seh-native',binary)
        data=binary.read_bytes()
        if not data.startswith(b'\x7fELF'):raise ProofError('image contains no native ELF')
        image_id=docker.call('image','inspect','--format','{{.Id}}',image).stdout.strip()
        if not re.fullmatch(r'sha256:[a-f0-9]{64}',image_id):raise ProofError('missing image identity')
        # Freeze the actual image ID for all subsequent test launches.
        report['policy_artifact']={'scope':'NATIVE_IMAGE_BINARY_AND_CHECKED_POLICY_DEFINITIONS','binary_file':binary.name,
            'binary_sha256':sha(data),'image_id':image_id,'proof_sha256':record['files']['PROOF.bend'],
            'service_sha256':record['files']['service.bend'],'dockerfile_sha256':sha((context/'Dockerfile').read_bytes()),
            'compiler_semantic_preservation':'NOT_PROVED','whole_service_proof':'NOT_ESTABLISHED'}
        row['status']='PASS';return image_id
    except Exception as exc:
        row['detail']=f'{type(exc).__name__}: {exc}';return None
    finally:
        print('SEH_LIVE_POLICY_BUILD '+row['status'],flush=True)


def seh_run(root, folder, args):
    from functools import partial
    from .seh_docker import Docker, hashes, discover, reference_run, toolchain_run
    from .seh_replacement_docker import run_replacement, finalize_replacement
    folder.mkdir();docker=Docker(args.docker,uuid.uuid4().hex[:16],args.timeout)
    report={'status':'INCOMPLETE','whole_service_proof':'NOT_ESTABLISHED','dependency_gate':'NOT_RUN','source_integrity':'NOT_CHECKED'}
    before=None
    try:
        service=next(s for s in discover(root) if s.name=='seh')
        protected=set(service.required)|set(service.modules)|{'tools/seh_control/git_deployment.py'}
        protected|={p.relative_to(root).as_posix() for p in (root/'tools/python3_to_bend2').iterdir() if p.is_file() and p.suffix in ('.py','.bend','.c','.h')}
        before=hashes(root,protected);report['source_sha256']=before
        # Always generate real candidate even when Docker is absent. This is
        # recorded as source emission, not native execution.
        pre=native.preflight(args.bend,wsl=args.wsl)
        if not version_ready(pre,wsl=args.wsl):
            report['policy_linkage']=compile_candidate(root,folder/'candidate')
            report['status']='SOURCE_EMITTED_NATIVE_UNAVAILABLE';report['error']=pre.detail
        else:
            docker.call('info','--format','{{.ServerVersion}}',timeout=30)
            with tempfile.TemporaryDirectory(prefix='seh-live-policy-') as tmp:
                work=Path(tmp)
                reference=reference_run(docker,root,service,work)
                report['reference_cases']=reference['cases'];report['reference_wire_count']=len(reference['frames'])
                container,report['bend_version']=toolchain_run(docker,work,args.toolchain_image,'2.0.40',root=root,report=report)
                run_replacement(docker,root,work,container,report,builder=partial(build_live,root=root,folder=folder,args=args),measure=False)
    except Exception as exc:
        report['error']=f'{type(exc).__name__}: {exc}'
    finally:
        report['cleanup_errors']=docker.cleanup()
        if before is not None:
            try:report['source_integrity']='PASS' if before==hashes(root,protected) else 'FAIL'
            except Exception:report['source_integrity']='FAIL'
        finalize_replacement(report)
        if report['replacement_milestone_gate']=='VERIFIED' and report.get('policy_kernel',{}).get('status')=='KERNEL_VERIFIED' and report.get('policy_artifact'):
            report['status']='VERIFIED_NATIVE_POLICY_SUBSET'
        elif report['status']!='SOURCE_EMITTED_NATIVE_UNAVAILABLE':report['status']='FAILED_OR_INCOMPLETE'
        write_json(folder/'report.json',report)
    return report


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--service',choices=('all','seh','stable_hub'),default='all')
    parser.add_argument('--wsl',action='store_true');parser.add_argument('--bend',default='bend')
    parser.add_argument('--docker',default='docker');parser.add_argument('--toolchain-image')
    parser.add_argument('--timeout',type=int,default=600)
    args=parser.parse_args(argv)
    if args.timeout<1:parser.error('positive timeout required')
    folder=ROOT/'runtime'/'reports'/'python3_to_bend2_production'/uuid.uuid4().hex[:16];folder.mkdir(parents=True)
    report={'schema':'py3-bend2.production-source.v1','services':{},'production_promotion':False,
            'whole_service_gate':'NOT_VERIFIED','translation_semantic_preservation':'NOT_ESTABLISHED'}
    for name,run in [('stable_hub',hub_run),('seh',seh_run)]:
        if args.service not in ('all',name):continue
        print(f'PY_BEND_PRODUCTION {name} BEGIN',flush=True)
        result=run(ROOT,folder/name,args);report['services'][name]=result
        print(f'PY_BEND_PRODUCTION {name} {result["status"]}',flush=True)
        if result.get('error'):print(f'PY_BEND_PRODUCTION_DETAIL {result["error"]}',flush=True)
    write_json(folder/'report.json',report)
    print('PY_BEND_PRODUCTION_SERVICES_GATE NOT_VERIFIED')
    print('SEH_FORMAL_PROOF_GATE NOT_VERIFIED\nSTABLE_HUB_FORMAL_PROOF_GATE NOT_VERIFIED')
    print('REPORT '+str(folder/'report.json'))
    return 2  # Never pass the whole-service gate on subset evidence.
