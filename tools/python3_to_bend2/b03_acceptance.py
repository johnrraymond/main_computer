"""Stable Hub B03: source audit, source-linked proof gate and actual native build.

No production connectivity, funds, Docker deployment or Python fallback. A
source-only run prepares evidence, but is deliberately not kernel acceptance.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import uuid
from . import native_execution as native, proof_gate
from .proof_stable_hub import inventory
from .proof_system import ProofError
from .service_verification import lean_check
from .service_objects_gate import project_attempt
from .stable_hub_compile import census, fingerprint, ENTRY
from .b03_native_bindings import transaction_gate, credit_gate
from .b03_http_binding import http_gate
from .b03_http_linked import linked_http_gate
from .b03_url_binding import url_gate
from .b03_module_lifecycle import module_gate
from .b03d_records import records_gate
from .b03d_generator_import import generator_import_gate
from .coolify import discover, HUB_CONTRACT

ROOT=Path(__file__).resolve().parents[2]
REFERENCE_TESTS=('tests/test_stable_hub_fdb_atomic_accounting.py','tests/test_stable_hub_financial_privacy.py','tests/test_law_stable_hub.py')


def sha(b):return hashlib.sha256(b).hexdigest()


def run(root,folder,args):
    root=Path(root).resolve();folder=Path(folder).resolve();folder.mkdir(parents=True,exist_ok=False)
    report={'schema':'py3-bend2.b03-stable-hub.v1','scope':'DISPOSABLE_PROOF_AND_BUILD_ONLY','production_promotion':False,'service_functional_equivalence':'NOT_ESTABLISHED','stages':{},'status':'B03_INCOMPLETE'}
    stages=report['stages']
    def save():
        p=folder/'report.json';tmp=folder/'report.tmp';tmp.write_text(json.dumps(report,indent=2,sort_keys=True)+'\n',encoding='utf-8');tmp.replace(p)
    def stage(name,action):
        print('B03',name,'BEGIN',flush=True)
        try: row=action()
        except Exception as exc:row={'status':'ERROR','diagnostic':f'{type(exc).__name__}: {exc}'}
        stages[name]=row;print('B03',name,row['status'],flush=True)
        if row.get('diagnostic'):print(str(row['diagnostic']).encode(sys.stdout.encoding or 'utf-8',errors='backslashreplace').decode(sys.stdout.encoding or 'utf-8'),flush=True)
        save();return row
    report['limitations']=[ 'Module lifecycle ABI is closed-world static imports with partial initialization and fatal startup errors; dynamic import/reload, namespace rebinding, arbitrary dataclass post-init protocols and arbitrary exception constructors are not linked. The financial records gate is isolated from production package initialization and covers scoped ASCII normalization, post-init and replace; other protocols and bounded integer power require native validation.','Conditional local proof cutpoints, not whole-service verification or proof of compiler correctness.','Injected SDK callback ABI is not live FoundationDB transactional refinement; real commit/conflict acceptance remains required.', 'The credit service ABI admits scalar values only. Full native functional acceptance remains required.','Temporal not enrolled for implementation or execution; static closure may still contain conditional imports.', 'HTTP linked lifecycle ABI covers ordinary cross-module inheritance, synchronous admission, request dispatch and cleanup; deferred rejection queues, full Hub resource hooks, exact stdlib metadata, dynamic native limits and graceful shutdown parity remain unverified.', 'Outbound urllib ABI is bounded ASCII, direct HTTP(S), buffered bodies, explicit total timeouts; redirects, custom openers and private HTTPS VPN routing are not linked and configured private routes fail closed.']
    service=None;before={};spec_before=None
    def source_audit():
        nonlocal service,before
        service=next(s for s in discover(root) if s.name=='stable_hub')
        paths=set(service.modules)|set(service.required)|{HUB_CONTRACT}
        before=fingerprint(root,paths)
        return {'status':'STATIC_CLOSURE_INVENTORIED','scope':'DECLARED_STATIC_DEPLOYMENT_CLOSURE_NOT_REACHABILITY_PROOF','modules':list(service.modules),'missing_inputs':list(service.missing),'external':list(service.external),'dynamic_sites':list(service.dynamic_import_sites),'source_sha256':before,'census':census(root,service),'excluded_optional_subsystem':'Temporal (not executed or implemented in this campaign)'}
    stage('source_audit',source_audit)
    generated=None
    def laws():
        nonlocal generated,spec_before
        generated=inventory(root);lean,negatives,work,meta=generated;spec_before=meta['input_sha256']
        (folder/'StableHubLaws.lean').write_bytes(lean.encode())
        report['proof_provenance']=meta
        return {'status':'SOURCE_LINKED_LAWS_PREPARED','arithmetic_laws':len(meta['arithmetic_laws']),'arithmetic_projections':len(meta['arithmetic_projections']),'decision_contracts':len(meta['decision_contracts']),'lifecycle_laws':len(meta['lifecycle_laws']),'context_pins':meta['context_pins'],'review_census_sites':len(meta['decision_and_update_census']),'arith_artifact_sha256':sha(lean.encode()),'mutations':len(negatives)+sum(w[2]=='false' for w in work)}
    stage('python_laws',laws)
    def arithmetic():
        if generated is None:return {'status':'BLOCKED_BY_SOURCE_LINKAGE'}
        lean,negative,_,_=generated
        positive={'status':'NOT_REQUESTED_SOURCE_ONLY'} if args.source_only else lean_check(folder/'StableHubLaws.lean',args)
        rows=[]
        for name,text,meta in negative:
            path=folder/('mutation_'+name+'.lean');path.write_bytes(text.encode())
            result={'status':'NOT_REQUESTED_SOURCE_ONLY'} if args.source_only else lean_check(path,args)
            # A missing kernel, timeout, generic parser error or source pin
            # failure cannot count as a mathematical rejection.
            output=result.get('stdout','')+'\n'+result.get('stderr','')
            rejected=(positive['status']=='KERNEL_VERIFIED_ABSTRACT_LEDGER' and result.get('exit',0)!=0 and 'SEH_LEAN_VERSION=Lean (version 4.34.0,' in output and re.search(r'omega.*(?:could not prove|failed)',output,re.I) is not None and meta['counterexample'] is not None)
            rows.append({'name':name,'artifact_sha256':sha(text.encode()),'source_mutation':meta,'kernel':result,'mathematical_rejection':rejected})
        ok=positive['status']=='KERNEL_VERIFIED_ABSTRACT_LEDGER' and all(r['mathematical_rejection'] for r in rows)
        return {'status':'KERNEL_VERIFIED_SOURCE_LINKED_INTEGER_SUBSET' if ok else ('SOURCE_ONLY_PREPARED' if args.source_only else 'INTEGER_PROOF_GATE_NOT_VERIFIED'),'positive':positive,'negative_controls':rows}
    stage('integer_laws',arithmetic)
    def decisions():
        if generated is None:return {'status':'BLOCKED_BY_SOURCE_LINKAGE'}
        _,_,work,_=generated
        ready=False if args.source_only else proof_gate.version_ready(native.preflight(args.bend,wsl=args.wsl),wsl=args.wsl)
        rows=[]
        for name,source,expectation in work:
            row=proof_gate.run_case(name,source,folder/name,bend=args.bend,wsl=args.wsl,timeout=args.timeout,ready=ready,expected=expectation)
            rows.append(row);print('B03 proof',name,row['status'],flush=True)
        # Verified rejection must be mathematical, not an unsupported form.
        ok=ready and all(r['status']==('VERIFIED_SUBSET' if r['expectation']=='valid' else 'VERIFIED_REJECTION') and (r['expectation']!='false' or (r['kernel']=='PROOF_REJECTED' and any(l.get('counterexamples') for l in r.get('laws',[])))) for r in rows)
        finite_ok=all(bool(r.get('laws')) and (not any(l['counterexamples'] or not l['nonvacuity_observed'] for l in r['laws']) if r['expectation']=='valid' else any(l['counterexamples'] for l in r['laws'])) for r in rows)
        return {'status':'KERNEL_VERIFIED_SOURCE_LINKED_DECISIONS' if ok else ('SOURCE_ONLY_PREPARED' if args.source_only and finite_ok else 'DECISION_PROOF_GATE_NOT_VERIFIED'),'finite_evidence_pass':finite_ok,'toolchain_ready':ready,'cases':rows}
    stage('decision_laws',decisions)
    def reference():
        if args.skip_reference_tests:return {'status':'NOT_REQUESTED'}
        # The unrelated repository-wide browser-build hook writes into the tree.
        # These two isolated reference suites use no custom conftest fixtures.
        flags=['--noconftest','-p','no:cacheprovider'] if os.environ.get('PY2BEND_EXECUTION_BACKEND')=='docker-v1' else []
        result=subprocess.run([sys.executable,'-m','pytest','-q',*flags,*REFERENCE_TESTS],cwd=root,capture_output=True,text=True,timeout=args.timeout,check=False)
        return {'status':'PYTHON_REFERENCE_PASS' if result.returncode==0 else 'PYTHON_REFERENCE_FAIL','scope':'EXISTING_TRANSACTIONAL_FAKE_AND_PRIVACY_TESTS_NOT_LIVE_FDB','exit':result.returncode,'tests':REFERENCE_TESTS,'stdout':result.stdout[-16000:],'stderr':result.stderr[-16000:]}
    stage('reference_tests',reference)
    if not args.proof_only:
        stage('native_fdb_callback_abi',lambda:transaction_gate(root,folder/'fdb_callback_abi',args))
        stage('native_credit_service_abi',lambda:credit_gate(root,folder/'credit_service_abi',args))
        stage('native_http_handler_abi',lambda:http_gate(root,folder/'http_handler_abi',args))
        stage('native_http_linked_lifecycle',lambda:linked_http_gate(root,folder/'http_linked_lifecycle',args))
        stage('native_outbound_url_abi',lambda:url_gate(root,folder/'outbound_url_abi',args))
        stage('native_module_lifecycle_abi',lambda:module_gate(root,folder/'module_lifecycle_abi',args))
        stage('native_financial_records',lambda:records_gate(root,folder/'financial_records',args))
        stage('native_generator_import',lambda:generator_import_gate(root,folder/'generator_import',args))
        stage('actual_stable_hub_entry',lambda:project_attempt(root,ENTRY,folder/'actual_hub',bend=args.bend,wsl=args.wsl,timeout=args.timeout,source_only=args.source_only,service_entry=True,without_temporal=getattr(args,'without_temporal',False)))
    else:stages['actual_stable_hub_entry']={'status':'NOT_REQUESTED_PROOF_ONLY'}
    def integrity():
        if generated is None or not before:return {'status':'NOT_ESTABLISHED'}
        same=fingerprint(root,before)==before and inventory(root)==generated
        return {'status':'PASS' if same else 'FAIL'}
    stage('source_integrity',integrity)
    proof_ok=(stages['integer_laws']['status']=='KERNEL_VERIFIED_SOURCE_LINKED_INTEGER_SUBSET' and stages['decision_laws']['status']=='KERNEL_VERIFIED_SOURCE_LINKED_DECISIONS' and stages['source_integrity']['status']=='PASS' and stages['reference_tests']['status']=='PYTHON_REFERENCE_PASS')
    report['proof_gate']='B03_SCOPED_SOURCE_LAWS_VERIFIED' if proof_ok else 'NOT_VERIFIED'
    report['native_binding_gate']='SCOPED_NATIVE_BINDINGS_PASS' if stages.get('native_fdb_callback_abi',{}).get('status')=='FDB_CALLBACK_NATIVE_SDK_FIXTURE_PASS' and stages.get('native_credit_service_abi',{}).get('status')=='CREDIT_SERVICE_ABI_NATIVE_PASS' else 'NOT_VERIFIED'
    report['http_binding_gate']=stages.get('native_http_handler_abi',{}).get('status','NOT_REQUESTED')
    report['http_lifecycle_gate']=stages.get('native_http_linked_lifecycle',{}).get('status','NOT_REQUESTED')
    report['outbound_url_gate']=stages.get('native_outbound_url_abi',{}).get('status','NOT_REQUESTED')
    report['module_lifecycle_gate']=stages.get('native_module_lifecycle_abi',{}).get('status','NOT_REQUESTED')
    report['financial_records_gate']=stages.get('native_financial_records',{}).get('status','NOT_REQUESTED')
    report['generator_import_gate']=stages.get('native_generator_import',{}).get('status','NOT_REQUESTED')
    report['limitations'].append('Generator/import acceptance is synchronous iteration and closed-world runtime imports; send/throw/close, suspended cleanup, arbitrary dynamic imports and native extension loading are not linked.')
    # Deliberately never promote an emitted/built binary to a functional pass.
    report['status']='B03_SCOPED_SOURCE_LAWS_VERIFIED' if proof_ok and args.proof_only else ('B03_PROOFS_VERIFIED_NATIVE_BUILT_FUNCTIONAL_PENDING' if proof_ok and report['native_binding_gate']=='SCOPED_NATIVE_BINDINGS_PASS' and report['http_binding_gate']=='HTTP_HANDLER_ABI_NATIVE_DIFFERENTIAL_PASS' and report['http_lifecycle_gate']=='HTTP_LINKED_LIFECYCLE_NATIVE_DIFFERENTIAL_PASS' and report['outbound_url_gate']=='OUTBOUND_URL_ABI_NATIVE_DIFFERENTIAL_PASS' and report['module_lifecycle_gate']=='MODULE_LIFECYCLE_ABI_NATIVE_DIFFERENTIAL_PASS' and report['financial_records_gate']=='FINANCIAL_RECORDS_NATIVE_DIFFERENTIAL_PASS' and report['generator_import_gate']=='GENERATOR_IMPORT_NATIVE_DIFFERENTIAL_PASS' and stages['actual_stable_hub_entry']['status']=='SERVICE_ENTRY_NATIVE_BUILT_NOT_CERTIFIED' else 'B03_INCOMPLETE')
    save();print('B03',report['status'],flush=True);return report


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--project-root',type=Path,default=ROOT);p.add_argument('--wsl',action='store_true');p.add_argument('--bend',default='bend');p.add_argument('--lean',default='auto');p.add_argument('--timeout',type=int,default=600);p.add_argument('--source-only',action='store_true');p.add_argument('--proof-only',action='store_true');p.add_argument('--skip-reference-tests',action='store_true')
    p.add_argument('--without-temporal',action='store_true',help='Explicit non-Temporal native Hub profile (refuses startup if configured)')
    a=p.parse_args(argv)
    if a.wsl:p.error('DIRECT_WSL_RETIRED: omit --wsl to use Docker')
    if not a.source_only:
        from .docker_toolchain import route_campaign
        routed=route_campaign('b03_acceptance',argv)
        if routed is not None:return routed
    root=a.project_root.resolve();folder=root/'runtime/reports/python3_to_bend2_b03'/f'{time.time_ns()}-{uuid.uuid4().hex[:8]}'
    r=run(root,folder,a);print('REPORT '+str(folder/'report.json'),flush=True)
    return 0 if r['status']=='B03_SCOPED_SOURCE_LAWS_VERIFIED' else 2

if __name__=='__main__':raise SystemExit(main())
