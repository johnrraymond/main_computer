"""Replay source-linked SEH verification against the retained native candidate.

The gate distinguishes actual proof evidence, arithmetic abstraction and open
refinement obligations. It deliberately cannot certify a whole service before
those refinement theorems exist. No deployment or service startup is performed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import uuid

from . import native_execution as native, cbmc_container
from .deployment import stage_seh, audit_namespace
from .production_policy import compile_candidate, check_context
from .proof_gate import _run_verdict, version_ready, verdict, outcome, without_launcher_warning
from .proof_system import ProofError
from .runnable_seh import SOURCE_PINS, CONTEXT_PINS, require_pins, SMOKE_CASES
from .seh_docker import Docker
from .seh_replacement_docker import REPLACEMENT_RECIPE
from .service_ledger_proof import generate
from .service_ledger_cbmc import check as cbmc_check

ROOT=Path(__file__).resolve().parents[2]
VERSION='4.34.0'
# A proof about a model is not admissible evidence for these stronger claims.
OPEN={
    'SERVICE_SPECIFICATION':'Whole-service specification covering external traces and liveness has not been checked.',
    'PYTHON_OPERATIONAL_SEMANTICS':'Concrete Python heap, exception and concurrency semantics are not formally linked.',
    'WHOLE_MODULE_LINKAGE':'The candidate uses specialized source-pinned lowering.',
    'TRANSLATION_CORRESPONDENCE':'Python-to-Bend whole-service trace refinement has not been proved.',
    'LEDGER_C_REFINEMENT':'Actual C scan, ID selection, heap writes and atomicity must refine the checked summary.',
    'AUTHENTICATION':'Cryptographic observation acquisition and session binding have not been proved.',
    'REPLAY_RESISTANCE':'Nonce freshness and cross-session lifetime refinement are not proved.',
    'ISOLATION':'Actual registry and connection ownership must refine the checked policy.',
    'ROUTING':'End-to-end message delivery refinement is not proved.',
    'FIFO':'Actual queue and socket ordering refinement is not proved.',
    'RESOURCE_ACCOUNTING':'Queue/in-flight ownership and actual ledger conservation correspondence are not proved.',
    'CONCURRENT_EXECUTION':'Scheduler, atomicity and all permitted concrete interleavings are not proved.',
    'EXCEPTION_AND_CANCELLATION':'Concrete cleanup and exception unwinding are not proved.',
    'RESOURCE_RECLAMATION':'Progress under failure and eventual reclamation are not proved.',
    'FOREIGN_EFFECT_CONTRACTS':'Native transport, crypto and runtime implementations lack checked refinement contracts.',
    'PROTOCOL_REFINEMENT':'Full WebSocket and wire protocol conformance is not formally established.',
    'WHOLE_SERVICE_COMPOSITION':'The preceding concrete obligations are not discharged.',
    'NATIVE_EXECUTABLE_SEMANTICS':'Bend/C native compiler semantic preservation is not proved.',
    'DEPLOYMENT_CORRESPONDENCE':'No production deployment attestation or environment refinement is established.',
}


def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def normalized_sha(path):return hashlib.sha256(Path(path).read_bytes().replace(b'\r\n',b'\n')).hexdigest()


def need(condition, detail):
    if not condition:raise ProofError(detail)


def write_json(path, data):
    temporary=path.with_suffix('.tmp')
    temporary.write_text(json.dumps(data,sort_keys=True,indent=2)+'\n',encoding='utf-8')
    temporary.replace(path)


def evidence_file(folder, name):
    need(type(name) is str and Path(name).name==name and name not in ('.','..'),'unsafe evidence filename')
    p=folder/name
    need(p.is_file() and not p.is_symlink() and p.resolve().is_relative_to(folder.resolve()),'missing/unsafe evidence '+name)
    return p


def replay_context(root, previous, fresh):
    """Reconstruct code from current source, never trust the prior status alone."""
    need(previous.is_file() and not previous.is_symlink(),'missing build report')
    saved=json.loads(previous.read_text(encoding='utf-8-sig'))
    need(saved.get('schema')=='py3-bend2.native-seh-candidate.v1' and saved.get('backend')=='seh-policy' and saved.get('status')=='NATIVE_SEH_CANDIDATE_VERIFIED','not an accepted native SEH build report')
    need(saved.get('source_integrity')=='PASS' and not saved.get('cleanup_errors') and saved.get('production_promotion') is False,'previous build was not clean/isolated')
    need(saved.get('policy_kernel',{}).get('status')=='KERNEL_VERIFIED','missing prior policy verdict')
    rows=saved.get('smoke_cases',[])
    need([x.get('name') for x in rows]==list(SMOKE_CASES) and all(x.get('status')=='VERIFIED' and x.get('reference',{}).get('status')=='PASS' and x.get('candidate',{}).get('status')=='PASS' and x['reference'].get('result')==x['candidate'].get('result') for x in rows),'missing or inconsistent prior smoke evidence')
    need(len(rows[1]['candidate']['result'])==40,'incorrect prior regression inventory')
    require_pins(root,SOURCE_PINS)
    old=previous.parent/'candidate'
    need(old.is_dir() and not old.is_symlink(),'retained build context unavailable')
    require_pins(old,CONTEXT_PINS)
    record=compile_candidate(root,fresh)
    require_pins(fresh,CONTEXT_PINS)
    prior=saved['policy_linkage']
    check_context(old,prior)
    need(set(prior['files'])==set(record['files'])==set(CONTEXT_PINS),'incomplete prior context inventory')
    for name in CONTEXT_PINS:
        need(normalized_sha(evidence_file(old,name))==normalized_sha(evidence_file(fresh,name)),'regenerated context mismatch '+name)
    # Dockerfile is not part of compile_candidate's initial file inventory.
    recipe=evidence_file(old,'Dockerfile')
    need(recipe.read_bytes().replace(b'\r\n',b'\n')==REPLACEMENT_RECIPE.encode(),'retained build recipe changed')
    artifact=saved['policy_artifact']
    binary=evidence_file(previous.parent,'seh-native.bin')
    digest=sha(binary)
    need(binary.read_bytes()[:4]==b'\x7fELF','retained artifact is not ELF')
    need(saved['binary_file']==artifact['binary_file']==binary.name and saved['binary_sha256']==artifact['binary_sha256']==digest,'retained binary hash mismatch')
    image=saved['image_id']
    need(isinstance(image,str) and re.fullmatch(r'sha256:[0-9a-f]{64}',image) and artifact['image_id']==image,'inconsistent image identity')
    for field,name in [('proof_sha256','PROOF.bend'),('service_sha256','service.bend'),('dockerfile_sha256','Dockerfile')]:
        need(artifact[field]==sha(evidence_file(old,name)),'prior artifact binding mismatch '+field)
    return saved,record,{'binary_sha256':digest,'image_id':image,'build_report_sha256':sha(previous),
                         'regenerated_context_sha256':record['files'],'prior_smokes':'HISTORICAL_NOT_RERUN'}


def image_identity(image, binary_digest, folder, args):
    """Read the executable out of an unstarted, network-disabled container."""
    docker=Docker(args.docker,uuid.uuid4().hex[:16],args.timeout)
    evidence={'status':'FAILED'}
    try:
        need(docker.call('image','inspect','--format','{{.Id}}',image,timeout=30).stdout.strip()==image,'retained image ID mismatch')
        name='py3-seh-verify-'+docker.token
        docker.containers.append(name)
        docker.call('create','--name',name,'--network','none',image,timeout=30)
        path=folder/'image-seh-native.bin'
        docker.call('cp',name+':/usr/local/bin/seh-native',path,timeout=30)
        need(path.read_bytes()[:4]==b'\x7fELF' and sha(path)==binary_digest,'image executable differs from retained native ELF')
        evidence.update(status='VERIFIED_ARTIFACT_IDENTITY_ONLY',image_id=image,binary_sha256=sha(path))
    except Exception as exc:
        evidence['error']=f'{type(exc).__name__}: {exc}'
    finally:
        evidence['cleanup_errors']=docker.cleanup()
        if evidence['cleanup_errors']:evidence['status']='FAILED'
    return evidence


LEAN_SCRIPT=r'''set -eu
lean=$1
if [ "$lean" = auto ]; then lean="$HOME/.elan/toolchains/leanprover--lean4---v4.34.0/bin/lean"; fi
if ! command -v "$lean" >/dev/null 2>&1; then echo LEAN_NOT_FOUND >&2; exit 127; fi
version=$("$lean" --version)
case "$version" in *"version 4.34.0,"*) ;; *) printf 'LEAN_VERSION_MISMATCH %s\n' "$version" >&2; exit 78;; esac
printf 'SEH_LEAN_VERSION=%s\n' "$version"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
cat > "$work/Ledger.lean"
cd "$work"
"$lean" Ledger.lean
printf 'SEH_LEDGER_LEAN_VERIFIED\n'
'''


def lean_check(path,args):
    try:
        if args.wsl:
            result=native._wsl(LEAN_SCRIPT,args.lean,source=path.read_bytes(),timeout=min(args.timeout,300))
        else:
            raw=subprocess.run(['sh','-c',LEAN_SCRIPT,'seh-ledger',args.lean],input=path.read_bytes(),capture_output=True,timeout=min(args.timeout,300),check=False)
            result=subprocess.CompletedProcess(raw.args,raw.returncode,native._decode(raw.stdout),native._decode(raw.stderr))
        output=without_launcher_warning(result.stdout,wsl=args.wsl)
        error=without_launcher_warning(result.stderr,wsl=args.wsl)
        # Lean success is required, not just a sentinel. Reject warning-based
        # incomplete proofs and any nonstandard axiom in the printed theorem.
        axioms=re.findall(r"depends on axioms: \[([^\]]*)\]",output)
        axiom_names=set(x.strip() for x in axioms[0].split(',') if x.strip()) if len(axioms)==1 else set()
        axiom_free='does not depend on any axioms' in output
        valid=(result.returncode==0 and not error.strip() and output.splitlines().count('SEH_LEDGER_LEAN_VERIFIED')==1
               and 'SEH_LEAN_VERSION=Lean (version 4.34.0,' in output
               and not re.search(r'\b(?:sorryAx|sorry|warning|error)\b',output,re.I)
               and ((len(axioms)==1 and axiom_names<= {'propext','Classical.choice','Quot.sound'}) or (not axioms and axiom_free)))
        infrastructure = 'Wsl/Service/' in output or 'Wsl/Service/' in error
        return {'status':'KERNEL_VERIFIED_ABSTRACT_LEDGER' if valid else ('INFRASTRUCTURE_FAILURE' if infrastructure else 'FAILED_OR_UNAVAILABLE'),**outcome(result),'axioms':sorted(axiom_names)}
    except subprocess.TimeoutExpired as exc:
        return {'status':'TIMEOUT','error':str(exc)}
    except OSError as exc:
        return {'status':'INFRASTRUCTURE_FAILURE','error':str(exc)}


def verify(root, previous, folder, args):
    root=Path(root).resolve();previous=Path(previous).resolve();folder=Path(folder).resolve()
    folder.mkdir(parents=True,exist_ok=False)
    report={'schema':'py3-bend2.whole-service-evidence.v1','service':'seh','gate':'NOT_VERIFIED','production_promotion':False,
            'obligations':{key:{'status':'NOT_ESTABLISHED','reason':value} for key,value in OPEN.items()},'evidence':{}}
    ev=report['evidence']
    def mark(key,value):
        ev[key]=value;write_json(folder/'report.json',report);print('SEH_VERIFY',key,value['status'],flush=True)
    try:
        print('SEH_VERIFY RECONSTRUCT_SOURCE BEGIN',flush=True)
        with stage_seh(root) as (stage,manifest,check):
            report['deployment']=manifest
            report['source_census']=audit_namespace(stage,stage/'main_computer/seh/relay.py')
            saved,record,artifact=replay_context(root,previous,folder/'candidate')
            mark('SOURCE_INTEGRITY',{'status':'VERIFIED_PINNED_CONTEXT','source_pins':SOURCE_PINS})
            mark('RETAINED_BUILD_PROVENANCE',{'status':'VERIFIED_HASH_LINKAGE_ONLY',**artifact})
            ledger=generate(folder/'candidate',folder/'ledger')
            report['ledger']=ledger
            # Cheap readiness probes first. An unresponsive host is not a failed theorem.
            pre=native.preflight(args.bend,wsl=args.wsl)
            ready=version_ready(pre,wsl=args.wsl)
            mark('BEND_PREFLIGHT',{'status':'READY' if ready else 'INFRASTRUCTURE_FAILURE','detail':pre.detail})
            try:
                probe=cbmc_container.call(args.docker,'info','--format','{{.ServerVersion}}',timeout=30)
                docker_ready=probe.returncode==0 and bool(probe.stdout.strip())
                mark('DOCKER_PREFLIGHT',{'status':'READY' if docker_ready else 'INFRASTRUCTURE_FAILURE',**outcome(probe)})
            except (OSError,subprocess.SubprocessError) as exc:
                docker_ready=False
                mark('DOCKER_PREFLIGHT',{'status':'INFRASTRUCTURE_FAILURE','error':str(exc)})
            if ready and docker_ready:
                mark('LEDGER_ARITHMETIC',lean_check(folder/'ledger'/'Ledger.lean',args))
                try:
                    checked=_run_verdict(folder/'candidate'/'PROOF.bend',args.bend,args.wsl,min(args.timeout,300))
                    mark('POLICY_KERNEL',{'status':verdict(checked,wsl=args.wsl),**outcome(checked),'laws':record['proof_laws']})
                except (OSError,subprocess.SubprocessError) as exc:
                    mark('POLICY_KERNEL',{'status':'INFRASTRUCTURE_FAILURE','error':str(exc)})
                mark('NATIVE_ARTIFACT_CORRESPONDENCE',image_identity(artifact['image_id'],artifact['binary_sha256'],folder,args))
                # The local C checks consume regenerated, source-pinned C, not
                # the historical Docker image or its binary. A missing or
                # mismatched image must still fail artifact certification, but
                # must not suppress independent source-level proof evidence.
                # Retain the cheap proof/readiness guards before expensive CBMC.
                prerequisites={'LEDGER_ARITHMETIC':'KERNEL_VERIFIED_ABSTRACT_LEDGER','POLICY_KERNEL':'KERNEL_VERIFIED'}
                blocked=[k for k,status in prerequisites.items() if ev[k]['status']!=status]
                if getattr(args,'skip_cbmc',False):
                    mark('CONCRETE_C_LEDGER',{'status':'NOT_RUN_BY_REQUEST'})
                elif blocked:
                    mark('CONCRETE_C_LEDGER',{'status':'NOT_RUN_PREREQUISITE_FAILED','blocked_by':blocked})
                else:
                    mark('CONCRETE_C_LEDGER',cbmc_check(folder/'ledger'/'ledger_harness.c',folder/'ledger',args))
                    if ev['CONCRETE_C_LEDGER']['status']=='VERIFIED_CUTPOINTS_REVIEWED_COMPOSITION':
                        report['obligations']['LEDGER_C_REFINEMENT']['reason']='All local C cutpoint obligations verified; reviewed projection and induction/composition rule not independently kernel-checked. Caller serialization and ownership remain open.'
            else:
                for key in ('LEDGER_ARITHMETIC','POLICY_KERNEL','NATIVE_ARTIFACT_CORRESPONDENCE','CONCRETE_C_LEDGER'):
                    mark(key,{'status':'NOT_RUN_INFRASTRUCTURE_UNAVAILABLE'})
            # The proof input and exact original source must remain stable
            # throughout external checker and Docker interactions.
            check();require_pins(root,SOURCE_PINS);check_context(folder/'candidate',record)
            for name,digest in ledger['files'].items():need(sha(folder/'ledger'/name)==digest,'ledger proof artifact changed '+name)
            need(sha(previous)==artifact['build_report_sha256'],'prior build report changed during verification')
            need(sha(previous.parent/'seh-native.bin')==artifact['binary_sha256'],'retained ELF changed during verification')
            report['source_integrity']='PASS'
    except Exception as exc:
        report['error']=f'{type(exc).__name__}: {exc}'
        print('SEH_VERIFY ERROR',report['error'],flush=True)
    finally:
        report['trust_assumptions']=['Bend/Lean checker implementation and standard logical axioms','source-pinned C arithmetic summary is a reviewed abstraction, not a verified extraction','serialized ledger calls and correct identity/ownership observations','Docker and filesystem report exact artifact bytes','native compiler, C runtime, OS, crypto and network effects remain unverified']
        # No report field, old acceptance result or partial proof can promote
        # the service. Whole-service composition requires concrete checked
        # theorem producers not implemented by this patch.
        write_json(folder/'report.json',report)
    return report


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('service',choices=('seh',))
    parser.add_argument('--build-report',type=Path,required=True,help='retained report from build --backend seh-policy')
    parser.add_argument('--project-root',type=Path,default=ROOT)
    parser.add_argument('--wsl',action='store_true');parser.add_argument('--bend',default='bend');parser.add_argument('--lean',default='auto')
    parser.add_argument('--docker',default='docker');parser.add_argument('--cbmc',default='auto',help='auto uses installed pinned Docker image; other values explicitly select a local checker');parser.add_argument('--timeout',type=int,default=3600)
    parser.add_argument('--skip-cbmc',action='store_true',help='only check source, Lean, Bend and native artifact identity')
    parser.add_argument('--cbmc-memory-mb',type=int,default=4096)
    parser.add_argument('--cbmc-cpus',type=float,default=2.0)
    parser.add_argument('--cbmc-timeout',type=int,default=300,help='maximum seconds per local ledger obligation')
    args=parser.parse_args(argv)
    if args.timeout<1 or args.cbmc_timeout<1:parser.error('timeouts must be positive')
    if args.cbmc_memory_mb<256 or not 0.1<=args.cbmc_cpus<=64:parser.error('invalid CBMC resource limits')
    root=args.project_root.resolve()
    folder=root/'runtime'/'reports'/'python3_to_bend2_service_verification'/uuid.uuid4().hex[:16]
    result=verify(root,args.build_report,folder,args)
    for name,row in result['obligations'].items():print('SEH_VERIFY',name,row['status'],flush=True)
    print('SEH_FORMAL_PROOF_GATE',result['gate'],flush=True)
    print('REPORT',folder/'report.json',flush=True)
    return 2
