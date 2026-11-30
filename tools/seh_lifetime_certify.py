"""Source-bound recertification of the deployed Python SEH lifetime repair.

Run from the repository root: python -m tools.seh_lifetime_certify --wsl
Normal certification uses no native candidate, production credential, live tunnel
or remote mutation. Explicit --deploy-certified is a separate authorized operation.
The receipt covers the repaired Python source, bounded live tests and the checked
pure policy/allocator contracts, not a whole-service formal proof.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import time
import uuid

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = 'main-computer.seh.python-lifetime-recertification.v1'
RELAY = 'main_computer/seh/relay.py'
WRITER = 'main_computer/seh/stream_writer.py'
SPEC = 'main_computer/seh/proof.py'
# Reviewed normalized source hashes. Do not repin the historical native build.
REVIEWED = {
    '.dockerignore': '39c588e033b0857ab9e062f6cecbe134f0024de1ff1ab7320906200c4fa79501',
    'deploy/seh/Dockerfile': 'a043e2f82c6f14359550eb908d18ecba98719a7f3f7f823e254076ff9bf39079',
    'main_computer/seh/__init__.py': 'e1e8a4f8d8ae0d6fdd731372b721d6682b4023171e9d386c87c45c8cefa50055',
    RELAY: 'c1b74908c517791db060cbe126c41a54d78f554dfe93b80a2d6e6198a4116ed4',
    WRITER: '724bef6def9f25e6d9edb1960aaa2c2d03b800d90edac5bc3d0f94d154e5b6c1',
    'main_computer/slh/authenticator.py': 'cf6cd22975c2346d9dc9e0d9d02194d0f0e04312aca1ae7a6a7a61ded90dbc74',
    SPEC: '0b5203ba45ce6b785cdcb78b5771e0991f502c16ba04333ee71736bf35dc90bc',
}
IMAGE_INPUTS = tuple(p for p in REVIEWED if p != SPEC)
IMAGE_MODULES = tuple(p for p in IMAGE_INPUTS if p.endswith('.py'))
TESTS = ('tests/test_seh_lifetime_ownership.py', 'tests/test_seh_real_relay.py',
         'tests/test_seh_stream_write_queues.py', 'tests/test_seh_docker_image_contract.py',
         'tests/test_seh_lifetime_certify.py')
CASES = (('unbound', 0), ('regression', 0), ('lifetime_repair', 0),
         ('pending_capacity', 16), ('admin_capacity', 8), ('stream_capacity', 64),
         ('lab_isolation', 0), ('lab_capacity', 2), ('max_frame', 1048576),
         ('oversize_downstream', 1048576))
SUCCESS = 'PYTHON_SEH_LIFETIME_RECERTIFIED'


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def sha(data):
    return hashlib.sha256(data if isinstance(data, bytes) else data.encode('utf-8')).hexdigest()


def normal(data):
    return data.replace(b'\r\n', b'\n')


def reviewed_sources(root):
    result = {}
    for rel, expected in REVIEWED.items():
        path = root / rel
        require(path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(root),
                'Missing/unsafe reviewed source: '+rel)
        data = path.read_bytes()
        require(sha(normal(data)) == expected, 'Reviewed Python SEH source changed: '+rel)
        result[rel] = {'raw_sha256':sha(data), 'lf_sha256':expected}
    return result


def policy_book(root):
    """Reuse only actual Python-side policy laws; do not transfer C evidence."""
    from tools.python3_to_bend2.proof_seh import extract
    from tools.python3_to_bend2.proof_seh_highlevel import extract_relay_policy
    from tools.python3_to_bend2.proof_stateful import extract_writer_guards
    admission, admission_ev = extract(root)
    relay_text = (root / RELAY).read_text(encoding='utf-8')
    relay_defs, relay_ev = extract_relay_policy(relay_text)
    writer_expr, writer_ev = extract_writer_guards((root/WRITER).read_text(encoding='utf-8'))
    fn = next(n for n in ast.parse(admission).body if isinstance(n, ast.FunctionDef) and n.name=='refuse_admission')
    original = ast.parse((root/SPEC).read_text(encoding='utf-8'))
    laws = [n for n in original.body if isinstance(n, ast.FunctionDef) and not n.name.startswith('native_')]
    require(len(laws)==18, 'Unexpected Python-only policy inventory')
    cls = next(n for n in ast.parse(relay_text).body if isinstance(n, ast.ClassDef) and n.name=='SEHRelay')
    methods = {n.name:n for n in cls.body if isinstance(n,ast.FunctionDef)}
    # Extract the actual new guards, with exact AST matching of both condition
    # and control action; abstract only the object-identity observations.
    def extract_guard(method, statement, atoms):
        expected=ast.parse(statement).body[0]
        key=lambda node: ast.dump(node, include_attributes=False)
        rows=[n for n in ast.walk(methods[method]) if isinstance(n,ast.If) and key(n)==key(expected)]
        require(len(rows)==1,'Lifetime guard source changed: '+method)
        mapping={key(ast.parse(expr,mode='eval').body):name for expr,name in atoms.items()}
        seen=[]
        class Abstract(ast.NodeTransformer):
            def visit(self,node):
                k=key(node)
                if k in mapping:
                    seen.append(mapping[k]);return ast.copy_location(ast.Name(id=mapping[k],ctx=ast.Load()),node)
                return super().visit(node)
        # Preserve `is not` polarity as a positive named observation.
        result=Abstract().visit(ast.parse(ast.unparse(rows[0].test),mode='eval').body)
        require(sorted(seen)==sorted(mapping.values()),'Incomplete lifetime guard abstraction')
        return ast.unparse(result), {'line':rows[0].lineno,'ast_sha256':sha(key(rows[0])),'atoms':atoms}
    outbound, out_ev=extract_guard('_send_slh',"if target is None or target is not tunnel:\n    raise ConnectionError('Original authenticated SLH tunnel unavailable')",{'target is None':'missing','target is not tunnel':'different'})
    inbound, in_ev=extract_guard('_handle_slh','if self._client_tunnels.get((lab_id, sid)) is not ws:\n    continue',{'self._client_tunnels.get((lab_id, sid)) is not ws':'different'})
    code=('from tools.python3_to_bend2.proof_system import theorem, assume, prove\n\n'+ast.unparse(fn)+'\n\n'+relay_defs+'\n'
          +f'def python_charge_refusal(frame_limit_hit: bool, stream_limit_hit: bool, aggregate_limit_hit: bool) -> bool:\n    return {writer_expr}\n\n'
          +f'def outbound_refused(missing: bool, different: bool) -> bool:\n    return {outbound}\n\n'
          +f'def inbound_refused(different: bool) -> bool:\n    return {inbound}\n\n'
          +'\n\n'.join(ast.unparse(n) for n in laws)+'\n\n'+'''@theorem
def python_budget_refuses_over_limit(frame_limit_hit: bool, stream_limit_hit: bool, aggregate_limit_hit: bool):
    prove(python_charge_refusal(frame_limit_hit, stream_limit_hit, aggregate_limit_hit) == (frame_limit_hit or stream_limit_hit or aggregate_limit_hit))

@theorem
def old_tunnel_cannot_send(missing: bool, different: bool):
    prove(outbound_refused(missing, different) == (missing or different))

@theorem
def foreign_tunnel_cannot_dispatch(different: bool):
    prove(inbound_refused(different) == different)
''')
    return code, {'admission':admission_ev,'relay':relay_ev,'writer':writer_ev,
                  'outbound_owner':out_ev,'inbound_owner':in_ev,
                  'scope':'SOURCE_LINKED_PYTHON_BOOLEAN_GUARDS_ONLY'}


ALLOC_THEOREMS = ('next_bounded','next_monotone','exhaustion_stops','issued_strict','history_monotone','no_reuse_after_history')


def allocator_book(root):
    # Check actual implementation, including global lock, increment and suffix,
    # before emitting the arithmetic model. No claim of Python interpreter or
    # threading implementation verification is inferred from this mapping.
    tree=ast.parse((root/RELAY).read_text(encoding='utf-8'))
    allocator=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='_new_stream_id')
    expected=ast.parse('''def _new_stream_id() -> str | None:
    global _stream_sequence
    nonce = secrets.token_urlsafe(18)
    with _stream_sequence_lock:
        if _stream_sequence >= _STREAM_SEQUENCE_MAX:
            return None
        _stream_sequence += 1
        return f'{nonce}-{_stream_sequence:016x}'
''').body[0]
    key=lambda n:ast.dump(n,include_attributes=False)
    require(key(allocator)==key(expected),'Unexpected allocator control flow')
    assignments={n.targets[0].id:n.value for n in tree.body if isinstance(n,ast.Assign) and len(n.targets)==1 and isinstance(n.targets[0],ast.Name)}
    for name,expr in {'_STREAM_SEQUENCE_MAX':'(1 << 64) - 1','_stream_sequence':'0','_stream_sequence_lock':'threading.Lock()'}.items():
        require(name in assignments and key(assignments[name])==key(ast.parse(expr,mode='eval').body),'Allocator state drift: '+name)
    return '''import Lean
namespace SEHPythonLifetime

def maxSequence : Nat := 18446744073709551615
def advance (n : Nat) : Nat := if n < maxSequence then n + 1 else n

theorem next_bounded (n : Nat) (h : n ≤ maxSequence) : advance n ≤ maxSequence := by
  unfold advance
  split <;> omega

theorem next_monotone (n : Nat) : n ≤ advance n := by
  unfold advance
  split <;> omega

theorem exhaustion_stops (n : Nat) (h : maxSequence ≤ n) : advance n = n := by
  unfold advance
  split <;> omega

theorem issued_strict (old current : Nat) (h : old ≤ current) (hroom : current < maxSequence) : old < advance current := by
  unfold advance
  split <;> omega

inductive History : Nat → Nat → Prop where
  | initial (n : Nat) : History n n
  | step {a b : Nat} : History a b → History a (advance b)

theorem history_monotone {a b : Nat} (h : History a b) : a ≤ b := by
  induction h with
  | initial => exact Nat.le_refl _
  | @step b _previous ih => exact Nat.le_trans ih (next_monotone b)

theorem no_reuse_after_history {old current : Nat} (h : History old current) (hroom : current < maxSequence) : old < advance current :=
  issued_strict old current (history_monotone h) hroom
'''+'\n'.join('#print axioms '+n for n in ALLOC_THEOREMS)+'\nend SEHPythonLifetime\n'


def allocator_verdict(code, stdout, stderr):
    require(code==0 and not stderr.strip() and 'SEH_ALLOCATOR_KERNEL_OK' in stdout.splitlines(),'Lean rejected allocator arithmetic')
    require(re.search(r'^SEH_LEAN_VERSION=Lean \(version 4\.34\.0(?:,|\s)',stdout,re.M),'Unexpected Lean version')
    require(not re.search(r'\b(error|warning):|sorryAx',stdout,re.I),'Lean diagnostic or unproved theorem')
    results={}
    for line in stdout.splitlines():
        match=re.fullmatch(r"'SEHPythonLifetime\.(\w+)' (?:depends on axioms: \[(.*?)\]|does not depend on any axioms)",line.strip().rstrip('.'))
        if match:
            require(match[1] not in results,'Duplicate allocator theorem audit')
            results[match[1]]=sorted(x.strip() for x in (match[2] or '').split(',') if x.strip())
    require(set(results)==set(ALLOC_THEOREMS) and all(set(x)<={'propext','Classical.choice','Quot.sound'} for x in results.values()),'Incomplete/untrusted allocator theorem audit')
    return results


def check_allocator(folder, source, args):
    from tools.python3_to_bend2.native_execution import _wsl
    from tools.python3_to_bend2.proof_gate import without_launcher_warning
    path=folder/'Allocator.lean';path.write_bytes(source.encode('utf-8'))
    if args.wsl:
        script='''set -eu
lean="$HOME/.elan/toolchains/leanprover--lean4---v4.34.0/bin/lean"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
cat > "$work/Allocator.lean"
printf 'SEH_LEAN_VERSION='
"$lean" --version
"$lean" "$work/Allocator.lean"
printf 'SEH_ALLOCATOR_KERNEL_OK\\n'
'''
        r=_wsl(script,'lean',source=path.read_bytes(),timeout=args.timeout)
        out=without_launcher_warning(r.stdout,wsl=True);err=without_launcher_warning(r.stderr,wsl=True)
    else:
        v=subprocess.run(['lean','--version'],capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=30)
        require(v.returncode==0 and not v.stderr.strip(),'Lean unavailable: '+v.stderr)
        r=subprocess.run(['lean',str(path)],capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=args.timeout)
        out='SEH_LEAN_VERSION='+v.stdout+r.stdout+('SEH_ALLOCATOR_KERNEL_OK\n' if r.returncode==0 else '');err=r.stderr
    (folder/'lean.stdout.txt').write_bytes(out.encode('utf-8'));(folder/'lean.stderr.txt').write_bytes(err.encode('utf-8'))
    try: theorems=allocator_verdict(r.returncode,out,err)
    except Exception as exc: raise RuntimeError(str(exc)+': '+ascii(out+'\n'+err)) from exc
    return {'status':'KERNEL_VERIFIED_SERIAL_ALLOCATOR_MODEL','theorems':theorems,'source_sha256':sha(source),
            'scope':'arbitrary serialized counter history; reviewed Python lock and fixed-width hex formatting correspondence; no cross-process/restart proof'}


def stage(root, context, sources):
    context.mkdir()
    for rel in IMAGE_INPUTS:
        data=(root/rel).read_bytes()
        require(sha(data)==sources[rel]['raw_sha256'],'Source changed during build staging: '+rel)
        path=context/rel;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data)


def probe_source():
    from tools.python3_to_bend2.seh_replacement_docker import DIRECTORY, PROBE_FILES
    from tools.python3_to_bend2.service_ledger_repair import candidate_probe
    return candidate_probe('\n'.join((DIRECTORY/p).read_text(encoding='utf-8') for p in (*PROBE_FILES,'seh_replacement_probe.py')))


def image_binding(docker, image, sources):
    cfg=json.loads(docker.call('image','inspect','--format','{{json .Config}}',image).stdout)
    require(cfg.get('User')=='seh' and cfg.get('Cmd')==['python','-m','main_computer.seh.relay'] and
            '8080/tcp' in (cfg.get('ExposedPorts') or {}) and cfg.get('Healthcheck'),'Unexpected production Docker image contract')
    script='import hashlib,json,os,shutil,sys; from pathlib import Path; print(json.dumps({"uid":os.getuid(),"wget":bool(shutil.which("wget")),"files":{p:hashlib.sha256(Path("/opt/seh",p).read_bytes()).hexdigest() for p in '+repr(IMAGE_MODULES)+'},"python":sys.version}))'
    name='seh-python-source-check-'+docker.token
    result=docker.call(*docker.run_args(name),'--pull=never','--entrypoint','python',image,'-c',script,timeout=30)
    record=json.loads(result.stdout)
    require(record['uid']!=0 and record['wget'] and record['files']=={p:sources[p]['raw_sha256'] for p in IMAGE_MODULES},'Actual image runtime files differ from reviewed Python source')
    return {'status':'VERIFIED_PYTHON_IMAGE_SOURCE',**record}


def write_report(folder, report):
    path=folder/'report.json';scratch=folder/'report.tmp'
    scratch.write_text(json.dumps(report,indent=2,sort_keys=True,ensure_ascii=True)+'\n',encoding='utf-8');scratch.replace(path)


def certify(root, args):
    from tools.python3_to_bend2 import native_execution as native
    from tools.python3_to_bend2.proof_gate import version_ready, verdict, _run_verdict, outcome
    from tools.python3_to_bend2.proof_system import parse, emit, python_evidence
    from tools.python3_to_bend2.seh_docker import Docker
    from tools.python3_to_bend2.seh_replacement_docker import case_run
    folder=root/'runtime/reports/seh_lifetime_certification'/str(time.time_ns());folder.mkdir(parents=True)
    report={'schema':SCHEMA,'status':'INCOMPLETE','formal_gate':'NOT_VERIFIED','production_promotion':False,
            'native_evidence_transferred':False,'scope':'repaired real Python deployment source; not whole-service formal certification',
            'checks':{},'smoke':{}}
    docker=None
    def mark(name,value):
        report['checks'][name]=value;write_report(folder,report)
        print('SEH_PYTHON_CERT',name,value['status'],flush=True)
    try:
        report['source']=reviewed_sources(root);write_report(folder,report)
        print('SEH_PYTHON_CERT SOURCE REVIEWED',flush=True)
        print('SEH_PYTHON_CERT LOCAL_REGRESSIONS BEGIN',flush=True)
        p=subprocess.run([sys.executable,'-m','pytest','-q','--confcutdir=tests',*TESTS],cwd=root,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=args.timeout)
        mark('local_regressions',{'status':'PASS' if p.returncode==0 else 'FAIL',**outcome(p)})
        print(p.stdout,end='',flush=True);require(p.returncode==0,'Python regression suite failed: '+ascii(p.stderr))
        # Separate proof stages retain diagnostics; do not certify partial runs.
        print('SEH_PYTHON_CERT POLICY BEGIN',flush=True)
        code,meta=policy_book(root);book=parse(code);proof=folder/'PROOF.bend';proof.write_bytes(emit(book).encode('utf-8'))
        _, rows=python_evidence(code,book)
        require(all(row['nonvacuity_observed'] and not row['counterexamples'] for row in rows),'Python policy evaluation failed')
        (folder/'policy_source.py').write_bytes(code.encode('utf-8'))
        pre=native.preflight(args.bend,wsl=args.wsl);require(version_ready(pre,wsl=args.wsl),'Bend unavailable: '+pre.detail)
        r=_run_verdict(proof,args.bend,args.wsl,args.timeout)
        status=verdict(r,wsl=args.wsl);mark('policy',{'status':status,'laws':[x.name for x in book.laws],'proof_sha256':sha(proof.read_bytes()),'source_mapping':meta,'python_evaluation':rows,**outcome(r)})
        require(status=='KERNEL_VERIFIED','Policy proof failed: '+ascii(r.stdout+'\n'+r.stderr))
        print('SEH_PYTHON_CERT ALLOCATOR BEGIN',flush=True)
        mark('allocator',check_allocator(folder,allocator_book(root),args))
        print('SEH_PYTHON_CERT IMAGE_BUILD BEGIN',flush=True)
        context=folder/'image-context';stage(root,context,report['source'])
        docker=Docker(args.docker,uuid.uuid4().hex[:16],args.timeout)
        image=docker.build(context,'python-lifetime',context/'deploy/seh/Dockerfile')
        image_id=docker.call('image','inspect','--format','{{.Id}}',image).stdout.strip()
        require(re.fullmatch(r'sha256:[0-9a-f]{64}',image_id),'Missing image identity')
        report['image']={'tag':image,'image_id':image_id};mark('image_binding',image_binding(docker,image_id,report['source']))
        probe=probe_source();(folder/'wire_probe.py').write_bytes(probe.encode('utf-8'));report['probe_sha256']=sha(probe)
        for case,limit in CASES:
            print('SEH_PYTHON_CERT SMOKE',case,'BEGIN',flush=True)
            # Python image is both disposable probe host and actual service.
            # The existing reference mode intentionally does not demand an ELF.
            row=case_run(docker,image_id,image_id,probe,case,limit,'reference')
            report['smoke'][case]=row;write_report(folder,report)
            print('SEH_PYTHON_CERT SMOKE',case,row['status'],flush=True)
            if row['status']!='PASS': print('SEH_PYTHON_CERT DETAIL',ascii(row),flush=True)
        require(set(report['smoke'])=={n for n,_ in CASES} and all(v['status']=='PASS' for v in report['smoke'].values()),'One or more deployed Python image smoke cases failed')
        require(reviewed_sources(root)==report['source'],'Source changed during recertification')
        report['status']=SUCCESS
    except Exception as exc:
        report['error']=str(exc);print('SEH_PYTHON_CERT ERROR',ascii(str(exc)),flush=True)
    finally:
        if docker is not None:
            # Preserve successful image for inspection only; remove disposable containers.
            if report['status']==SUCCESS and report.get('image',{}).get('tag') in docker.images:
                docker.images.remove(report['image']['tag'])
            report['cleanup_errors']=docker.cleanup()
            if report['cleanup_errors']:report['status']='INCOMPLETE_CLEANUP'
        write_report(folder,report)
        print('SEH_PYTHON_CERT',report['status'],flush=True)
        print('SEH_FORMAL_PROOF_GATE NOT_VERIFIED',flush=True)
        print('REPORT',folder/'report.json',flush=True)
    return 0 if report['status']==SUCCESS else 2


def verified_receipt(root, path):
    report=json.loads(path.read_text(encoding='utf-8'))
    require(report.get('schema')==SCHEMA and report.get('status')==SUCCESS and report.get('cleanup_errors')==[],'Recertification has not passed')
    require(report.get('source')==reviewed_sources(root),'Recertified worktree source no longer matches')
    checks=report.get('checks',{})
    require(set(checks)=={'local_regressions','policy','allocator','image_binding'} and
            checks['local_regressions']['status']=='PASS' and checks['policy']['status']=='KERNEL_VERIFIED' and
            checks['allocator']['status']=='KERNEL_VERIFIED_SERIAL_ALLOCATOR_MODEL' and
            checks['image_binding']['status']=='VERIFIED_PYTHON_IMAGE_SOURCE','Incomplete recertification evidence')
    require(set(report.get('smoke',{}))=={n for n,_ in CASES} and all(v['status']=='PASS' for v in report['smoke'].values()),'Incomplete image smoke evidence')
    return report


def deployment_plan(root, args):
    """Verify certified published source; default to read-only deployment planning."""
    from tools.seh_control.git_deployment import git_source, redeploy_canonical_runtime, SEHGitPublicationError
    paths=sorted((root/'runtime/reports/seh_lifetime_certification').glob('*/report.json'),reverse=True)
    receipt=args.receipt or (paths[0] if paths else None)
    require(receipt is not None,'No recertification report; run normal certification first')
    verified_receipt(root,Path(receipt))
    try: published=git_source(root)
    except SEHGitPublicationError as exc:
        print('SEH_PYTHON_CERT PUBLICATION_REQUIRED',str(exc),flush=True)
        if exc.git_command:print(exc.git_command,flush=True)
        return 2
    revision=published['revision']
    # Bind the exact remote Git blobs to the reviewed canonical source, not
    # merely the current worktree or a Git revision string.
    for rel in IMAGE_INPUTS:
        blob=subprocess.run(['git','-C',str(root),'show',revision+':'+rel],capture_output=True,timeout=25,check=True).stdout
        require(sha(normal(blob))==REVIEWED[rel],'Published source differs from certified input: '+rel)
    if getattr(args,'deploy_certified',False):
        require(revision==args.expected_certified_revision,'Published revision changed since approved plan')
        result=redeploy_canonical_runtime(root/'runtime/state',args.network,execute=True,
                certified_revision=revision,expected_application_uuid=args.expected_application_uuid,
                expected_previous_revision=args.expected_previous_revision)
        print(json.dumps(result,indent=2),flush=True)
        return 0 if result.get('status') in ('SEH_REDEPLOY_HARNESS_COMPLETE','CERTIFIED_REVISION_ALREADY_DEPLOYED') else 2
    plan=redeploy_canonical_runtime(root/'runtime/state',args.network,execute=False)
    require(plan.get('status')=='PLAN_ONLY','Canonical redeployment preflight refused')
    require(plan.get('prior_redeployment_phase')!='FAILED','Prior canonical deployment failed; reconcile it before a new deployment')
    result={'status':'READY_FOR_REDEPLOY' if plan['git_revision']==revision else 'CERTIFIED_REVISION_PIN_UPDATE_REQUIRED',
            'application_uuid':plan['application_uuid'],'current_revision':plan['git_revision'],'certified_revision':revision,
            'receipt':str(receipt),'prior_redeployment_phase':plan.get('prior_redeployment_phase'),'remote_mutation':False}
    if 'historical_redeployment' in plan:result['historical_redeployment']=plan['historical_redeployment']
    print(json.dumps(result,indent=2),flush=True)
    return 0 if result['status']=='READY_FOR_REDEPLOY' else 2


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--wsl',action='store_true');p.add_argument('--bend',default='bend');p.add_argument('--docker',default='docker');p.add_argument('--timeout',type=int,default=600)
    p.add_argument('--project-root',type=Path,default=ROOT);p.add_argument('--plan-deploy',action='store_true',help='Read-only published revision and canonical deployment preflight')
    p.add_argument('--receipt',type=Path);p.add_argument('--network',choices=('mainnet','testnet','test','dev'),default='mainnet')
    p.add_argument('--deploy-certified',action='store_true',help='Upgrade exact existing canonical UUID to the certified published revision and verify deployment')
    p.add_argument('--expected-application-uuid');p.add_argument('--expected-previous-revision');p.add_argument('--expected-certified-revision')
    p.add_argument('--execute-mutations',action='store_true');p.add_argument('--yes-i-know-this-mutates-seh',action='store_true')
    args=p.parse_args(argv);root=args.project_root.resolve()
    approvals=(args.execute_mutations,args.yes_i_know_this_mutates_seh,args.expected_application_uuid,args.expected_previous_revision,args.expected_certified_revision)
    if (args.timeout<=0 or (args.receipt and not (args.plan_deploy or args.deploy_certified)) or
            (args.plan_deploy and args.deploy_certified) or
            (args.deploy_certified and not all(approvals)) or
            (not args.deploy_certified and any(approvals))):p.error('Certified deployment requires both mutation approvals and the exact UUID, old and certified revisions; use only one deployment mode')
    if args.plan_deploy or args.deploy_certified:
        try:return deployment_plan(root,args)
        except Exception as exc:print('SEH_PYTHON_CERT DEPLOY_REFUSED' if args.deploy_certified else 'SEH_PYTHON_CERT DEPLOY_PLAN_REFUSED',ascii(str(exc)),flush=True);return 2
    return certify(root,args)


if __name__=='__main__':raise SystemExit(main())
